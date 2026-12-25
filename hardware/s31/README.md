# ESP32-S31 电路板 · A2-EVT 静态设计验证版

请勿直接投板或采购整套物料。正式工程为双层 65 × 65 mm、设计厚度 1.60 mm 的 ESP32-S31-WROOM-1-N16R16V 主板，包含 Type-C/CH340C 手动烧录口、三颗分域 AMS1117-3.3、2.8 寸屏幕与触摸 FPC、USB-A Host、TF 卡、NS4168 功放、8 Ω 扬声器接口、J12 独立 3.3 V 输入和 J13 INMP441 麦克风模块接口。

## 工程与交付

- 原理图：`s31.kicad_sch`
- PCB：`s31.kicad_pcb`
- 规则：`s31.kicad_dru`
- BOM：`bom.csv`
- 逐针表：`pins.csv`，176 条引脚数据行（含表头共 177 行）
- 历史手册：[ESP32-S31-用户手册-A2-EVT.pdf](ESP32-S31-用户手册-A2-EVT.pdf)
- 本轮修改说明：[ESP32-S31-本轮修改说明.pdf](ESP32-S31-本轮修改说明.pdf)
- 制造资料：[fabrication-review/README.md](fabrication-review/README.md)

工程包含 91 件器件、104 个命名网络、87 个已连接网络和 17 个 NC。常用小阻容优先采用英制 0402，电解、钽电容、功率和连接器按耐压、功耗及机械尺寸采用更大封装。

## 供电与烧录

J2 输入 5 V，建议使用额定至少 3 A 的电源。U2、U6、U7 三颗 AMS1117-3.3 分别给主控逻辑、TF/显示触摸和音频供电，输出及散热片严格分域，禁止并联。三路线性稳压器总耗散约 2.78 W 量级，必须在样板上测试温升、纹波、峰值和上电行为。

J11 是独立 USB Type-C 数据烧录口。U5 使用 CH340C，D2 使用 USBLC6-2SC6，CC1/CC2 各有 5.1 kΩ 下拉。J11 VBUS 只给烧录电路供电，不给整板供电，也不与 J2 的 +5 V 直接并接。当前不支持 DTR/RTS 自动下载，操作顺序为 J2 给主板供电，连接 J11，按住 BOOT，短按 EN，约 0.1 秒后松开 BOOT，烧录后按 EN 运行。使用 J1 外部串口时必须断开 J11。

J12 提供独立 3.3 V 直供入口，必须与 J2 互斥使用。J13 提供 INMP441 模块的 3.3 V、GND、I²S BCLK、WS 和 SD，分别使用 GPIO15、GPIO16、GPIO17。使用 J13 时 J7.5–J7.7 不作为独立 GPIO 使用。J13 是模块接口，不等同于板载裸 MEMS 麦克风。

## 屏幕和接口限制

J9 为 18 针 LCD FPC，J10 为 6 针电容触摸 FPC，J6 仍可连接鸿讯 28005 模块。J6 模块线束与 J9/J10 裸屏接口必须二选一。裸屏的实际发货 SKU、触点面、排线厚度、插入深度和背光参数尚未通过实物确认，当前不能声称裸屏可直接插装。模块接线请使用 `validation/hx28005/j1-j6.csv`，禁止 14 针同序直插。

## 验证

KiCad 10.0.9 全严重度 ERC 为 0 错误、0 警告。完整 DRC 为 0 违规、0 未连接、0 图板一致性差异。本轮已通过 XML、BOM、176 条逐针表、USB 走线、主板 ERC/DRC 和鸿讯参考图 ERC 检查。用户手册、Gerber、Excellon 和装配资料沿用历史版本，本轮未重新生成。

```powershell
python -X utf8 verify_bundle.py --kicad-cli E:\esp32\KiCad\10.0\bin\kicad-cli.exe
python -X utf8 validation/check_display.py --module
```

`validation/check_display.py` 不带 `--module` 时仍会报告裸屏实物资料不完整，这是保留的真实门槛。制造资料仅用于工程审查，不能替代板厂叠层确认、样板装配、上电、温升、USB 阻抗、音频、TF、无线和屏幕实测。禁止直接下单或投板。

