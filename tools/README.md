# Pico 量产配置工具

在 Windows 双击仓库根目录的 [Pico-Factory.bat](../Pico-Factory.bat)。默认载入[官方 Pico 接线预设](pico-default.json)。在四个功能分组框中勾选功能、分配信号和活动灯，再到 **配置与构建** 点击 **编译固件和驱动**。完成后点 **打开产物目录**。**保存配置**可保存板型 JSON，下一批可直接载入。构建过程只生成文件，烧录和安装驱动由工位执行。

## 选脚和联动

界面列出 GPIO 和官方 Pico 的物理脚号。已被启用功能、指示灯或保留清单占用的脚，在其他信号菜单中显示为灰色。关闭整个功能可释放其引脚，同时保留配置值。重新启用时如有冲突，窗口指出具体 GPIO 和两个使用者，修正后恢复构建。GP25 可选择为板载 LED。预设保留 GP6–9 供原参考板旁听线使用；量产固件不启动参考采样器，移除这些接线后可清空保留项。[官方板卡资料](https://www.raspberrypi.com/documentation/microcontrollers/pico-series.html)

| 功能 | 可用接线规则 |
|---|---|
| 安路 AL-Link、XDS110 四线 JTAG | TCK、TMS、TDI、TDO 分别选择独立空闲脚，允许非连续或倒序 |
| CMSIS-DAP / SWD | SWCLK 和 SWDIO 可独立分配 |
| CDC · 任意 GPIO | 合法的硬件收发脚优先使用 UART0 或 UART1，其他组合使用 PIO1。TX 和 RX 也可倒序 |
| CDC · 硬件 UART（同一外设） | 选主信号后，从同一个 UART 的可用引脚中保留或补选另一个信号 |
| CDC · 硬件 UART（TX、RX 相邻） | **先选 TX** 或 **先选 RX**。选 TX=GP4 会自动选 RX=GP5；反向选 RX=GP13 会自动选 TX=GP12。配对项已占用时，主信号的相应选项也置灰 |
| 指示灯 | 每盏可独立关闭，或选 GPIO 和有效电平。外接 LED 应串接限流电阻。GP25 板载灯高电平点亮 |

硬件 UART0 的 TX 可用 GP0、12、16、28，RX 可用 GP1、13、17；UART1 的 TX 可用 GP4、8、20，RX 可用 GP5、9、21。菜单会进一步扣除实际占用。相邻模式是可选板型约束。例如在完整预设中 GP4/5 已用于 CDC 指示灯，要将它们作为串口对，先关闭或改配这两盏灯。[RP2040 数据手册](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf)

默认 JTAG/SWD/CDC 信号沿用[默认接线](../README.md#默认接线)。以下五个 LED 输出默认高有效。短事务延长显示约 50 ms，连续事务刷新显示。TX 和 RX 方向以 Pico 的 UART 为准。

| 默认活动灯 | GPIO | 物理脚 |
|---|---|---|
| AL-Link Busy | GP20 | 26 |
| CMSIS-DAP Busy | GP21 | 27 |
| XDS110 Busy | GP22 | 29 |
| CDC TX，Pico 发往目标 | GP4 | 6 |
| CDC RX，Pico 收到目标数据 | GP5 | 7 |

## 构建机和产物

使用带 Tk 的 Python 3.10+、CMake、Ninja、Pico SDK 2.2.0 及 ARM 工具链。默认从当前用户的 `.pico-sdk` 读取本项目已验证的 SDK、工具链、picotool、pioasm。可用 `PICO_SDK_PATH`、`PICO_TOOLCHAIN_PATH`、`picotool_DIR`、`pioasm_DIR` 覆盖位置。命令行与界面共用约束检查和生成器。

```powershell
.\Pico-Factory.bat tools/pico-default.json --check
.\Pico-Factory.bat tools/pico-default.json --output release/factory
```

每次成功构建创建一个带时间戳的独立批次目录。包括常驻固件 `probe.uf2`、配置快照 `config.json`、带排针号和 LED 极性的 `pinout.txt`、完整构建日志，以及记录 USB 接口、后端选择和文件 SHA-256 的 `manifest.json`。`usb.uart` 为 0 或 1 时使用相应硬件 UART，−1 为 PIO。发布前工具从最终 UF2 读回并核对 VID/PID、修订号、接口、IAD 和端点。按住 BOOTSEL 接入待生产的 Pico，将该批次的 UF2 复制到 RPI-RP2。

## Windows x64 驱动

托盘入口自动列出已接入、带 XDS110 和 AL-Link 的本项目 Pico。仅一块时自动挂载，多块时点击 **选择 Pico** 菜单中的设备即可切换。

烧录并接入 Pico，在管理员命令提示符中进入批次目录并执行 `drivers\install.bat`。安路板型支持在命令末尾指定八位序列号。若提示需要重启，重启后重跑命令。原 `install.ps1` 入口也调用同一 BAT。

- HID 和 USB CDC 使用 Windows 内置类驱动，XDS110 使用 CCS 原签名调试驱动。带 XDS110 的板型保留诊断口，UART 数据口按发布清单的接口号识别。
- AL-Link 使用原版 x64 1.2.3.20 的 INF/CAT/SYS 及随包的 `bind-al.exe`。绑定工具识别本配置的 USB 修订号，并将对应物理接口绑定到已暂存的安路驱动。AL-Link 与 XDS110 同时启用时，还会设置物理后端 GUID。工位安装 usbip-win2 和 64 位 Python 后，双击配置包中的 `AL-Link.exe`，自动识别 Pico 并挂载，右击托盘图标可退出并卸载。构建该入口使用 Windows 的 .NET Framework 4.x C# 编译器，可通过 `CSC` 指定路径。手动转发和排错命令见随包 README。
- 构建机可用 `TI_XDS110_DRIVERS` 和 `ANLOGIC_DRIVER_DIR` 指定厂商包目录。安路绑定工具需要 MinGW-w64 x64 GCC（`MINGW_GCC`）。厂商包校验使用微软 Windows SDK 的 SignTool（`SIGNTOOL`）。安装电脑无需安装签名工具。
- “主题中没有签名”可出现在直接安装 `probe-*.inf` 时。该组 INF/CAT 为可选的定制方案，需要发布方签名。默认 BAT 仅使用系统类驱动及厂商原包。厂商标识和驱动的对外分发仍需相应授权。

## 验证与扩展

`python tools/test_editor.py` 实际操作 Tk 菜单，检查禁用项、双向自动配对、禁用 LED 和冲突恢复。`python tools/test_matrix.py` 为四个功能的全部 15 种非空组合分别编译、检查 UF2 并生成驱动包，含非相邻引脚、硬件 UART 和 PIO 配置。

实板复测使用 RAM 镜像，GP1 TX 与 GP0 RX 短接。1200 至 921600 五档回环通过，且 F280039C、STM32H743、EG4S 三个目标均响应。五路指示灯检查了 GPIO 的输出使能、忙/闲电平及活动计数，包含低有效 RX；外接 LED 的亮度和装配仍需在成品上目检。带 XDS110 的量产镜像可在诊断口发送 ASCII `L`，读取各灯事件计数、GPIO 输入电平与输出使能掩码，用于工位复测。

iCE40UP5K-SG48I 和 Xilinx 暂列为后续功能。增加后端时，应在 `config.py` 登记真正的引脚、成组约束和 USB 接口，接入对应的固件源和驱动规则，再扩展组合测试与目标实板验收。

