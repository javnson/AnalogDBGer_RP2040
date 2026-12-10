using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

internal sealed class DeviceWindow : Form
{
    internal event Action DevicesChanged;
    protected override void WndProc(ref Message m)
    {
        base.WndProc(ref m);
        if (m.Msg == 0x219 && m.WParam.ToInt64() == 7 && DevicesChanged != null)
            DevicesChanged();  // WM_DEVICECHANGE / DBT_DEVNODES_CHANGED
    }
}

internal sealed class ALLinkTray : ApplicationContext
{
    private readonly DeviceWindow window = new DeviceWindow();
    private readonly ContextMenuStrip menu = new ContextMenuStrip();
    private readonly NotifyIcon icon = new NotifyIcon();
    private readonly ToolStripMenuItem status = new ToolStripMenuItem();
    private readonly ToolStripMenuItem devices = new ToolStripMenuItem("选择 Pico");
    private readonly ToolStripMenuItem details = new ToolStripMenuItem("查看错误");
    private readonly ToolStripMenuItem quit = new ToolStripMenuItem("退出并卸载");
    private readonly System.Windows.Forms.Timer debounce = new System.Windows.Forms.Timer { Interval = 500 };
    private readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    private readonly StringBuilder output = new StringBuilder();
    private string[] available = new string[0];
    private string active, pending, lastError;
    private Process bridge;
    private bool quitting, stopping;

    private ALLinkTray()
    {
        var handle = window.Handle;
        window.DevicesChanged += delegate { debounce.Stop(); debounce.Start(); };
        debounce.Tick += delegate { debounce.Stop(); RefreshDevices(); };
        status.Enabled = false;
        details.Visible = false;
        details.Click += delegate { MessageBox.Show(lastError, "AL-Link", MessageBoxButtons.OK, MessageBoxIcon.Information); };
        quit.Click += delegate { quitting = true; pending = null; StopBridge(); };
        menu.Items.Add(status);
        menu.Items.Add(devices);
        menu.Items.Add(details);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(quit);
        menu.Opening += delegate { RefreshDevices(); };
        icon.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        icon.ContextMenuStrip = menu;
        icon.MouseClick += delegate(object sender, MouseEventArgs e) {
            if (e.Button == MouseButtons.Left) menu.Show(Cursor.Position);
        };
        SetStatus("正在查找 Pico");
        icon.Visible = true;
        window.BeginInvoke(new Action(delegate {
            RefreshDevices();
            if (available.Length > 1) menu.Show(Cursor.Position);
        }));
    }

    private void SetStatus(string text)
    {
        status.Text = text;
        icon.Text = "AL-Link · " + text;
    }

    private void Report(string message)
    {
        if (lastError != message) icon.ShowBalloonTip(4000, "AL-Link", message, ToolTipIcon.Warning);
        lastError = message;
        details.Visible = true;
    }

    private void RefreshDevices()
    {
        if (quitting) return;
        string[] found;
        try
        {
            var start = new ProcessStartInfo(Path.Combine(root, @"drivers\bind-al.exe"), "--list");
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.RedirectStandardOutput = true;
            using (var probe = Process.Start(start))
            {
                string lines = probe.StandardOutput.ReadToEnd();
                probe.WaitForExit();
                if (probe.ExitCode != 0) throw new IOException("无法枚举 Pico，请从完整的新配置包启动。");
                found = lines.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
                    .Where(s => Regex.IsMatch(s, @"\A[0-9A-Fa-f]{8}\z")).Select(s => s.ToUpperInvariant())
                    .Distinct().OrderBy(s => s).ToArray();
            }
        }
        catch (Exception error)
        {
            SetStatus("枚举失败");
            Report(error.Message);
            return;
        }
        bool changed = !available.SequenceEqual(found);
        available = found;
        while (devices.DropDownItems.Count > 0) devices.DropDownItems[0].Dispose();
        devices.Enabled = found.Length > 0;
        foreach (string serial in found)
        {
            string selection = serial;
            var item = new ToolStripMenuItem("Pico · " + serial);
            item.Checked = serial == active;
            item.Click += delegate { SelectDevice(selection); };
            devices.DropDownItems.Add(item);
        }
        if (active != null && !found.Contains(active)) { StopBridge(); return; }
        if (bridge == null && changed && found.Length == 1) SelectDevice(found[0]);
        else if (bridge == null && (changed || !details.Visible))
            SetStatus(found.Length == 0 ? "等待接入 Pico" : "请选择 Pico");
    }

    private void SelectDevice(string serial)
    {
        if (quitting || (serial == active && !stopping)) return;
        if (bridge != null)
        {
            pending = serial;
            StopBridge();
            return;
        }
        active = serial;
        lastError = null;
        details.Visible = false;
        lock (output) output.Clear();
        SetStatus(serial + " · 正在挂载");
        var start = new ProcessStartInfo("python.exe",
            "-u al-link-loopback.py --tray --dll al-cyusb.dll --serial " + serial);
        start.WorkingDirectory = Path.Combine(root, "al-loopback");
        start.UseShellExecute = false;
        start.CreateNoWindow = true;
        start.RedirectStandardInput = start.RedirectStandardError = start.RedirectStandardOutput = true;
        start.StandardErrorEncoding = start.StandardOutputEncoding = Encoding.UTF8;
        start.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        var proc = new Process { StartInfo = start, EnableRaisingEvents = true };
        proc.OutputDataReceived += Receive;
        proc.ErrorDataReceived += Receive;
        proc.Exited += delegate { window.BeginInvoke(new Action(delegate { Finished(proc); })); };
        bridge = proc;
        try
        {
            proc.Start();
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
        }
        catch (Win32Exception error)
        {
            bridge = null;
            active = null;
            proc.Dispose();
            SetStatus("启动失败");
            Report("请确认 64 位 Python 已加入 PATH。\n" + error.Message);
        }
    }

    private void Receive(object sender, DataReceivedEventArgs e)
    {
        if (String.IsNullOrWhiteSpace(e.Data)) return;
        Match ready = Regex.Match(e.Data, @"^READY ([0-9a-fA-F]{8}) (\d+)$");
        if (!ready.Success)
        {
            lock (output)
            {
                output.AppendLine(e.Data);
                if (output.Length > 3000) output.Remove(0, output.Length - 3000);
            }
            return;
        }
        window.BeginInvoke(new Action(delegate {
            if (stopping || sender != bridge) return;
            SetStatus(String.Format("{0} · 已挂载到端口 {1}", ready.Groups[1], ready.Groups[2]));
            icon.ShowBalloonTip(3000, "AL-Link 已就绪", "可以在 TD 中选择 Cable 0。", ToolTipIcon.Info);
        }));
    }

    private void StopBridge()
    {
        if (bridge == null) { if (quitting) ExitThread(); return; }
        if (stopping) return;
        stopping = true;
        SetStatus("正在卸载…");
        bridge.StandardInput.Close();
    }

    private void Finished(Process proc)
    {
        proc.WaitForExit();
        bool failed = proc.ExitCode != 0;
        proc.Dispose();
        bridge = null;
        active = null;
        if (failed || !stopping)
        {
            string detail;
            lock (output) detail = output.ToString().Trim();
            if (detail.Length == 0) detail = "连接已结束，可以在菜单中重新选择 Pico。";
            Report(detail);
            if (quitting && failed) MessageBox.Show(detail, "AL-Link 卸载失败");
        }
        stopping = false;
        if (quitting) { ExitThread(); return; }
        string next = pending;
        pending = null;
        SetStatus(available.Length == 0 ? "等待接入 Pico" : "请选择 Pico");
        if (!failed && next != null && available.Contains(next)) SelectDevice(next);
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            icon.Visible = false;
            debounce.Dispose();
            menu.Dispose();
            icon.Dispose();
            window.Dispose();
        }
        base.Dispose(disposing);
    }

    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        bool first;
        using (var mutex = new Mutex(true, @"Local\AnalogDBGer.ALLinkTray", out first))
        {
            if (!first)
            {
                MessageBox.Show("AL-Link 已经运行，请查看通知区域的图标。", "AL-Link");
                return;
            }
            using (var tray = new ALLinkTray()) Application.Run(tray);
        }
    }
}
