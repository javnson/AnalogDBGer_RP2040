# 一块 Pico 同时连接三个目标

官方 Raspberry Pi Pico 的 USB 口连接 Windows。三个目标各自供电，分别与 Pico 共地。下表的物理脚号是 Pico 排针编号。EG4S 一列同时给出 NG88 封装脚号。连接已供电目标时使用板上 3.3 V 调试电平。

| 目标 | Pico GPIO（物理脚号）→ 目标信号 |
| --- | --- |
| Anlogic EG4S20NG88 | GP16（21）→ TDI（芯片 25），GP17（22）← TDO（21），GP18（24）→ TCK（26），GP19（25）→ TMS（22） |
| STM32H743IIT6 | GP2（4）→ SWCLK / PA14，GP3（5）↔ SWDIO / PA13 |
| TMS320F280039C | GP10（14）→ TCK，GP11（15）→ TMS，GP12（16）→ TDI，GP13（17）← TDO |
| 地 | 可分别取 Pico 物理 3、13、23 脚接各目标 GND |

## 固件和 Windows 接口

按住 BOOTSEL 接入 Pico，将 [TRIPLE.uf2](firmware/profiles/TRIPLE.uf2) 复制到 RPI-RP2 根目录。重新枚举后，物理 USB 父设备为 `0451:BEF3`，修订号 `7933`。MI_02 使用 TI XDS110 Bulk 驱动，MI_03 使用安路 CyUSB，MI_04 为 CMSIS-DAP HID。MI_00/01 是诊断串口，MI_05/06 是应用数据串口。此板 TI 序列号为 `D3346F2A`。多块板分别选择自己的序列号。[单 Pico 枚举记录](logs/triple-solo-enumeration.txt) · [宏和 Windows 驱动包](profiles.md)

在[已有 Pico SDK 构建环境](profiles.md)中，将 CMake 配置改为 `-DPROBE_PROFILE=TRIPLE -DXDS110_RAM_ONLY=OFF`，再执行 `cmake --build build/profiles/TRIPLE`。输出为 `build/profiles/TRIPLE/pico_xds110.uf2`。独立 XDS110 可选择 [RAM 试用版](firmware/profiles/XDS110_RAM.uf2) 或 [Flash 常驻版](firmware/profiles/XDS110_FLASH.uf2)。本次实板使用三功能常驻版。

## USB 虚拟串口

Windows 已为这块 Pico 的应用数据口（MI_05/06）自动加载系统驱动 `usbser`，分配为 **COM13**。用串口终端打开此口，按目标固件设置波特率，默认可用 **115200、8N1、无流控**。原来的 **COM11**（MI_00/01）接收探针诊断命令。换电脑或换探针时，COM 号可能改变，可用设备管理器的硬件 ID 确认数据口带有 `VID_0451&PID_BEF3&MI_05`。

| 官方 Pico 排针 | 目标板 3.3 V UART |
| --- | --- |
| 物理 1 脚 GP0，UART0 TX | 接目标 RX |
| 物理 2 脚 GP1，UART0 RX | 接目标 TX |
| 物理 3 脚 GND | 接目标 GND |

接入目标前取下 GP0 与 GP1 之间的回环跳线。目标板独立供电。数据口双向透传二进制字节，支持 5–8 个数据位、无/奇/偶校验和 1 或 2 个停止位。串口终端应关闭软、硬件流控。

**复测方法**　让 GP0 和 GP1 脱离目标 UART，短接这两脚，关闭占用数据口的终端。在安装了 pySerial 的 Python 环境中运行下列命令。脚本按序列号和接口号选择数据口并逐字节校验回读。

```powershell
python host/test-uart-loopback.py --serial D3346F2A
```

本板在 1200、9600、57600、115200、921600 五档均通过回环，包括 7E1 和 8O2。在另一轮 115200 8N1 持续收发期间，262144 字节逐字节一致，F280039C 的 IR/DR 完整性、链长和断链测试全部通过，H743 返回 CPUID `0x411FC271` 和 DBGMCU_IDCODE `0x20036450`，EG4S 三次返回 `0x06014C35` 并回读 TDI 标记。随后 COM11 也正常返回探针序列号。[五档回环结果](logs/uart-loopback.txt) · [并发实测](logs/uart-composite.txt)

## CCS 12.8、Iris 和 C2000Ware

1. Iris 的目标配置选择 **Texas Instruments XDS110 USB Debug Probe**、**TMS320F280039C**、**JTAG 四线模式**，并按序列号选择 Pico。本机在 `Iris_Node_Env/targetConfigs/TMS320F280039C.ccxml` 调整了这两项。其他板使用自己的序列号。[当前配置副本](host/c2000-reference/iris-pico.ccxml) · [修改前副本](analysis/xds110/iris-original.ccxml)
2. 在 Target Configuration 中执行 **Test Connection**。IR、DR 各有六组图样。两段均应报告成功。同条件的原装对照还验证了 IR 6 位、DR BYPASS 1 位及 IR/DR 断链检查。[双探针对照](analysis/xds110/README.md)启动 Iris 的正常 Debug 后可命中 `gmp_base_entry()` 的硬件断点。[完整扫描输出](logs/iris-test-connection.txt) · [Iris 调试画面](logs/iris-debug.jpg)
3. 在仓库根目录构建例程。构建入口使用本机 C2000Ware 26.00.00.00、TI C28x 编译器和 SysConfig，路径可以用参数覆盖。两个 .out 均链接到目标 RAM。

   ```powershell
   .\host\c2000-reference\build-examples.ps1 -Example fir
   .\host\c2000-reference\build-examples.ps1 -Example timer
   ```

4. FIR 的 CCS GUI 复测沿用 Iris 调试会话并选中已连接的 C28xx_CPU1。在 **Scripting Console** 定义 `var firImage='E:/CtinyProj/Analog_RP2040_Dbger/AnalogDBGer/build/fir/fir.out'`，回车，再输入 `loadJSFile E:/CtinyProj/Analog_RP2040_Dbger/AnalogDBGer/host/c2000-reference/graph-fir.js`。脚本加载、验证、运行、暂停并检查 pass 和 fail。选择 **Tools → Graph → Dual Time → Import**，载入 [fir.graphProp](host/c2000-reference/fir.graphProp)，再点 **Refresh**。A、B 分别取 `test_input`、`test_output`，数据为 32 位浮点，采集区为 512，显示窗为 256。此模板由 CCS 在实板调试会话中导出，A、B 的显示量程均为 ±10。输入开头有样本大于 10，需要看完整峰值时把 A 的上限调至 12。[输入窗口](logs/triple-graph-input.png) · [输出窗口](logs/triple-graph-output.png)
5. 独占使用 DSS 时先结束占用同一 Pico 的 CCS 调试会话，在仓库根目录执行下列命令。FIR 对实际读回的 512 个样本逐一比较 TI 参考值。Timer 读取三个 ISR 计数及 PRD、TIM、TCR。[FIR 日志](logs/triple-fir.txt) · [逐点数据](logs/triple-fir.csv) · [定时器结果](logs/triple-timer.txt)

   ```powershell
   $scripts = 'host/c2000-reference'
   $dss = 'C:/ti/ccs1281/ccs/ccs_base/scripting/bin/dss.bat'
   & $dss "$scripts/verify-fir.js" (Resolve-Path "$scripts/iris-pico.ccxml") (Resolve-Path build/fir/fir.out) "$PWD/build/fir-readback.csv"
   & $dss "$scripts/verify-timer.js" (Resolve-Path "$scripts/iris-pico.ccxml") (Resolve-Path build/timer/timer.out)
   ```

## STM32 和 EG4S

Keil 选择 CMSIS-DAP Debugger、SW。µVision 5.38 通过三功能板读回 CPUID = 0x411FC271、DBGMCU_IDCODE = 0x20036450。原版 pyOCD 在 100 kHz 得到相同结果。[Keil 记录](logs/triple-keil.txt)pyOCD 探测可选 CoreSight ROM 表时记录了 FAULT，两个目标寄存器均成功返回。[H743 日志](logs/triple-solo-h743.txt)

物理 MI_03 使用原安路 CyUSB ABI，在 EG4S 连续三次读到 ID `06014C35`，TDI 标记 `A596C31D` 均从 TDO 回读。TD 5.0 在打开线缆时还检查 USB 标识。独立安路标识的本地适配和工具端结果见[协议记录](analysis/xds110/README.md)。[物理接口](logs/triple-eg4s.txt) · [回环实板记录](logs/triple-loopback-eg4s.txt)

## 让原版 TD 看到独立的安路设备

本机使用 usbip-win2 0.9.7.7。两个内核驱动均通过 `signtool verify /kp /c` 和 Microsoft Windows Hardware Compatibility Publisher 签名验证。官方安装程序选择 compact，安装后提示重启。本次 Windows 会话已经成功创建控制器、挂载和完成 TD 下载。[上游发布页](https://github.com/vadimgrn/usbip-win2/releases/tag/v.0.9.7.7) · [本机签名记录](logs/triple-usbip-signatures.txt)

第一次准备主机时，在仓库根目录先创建 `build` 目录，再用 MinGW-w64 x64 生成 Python 调用的 CyUSB DLL。先安装 TD 的签名安路驱动并将它绑定到 Pico MI_03（可用 `host/bind_native.c`，按实际 oem 编号和序列号选择）。如果使用原版安路驱动，管理员 PowerShell 对这块 Pico 执行一次下列第二条命令。它验证序列号、修订号和父子关系，再仅为物理 MI_03 设置独立接口 GUID 并重启这个接口。使用本仓库 INF 的 TripleBackend 节部署时，硬件节已设置该值；自制驱动包仍需正式目录签名。

```powershell
gcc -shared -O2 -Ihost third_party/al_openocd/al_link_cyusb.c -lsetupapi -o build/al-cyusb.dll
.\host\set-al-loopback-interface.ps1 -Serial D3346F2A
```

物理 Pico 接入后，在一个普通 PowerShell 窗口运行本地服务，在第二个窗口挂载。服务只监听 127.0.0.1。TD 用 cable 0，CCS 继续按 Pico 序列号选 XDS110，Keil 通过 HID。

```powershell
.\host\start-al-loopback.ps1 -Serial D3346F2A
# 在另一个窗口执行
& 'C:/Program Files/USBip/usbip.exe' attach -r 127.0.0.1 -b 1-1
& 'C:/Program Files/USBip/usbip.exe' port
```

Windows 应显示 `USB\VID_336C&PID_1001\D3346F2A-AL`，原版 Anlogic 驱动会绑定此节点。关闭或更换 Pico 前，先按 `usbip.exe port` 给出的端口号执行 `usbip.exe detach -p 1`，再停止转发进程。主机重启后重新启动服务并挂载。如需恢复物理接口的原始 GUID，先卸载虚拟连接、停服务，再以管理员身份执行 `set-al-loopback-interface.ps1 -Serial D3346F2A -Restore`。

原版 TD 5.0.43066 识别 EAGLE_S20_QFN88，61.92 秒完成 LED 位流的 SRAM 下载。随后 TD 同步 ChipWatcher 配置并成功读取 BRAM 0x0004；此轮验证到存储器读回。下载期间，STM32 的 CPUID 和 DBGMCU_IDCODE 各连续读回五次。CCS 的 FIR 调试会话保持打开。[下载日志](logs/triple-td-virtual-isolated.txt) · [ChipWatcher](logs/triple-chipwatcher-bram.txt) · [并行读数](logs/triple-concurrent-h743.txt)

## 兼容范围

C28x 的实板覆盖含四线扫描、寄存器、内存、运行控制、硬件断点、数据观察点、Flash 擦写和镜像校验。CCS 的 GTI 层由 TI 主机软件提供，Pico 实现 USB 探针协议。其他处理器架构、两线 cJTAG、Echo 等条目的状态按命令列在覆盖表中。EnergyTrace 和目标供电测量按项目范围排除。[命令覆盖表](analysis/xds110/coverage.csv) · [硬件断点及观察点](logs/xds-pico-breakpoints.txt) · [Flash 擦写](logs/xds-pico-flash-erase.txt)
