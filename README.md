# ESP32-S31 电路板 · A2-EVT 当前静态工程

请勿直接投板或采购整套物料。正式工程为双层 80 × 80 mm、设计厚度 1.60 mm 的 ESP32-S31-WROOM-1-N16R16V 主板，包含 Type-C/CH340C 手动烧录口、2.8 寸屏幕与触摸 FPC、USB-A Host、TF 卡、NS4168 功放、8 Ω 扬声器接口、J12 独立 3.3 V 输入和 J13 INMP441 麦克风模块接口。

## 工程与交付

- 原理图：`s31.kicad_sch`
- PCB：`s31.kicad_pcb`
- 规则：`s31.kicad_dru`
- BOM：`bom.csv`，当前 105 个器件
- 逐针表：`pins.csv`，176 条引脚数据行
- 网表：`reports/s31.xml`
- 校验摘要：`reports/current-summary.json`
- Gerber 与 Excellon 钻孔文件单独输出在工作区 `release-staging/ESP32-S31-A2-EVT-fab/`
- 用户手册 PDF 单独提供，不纳入 GitHub 工程仓库

## 供电与接口

U2 `MP1584EN-LF-Z` 是当前唯一的主 5 V 至 3.3 V Buck。旧 U6、U7 AMS1117 已删除。D4 提供外部 bootstrap，R43 的 EN 分压下臂为 47 kΩ。C38 位于 J12 `+3V3_EXT` 输入侧，C39 位于公共 `+3V3` 输出侧。U8 为 TPS22910A 系列反向电流阻断负载开关。

J2 5 V 与 J12 3.3 V 必须互斥使用。J13 提供 INMP441 模块的 3.3 V、GND、I²S BCLK、WS 和 SD，分别使用 GPIO15、GPIO16、GPIO17。J13 是模块接口，不等同于板载裸 MEMS 麦克风。

## 验证与限制

当前 ERC 为 0 errors、0 warnings。DRC 为 0 errors、22 warnings，未布线为 0。warning 包含 1 个孔间距、1 个库封装不一致、3 个 silk over copper、5 个 silk overlap、9 个 dangling track 和 3 个 dangling via。当前 ZIP 版本的 Gerber、PTH/NPTH 钻孔文件已经重新生成，制造放行仍未完成。

峰值电流、温升、纹波、反向注入、USB 摄像头 UVC、TF、显示、触摸、音频、无线和并发功能尚未实测。U2 局部封装修正仍需实物核对。工程文件、制造输出和用户手册均不能替代板厂审查与样板验收。
