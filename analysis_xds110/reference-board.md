# F28003x JTAG 对照记录

2026-12-08，两块同型号目标板分别连接 Pico 和原装 XDS110。两侧实测 JTAG IDCODE 都为 `0x0BB7902F`。字段为版本 0、器件号 0xBB79、制造商 0x017（TI），与 TI 的 F28003x BSDL 一致。此值由该系列多个型号共用；具体料号来自板卡信息。[TI BSDL SPRM799](https://www.ti.com/lit/zip/sprm799)

## Pico 的最小扫描程序

当前源码生成的 `C2000_SCAN` 使用 GP14/TCK（物理 19）、GP15/TMS（20）、GP12/TDI（16）、GP13/TDO（17）。以下为 2026-12-08 的复测记录，链接指向当日针序的历史固件。

`PROBE_PROFILE=C2000_SCAN` 生成 RAM 专用镜像，使用 GP10/TCK、GP11/TMS、GP12/TDI、GP13/TDO。官方 Pico 对应物理脚 14、15、16、17，地线可接物理脚 13。BOOTSEL 模式下将 [C2000_SCAN.uf2](https://github.com/javnson/AnalogDBGer_RP2040/blob/b45e0ae81c468d194b6399ca4629066fa100194f/firmware/profiles/C2000_SCAN.uf2) 复制到 RPI-RP2。程序运行时会枚举为 USB CDC 串口。用设备管理器中的实际 COM 号替换示例中的 COM8。

```powershell
.\analysis_xds110\scripts\read-c2000-id.ps1 -Port COM8 -Diagnostics -ReturnToFlash
```

脚本按三组时序读复位后的 DR；诊断模式另测显式 IDCODE、BYPASS 和 cJTAG。ReturnToFlash 让 Pico 重启并运行原有 Flash 固件。初次试验的三个半周期为 20、10、5 µs，三次均读到预期 ID。该次移入标记的后续回读全为 1。[Pico 首次有效记录](captures/c2000-idcode.txt)

## 原装 XDS110 对照

使用序列号 LS420APL 的探针、固件 3.0.0.43、OpenOCD 0.12.0 的 xds110 驱动，只配置六位 IR 的 TAP，未加载 C28x 程序。第二块板在显式选择 IDCODE（IR=0x04）后，先返回器件 ID，再返回 32 位前移入的标记 0x596AC3E1。选择 BYPASS（IR=0x3F）后，输出为 0xB2D587C2，正好是标记延迟一位。这两个测试可以分别验证 32 位和一位移位路径。[TAP 枚举](captures/xds110-reference-jtag.txt) · [移位测试](captures/xds110-reference-dr.txt)

硬件 USB Sniffer 以高速模式采集。历史版本归档的文件保留此次 XDS110 总线地址 49 的控制端点和两个调试端点。下表帧号直接对应导出的 PCAPNG。CSV 列出 17 对完整的 USB 命令与应答，其状态字段均为零。[Wireshark 抓包](captures/xds110-reference-hs.pcapng) · [命令列表](captures/xds110-reference-commands.csv)

| 请求帧 → 应答帧 | 实测内容 |
|---|---|
| 64 → 3279 | 主机经 EP 0x02 发送 XDS_CONNECT (0x01)，经 EP 0x83 取得成功状态 |
| 3284 → 3287 | XDS_VERSION (0x03) 返回固件 3.0.0.43、硬件 0x0023 |
| 5334 → 5525 | OCD_SCAN_REQUEST (0x3B) 执行 DR 扫描。成功应答的数据以 `2F 90 B7 0B` 开头，小端解码为 0x0BB7902F |
| 5538 → 5541 | 第二个 OCD_SCAN_REQUEST 执行 IR 扫描，返回字节 0xC1 |
| 5608 → 8843 | XDS_DISCONNECT (0x02) 成功 |

这份抓包的上位机是 OpenOCD。后续实现 Pico 的 XDS110 兼容接口时，可用它验证帧头、端点、版本查询和批量 JTAG 扫描。原装探针的 CCS 会话见下节。[OpenOCD XDS110 驱动源码](https://github.com/openocd-org/openocd/blob/v0.12.0/src/jtag/drivers/xds110.c)

## CCS 原生 C28x 调试会话

2026-12-08，CCS 12.8.1 DSS 和 CCS 21.0 Scripting 分别用同一支 XDS110 连接第二块板的 C28xx_CPU1。两次正式采集均关闭 HaltOnConnect，观察到目标正在运行，然后由脚本暂停核心、读取 PC 和三个芯片寄存器，再恢复运行。两份日志都记录了断开前的 halted=false。采集前的首次通路检查使用了默认 HaltOnConnect，连接时 CCS 自动暂停过核心。配置使用仅返回校验常数的 GEL，以免运行板级 GEL 的连接初始化。整个过程没有加载程序或烧写 Flash。

| 读取项 | C28x 字地址 | CCS 12.8.1 实测 | CCS 21.0 实测 | 12.8.1 请求帧 → 应答帧 | 21.0 请求帧 → 应答帧 |
|---|---|---|---|---|---|
| PC | CPU 寄存器 | 0x093F63 | 0x0927FF | — | — |
| PARTIDL | 0x5D008 | 0x00072580 | 0x00072580 | 41022 → 41025 | 41244 → 41247 |
| PARTIDH | 0x5D00A | 0x05FF0500 | 0x05FF0500 | 41976 → 41979 | 42274 → 42281 |
| REVID | 0x5D00C | 0x0000 | 0x0000 | 42030 → 42037 | 42322 → 42325 |

PC 随暂停时刻变化。表中六对寄存器请求和应答都按地址、长度、状态和小端数据与 CCS 日志逐项核对。地址采用 C28x 的 16 位字寻址；例如 PARTIDL 请求包含起始地址 0x5D008 和结束边界 0x5D00A，应答的四个数据字节是 80 25 07 00。[CCS 12.8.1 抓包](captures/xds110-ccs1281.pcapng) · [12.8.1 日志](captures/xds110-ccs1281.txt) · [CCS 21.0 抓包](captures/xds110-ccs21.pcapng) · [21.0 日志](captures/xds110-ccs21.txt) · [六对 USB 帧及原始字节](captures/xds110-ccs-registers.csv)

### 对 Pico 实现的约束

两版 CCS 的配置均选择 1149.1；USB 上均有命令 0x2B、参数 01 00 00 00，这也是 OpenOCD 在 JTAG 模式使用的初始化序列。CCS 12.8.1 抓到了 1494 个命令字为 0x0C 的 OUT 数据包（OpenOCD 源码将其命名为 XDS_JTAG_SCAN），三个器件寄存器读取则都使用 0x33。0x33 的证据目前覆盖上述三个地址。两个版本都没有在此次会话里使用 OpenOCD 的 0x3B。PCAPNG 经过探针端点过滤，部分相邻 USB 命令包缺少对应方向的数据，命令出现次数按观察到的 OUT 包计数。USB 抓包给出电脑与探针之间的命令，目标端各引脚的波形仍需用逻辑分析仪观测。

GP12 复测已通过 32 位标记移位和一位 BYPASS。原装探针的汇编单步、指令断点和数据观察点，以及 Pico 执行首组 XDS110 扫描请求的结果，见 [GTI 与 XDS110 调试协议分析记录](README.md)。

### 在仓库根目录复测参考板

连接一支 XDS110 和 F280039C 参考板，关闭占用探针的调试会话。按 CCS 版本选择一条命令。运行中的目标会短暂停机。

```powershell
.\analysis_xds110\scripts\read-ccs12.ps1
& 'C:\ti\ccs2100\ccs\scripting\run.bat' (Resolve-Path '.\analysis_xds110\scripts\read.js')
```

CCS 12.8.1 安装在其他目录时，可向脚本传入 -Dss 指定 dss.bat。复测生成的临时 CCXML 会引用仓库中的 reference.gel，脚本在附加目标前检查该 GEL 的标记函数。

硬件 USB Sniffer 使用 High Speed 和折叠空闲帧选项。重新采集时先启动抓包，再执行上面的脚本，等脚本退出后停止抓包。总线地址可能随重新插拔发生变化。查看帧表时使用各文件自己的帧号；下例在已归档的任一 CCS 抓包中选出对应 PARTIDL 请求。

```text
usbll.data[0:8] == 2a:12:00:33:08:d0:05:00
```
