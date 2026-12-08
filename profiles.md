# 多块 Pico 的功能配置和 Windows 部署

F28003x 的独立 RAM 诊断配置为 `C2000_SCAN`，生成 `c2000_scan.uf2`。接线、复读命令和原装 XDS110 的 USB 抓包见 [C2000 实板对照](c2000-reference.md)。

给同一用途的 Pico 刷同一个 UF2 即可。序列号取自各板的 Flash 唯一 ID。Keil 或原版 pyOCD 可据此区分探针；TD 通过 Cable 编号选择 FPGA。多板首次接线时可逐个插入，并记录板上标签、序列号与本次 TD 枚举的 Cable 编号。

| CMake 选项 `PROBE_PROFILE` | 镜像 | 接口与接线 | Windows 驱动 |
|---|---|---|---|
| `DUAL`（默认） | [DUAL.uf2](firmware/profiles/DUAL.uf2) | MI_00 为 AL-Link，GP16–19；MI_01 为 CMSIS-DAP HID，GP2/3。保留 MI_00 的旧版 DAP Bulk 端点 | 父设备 usbccgp，MI_00 安路驱动，MI_01 系统 HID |
| `AL_LINK` | [AL_LINK.uf2](firmware/profiles/AL_LINK.uf2) | 仅有 FPGA JTAG 的三个 Bulk 端点，使用 GP16–19 | TD 自带的安路驱动按整机匹配 |
| `CMSIS_DAP` | [CMSIS_DAP.uf2](firmware/profiles/CMSIS_DAP.uf2) | 单个 CMSIS-DAP HID 接口，使用 GP2/3 | 系统 HID，可直接用于 Keil |

两个目标的供电和引脚定义见[接线表](dual-debug.md)。AL-Link 单功能模式在序列号末尾加 `-AL`，把 Windows 的单功能设备实例与同板的双功能实例区分开。多探针 STM32 调试使用 HID 和序列号选择，旧的项目专用 Bulk 适配器只选择第一支匹配的探针。

带 AL-Link 的两个配置沿用实验所用的安路 VID/PID `336C:1001`。CMSIS-DAP 单功能使用 `1209:0001` 进行内部测试；这是共用测试 PID，分发或量产前须使用获授权的设备标识。[测试 PID 的使用条件](https://pid.codes/1209/0001/)

三功能选择 `TRIPLE`，目标引脚、USB 接口、常驻固件和实测见[三目标实板说明](triple-debug.md)。独立 `XDS110` 默认在 RAM 中运行，`-DXDS110_RAM_ONLY=OFF` 可生成常驻版。独立 `C2000_SCAN` 是早期四线 CDC 诊断配置。每个档位单独使用一个构建目录。

`TRIPLE` 的 CMake 开关 `PROBE_UART_BRIDGE` 默认开启，随常驻镜像提供 GP0/GP1 数据串口。只需要三个目标调试接口和探针诊断口时，可在配置命令中追加 `-DPROBE_UART_BRIDGE=OFF`。两个配置均已构建通过。开启时 Windows 为新增的 MI_05/06 加载系统 CDC 串口驱动。[端口识别与复测](triple-debug.md#usb-虚拟串口)

量产板型可使用[图形配置器](factory/README.md)，支持每个功能独立开关、信号和 LED 重映射、受约束的引脚联动以及按接口生成驱动。下列固定档位用于复现既有板型。

## 选择宏和构建

[probe_profile.h](pico-al-link/probe_profile.h) 中的双功能和两个单功能档位使用 `PROFILE_DUAL`、`PROFILE_AL_LINK` 和 `PROFILE_CMSIS_DAP`。用 CMake 的 `PROBE_PROFILE` 选择其一。该选项同时决定 USB 描述符、TinyUSB 类、编译单元以及启用的目标引脚。板级设置和 SDK 路径沿用[构建说明](dual-debug.md#从源码构建)。

在本机仓库根目录的 PowerShell 中执行下例，将第一行改成所需配置。每个配置有独立的构建目录，UF2 位于该目录的 `pico_al_link.uf2`。

```powershell
$profileName = 'DUAL'
$sdkTools = "$env:USERPROFILE/.pico-sdk"
cmake -S pico-al-link -B "build/profiles/$profileName" -G Ninja "-DPROBE_PROFILE=$profileName" -DPICO_BOARD=pico "-DPICO_SDK_PATH=$sdkTools/sdk/2.2.0" "-DPICO_TOOLCHAIN_PATH=$sdkTools/toolchain/14_2_Rel1" "-Dpicotool_DIR=$sdkTools/picotool/2.2.0-a4/picotool" "-Dpioasm_DIR=$sdkTools/tools/2.2.0/pioasm"
cmake --build "build/profiles/$profileName"
```

## 为双功能设备准备一次性安装的驱动包

[pico-dual.inf](drivers/windows/pico-dual.inf) 适用 Windows x64 10 1709 及以上。父节点匹配 `USB\VID_336C&PID_1001&REV_7921`，通过微软 usb.inf 的 Composite.Dev 节加载 usbccgp。FPGA 子节点匹配同一硬件 ID 加 `&MI_00`，使用安路 x64 内核驱动和 TD 所需的设备接口 GUID。该包用独立服务名 AnalogDBGerALLink，从自己的 Driver Store 目录加载驱动。Windows 为 MI_01 自动加载 HID。两个匹配项均与板卡序列号无关。[微软复合设备说明](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/support-for-interface-collections)

本包匹配双功能修订号 7921 的父节点和 MI_00，并匹配三功能修订号 7933 的 MI_03。以前已验证的 [pico-native.uf2](firmware/pico-native.uf2) 报告 0101，可继续使用[原有按实例绑定方法](native-debug.md)。同一块已绑定的板正常重新插拔时，Windows 通常会沿用原绑定。若另一款设备报告完全相同的 VID/PID/REV，Windows 也会将它视为匹配对象，部署前应核对设备标识。

1. 在打包机准备 WDK 的 Inf2Cat 和本机实测的安路 x64 1.2.3.20 二进制。运行下面的脚本生成包含 INF、SYS 和 CAT 的目录。脚本核对 SYS 的 SHA-256，默认从系统驱动目录读取；也可以通过 `-VendorSys` 指定厂商驱动文件。默认输出目录为 `build/driver-package`；再次打包可用 `-OutputDirectory` 指定空目录。厂商 SYS 仅放入本地构建目录，对外分发前需确认其授权。

   ```powershell
   .\drivers\windows\prepare-package.ps1 -Inf2Cat 'Inf2Cat.exe'
   ```

2. 为最终包取得符合目标 Windows 签名策略的目录签名。安路原包的 CAT 覆盖其原有文件；修改后的 INF 和它引用的 SYS 需由新 CAT 一起覆盖。改动 INF 或 SYS 后需重新生成并签署目录。[微软 Driver Store 要求](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/driver-store)
3. 取得可部署的签名包后，在每台电脑的管理员终端执行一次。下例从仓库根目录运行；复制到其他电脑时，把路径换成完整驱动包的位置。

   ```powershell
   pnputil /add-driver ".\build\driver-package\pico-dual.inf" /install
   ```

4. 插入两块采用 `DUAL` 固件的 Pico，分别核对父节点、MI_00 和 MI_01 的驱动，并用 `pyocd list --probes` 确认两个不同的序列号。若已暂存新包而父设备仍采用厂商整机驱动，运行 `pnputil /enum-devices /instanceid '实际设备实例路径' /drivers` 检查签名等级及硬件 ID 排名。PnPUtil 的 /install 遵循系统驱动排名。[微软驱动排名说明](https://learn.microsoft.com/en-us/windows-hardware/drivers/install/how-windows-ranks-driver-packages)

## 验证状态

早期 DUAL、AL_LINK 和 CMSIS_DAP 三种配置均用官方 Pico 的 SDK 2.2.0 构建成功。已从三个 UF2 的实际数据中核对 VID/PID、修订号、序列号索引、接口数量及端点类型和地址。WDK InfVerif 的 /w 与 /h 均通过，Inf2Cat 生成新 CAT，报告零错误、零警告。本地包的 CAT 尚未签名，本轮未将新包安装到系统，也未把三种镜像逐一刷入板卡。多板首次插入后的自动绑定、TD 对新服务的访问和各模式的硬件回归仍需以签名包实测。上一版双功能固件的 Keil、TD 和并发硬件记录见[实板验收](native-debug.md)。

三功能版已补充 `TripleBackend.NT.HW`，为物理 MI_03 指定独立 CyUSB 接口 GUID，由本地回环模块向 TD 提供原安路 GUID。该版 INF 的 InfVerif /w、/h 及 Inf2Cat 均通过。原版签名服务配合单实例 GUID 的实板部署、两路 XDS110 镜像与三个目标的复测见[三功能部署说明](triple-debug.md)。
