# AnalogDBGer

本项目使用官方 Raspberry Pi Pico 实现安路 AL-Link 兼容探针，目标芯片为 EG4S20NG88。实板已验证 TD 5.0.43066 的 JTAG SRAM 下载和 ChipWatcher 在线采集。

## 仓库范围

当前 Git 工作树位于 `E:\CtinyProj\Analog_RP2040_Dbger\AnalogDBGer`。实验源码、固件、接线说明和采样记录目前位于上一级 `E:\CtinyProj\Analog_RP2040_Dbger`。本仓库的 [.gitignore](.gitignore) 从工作树根目录生效。仅克隆本仓库时，上一级的实验资料不会随克隆取得。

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
