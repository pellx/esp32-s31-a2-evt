# ESP32-S31 电路板 · A0-WIP 工程审查版

**请勿直接投板或采购整套物料。** 本版用于审查已经画出的子系统。指定淘宝商品 747310093220 的 2.8 寸电容触摸款缺少发货版本图纸。屏幕座、触摸和背光电路未接入。J6 是 14 脚实验排针，不可接 18 针 FPC。没有可验证的固件或实物测试结果。

[用户手册及全部图纸](ESP32-S31-用户手册-A0-WIP.pdf) · [逐针表](pins.csv) · [物料表](bom.csv) · [装配说明](validation/assembly.md)

## 打开工程

1. 将压缩包完整解压到可写目录。使用 KiCad 10.0.9 打开 [s31.kicad_pro](s31.kicad_pro)。保留 [原理图](s31.kicad_sch)、[PCB](s31.kicad_pcb)、[板级规则](s31.kicad_dru)、两个库表、S31.kicad_sym、S31.pretty 和 3dmodels 的相对位置。
2. 安装 KiCad 10 的标准符号库、封装库与三维模型库。项目库表通过 KiCad 10 的库目录变量定位文件，项目自定义库使用 KIPRJMOD。五个自制 STEP 的用途和局限见[模型说明](3dmodels/README.md)。
3. 板框中心线为 64 × 65 mm，双面铜，厚 1.6 mm。板图提交为 `da8bf85`，原理图最近变更为 `30827ac`。核对右下角 A0-WIP。四个 M2.5 安装孔要求两侧绝缘，外径不超过 5.50 mm。先装螺钉再插 J6。
4. 板上 48 个电子器件、4 个非镀通孔。主控为 ESP32-S31-WROOM-1-N16R16V。小电阻及 100 nF 电容使用英制 0402，储能及承受偏压的器件另选合适尺寸。BOM 有 24 种主料号或候选。缺报价的行为空，阶梯价和同料总数不能按行相加。C15 已标记暂缓采购。

## 使用前须完成的检查

| 项目 | 要点 |
| --- | --- |
| 供电及下载 | 仅从 J2 输入稳压 5 V。1 脚正，2 脚地。按 5 V、2.5 A 以上的电源容量预留，首次通电限流。J1 只接 3.3 V 串口 TX、RX、GND。 |
| [USB 主机](validation/host-tests.md) | J3 是 USB-A 主机。GPIO4 使能，GPIO5 故障低有效。5 V / 500 mA 为负载预算。禁止向 J3 回送电压。需补充叠层、90 Ω 差分阻抗和信号完整性验证。需 ESP-IDF 主机栈和设备类驱动。录音、重插和 HID 换插都待测试。 |
| [音频和 TF](validation/audio-tf-tests.md) | J5 接 8 Ω 无源桥接负载，两端不得接地。确认 NS4168 裸露底盘接法。J4 每次挂载前指定 SDMMC Slot 1、单线、3.3 V，GPIO38 保持输入，禁止四线回退。 |
| [显示和触摸](validation/display-gate.md) | 取得所选版本的规格书、插座图、触点朝向、背光及触摸图纸后，逐脚补齐证据并重新设计。当前独立资料检查应返回 1。 |
| [制造数据](fabrication-review/README.md) | 只供核对。J5 的成品镀孔、C12 底座和浪涌、C13 偏压、C15 替代料和焊盘、过孔盖油及线束间隙均须确认。无线、电源、热、机械与并发工作均待实测。 |

## 复核方法

原生全严重度 [ERC](reports/erc.json)、[DRC](reports/drc.json) 均为 0 错误和警告，未连接与图板差异均为 0。报告保留 KiCad 默认忽略项，项目无额外豁免。[XML](reports/s31.xml) 中共 72 个网络，包含 70 个有效网络和两个 NC。有效网络连接 222 个端点。CSV 覆盖 U1 全部 61 脚和 J1–J8 共 67 个逻辑接点。静态通过仅针对已画出的网络。

先比对压缩包旁的同名 .sha256 与 PowerShell 的 `Get-FileHash .\ESP32-S31-A0-WIP.zip -Algorithm SHA256` 输出。在解压后的工程根目录使用 Python 3.11 和完整 KiCad 10.0.9。下例假定 kicad-cli 在 PATH 上，也可传入安装路径。

```powershell
python -X utf8 verify_bundle.py --release --kicad-cli kicad-cli
python -X utf8 verify_bundle.py --release --zip "E:\path\ESP32-S31-A0-WIP.zip" --sha256 "E:\path\ESP32-S31-A0-WIP.sha256" --kicad-cli kicad-cli
python -X utf8 validation/check_display.py
```

第一条先检查 SHA256SUMS.txt 中的 51 个文件，再在临时目录重建工程，检查网表、BOM、每个引脚、报告、模型和图板一致性，预期返回 0。第二条在同一基础上增加 ZIP 顶层目录、52 个 ZIP 条目、内部清单、外部 ZIP SHA256 和包内脚本实跑校验，预期返回 0。校验只验证文件完整性、静态工程和脚本结果。直接检查 Git 工作区时省略 `--release`，该目录没有打包时生成的清单。三维核对以本版 KiCad 库的模型几何为基准，升级库后可能需要重新审核。第三条只检查屏幕资料完整性，预期返回 1。不要把这项待核状态作为电气检查通过的依据。

以下两项必须使用带 pcbnew 的 KiCad Python。结果见 [USB 极性及走线](reports/usb.txt) 和 [对侧地铜采样](reports/usb-ground.json)。D+ 和 D- 极性与各自回流孔已核查，串阻至 J3 的最长参考地缺口约 2.26 mm。实际眼图和阻抗未验证。

```powershell
$KiPython = Join-Path (Split-Path (Get-Command kicad-cli).Source) 'python.exe'
& $KiPython -B validation/usb_check.py s31.kicad_pcb
& $KiPython -B validation/signal-check.py s31.kicad_pcb
```

手册可用 PowerShell 中的 `.\rebuild-manual.ps1 -Cli (Get-Command kicad-cli).Source` 重新导出，参见[脚本](rebuild-manual.ps1)。要求 Windows、等线和 Arial 字体、Python 的 ReportLab 与 PyMuPDF。生成结果放在 manual-build 目录，保留随包原件。正文、板图裁切、装配方位和验收数字属于本版，改板后必须先同步修订 [manual.py](manual.py) 并复核生成文件。签核前核对元件实物、板厂叠层、固件版本和全部实测记录。
