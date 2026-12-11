# AnalogDBGer

一块官方 RP2040 Pico 可按需同时提供安路 EG4S20NG88 的 AL-Link、STM32H743 的 CMSIS-DAP/SWD、F280039C 的 XDS110 和 USB 转 UART。首次使用请先准备 Windows x64 构建机，再运行 [Pico-Factory.bat](Pico-Factory.bat)。

## 第一次构建前先安装 Python

安装 **64 位 Python 3.10 或更高版本**，图形配置器还需要安装程序中的 **Tcl/Tk（tkinter）** 组件。批处理直接调用 `python`。使用传统安装程序时可勾选 **Add python.exe to PATH**；已有 Python 的机器，应确保运行批处理的 Windows 用户能在普通终端中直接执行 `python`。修改 PATH 后重新打开 PowerShell，在仓库根目录运行以下命令。[Python 官方 Windows 下载](https://www.python.org/downloads/windows/)

```powershell
where.exe python
python --version
python -c "import sys, tkinter; print(sys.executable, tkinter.TkVersion)"
.\Pico-Factory.bat release/iris_node.json --check
```

第三条应打印实际解释器路径和 Tk 版本。若 `python` 打开商店或提示找不到命令，检查当前用户的 PATH 和 Windows 应用执行别名；若只有 `py` 可用，还需让 `python` 命令生效。若缺少 `tkinter`，通过 Python 安装程序补装 Tcl/Tk。`--check` 只校验板型配置并打印 USB 布局。Iris Node 预设应列出 `xds`、`al` 和 `cdc`，完整编译与驱动打包在下一步验证。

## 准备构建机并生成量产包

下一版的量产 INI、开发者界面、按板卡身份自动映射和双板验收条件见 [Windows 服务需求](tools/windows-service-requirements.md)。

| 构建内容 | 需要准备的工具或文件 |
|---|---|
| 所有板型的固件 | 安装 CMake（项目要求 3.16+）和 Ninja，将其可执行文件目录加入 PATH。重新打开终端，确认 `cmake --version`、`ninja --version` 均能输出版本。 |
| RP2040 工具链 | 准备 Pico SDK 2.2.0（含 TinyUSB 子模块）、Arm GNU Toolchain 14_2_Rel1（`arm-none-eabi-gcc`）、picotool 和 pioasm。可通过[树莓派官方 Pico 扩展](https://github.com/raspberrypi/pico-vscode)安装对应 SDK 和工具。 |
| 所有板型的 Windows 驱动包 | 安装带 `Inf2Cat.exe` 的 [Windows Driver Kit](https://learn.microsoft.com/en-us/windows-hardware/drivers/download-the-wdk)。脚本会在 Windows Kits 的版本目录中查找 `x86/Inf2Cat.exe`；自定义位置用 `INF2CAT` 指向该文件。 |
| 启用 XDS110 | 安装 TI CCS 的 XDS110 驱动组件。`TI_XDS110_DRIVERS` 指向包含 `xds110_debug.inf`、`xds110_debug.cat`、`i386`、`x64` 的目录。 |
| 启用 AL-Link | 准备安路 x64 **1.2.3.20** 的 `anlocyusb.sys`。默认读取 `%SystemRoot%\System32\drivers\anlocyusb.sys`；其他位置用 `ANLOGIC_SYS` 指向文件。原签名 INF、CAT、SYS 默认从 Driver Store 查找，也可用 `ANLOGIC_DRIVER_DIR` 指定。打包脚本会校验其 SHA-256。 |
| 启用 AL-Link（含 Iris Node） | 构建机还需要 **MinGW-w64 x64 GCC** 来编译 Windows 绑定工具和所需 DLL。可安装 MSYS2 UCRT64 GCC，并将 `MINGW_GCC` 指向其 `gcc.exe`。 |

脚本默认在当前用户的 `%USERPROFILE%\.pico-sdk\` 下查找以下位置。若已安装到其他目录，在运行批处理的同一 PowerShell 中设置对应环境变量，例如 `$env:PICO_SDK_PATH = 'D:\pico-sdk\sdk\2.2.0'`（替换成实际安装位置）。双击启动配置器时，需将自定义路径保存到当前用户的环境变量中。

| 环境变量 | 默认相对目录 | 指向的内容 |
|---|---|---|
| `PICO_SDK_PATH` | `sdk/2.2.0` | 包含 `external/pico_sdk_import.cmake` 的 SDK 根目录 |
| `PICO_TOOLCHAIN_PATH` | `toolchain/14_2_Rel1` | 包含 `bin/arm-none-eabi-gcc.exe` 的工具链根目录 |
| `picotool_DIR` | `picotool/2.2.0-a4/picotool` | picotool 的 CMake 包配置目录 |
| `pioasm_DIR` | `tools/2.2.0/pioasm` | pioasm 的 CMake 包配置目录 |

构建 Iris Node 批次时，从仓库根目录运行：

```powershell
.\Pico-Factory.bat release/iris_node.json
```

本批起，所有带 XDS110 的标准配置和 Iris Node 预设均使用 GP14/TCK、GP15/TMS。旧批次曾使用 GP10/TCK、GP11/TMS。同一功能组合沿用原 USB 修订号，辨别接线请查看所烧批次的 `pinout.txt`。

成功后，终端会打印 `release/factory/` 下本次批次的目录。确认其中包含 `probe.uf2`、`drivers/`、`al-loopback/`（Iris Node）、`config.json`、`pinout.txt`、`build.log` 和 `manifest.json`。需要调整功能或引脚时，双击批处理打开图形配置器，载入板型 JSON，修改后点击 **编译固件和驱动**。通用 Pico 预设见 [pico-default.json](tools/pico-default.json)。

## 生成 GitHub Release 发布包

在具备上述完整构建环境的 Windows x64 机器上，运行根目录的 [Pack-Release.bat](Pack-Release.bat)，或执行 `python tools/pack.py`。脚本基于 [官方 Pico 引脚预设](tools/pico-default.json) 构建以下十种配置，并在全部成功后将本次批次写入 `release/packs/AnalogDBGer-<时间戳>/`。

| 配置目录 | 启用功能 |
|---|---|
| `UART2USB` | USB 转 UART |
| `DAPLINK` | CMSIS-DAP / SWD |
| `DAPLINK_UART` | CMSIS-DAP、UART |
| `DAPLINK_ALLINK` | CMSIS-DAP、安路 AL-Link |
| `DAPLINK_ALLINK_UART` | CMSIS-DAP、安路 AL-Link、UART |
| `XDS110` | XDS110 四线 JTAG |
| `XDS110_UART(std)` | XDS110、标准引脚 UART（GP0 TX、GP1 RX） |
| `XDS110_ALLINK` | XDS110、安路 AL-Link |
| `XDS110_ALLINK_UART` | XDS110、安路 AL-Link、UART |
| `FULL` | 全部四项 |

批次目录内的 ZIP 和 `SHA256SUMS.txt` 可作为 GitHub Release 附件。ZIP 里每个配置目录都包含常驻固件、对应驱动、接线清单及中文 README。默认安装入口为 `drivers/install.bat`，随包的可选定制 CAT 另行签名后方可按自定义 INF 部署。对外分发厂商驱动和使用兼容 VID/PID 时，需具备相应授权。

## 烧录与首件验收

1. **准备工位。** 复制同一批次的完整目录。烧录并连接 Pico 后，从本批目录在管理员命令提示符运行 `drivers\install.bat`。Windows 使用系统类驱动、TI 原签名驱动和安路原签名驱动；安路接口由随包工具按板型绑定。Iris Node 的 AL-Link 转发还需要工位安装 usbip-win2，并可用 `python` 启动 64 位解释器加载随包 DLL。[Windows 驱动部署与分发说明](tools/README.md#windows-x64-驱动)
2. **烧录 Pico。** 按住 BOOTSEL，用 USB 数据线接入电脑，出现 `RPI-RP2` 盘后松开，将本批 `probe.uf2` 复制到该盘。Pico 重启后，在设备管理器中按 `manifest.json` 核对 USB 接口并记录探针序列号。
3. **验收 Iris Node。** 按本批 `pinout.txt` 接线并共地。CCS 选择对应序列号和 F280039C 四线 JTAG，运行 **Test Connection**。双击批次目录中的 `AL-Link.exe`，在通知区域确认端口已挂载后，用安路 TD 扫描 Cable 0 并确认 EG4S20NG88。
4. **验收用户串口。** 断开目标串口，短接 Pico 的 UART TX 和 RX。在 `manifest.json` 的 `usb.interfaces.cdc` 对应数据 COM 口上关闭本地回显，以 115200、8N1 发送已知字符串并核对返回内容。Iris Node 预设的数据接口为 MI_04；仓库的 `test-uart-loopback.py` 固定筛选 MI_05，适用于对应布局的板型。记录批次、序列号及各项结果后再复用该批次包。

| 目录 | 内容 |
|---|---|
| [src](src/) | Pico 固件、USB 描述符、调试协议和板级引脚实现 |
| [tools](tools/) | 图形配置器、命令行构建、驱动生成和实板复测工具 |
| [tools/al-link](tools/al-link/) | 安路 CyUSB 驱动模板、USB/IP 转发和 Windows 绑定工具 |
| [third_party](third_party/) | 随项目使用的开源组件 |
| [analysis_xds110](analysis_xds110/README.md) | XDS110 抓包、解析程序、CCS 复测脚本和命令覆盖 |

## 默认接线

各目标板独立供电并与 Pico 共地，调试口使用 3.3 V 电平。表中数字为 Pico 的 GPIO 编号，括号内为物理排针号。定制板型以本批生成的 `pinout.txt` 为准。

| 功能 | Pico 与目标的连接 |
|---|---|
| AL-Link · EG4S20NG88 | GP16（21）→ TDI，GP17（22）← TDO，GP18（24）→ TCK，GP19（25）→ TMS；目标芯片对应 25、21、26、22 脚 |
| CMSIS-DAP · STM32H743 | GP2（4）→ SWCLK / PA14，GP3（5）↔ SWDIO / PA13 |
| XDS110 · F280039C | GP14（19）→ TCK，GP15（20）→ TMS，GP12（16）→ TDI，GP13（17）← TDO |
| USB CDC UART | GP0（1）→ 目标 RX，GP1（2）← 目标 TX，GND（3）接目标 GND |

## 在开发工具中使用

- **CCS** 选择 XDS110、F280039C 和四线 JTAG，按板卡序列号选探针，在 Target Configuration 中运行 Test Connection。[CCS 测试与命令分析](analysis_xds110/README.md)
- **Keil** 选择 CMSIS-DAP Debugger 和 SW。使用 GDB 时可运行 `.\h743-gdb.cmd -u 探针序列号`，服务默认监听本机 3333 端口；需安装支持 STM32H743 的 pyOCD。
- **安路 TD** 选择 AL-Link。与 XDS110 同时启用时，运行本批驱动安装程序后，Windows 将物理接口显示为 **PICO AL-Link**。双击 `AL-Link.exe` 挂载后，TD 通过独立的 **Anlogic AL-Link**（`336C:1001`）访问该接口。结束 TD 后右击托盘图标，选择 **退出并卸载**。[Windows 驱动部署](tools/README.md#windows-x64-驱动)
- **串口终端** 根据发布清单的 `interfaces.cdc` 识别数据口，常用参数为 115200、8N1、无流控。带 XDS110 的配置还有独立的诊断口。

本地日志、构建缓存和发布包由 [.gitignore](.gitignore) 排除。量产批次的固件和驱动可随配置重新生成。
