# 在 Windows 上同时使用 Keil 和 TD

本文记录实板已验证的 REV_0101 镜像。当前源码默认构建 REV_7921；三个可选镜像及新 INF 的适用范围见[功能宏与多设备部署](profiles.md)。

官方 Raspberry Pi Pico 运行 [pico-native.uf2](firmware/pico-native.uf2) 后，通过一根 USB 线提供以下两个接口。使用[现有双板接线](dual-debug.md)，两块目标板各自供电。

| Windows 设备 | 驱动 | 用途 |
|---|---|---|
| USB Composite Device，336C:1001，序列号 E6609CB2D3346F2A | usbccgp | 拆分两个接口 |
| MI_00，Anlogic AL-Link | ANLOCYUSB | TD 下载、ChipWatcher |
| MI_01，USB 输入设备 / 供应商定义的 HID | Windows HID | Keil CMSIS-DAP Debugger、原版 pyOCD |

## 日常使用

1. 打开 H743 的 µVision 工程。在 **Options for Target → Debug → Use** 中选 **CMSIS-DAP Debugger**，进入 **Settings**，端口选 **SW**，初次测试可选 **1 MHz**。有多支探针时选择上表的序列号。现有接线没有 NRST，连接运行中的程序可选普通连接或 Attach。观察已有程序时，关闭 **Load Application at Startup** 和 **Utilities → Update Target before Debugging**，按需加载与目标程序匹配的符号。
2. 在 TD 选择 **AL-Link / Cable 0**，以 JTAG 模式加载板级位流。当前实测使用上一级实验目录的 `target/EG4S_280039C_TEST_LED.bit`。在 FPGA 工程中打开 `dsp_vire.cwc`，点击 **Single trigger** 采样。此次位流下载至 SRAM，掉电后需重新配置。
3. 使用 GDB 时先退出 Keil 的 STM32 调试会话，然后在仓库根目录运行以下命令。TD 可持续使用。HID 和兼容 Bulk 共用一个 SWD 控制器，同一时间使用一个 STM32 客户端。

```powershell
.\.venv\Scripts\pyocd.exe list --probes
.\.venv\Scripts\pyocd.exe gdbserver -u E6609CB2D3346F2A -t stm32h743xx -M attach -f 1000000
```

## 在另一台 Windows 电脑上安装

先安装 TD 随附的签名 AL-Link 驱动。该驱动匹配整机硬件 ID，本机首次插入时它抢先绑定父设备并报 Code 10。解决办法是为这支 Pico 的父设备指定微软复合驱动，再把安路驱动绑定到它的 MI_00 子接口。MI_01 自动使用 Windows HID。本机签名安路驱动版本为 1.2.3.20。[微软复合设备枚举说明](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/enumeration-of-the-composite-parent-device) · [微软按实例安装驱动的 API](https://learn.microsoft.com/en-us/windows/win32/api/newdev/nf-newdev-diinstalldevice)

1. 在设备管理器中找到 Pico，查看“设备实例路径”，记下末尾的 16 位序列号。以下命令使用本机序列号。用 `pnputil /enum-devices /instanceid 'USB\VID_336C&PID_1001\E6609CB2D3346F2A' /drivers` 查找提供商为 Anlogic、原始名称为 anlocyusb.inf 的已发布 INF。本机为 oem9.inf，其他电脑请使用各自的编号。
2. 在仓库根目录用 Windows 原生 x64 GCC 编译[绑定工具](host/bind_native.c)。无安装参数时可预览；安装需确认 UAC。工具只处理指定序列号的父设备及其 MI_00 直属子接口，使用 Windows 已暂存的驱动。

```powershell
New-Item build -ItemType Directory -Force | Out-Null
gcc -std=c11 -O2 -Wall -Wextra host/bind_native.c -lsetupapi -lcfgmgr32 -o build/bind_native.exe
.\build\bind_native.exe E6609CB2D3346F2A oem9.inf
Start-Process .\build\bind_native.exe -Verb RunAs -Wait -ArgumentList 'E6609CB2D3346F2A oem9.inf --install'
```

3. 核对父设备、MI_00 和 MI_01 的状态均为 OK。用 Keil 或原版 pyOCD 选择探针。日常使用无需管理员权限。

## 2026-12-08 实板验收

| 项目 | 本机结果 |
|---|---|
| Windows | 父设备、安路子接口、HID 子接口及其 HID 集合均为 OK。[枚举](logs/native-enumeration.txt) · [绑定](logs/native-binding.txt) |
| Keil | µVision 5.38 自带的 CMSIS-DAP Debugger 在独立 H743 工程中读得 CPUID = 0x411FC271，DBGMCU_IDCODE = 0x20036450。调试脚本随后执行 G，退出后确认 H743 运行。[µVision 命令输出](logs/native-keil.txt) · [最终状态](logs/native-final-status.txt) |
| TD 下载 | 三次读得 EG4S IDCODE 0x06014C35。TD 5.0.43066 验证 EAGLE_S20_QFN88，40.24 秒完成 SRAM 下载。[JTAG 记录](logs/native-idcode.txt) · [下载日志](logs/native-td-sram.txt) |
| 并行通信 | 原版 pyOCD 保持 HID 连接并读取 H743 DBGMCU_IDCODE，连续 60 次均为 0x20036450。该时段覆盖上述 TD 下载。[连续读数](logs/native-parallel-swd.txt) |
| ChipWatcher | 新的单次触发导出 1024 点，触发样点为 342。CSN、MISO、MOSI、SCLK 在整个窗口分别保持 1、0、1、1。[CSV](logs/native-chipwatcher.csv) · [现场波形](logs/native-chipwatcher.jpg) |

本轮验证了 STM32 的 SWD 调试和 FPGA 的 SRAM 下载、在线采集。STM32 Flash 烧录、SWO、硬件 NRST 和 FPGA 外部 Flash 烧录尚未在本轮验证。原版 pyOCD 探测 H743 AP#2 ROM 表时有 FAULT ACK，AP#0 的内核寄存器读取成功。[探测记录](logs/native-h743.txt)

## 构建和回退

USB 描述符及 JTAG 位于 pico-al-link/main.c，DAP 报文校验与传输位于 pico-al-link/dap_usb.c。TinyUSB 提供 HID 类，Arm CMSIS-DAP 和 Raspberry Pi Debug Probe 提供 DAP 命令和 PIO SWD。接口 1 通过 0x03/0x83 传送 64 字节 HID 报告。接口 0 提供安路端点 0x06/0x82/0x08，兼容旧主机适配器的端点为 0x01/0x81。[上游来源及许可证](third_party/README.md) · [Arm CMSIS-DAP USB 配置](https://arm-software.github.io/CMSIS_5/5.8.0/DAP/html/group__DAP__ConfigUSB__gr.html)

按[构建说明](dual-debug.md#从源码构建)生成 build/pico_al_link.uf2。按住 BOOTSEL 接入 Pico，再将 UF2 复制到 RPI-RP2。当前 [pico-native.uf2](firmware/pico-native.uf2) 的 SHA-256 为 `80DE98C101EA1C4236506C881347DF5FF805F21904A904BF5C1E94EAD2357F8B`。如需回到上一版单接口及专用 GDB 适配器，可刷回 [pico-dual.uf2](firmware/pico-dual.uf2)。
