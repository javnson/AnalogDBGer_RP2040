# Pico 量产配置工具

在 Windows 双击仓库根目录的 [Pico-Factory.cmd](../Pico-Factory.cmd)。默认载入[官方 Pico 接线预设](pico-default.json)。勾选功能、分配信号和活动灯，再点 **编译固件和驱动**。完成后点 **打开产物目录**。**保存配置**可保存板型 JSON，下一批可直接载入。构建过程只生成文件，烧录和安装驱动由工位执行。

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

默认 JTAG/SWD/CDC 信号沿用[现有接线](../triple-debug.md)。以下五个 LED 输出默认高有效。短事务延长显示约 50 ms，连续事务刷新显示。TX 和 RX 方向以 Pico 的 UART 为准。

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
python factory/build.py factory/pico-default.json --check
python factory/build.py factory/pico-default.json --output release/factory
```

每次成功构建创建一个带时间戳的独立批次目录。包括常驻固件 `probe.uf2`、配置快照 `config.json`、带排针号和 LED 极性的 `pinout.txt`、完整构建日志，以及记录 USB 接口、后端选择和文件 SHA-256 的 `manifest.json`。`usb.uart` 为 0 或 1 时使用相应硬件 UART，−1 为 PIO。发布前工具从最终 UF2 读回并核对 VID/PID、修订号、接口、IAD 和端点。按住 BOOTSEL 接入待生产的 Pico，将该批次的 UF2 复制到 RPI-RP2。

## Windows x64 驱动

- 每批的 `drivers` 目录按同一配置生成 INF 和 CAT。父设备、HID 和串口使用系统驱动；定制 INF 精确匹配 VID/PID、修订号，以及相应的 MI。构建机需提供 WDK 的 Inf2Cat，可用 `INF2CAT` 指定程序路径。
- 选中 XDS110 时，工具保留 MI_00/01 诊断串口，MI_02 使用 CCS 的原版签名调试驱动。设置 `TI_XDS110_DRIVERS` 可指定已安装的 TI 驱动目录。CDC 开关控制用户 UART。用串口终端连接 `manifest.json` 的 `interfaces.cdc`，实际 COM 号由 Windows 分配。
- 选中 AL-Link 时，工具核对并打包本机安路 x64 1.2.3.20 的驱动文件，可通过 `ANLOGIC_SYS` 指定。AL-Link 与 XDS110 同时启用时，还会生成 `al-loopback` 目录，构建机需有 MinGW-w64 x64 GCC，可用 `MINGW_GCC` 指定。运行工位安装 usbip-win2 后，用 `al-loopback/start.ps1 -Serial 实际序列号` 启动服务，再执行 `usbip.exe attach -r 127.0.0.1 -b 1-1`。服务监听本机回环。[安路虚拟设备部署步骤](../triple-debug.md)
- 本地生成的 CAT 已覆盖对应包文件。**对外量产部署需取得适用的签名**，签署定制 CAT 后，在管理员 PowerShell 执行该批次的 `drivers/install.ps1`。随包附带的 TI 原版目录保留厂商签名。重新签名会改变 CAT 的 SHA-256，签名发布工位应记录最终分发包的校验值。[微软驱动目录文件说明](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/catalog-files)
- 纯 CMSIS-DAP / CDC 配置可在“通用 VID:PID”填写获授权的标识，留空使用实验标识 `1209:0001`。XDS110 和安路原厂工具分别依赖现有兼容 VID/PID。商品化前需落实这些标识和厂商驱动的使用、分发授权。

## 验证与扩展

`python factory/test_editor.py` 实际操作 Tk 菜单，检查禁用项、双向自动配对、禁用 LED 和冲突恢复。`python factory/test_matrix.py` 为四个功能的全部 15 种非空组合分别编译、检查 UF2 并生成驱动包，含非相邻引脚、硬件 UART 和 PIO 配置。[构建与驱动校验记录](../logs/factory-build.txt)

实板复测使用 RAM 镜像，GP1 TX 与 GP0 RX 短接。1200 至 921600 五档回环通过，且 F280039C、STM32H743、EG4S 三个目标均响应。五路指示灯检查了 GPIO 的输出使能、忙/闲电平及活动计数，包含低有效 RX；外接 LED 的亮度和装配仍需在成品上目检。带 XDS110 的量产镜像可在诊断口发送 ASCII `L`，读取各灯事件计数、GPIO 输入电平与输出使能掩码，用于工位复测。[实板记录](../logs/factory-ram.txt)

iCE40UP5K-SG48I 和 Xilinx 暂列为后续功能。增加后端时，应在 `config.py` 登记真正的引脚、成组约束和 USB 接口，接入对应的固件源和驱动规则，再扩展组合测试与目标实板验收。

