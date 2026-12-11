# 初步测试记录 · 2026-12-11

使用 Windows x64 和官方 Raspberry Pi Pico，板卡序列号 E6609CB2D3346F2A。该轮测试只连接 Pico 的 USB，所有目标板均断开。

| 检查项 | 本次观测 |
|---|---|
| 两种物理身份 | 分别写入两种 UF2，Windows 枚举到 1209:0001 和 1209:0002，完整板号相同。固件报告六个功能及实际 GPIO 表。 |
| 量产策略 | 启动映射程序后自动建立 al_link、cmsis_dap；写量产策略的面板请求被拒绝。 |
| 专业版四个 USB 子设备 | usbip-win2 同时挂载 336C:1001、1209:0003、0451:BEF3、1209:0004。Windows 将它们绑定到安路驱动、HID、TI 驱动、usbser。 |
| AL-Link | 经厂商 CyUSB 设备路径，配置端点 08 写入两字节，数据端点 06 写入四字节，82 返回四字节。悬空的 TDO 无芯片 ID 含义。 |
| CMSIS-DAP、XDS110 | Windows HID DAP_Info 返回 00 01 31。TI xdsdfu -e 识别 D3346F2A。通过 TI 虚拟接口发出版本查询，收到 2a0a0000000000430000032300。 |
| UART | 以 115200 8N1 打开虚拟 COM，写入 128 字节。RX 未接回环，此项未验证双向内容。 |
| Xilinx XVC | 对本机 TCP 端口发送 getinfo、settck、shift。3001 ns 请求得到 4000 ns，1、9、2048 位移位返回对应字节数。TDO 数据值未作判断。 |
| iCE40 SRAM | 服务向 Pico 分块送入 128 KiB 测试数据。Pico 执行发送并检查 CDONE，目标缺席时由界面协议返回失败。未用仪器测量时钟或位流。 |
| 外置 SPI NOR | 在桌面 C 测试夹具中运行固件实际的 SPI 指令代码，验证 EF4016 门限、跨扇区、保留最后扇区尾部、跳过相同数据及读回不符的错误路径。 |
| 专业面板 | Tk 界面通过服务发现板卡，恢复六项选择。独立打包的 ProbePanel.exe 在本机打开主窗口，关闭窗口不承担停止服务的职责。 |
| 多板隔离和失败回滚 | 两块模拟板独立映射，同名功能路由到不同实例。模拟 attach 失败后原映射保持可用。还需两块真实 Pico 并行复测。 |

## 复测入口

- Python 回归测试运行 python production/test_mapping.py -v。
- NOR 测试使用宿主 C 编译器，构建目录包含 layout_generated.h。在 Visual Studio x64 开发者终端进入仓库根目录执行下列命令。

~~~bat
cl /nologo /std:c11 /utf-8 /Ifirmware/tests /Ifirmware /Ibuild/mapped-probe firmware/tests/nor_fixture.c firmware/ice_flash.c /Fobuild/mapped-probe/ /Febuild/mapped-probe/nor_fixture.exe
build\mapped-probe\nor_fixture.exe
~~~

接目标板后需逐项验证 TD、Keil、CCS、UART 收发、iCE40 SRAM 配置、外置 NOR 掉电启动、Vivado 下载与 ILA。服务开机前登录场景、USB 休眠恢复和第二台干净 Windows 机器也需单独验收。
