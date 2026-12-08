# AnalogDBGer

一块官方 Raspberry Pi Pico 可同时作为 EG4S20NG88 的 AL-Link 和 STM32H743IIT6 的 CMSIS-DAP/SWD 调试器。实板已验证 STM32 硬件断点、单步，以及同一 GDB 会话期间的 TD 下载和 ChipWatcher 采集。

原生 USB 双接口固件已通过双目标实板验证。Keil µVision 使用 **CMSIS-DAP Debugger** 连接 H743，TD 使用 **Anlogic AL-Link** 连接 EG4S。安装、Keil 设置、回退和本轮实测见[原生双接口使用说明](native-debug.md)。上一版单接口固件和专用 GDB 入口见[旧版使用说明及接线表](dual-debug.md)。

F280039C 四线接线、原装 XDS110 对照和 Pico 扫描原型见 [C2000 实板记录](c2000-reference.md)。CCS 操作对应的 USB 帧、GTI 说明及兼容进度见 [XDS110 分析记录](analysis/xds110/README.md)。

三功能常驻版在同一块 Pico 上增加 CCS 原生 XDS110 接口。Iris 工程的 Test Connection 已通过 IR 和 DR 全部图样，C2000Ware FIR 和 CPU Timer 例程已在 F280039C 上运行。三组排针、软件选择、波形查看与逐项复测见[三目标实板说明](triple-debug.md)。

常驻版还提供独立的 USB 转 3.3 V UART，可在 CCS、Keil 和 TD 工作时通过串口终端与目标通信。本板数据口为 COM13，GP0 发、GP1 收。[串口接线与复测](triple-debug.md#usb-虚拟串口)

四个功能的任意组合可用 [Pico 量产配置工具](factory/README.md) 生成。双击 [Pico-Factory.cmd](Pico-Factory.cmd) 选择功能、设置 GPIO 和五路活动灯，一键输出常驻 UF2、接线表和相应的 Windows x64 驱动包。

## 仓库范围

为多块 Pico 选择双功能、仅 AL-Link 或仅 CMSIS-DAP 固件，以及准备 Windows 自动绑定驱动包，请参阅[功能宏与多设备部署](profiles.md)。

当前 Git 工作树位于 `E:\CtinyProj\Analog_RP2040_Dbger\AnalogDBGer`。本次双调试的源码、固件、Windows 主机适配器和证据位于本仓库。早期 AL-Link 单功能实验资料位于上一级 `E:\CtinyProj\Analog_RP2040_Dbger`。本仓库的 [.gitignore](.gitignore) 从工作树根目录生效。仅克隆本仓库时，上一级的实验资料不会随克隆取得。

## 文件收录约定

将实验资料按原目录结构纳入工作树时，按下表维护。

| 类别 | Git 处理方式 |
|---|---|
| 源码和文档 | 收录 `pico-al-link/`、`host/` 中的源码、头文件和构建配置，以及接线说明和复现流程。 |
| 已验证的实验输入 | 收录 `firmware/` 中的 UF2 和 `target/` 中配套的 FPGA 位流、BID、CWC。保留这些文件可以用同一套固件和探针配置复测。 |
| 实测证据与参考资料 | 收录 `logs/` 中选定的枚举、IDCODE、SRAM 下载记录、波形 CSV 和截图，以及 `refs/` 中随项目保存的参考手册。TD 自动生成的 `logs/td_*.log` 默认忽略。 |
| 本地生成文件 | 忽略 CMake/Ninja 构建目录、本地 CMake 预设、可重新编译的 `host/scan.exe` 和 Windows 文件夹元数据。 |
| 上游源码 | 忽略独立检出的 `refs/al_openocd/`。主机扫描器复用其中的 CyUSB 源码，复现时应恢复到下述固定提交。 |

在实验工程根目录运行以下命令，可恢复主机扫描器的源码依赖。若已有检出，可用 `git -C refs/al_openocd rev-parse HEAD` 核对版本。[安路上游固定提交](https://github.com/AnlogicInfo/al_openocd/tree/3580f4327d61a5a8d78462c8caa96ee8e28ca4d4)

```powershell
git clone https://github.com/AnlogicInfo/al_openocd.git refs/al_openocd
git -C refs/al_openocd checkout --detach 3580f4327d61a5a8d78462c8caa96ee8e28ca4d4
```

## 检查规则

在本仓库根目录执行 `git check-ignore -v --no-index -- build/pico_al_link.uf2` 可查看命中的规则。将路径换为 `firmware/pico_al_link.uf2` 时，预期没有输出，退出码为 1，表示已验证固件可以纳入版本管理。提交前可用 `git status --short --ignored` 检查实际工作树。
