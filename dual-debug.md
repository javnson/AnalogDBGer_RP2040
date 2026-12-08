# 一块 Pico 同时调试 EG4S20NG88 和 STM32H743IIT6

本文记录上一版单接口固件及其专用适配器。当前实板的 Keil、TD 和原生 USB 接口见[原生双接口使用说明](native-debug.md)。

Windows x64 上，一根 Pico USB 数据线提供两条通路。TD 5.0.43066 继续通过安路 CyUSB 驱动访问 AL-Link。STM32 使用 Raspberry Pi Debug Probe 的 PIO SWD 和 Arm CMSIS-DAP 命令，通过项目随附的 pyOCD 适配器提供 GDB 服务。两侧共享安路驱动，分别读写各自的 USB 端点。

| Pico 物理脚 | 信号 | 目标 |
|---|---|---|
| 21 / 22 / 24 / 25 | GP16 TDI / GP17 TDO / GP18 TCK / GP19 TMS | EG4S20NG88 25 / 21 / 26 / 22 脚 |
| 23 | GND | FPGA 板 GND |
| 4 / 5 | GP2 SWCLK / GP3 SWDIO | H743 调试口 SWCLK / SWDIO |
| 3 | GND | H743 板 GND |

两块目标板各自供电，接口为 3.3 V。当前接线使用 SWD 的 attach 方式。硬件 NRST 和 SWO 均未连线。

## 开始调试

使用本节流程时，Pico 应运行[旧版双调试固件](firmware/pico-dual.uf2)，并已配置 Python 环境。在本目录运行：

```powershell
.\h743-gdb.cmd
```

在第二个终端打开与板上应用相符的 ELF，再连接服务。只看寄存器和汇编时，可以直接启动 `arm-none-eabi-gdb`。

```gdb
target extended-remote 127.0.0.1:3333
set mem inaccessible-by-default off
monitor halt
info registers pc sp
stepi
detach
```

需要运行到源码断点时，用 GDB 加载匹配的 ELF，执行 `hbreak 函数名` 和 `continue`。也可以把支持外部 GDB Server 的 IDE 指向 `127.0.0.1:3333`。TD 照常选择 AL-Link，下载 FPGA 的 SRAM 位流，或在 ChipWatcher 中执行 Single trigger。两款工具可同时保持连接。

### 在另一台 Windows 电脑上复现

1. 安装安路 TD 的 AL-Link 驱动、64 位 Python 和 Arm GDB。本次使用 Python 3.13 和 pyOCD 0.46.1。请保留安路驱动绑定。
2. 需要重新部署 Pico 时，按住 BOOTSEL 接入 USB，将 `firmware/pico-dual.uf2` 复制到 RPI-RP2。SHA-256 为 `7BC3B865F6B446CBD8C4EEE6B736D3DEE7CF21FC1E7A122312D0FC772A8D5A7C`。
3. 从本仓库根目录创建环境。Windows 适配器加载随仓库提供的 `host/dual_dap.dll`。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyocd==0.46.1
.\.venv\Scripts\python.exe host/pico_pyocd.py list --probes
.\h743-gdb.cmd
```

独立核对 H743 身份时，先结束当前 GDB 服务，再运行以下命令。该适配器独占 SWD 通道，允许 TD 并行打开 FPGA 通道。当前主机实现选择第一台 `336C:1001` 设备并核对其 DAP 产品名，适用于本次单探针配置。

```powershell
.\.venv\Scripts\python.exe host/pico_pyocd.py commander -W -u picodual: -t stm32h743xx -M attach -f 1000000 -c "status" -c "read32 0xe000ed00" -c "read32 0x5c001000"
```

### 兼容范围

Windows 设备管理器显示 Anlogic AL-Link。现有签名 INF 按整台 USB 设备绑定，项目使用 CyUSB 的共享句柄传送 CMSIS-DAP 报文。已验证的 STM32 入口是随附的 pyOCD/GDB 服务。需要系统原生枚举独立 CMSIS-DAP HID/WinUSB 设备的客户端不能直接使用此配置。Arm DAPLink 的拖盘烧写、虚拟串口及 SWO 不在本固件实现范围内。

调试器通过 SWD 支持内存和寄存器访问。实测时 H743 正在 `0x9000xxxx` 地址范围执行已有程序。GDB 命令中的 `set mem inaccessible-by-default off` 允许显式读取设备描述之外的已知地址；工程源码断点还需要正确的 ELF。实验保留 H743 原应用，未验证 STM32 的 Flash 擦写，也未测试外部存储烧录算法。

## 2026-12-08 实板结果

| 验收项 | 结果 |
|---|---|
| H743 识别 | SWD 时钟请求 1 MHz，DP IDR 为 `0x6BA02477`，CPUID 为 `0x411FC271`，DBGMCU_IDCODE 为 `0x20036450`。[器件读数](logs/h743-id.txt) |
| 调试控制 | GDB 暂停并读取寄存器，单步后 PC 从 `0x90003B78` 变为 `0x90003B7E`。独立测试在 `0x900038B8` 设置硬件断点，命中后移除，确认恢复 Running。[GDB 日志](logs/gdb.txt) · [断点记录](logs/hardware-breakpoint.txt) |
| EG4S 识别和下载 | AL-Link 实测三次返回 `0x06014C35`，32 位测试字正确回读。TD 通过板级位流的器件校验并完成 SRAM 下载，耗时 40.00 秒。[IDCODE](logs/dual-idcode.txt) · [TD 日志](logs/dual-td-sram.txt) |
| 同时工作 | 保持一个 GDB 会话，恢复 H743 运行，每约一秒读一次 DBGMCU_IDCODE，连续 150 次得到同值。期间完成上述 TD 下载和两轮 ChipWatcher 采集。[持续读数](logs/gdb-monitor.txt) · [会话记录](logs/server.txt) |
| 新采样 | 两轮实际导出 681 和 1024 点。第二轮四路 SPI 值保持 1/0/1/1，触发标记为第 342 点。这一窗口记录了静态电平。[第一次 CSV](logs/dual-chipwatcher.csv) · [第二次 CSV](logs/dual-chipwatcher-repeat.csv) · [截图](logs/dual-chipwatcher-repeat.jpg) |

pyOCD 在 AP#2 的 CoreSight ROM 表中报告两个无效组件，并在读取一个条目时收到 FAULT ACK。AP#0 的 Cortex-M7、FPB、DWT 探测成功，上表的内核读写控制、断点和并发测试均已完成。未验证这几个 AP#2 条目的跟踪功能。

## 从源码构建

当前源码默认生成原生双接口版本，旧版单接口镜像保存在 `firmware/pico-dual.uf2`。

探针在原 AL-Link 实现的基础上添加独立端点 `0x01 OUT / 0x81 IN`。USB 单包上限为 64 字节，DAP 单路逐包应答。EG4S 继续使用 `0x06 OUT / 0x82 IN / 0x08 OUT`。所需上游源文件和许可证在 [third_party](third_party/README.md)。

本机安装了 Pico SDK 2.2.0、Ninja、Arm GCC 14.2、pioasm、picotool 和 MSYS2 UCRT64 GCC。从仓库根目录执行：

```powershell
$base="$env:USERPROFILE/.pico-sdk"
cmake -S pico-al-link -B build -G Ninja -DPICO_BOARD=pico "-DPICO_SDK_PATH=$base/sdk/2.2.0" "-DPICO_TOOLCHAIN_PATH=$base/toolchain/14_2_Rel1" "-Dpicotool_DIR=$base/picotool/2.2.0-a4/picotool" "-Dpioasm_DIR=$base/tools/2.2.0/pioasm"
cmake --build build
$env:Path="C:\msys64\ucrt64\bin;$env:Path"
gcc -O2 -Wall -shared -Ihost host/dual_dap.c third_party/al_openocd/al_link_cyusb.c -lsetupapi -o host/dual_dap.dll
```

编译输出为 `build/pico_al_link.uf2` 和 `host/dual_dap.dll`。早期仅含 AL-Link 的已验证回退固件保存在本机上一级实验目录的 `firmware/pico_al_link.uf2`。
