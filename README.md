# AnalogDBGer

一块官方 RP2040 Pico 可按需同时提供安路 EG4S20NG88 的 AL-Link、STM32H743 的 CMSIS-DAP/SWD、F280039C 的 XDS110 和 USB 转 UART。双击 [Pico-Factory.bat](Pico-Factory.bat)，选择功能、引脚和活动指示灯，再点 **编译固件和驱动**。[量产配置说明](tools/README.md)

也可以从仓库根目录运行批处理，构建指定板型。每次成功构建都会在 `release/factory/` 生成独立目录，其中包含 `probe.uf2`、Windows 驱动包、配置、接线表和校验清单。

```powershell
.\Pico-Factory.bat tools/pico-default.json --check
.\Pico-Factory.bat tools/pico-default.json
```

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
| XDS110 · F280039C | GP10（14）→ TCK，GP11（15）→ TMS，GP12（16）→ TDI，GP13（17）← TDO |
| USB CDC UART | GP0（1）→ 目标 RX，GP1（2）← 目标 TX，GND（3）接目标 GND |

## 在开发工具中使用

- **CCS** 选择 XDS110、F280039C 和四线 JTAG，按板卡序列号选探针，在 Target Configuration 中运行 Test Connection。[CCS 测试与命令分析](analysis_xds110/README.md)
- **Keil** 选择 CMSIS-DAP Debugger 和 SW。使用 GDB 时可运行 `.\h743-gdb.cmd -u 探针序列号`，服务默认监听本机 3333 端口；需安装支持 STM32H743 的 pyOCD。
- **安路 TD** 选择 AL-Link。与 XDS110 同时启用时，按批次驱动包部署后启动 `al-loopback/start.ps1` 并挂载本机 USB/IP 设备。[Windows 驱动部署](tools/README.md#windows-x64-驱动)
- **串口终端** 根据发布清单的 `interfaces.cdc` 识别数据口，常用参数为 115200、8N1、无流控。带 XDS110 的配置还有独立的诊断口。

本地日志、构建缓存和发布包由 [.gitignore](.gitignore) 排除。量产批次的固件和驱动可随配置重新生成。
