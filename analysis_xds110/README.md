# F280039C 的 XDS110 调试协议分析记录

`captures/` 收录参考探针与 Pico 的 USB 捕获、JTAG 边沿和配套的实板读数。`scripts/` 包含 CCS 采集、解析和复测程序。根目录的 CSV 和 JSON 是分析结果。本机迁入的完整总线抓包和一次性实验脚本保存在 Git 忽略的 `local/`，其中的原始脚本保留当时的端口和路径。

在仓库根目录执行 `python analysis_xds110/scripts/index-captures.py` 可从随库捕获重建索引。采集新的参考板会话可运行 `python analysis_xds110/scripts/capture-ccs.py ccs12`，也可选择 `ccs12-operations` 或 `ccs21`。需有对应版本的 CCS 及 USB 硬件抓包器，可用 `--sniffer` 指定抓包程序。USBPcap 的 dbgjtag 采集脚本为 [collect-reference-diag.py](scripts/collect-reference-diag.py)，使用脚本中指定的实验台探针序列号。

## 原装探针重接后的同条件对照

CCS 12.8.1 同一份四线板卡配置，仅替换 `pod_serial`。原装 LS420APL 连接第二块 F280039C，Pico D3346F2A 连接第一块。各运行一次 `dbgjtag -rv -o -S` 的 integrity、pathlength 和 brokenpath。两支探针均通过 IR/DR 六组完整性图样、测得 IR 长 6 位和 DR BYPASS 长 1 位，IR/DR 的断链检查也均通过。[原装输出](captures/dbgjtag-LS420APL.txt) · [Pico 输出](captures/dbgjtag-D3346F2A.txt)

USBPcap 在同一根控制器总线上只采集上述两个 USB 地址。本次地址为原装 29、Pico 28。配对索引只解析调试 Bulk OUT 02、IN 83，以 XDS 长度字段组装跨 URB 的应答，再按原始请求字节序列对齐。原装共 154 笔事务，Pico 共 146 笔。142 对的请求与完整响应逐字节相同，包括进入 Pause-DR 的 `09 05 00 00 00 02 00 00 00`。另有四对 `06` 读取 nTRST 状态，原装返回 1，Pico 返回 0；主机随后仅对原装多发送四对 `05 00` 和 `07 f8 2a 00 00`。Pico 四线接头无独立 nTRST 线，固件报告软件维护的状态，并通过 TMS 复位 TAP。这里保留原始差异。[双探针抓包](captures/xds110-dbgjtag-comparison.pcap) · [请求和响应逐笔对照](dbgjtag-comparison.csv)

单独在原装探针上还执行了 TI 提供的 `-T control`、`-T memory`、`-T observe`。三项均由 dbgjtag 报告当前 TBC 版本不支持，即使进程退出码是零。包含三个扫描测试及这三个诊断入口的参考抓包共有 246 对完整事务，0x00 出现零次。因此这些命令没有提供 XDS_ECHO 的请求格式或成功应答。早先 Echo 对照后失去响应的原因仍未确定。[诊断全文](captures/xds110-reference-dbgjtag.txt) · [独立参考抓包](captures/xds110-reference-dbgjtag.pcap)

在仓库根目录可以用以下命令复测（先释放对应探针上的 CCS 调试会话），或使用本目录的参考抓包离线重建 CSV。最后两个数字是此次抓包中对应的 USB 地址，复用其他文件时按实际枚举值填写。

```powershell
.\analysis_xds110\scripts\check-integrity.ps1 -Serial LS420APL
.\analysis_xds110\scripts\check-integrity.ps1 -Serial D3346F2A
python analysis_xds110/scripts/compare-integrity.py analysis_xds110/captures/xds110-dbgjtag-comparison.pcap build/comparison.csv --reference 29 --pico 28
```

## 三功能版实测更新 · 2026-12-08

以下条目对应常驻 TRIPLE 固件。后文保留早期 CDC 原型和原装对照的时间顺序。

| 场景 | 主机请求及固件行为 | 可复查的证据 |
| --- | --- | --- |
| Iris Test Connection | 旧版通过六组 IR，在第一组 DR 前返回 −1。CDC 报出 `09 05 00 00 00 02 00 00 00`。目的为 Pause-DR，路径参数 2 要求经过 Capture。实现经 Capture、经 Idle 及最短路径后，使用该工程的 testBoard.dat 执行原 dbgjtag 命令，IR、DR 各六组均通过。 | [原故障](captures/pico-fourwire-integrity.txt) · [修复后同一检查](captures/iris-test-connection.txt) |
| CCS Graph 连续块读取 | `33 00 d0 00 00 00 d8 00 00 01 01 01 01 01 00 00 00 10` 从 C28 字地址 0xD000 读到 0xD800（不含），共 2048 个 16 位字。原读校验预留了写请求头的长度，错误拒绝 4096 字节。现在按读响应的四字节状态和写请求的 21 字节头分别限长。CCS 12.8 Dual Time 已显示目标 RAM 的 FIR 输入和输出。 | [固件](../src/xds110/engine.c) · [输入图](captures/triple-graph-input.png) · [输出图](captures/triple-graph-output.png) · [输出与参考逐点对照](captures/triple-fir.csv) |
| C28x 核心和外设 | 硬件指令断点、数据写观察点、Flash 擦写和镜像校验均有实板记录。FIR 的 PC、SP、ACC、ST1 和三个 CPU Timer 的 PRD、TIM、TCR 均已回读。 | [断点](captures/xds-pico-breakpoints.txt) · [Flash](captures/xds-pico-flash-erase.txt) · [FIR](captures/triple-fir.txt) · [Timer](captures/triple-timer.txt) |

OpenOCD 主机驱动定义了 GOTO 的 transit 值 1、2、3（quickest、via capture、via idle）及 XDS110 扫描和批处理格式。C28x 内存和寄存器操作另以真实设备请求、JTAG 边沿和目标读回核对。25 项参考波形的起止状态及移位数据可离线复查。[OpenOCD xds110.c](https://github.com/openocd-org/openocd/blob/v0.12.0/src/jtag/drivers/xds110.c) · [目标波形](target-waves.json) · [扫描解析](target-scans.csv)

[覆盖表](coverage.csv)逐项列出 CCS 21 主机字符串表中的 92 个命令名。编号由诊断表顺序和已知命令交叉对应；`reference_capture` 指观测到该编号，`C28x scoped` 表示按已知参数处理。其他架构、未观测参数和未覆盖命令仍需单独验证。EnergyTrace 和可编程目标电源按本项目范围排除。故障诊断可用辅助串口发送 `?` 查最近 opcode、`E` 查最后一次失败的请求前缀；该记录会保留到下一次失败或探针重启。

三功能板的安路物理接口及本地 USB/IP 转发均已连续三次回读 EG4S ID 和 TDI 标记。物理后端与虚拟节点最初共用安路接口 GUID，TD 在 cable 0、1 均报打开失败，而按路径指定虚拟节点可正常扫描。将物理 MI_03 改用独立 CyUSB GUID 后，TD 在 cable 0 成功完成 61.92 秒的 SRAM 下载和 ChipWatcher BRAM 读回。[厂商下载记录](https://github.com/javnson/AnalogDBGer_RP2040/blob/b45e0ae81c468d194b6399ca4629066fa100194f/logs/triple-td-virtual-isolated.txt) · [ChipWatcher 读回](https://github.com/javnson/AnalogDBGer_RP2040/blob/b45e0ae81c468d194b6399ca4629066fa100194f/logs/triple-chipwatcher-bram.txt) · [回环实测](https://github.com/javnson/AnalogDBGer_RP2040/blob/b45e0ae81c468d194b6399ca4629066fa100194f/logs/triple-loopback-eg4s.txt) · [USB/IP 格式](https://docs.kernel.org/usb/usbip_protocol.html)


2026-12-08。第一块 F280039C 板接官方 Pico，第二块同型号板接原装 XDS110（LS420APL，固件 3.0.0.43）。原装探针用 CCS 12.8.1 DSS 实测了暂停、寄存器访问、汇编单步、指令断点、数据写观察点、SRAM 读写和恢复运行。Pico 已实测四线扫描和一部分 XDS110 命令载荷。两块板各自运行原有应用。项目的接线和前一轮只读对照见 [F28003x JTAG 对照记录](reference-board.md)。

## GTI 所在的位置

TI 将 GTI 定义为 **Generic Target Interface**。本机 CCS 12.8.1 附带 API 文档、头文件和调用示例。示例通过 GetProcAddress 从主机驱动解析 GTI_INIT_EX、GTI_CONNECT、GTI_READREG 和 GTI_READMEM_BLK 等入口。目标数据库的 tixds510c28x.xml 把 C28xx 的 TIXDS110 连接映射到 tixds28x.dvr。对本项目而言，现有 CCS 可以继续使用这套主机驱动，Pico 要兼容它发往探针的 USB 事务，再对真实目标执行相应操作。[TI 本机 GTI 说明](C:/ti/ccs1281/ccs/ccs_base/emulation/doc/gti_api/documentation/main.html) · [TI 调用示例](C:/ti/ccs1281/ccs/ccs_base/emulation/doc/gti_api/examples/source/GTI_API_Example.cpp) · [C28xx 驱动选择](C:/ti/ccs1281/ccs/ccs_base/common/targetdb/drivers/tixds510c28x.xml)

| 主机接口示例 | 可对照的实验 | 还需区分的行为 |
|---|---|---|
| GTI_CONNECT / GTI_DISCONNECT | 探针连接、CPU 附加、恢复、断开 | USB 探针连接与 CPU 附加有独立状态 |
| GTI_READREG / GTI_WRITEREG | PC、ACC、SP，ACC 原值写回 | 多次低层扫描组成一次寄存器访问 |
| GTI_READMEM_BLK / GTI_WRITEMEM_BLK | 五个 16 位字的连续读取，单字 SRAM 原值写回 | 页、宽度、地址范围及错误返回 |
| GTI_STEP / GTI_RUN_EX / GTI_HALT | 一条汇编指令、继续执行、暂停后读取 PC | 调试器轮询、真正的停止原因 |
| GTI_SETBP_EX / GTI_CLEARBP_EX | 指令断点、数据写观察点的设置和清除 | 核内断点与 ERAD 资源的编程路径 |

表中 GTI 名称是 TI 文档中的主机能力。本轮观测点是 DSS 操作和 USB 总线，未记录主机进程内实际调用的 GTI 函数栈。后续若需判定特定重载或 capability 位，可在相同场景增加主机侧日志。[本机 GTI 头文件入口](C:/ti/ccs1281/ccs/ccs_base/emulation/doc/gti_api/examples/source/gti.h)

## CCS 的命令覆盖

六份抓包合计观察到 23 种 OUT 命令字。四份 CCS 会话合计 19 种，CCS 12.8.1 单次扩展会话为 18 种、3571 个带完整载荷的 OUT 包。基础读取与扩展会话在 12.8.1 下出现了同样的 18 个命令字，区别主要在参数、命令次序和目标状态。CCS 21.0 的读取会话还用到了 0x49。完整索引逐项列出出现次数、实例帧和请求字节。[命令索引](commands.csv) · [扩展抓包](captures/xds110-ccs1281-coverage.pcapng) · [扩展会话日志](captures/xds110-ccs1281-coverage.txt)

| 命令字 | 证据及当前解释 |
|---|---|
| 01、02、03、04、05、07、09、0C、0E、2B、2C、3B | OpenOCD 驱动标注了连接、断开、版本、时钟、复位信号、TAP 状态和扫描。2B 的参数 1 在该驱动中表示 JTAG；3B 是 OpenOCD 批量扫描。各上位机实际使用的子集见 CSV。 |
| 33、34 | 本次直接对照了目标地址、范围、读回值或写入值。33 用于所测字地址读取，34 用于所测写入。剩余控制字段仍需针对页、访问宽度、重试等做差分实验。 |
| 0A、0B、0D、2D、2E | 在启动、调试或轮询中出现。2D、2E 在扩展会话各有 358 个 OUT 包。单步、访问寄存器和断点操作共享多种命令。当前保留原始字段和阶段关联。 |
| 06、1A、2F、49 | 已保留实例帧；06 出现在初始化，1A 和 2F 出现在收尾，49 出现在本次收集的 CCS 21.0 样本。具体语义待证。 |

统计以硬件抓包器实收的端点数据为准，可能有 USB 重传或缺包。源码命名和现场推断分别列出。[OpenOCD 0.12.0 XDS110 驱动](https://github.com/openocd-org/openocd/blob/v0.12.0/src/jtag/drivers/xds110.c)

## 按调试操作定位帧

每个阶段前，脚本读一次 PARTIDL。在最新抓包中找到了 13 个相同请求及其值为 0x00072580 的应答，顺序与 DSS 的 13 条 MARK 逐个吻合。phases.csv 给出标记帧、后续数据帧范围、命令计数，包含调试器后台事务及相邻标记操作的准备或收尾。下表帧号均属于 coverage 抓包。另一次独立会话也命中了硬件断点。[阶段索引](phases.csv) · [第二份断点样本](captures/xds110-ccs1281-operations.pcapng) · [对应日志](captures/xds110-ccs1281-operations.txt)

| 操作 | CCS 实测及 USB 证据 |
|---|---|
| 读寄存器、原值写 ACC | PC=0x927F8、ACC=3、SP=0x40E。37476–37765 为读取阶段，37782–38161 为写回及验证阶段。两者都有 0C、0D、2D、2E。 |
| 读五个 16 位字 | 38224 → 38231，33 请求范围为 [0x5D008, 0x5D00D)，应答数据 80 25 07 00 00 05 FF 05 00 00，与 CCS 的五个字逐个相符。 |
| 汇编单步 | 38296–39015，CCS 单步后仍暂停，PC 从 0x927F8 变为 0x927FA。 |
| 指令硬件断点 | 39030–39397 设置 AET 断点。39592 → 39599 的 34 请求尾部 F8 27 09 00 与断点地址相同。继续运行后，CPU 自行停在 0x927F8，随后删除断点；另一次独立测试命中 0x923C0。 |
| SRAM 单字写回 | CPU 停机时读取 SP−1，对确认落在 M1 SRAM 的 0x40D 写回原来的 16 位值 0。40862 → 40869 为 34 写应答，40922 → 40929 为 33 读回。同值实验验证了真实写事务和读回路径，数据模式覆盖仍有限。 |
| 数据写观察点 | 在 0x40E 设置 AET 写观察点。41560 → 41567 向 0x5E902 起的两个字写入 0x0000040E。恢复运行后在超时前自行停机，PC=0x92D4A。尚未独立解码触发原因位。 |
| 清除和恢复 | 44216–44553 为清除观察点阶段。DSS 确认断开前 CPU 正在运行。本轮使用原有程序，没有执行 Flash 擦写。 |

## 0x0C 的实现和 Pico 验证

扩展 CCS 会话的 1614 个 0C 请求分成 9 种参数组合。最常见的 813 次是 38 位 IR 扫描，post 字段为 6。另有 378 次 32 位 DR 扫描要求停在 Pause-DR。部分 8 位请求携带两个数据字节。后续需验证暂停态进出、前后附加位、步长、延时及 transit=2/7 的实际波形。完整参数按出现频次保存在 [扫描格式表](scan-formats.csv)。

Pico 采用 C2000_SCAN 的 RAM 镜像，经 CDC 命令 x 进入二进制模式。当前实现 01 建立扫描会话、02 释放 GPIO、09 转 Reset/Idle，以及 0C 的单次 IR/DR 扫描子集（起点 Reset/Idle，经 Capture，终点 Idle，零附加位和延时，长度与步长严格校验）。未实现的请求返回非零实验状态。其 USB 枚举仍是 CDC，原生 CCS 枚举和 F280039C 核心控制留待后续验收。[Pico 源码](../src/c2000_scan.c) · [实板二进制事务](captures/c2000-pico-xds-frames.txt)

- 确认 GP12 接线后，半周期 20、10、5 µs 下分别完整回读 A596C31D、596AC3E1、C3A51967。显式 IR=04 返回 ID 0BB7902F，IR=3F 时标记延迟一位，返回 B2D587C2。OScan1 此次仍为全 1，当前验收使用四线 JTAG。[首次返回时记录](captures/c2000-return-scan.txt) · [GP12 复测](captures/c2000-gp12-recheck.txt)
- Pico 还执行了与 coverage 第 8776 帧逐字节相同的 0C 请求。Pico 先复位 TAP，返回 ID 0BB7902F；原装探针会话在该帧的应答为零。随后将两块目标都置于 TAP Reset，向原装探针 Bulk 端点和 Pico CDC 发送相同的五条 0C 请求。两者的五条应答逐字节相同。原装探针抓包 3348 → 3351 返回 ID，3364 → 3367 返回 ID 和 32 位标记，3380 → 3383 返回 BYPASS 结果。[同初态原装探针抓包](captures/xds110-reference-matched-scans.pcapng) · [原装探针收发字节](captures/xds110-reference-matched-scans.txt) · [Pico 收发字节](captures/c2000-pico-xds-frames.txt)
- 后续先补常见扫描参数及同初态双探针对照，再接原生 USB Bulk 传输、Windows 枚举与 CCS 连接。用上述实测阶段逐项验收核心读写、单步和硬件触发。复位策略、错误恢复、断点资源耗尽、Flash 下载和校验仍缺独立样本。

## 复测

仓库根目录下可执行以下命令。第一条需要 pyserial、装入 C2000_SCAN 的 Pico 和实际 CDC 端口。第二条只接一支原装 XDS110，在参考板上暂停核心、原值写回 ACC 和一个 M1 SRAM 字、设置并移除硬件触发、恢复原运行状态。断点能否在一秒内命中取决于板上程序是否再次执行对应地址。第三条用 PyUSB、libusb-package 和指定序列号的原装探针重跑与 Pico 相同的扫描。第四条离线重建三份索引，需要 Wireshark 的 TShark。

```powershell
python analysis_xds110/scripts/test-pico-scan.py COM8
.\analysis_xds110\scripts\read-ccs12.ps1 -Operations
python analysis_xds110/scripts/test-pico-scan.py --reference LS420APL
python analysis_xds110/scripts/index-captures.py
```
