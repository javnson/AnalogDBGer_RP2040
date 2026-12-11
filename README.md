# AnalogDBGer

一块官方 Raspberry Pi Pico 可以同时服务于安路 FPGA、ARM MCU、TI C2000、UART、Lattice iCE40 和 Xilinx JTAG。Windows 通过一个物理 USB 传输接口识别 Pico。后台服务读取板卡序列号，再按产品策略或用户选择建立映射。

## 下载和安装

| 发布包 | 内容 | 使用方法 |
|---|---|---|
| firmware.zip | production.uf2 和 professional.uf2 | 选择与产品身份匹配的一个镜像 |
| production.zip | Windows x64 服务、产品策略、虚拟控制器和厂商驱动 | 默认产品自动发布 CMSIS-DAP 和 AL-Link |
| professional.zip | 同一套服务、专业版策略和图形界面 | 用户按板卡选择功能，服务保存选择 |

1. 按住 Pico 的 BOOTSEL 插入 USB，松开后将所选 UF2 复制到 RPI-RP2。重启后设备管理器中会出现一个 USB 串行设备，由服务独占。目标 UART 另有独立的虚拟 COM 号。
2. 完整解压对应 Windows 包。量产产品可在安装前编辑 product.ini。以管理员身份运行 install.bat。安装器将运行文件和策略复制到程序目录，并注册自动启动的 AnalogDBGer 服务。同机可安装两种策略，共用一个服务。安装时会短暂中断这台机器上的映射。
3. 量产板接入后自动发布产品 INI 指定的功能。专业板首次接入时打开 ProbePanel.exe，在设备列表选中板卡、勾选功能并点击“应用到此设备”。关闭窗口后后台服务继续运行。
4. 每次插拔由服务自动处理。使用 services.msc 查看服务状态。安装目录为 %ProgramFiles%\AnalogDBGer，运行日志在 state\service.log。物理串口被其他程序独占、重复序列号或本机 TCP 端口被占用时，检查面板错误及服务日志。

量产策略用十六进制 vid 和 pid 匹配产品型号。可添加 serial 精确绑定 16 位十六进制板号。enabled 接受下表功能名的逗号分隔列表。每个型号使用独立 PID；两份示例物理身份 1209:0001 和 1209:0002，以及面板使用的两个通用虚拟测试 PID，均用于实验。正式分发前应替换为获分配的标识，同时更新两侧配置。原厂工具所需的 AL-Link、XDS110 虚拟身份固定。

## 功能与接线

下表适用于随包 UF2。数字采用 GP 编号，括号为官方 Pico 的排针脚号。Pico 与目标板共地，例如物理 3 脚。信号直接相连要求兼容的 3.3 V I/O；低电压目标须通过匹配的电平转换器连接。目标板独立供电。

| INI 功能名 | 目标及软件入口 | Pico 与目标信号 |
|---|---|---|
| al_link | EG4S20NG88，安路 TD 的 Anlogic AL-Link | GP16 (21) → TDI，GP17 (22) ← TDO，GP18 (24) → TCK，GP19 (25) → TMS |
| cmsis_dap | STM32 / ARM，Keil 或 pyOCD 的 CMSIS-DAP HID | GP2 (4) → SWCLK，GP3 (5) ↔ SWDIO |
| xds110 | F280039C，CCS 的 Texas Instruments XDS110 USB Debug Probe | GP14 (19) → TCK，GP15 (20) → TMS，GP12 (16) → TDI，GP13 (17) ← TDO |
| cdc_uart | Windows 虚拟 COM 口 | GP0 (1) TX → 目标 RX，GP1 (2) RX ← 目标 TX |
| ice40 | Lattice iCE40UP5K-SG48I，面板加载原始 .bin 到配置 SRAM | GP6 (9) → SPI_SCK，GP7 (10) → SPI_SI，GP8 (11) → SPI_SS_B，GP9 (12) → CRESET_B，GP10 (14) ← CDONE |
| xilinx_xvc | Vivado Hardware Manager 的 Xilinx Virtual Cable | GP11 (15) → TCK，GP26 (31) → TMS，GP27 (32) → TDI，GP28 (34) ← TDO |

iCE40 使用从机 SPI 配置，CRESET_B 和 CDONE 需要目标侧上拉。检查板上配置 Flash 与 Pico 的总线隔离。面板在 CDONE 确认后报告成功。SRAM 掉电丢失；最多暂存 128 KiB，Pico 以 2 MHz 连续发出整个位流。请在板卡原理图中核实信号和封装脚号。[Lattice 配置时序 TN-02001](https://www.latticesemi.com/view_document?document_id=46502)

**断电保留配置**可使用专业面板的“写入 SPI Flash”。当前实现支持 JEDEC ID 为 EF 40 16 的 3.3 V W25Q32JV。使用独立 Flash 烧录接线或目标板的硬件选择开关：GP6 → Flash CLK，GP7 → Flash DI，GP8 → Flash /CS，GP10 ← Flash DO，GP9 → FPGA CRESET_B，两板共地。GP10 在此模式下须与 CDONE 断开。/WP 与 /HOLD 应由板端保持无效。先确认地址 0 可覆盖；程序读出器件 ID 后按 4 KiB 扇区更新，保留尾扇区的其他字节，逐页写入，再读回比较。结束后释放 FPGA 复位。其他 Flash 型号需核对指令和容量后再适配。[Winbond W25Q32JV 数据手册](https://media.digikey.com/pdf/Data%20Sheets/Winbond%20PDFs/W25Q32JV_RevI_5-4-21.pdf)

Xilinx 功能启用后，面板显示本板专用的 127.0.0.1 TCP 端口。在 Vivado Hardware Manager 添加 Xilinx Virtual Cable，填写这个地址和端口后扫描 JTAG 链。实现支持 XVC 1.0 的 getinfo、settck、shift；单向量上限为 2048 位。器件识别、.bit 下载和 ILA 访问由 Vivado 执行，需在对应板卡上验收。[AMD/Xilinx XVC 协议](https://github.com/Xilinx/XilinxVirtualCable)

默认活动灯高有效。AL-Link、DAP、XDS110 的 Busy 灯使用 GP20 (26)、GP21 (27)、GP22 (29)。UART TX、RX 灯使用 GP4 (6)、GP5 (7)。外接 LED 应串联限流电阻。空闲且尚未使用的目标信号保持输入，断开功能时释放已驱动的 GPIO。

## 构建与维护

源码按 firmware、production、professional 三部分组织。analysis_xds110 保存原始协议分析记录。发布产物位于 release/mapped。旧版包保留在此前的 Git 历史中。

- 安装 Pico SDK 2.2.0、Arm GNU 工具链、CMake 和 Ninja。运行 python firmware/build.py 生成两种 UF2，路径为 build/mapped-probe。可用 CMake 参数 -DPROBE_VID、-DPRODUCTION_PID、-DPROFESSIONAL_PID 配置物理身份。默认使用用户目录 .pico-sdk 下的 SDK 和工具链，也支持同名环境变量。
- 引脚定义见 firmware/pins.ini。可用 -DBOARD_LAYOUT=绝对路径 指定新板的 INI，LED 设为 -1 可禁用。构建会检查标准 Pico 排针和 GPIO 冲突。串口引脚优先使用片上 UART，无共用复用器时使用 PIO。
- Windows 打包使用带 Tk 的 x64 Python 3.13、pyserial 和 PyInstaller。运行 python -m pip install pyserial pyinstaller 后执行 python production/pack.py。打包器需要 TI 的 xds110_drivers 目录、安路签名的 anlocyusb 驱动包、usbip-win2 0.9.7.7 经哈希校验的 x64 安装包（USBIP_INSTALLER）及 WinSW 2.12.0 的 WinSW.NET461.exe（WINSW_EXE）。路径覆盖项见打包脚本。最终用户安装发布包无需 Python 或 PowerShell。
- 软件提供四个可由 Windows 枚举的独立虚拟 USB 设备。iCE40 使用服务提供的位流下载入口，Xilinx 使用 XVC 网络入口。服务仅监听本机回环地址，USB/IP 使用 3240，面板使用 47631，各板 XVC 使用面板所列端口。本地用户共享当前机器上的开发探针。
- USB/IP 虚拟控制器使用 usbip-win2，SCM 托管使用 WinSW。CMSIS-DAP 使用 Raspberry Pi Debug Probe 的 SWD PIO 和 Arm CMSIS-DAP 源码，固件中保留了上游许可证。[usbip-win2](https://github.com/vadimgrn/usbip-win2/releases) · [WinSW](https://github.com/winsw/winsw/releases/tag/v2.12.0) · [Raspberry Pi Debug Probe](https://github.com/raspberrypi/debugprobe/tree/262f9625d75a2bad8d76cc228ee5e21ca3a64d3a)

## 验收范围

初测使用一块无目标负载的 Pico。测试板卡枚举、协议应答、Windows 虚拟设备与服务生命周期。后续逐板验收 TD 下载与 ChipWatcher、Keil SWD、CCS 烧录/断点/Graph、UART 双向回环、iCE40 CDONE 与用户逻辑、Vivado 下载与 ILA。仅发现下载器或读到固定版本号不能证明目标链路已通过。
