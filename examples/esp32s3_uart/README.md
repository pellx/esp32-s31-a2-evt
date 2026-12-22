# ESP32-S3 串口下载示例

双击仓库根目录的 [Open-Example.cmd](../../Open-Example.cmd) 可以用工作区内的 KiCad 打开[串口下载示例](esp32s3_uart.kicad_pro)。脚本仅对本次启动指定 KiCad 的配置目录。也可以在 KiCad 10 中直接打开工程文件。

[查看原理图](preview/schematic.png) · [查看 PCB 三维预览](preview/board.png)

## 示例的使用边界

本示例为 44 × 36 mm 双层板，采用 ESP32-S3-WROOM-1 模组、外接稳压电源和手动串口下载。正式项目指定 ESP32-S31-WROOM-1，单独在 `hardware/` 下开发。两款模组需要分别核对封装和引脚。

- J1 第 1 脚接稳压 3.3 V，第 2 脚接地。电源至少应能提供 500 mA。不要接入 5 V。
- J2 第 1、2、3 脚分别为模组 TX、RX 和 GND。连接 3.3 V 逻辑的 USB 转串口适配器时，TX 接对端 RX，RX 接对端 TX，两端共地。
- 进入下载模式时按住 BOOT，按下并松开 RESET，再松开 BOOT。正常启动只需按下并松开 RESET。

示例尚未打样或通电验证。实际投板前需要确认供电保护、模组料号、天线周围的结构净空，以及[模组散热焊盘的加工和焊接工艺](ESP32_Example.pretty/README.md)。

## 本地检查

后续工作优先使用 Copper MCP。已用 Copper 1.1.1 对本示例的独立副本运行 `verify`，确认 KiCad 10.0.9 的 ERC 和 DRC 均为零错误、零警告，未布线项与一致性问题均为零。

如需复现初次建图时的检查，可从本仓库根目录运行以下命令。示例脚本使用 Python 3.11 和 [tools/requirements.txt](../../tools/requirements.txt) 中的依赖。

```powershell
python tools/kicad_mcp.py version
python tools/kicad_mcp.py check examples/esp32s3_uart
python examples/esp32s3_uart/check_nets.py
python tools/kicad_mcp.py check_board examples/esp32s3_uart
```

检查结果在 `build/examples/esp32s3_uart/` 下。查看 `erc.json` 和 `drc.json` 中的违规项、未连接项以及原理图一致性结果。网表测试从 `netlist.xml` 核对 7 个网络和 29 个引脚连接。修改电路后应同步复核测试预期。

## 示例所用的本地脚本

不带参数运行 `python tools/kicad_mcp.py` 会启动标准输入输出模式的本地 MCP 服务。带参数运行时，脚本作为客户端启动一次会话。服务通过 KiCad 原生文件和命令行工作。它没有注册为系统服务，也不需要打开网络端口。

`create` 接收新项目名和 KiCad 原理图内容，`add_board` 补充 PCB 并进行铺铜与检查。两个工具都拒绝覆盖已有设计。后续编辑可以在 KiCad 中保存，再运行上述检查。
