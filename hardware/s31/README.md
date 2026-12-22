# ESP32-S31 · A1-EVT 布局检查点

**尚有 37 处未连接，禁止投板。** 当前 [原理图](s31.kicad_sch) 与 [PCB](s31.kicad_pcb) 均已加入 J9、J10、背光及复位电路。KiCad 10.0.9 复核 67 件、78 个有效网络，ERC 0 错误和 0 警告，图板差异 0。除 37 个未连接项外未报其他 DRC 违规。

J9、J10 仅为试放。按开口向下从插座面观察，鸿讯手册背面图的 18 针座 1 脚在右，当前 J9 在左。复核裸屏实际针序、接触面、两条排线走向、丝印及背光额定值后再定版。禁止接屏上电。

以下正文、逐针表、BOM、归档报告、制造文件、合并手册及发行 ZIP 均对应旧版 A0-WIP，不适用于 A1。完整 A0 工程保存在 Git 提交 a8a4485。

---

# ESP32-S31 电路板 · A0-WIP 工程审查版

**请勿直接投板或采购整套物料。** 鸿讯 28005 电容模块可按 [13 根跳线表](validation/hx28005/j1-j6.csv) 接主板 J6。禁止 14 针直插，模块 J1.2 的地必须接主板 J6.14。模块 J1.13 与主板 J6.3 分别留空。主板 J1 是串口。完整接线、模块内部 18 针和独立 6 针表见[显示说明](validation/display-gate.md)。

单独打开[鸿讯接口参考工程](validation/hx28005/hx28005.kicad_pro)可查看模块内部接线、I²C 上拉及背光控制。参考图未选封装，不含 PCB，位号与主板分开。指定商品 747310093220 的裸屏 FPC 机械图、背光额定值及与该模块的对应关系仍待确认。主板未加裸屏插座，未验证固件与实物。

[用户手册及全部图纸](ESP32-S31-用户手册-A0-WIP.pdf) · [逐针表](pins.csv) · [物料表](bom.csv) · [装配说明](validation/assembly.md)

## 打开工程

1. 将压缩包完整解压到可写目录。使用 KiCad 10.0.9 打开 [s31.kicad_pro](s31.kicad_pro)。保留 [原理图](s31.kicad_sch)、[PCB](s31.kicad_pcb)、[板级规则](s31.kicad_dru)、两个库表、S31.kicad_sym、S31.pretty 和 3dmodels 的相对位置。
2. 安装 KiCad 10 的标准符号库、封装库与三维模型库。项目库表通过 KiCad 10 的库目录变量定位文件，项目自定义库使用 KIPRJMOD。五个自制 STEP 的用途和局限见[模型说明](3dmodels/README.md)。
3. 板框中心线为 64 × 65 mm，双面铜，厚 1.6 mm。板图与 `da8bf85` 相同，原理图 `4a6a9ae` 右下 07 区为外部接线表。四个 M2.5 安装孔要求两侧绝缘，外径不超过 5.50 mm。先装螺钉再插 J6。
4. 板上 48 个电子器件、4 个非镀通孔。主控为 ESP32-S31-WROOM-1-N16R16V。小电阻及 100 nF 电容使用英制 0402，储能及承受偏压的器件另选合适尺寸。BOM 有 24 种主料号或候选。缺报价的行为空，阶梯价和同料总数不能按行相加。C15 已标记暂缓采购。

## 使用前须完成的检查

| 项目 | 要点 |
| --- | --- |
| 供电及下载 | 仅从 J2 输入稳压 5 V。1 脚正，2 脚地。按 5 V、2.5 A 以上的电源容量预留，首次通电限流。J1 只接 3.3 V 串口 TX、RX、GND。 |
| [USB 主机](validation/host-tests.md) | J3 是 USB-A 主机。GPIO4 使能，GPIO5 故障低有效。5 V / 500 mA 为负载预算。禁止向 J3 回送电压。需补充叠层、90 Ω 差分阻抗和信号完整性验证。需 ESP-IDF 主机栈和设备类驱动。录音、重插和 HID 换插都待测试。 |
| [音频和 TF](validation/audio-tf-tests.md) | J5 接 8 Ω 无源桥接负载，两端不得接地。确认 NS4168 裸露底盘接法。J4 每次挂载前指定 SDMMC Slot 1、单线、3.3 V，GPIO38 保持输入，禁止四线回退。 |
| [显示和触摸](validation/display-gate.md) | 28005 电容款，3.3 V、四线 SPI、FT6336U。按实物选择 ST7789V 或 ILI9341V。只接模块 J1，模块 J4 留空。板端不直驱背光。 |
| [制造数据](fabrication-review/README.md) | 只供核对。J5 的成品镀孔、C12 底座和浪涌、C13 偏压、C15 替代料和焊盘、过孔盖油及线束间隙均须确认。无线、电源、热、机械与并发工作均待实测。 |

## 复核方法

原生全严重度 [ERC](reports/erc.json)、[DRC](reports/drc.json) 均为 0 错误和警告，未连接与图板差异均为 0。报告保留 KiCad 默认忽略项，项目无额外豁免。[XML](reports/s31.xml) 中共 72 个网络，包含 70 个有效网络和两个 NC。有效网络连接 222 个端点。CSV 覆盖 U1 全部 61 脚和 J1–J8 共 67 个逻辑接点。静态通过仅针对已画出的网络。

先比对压缩包旁的同名 .sha256 与 PowerShell 的 `Get-FileHash .\ESP32-S31-A0-WIP.zip -Algorithm SHA256` 输出。在解压后的工程根目录使用 Python 3.11 和完整 KiCad 10.0.9。下例假定 kicad-cli 在 PATH 上，也可传入安装路径。

```powershell
python -X utf8 verify_bundle.py --release --kicad-cli kicad-cli
python -X utf8 verify_bundle.py --release --zip "E:\path\ESP32-S31-A0-WIP.zip" --sha256 "E:\path\ESP32-S31-A0-WIP.sha256" --kicad-cli kicad-cli
python -X utf8 validation/check_display.py --module
python -X utf8 validation/check_display.py
```

前两条检查清单中的 55 个文件、主板网表、BOM、逐针表、报告、模型、图板一致性以及独立模块图的 ERC 和 51 个端点。第二条同时核对 56 个 ZIP 条目和外部哈希。请在对应的解包目录运行，预期返回 0。检查 Git 工程时省略 `--release`。第三条只核对模块线表、主板图上标注及逐针表，预期返回 0。第四条独立检查裸屏资料，当前预期返回 1。静态检查不覆盖实际线束、装配及功能测试。

以下两项必须使用带 pcbnew 的 KiCad Python。结果见 [USB 极性及走线](reports/usb.txt) 和 [对侧地铜采样](reports/usb-ground.json)。D+ 和 D- 极性与各自回流孔已核查，串阻至 J3 的最长参考地缺口约 2.26 mm。实际眼图和阻抗未验证。

```powershell
$KiPython = Join-Path (Split-Path (Get-Command kicad-cli).Source) 'python.exe'
& $KiPython -B validation/usb_check.py s31.kicad_pcb
& $KiPython -B validation/signal-check.py s31.kicad_pcb
```

手册可用 PowerShell 中的 `.\rebuild-manual.ps1 -Cli (Get-Command kicad-cli).Source` 重新导出，参见[脚本](rebuild-manual.ps1)。要求 Windows、等线和 Arial 字体、Python 的 ReportLab 与 PyMuPDF。生成结果放在 manual-build 目录，保留随包原件。正文、板图裁切、装配方位和验收数字属于本版，改板后必须先同步修订 [manual.py](manual.py) 并复核生成文件。签核前核对元件实物、板厂叠层、固件版本和全部实测记录。
