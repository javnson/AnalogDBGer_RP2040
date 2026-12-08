# 上游源码

- `debugprobe/` 包含 Raspberry Pi Debug Probe 的 PIO SWD 程序、CMSIS-DAP 命令实现和所需头文件。保留了各源文件的 SPDX 与版权声明。本工程将未完成应答的数量设为 1，返回 Pico 板卡序列号和产品名，并提供无 RTOS 的板级配置。编译使用 Pico SDK 2.2.0 自带的 TinyUSB。[Raspberry Pi 固定提交](https://github.com/raspberrypi/debugprobe/tree/262f9625d75a2bad8d76cc228ee5e21ca3a64d3a)
- `al_openocd/` 包含安路 OpenOCD 的 Windows CyUSB 传输代码和许可证。主机 DLL 使用共享打开方式，TD 和 pyOCD 可同时持有设备句柄。随附 DLL 为 Windows x64 构建，源码入口位于 `host/dual_dap.c`。[安路固定提交](https://github.com/AnlogicInfo/al_openocd/tree/3580f4327d61a5a8d78462c8caa96ee8e28ca4d4)
