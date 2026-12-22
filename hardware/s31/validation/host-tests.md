# ESP32-S31 A2-EVT · J3 主机口测试方案

**全部待验收。** 仅核对了 [逐针表](../pins.csv)、[PCB](../s31.kicad_pcb) 和公开资料。尚未编译固件或上电。以下电流档、时长和次数为建议试验条件，端口额定电流待定。

## 上电前

- 确认 U3 实装为 **AP2171WG-7**。SOT25 的 1 至 5 脚依次为 OUT、GND、低有效 FLG、高有效 EN、IN。查 C12 正极接 HOST_5V，J3.4 和两只外壳脚接地，VBUS 无短路。
- 断电测通断。J3.2 → D1.6/1 → R6 → U1.54 为 D−，J3.3 → D1.4/3 → R7 → U1.55 为 D+。D1.2 接地、D1.5 接 J3.1。检查插头能完全插入，Molex 图中固定孔中心至板边为 10.28 mm 参考值。核对连续地参考、90 Ω ±10% 等长差分线及每次换层的一对回流地孔。
- **只从 J2 输入稳压 5 V**，1 脚正、2 脚地。J11 为独立烧录口，电脑 VBUS 仅供串口桥及电平转换器 A 侧，禁止与 J2 或 J3 并接。使用 J1 前拔下 J11。J1 仅接 3.3 V 逻辑串口及地。禁用双 A 线、第二主机或向 J3 回送电压的外设。U3 关闭时若输出持续带电，再升高输入可能损伤器件。关闭 J3、拔除外设后，断开 J2，确认 VBUS 已放电，再恢复 J2 输入。

## 布局复核与订货

### USB 换层回流

以 [A2-EVT PCB](../s31.kicad_pcb) 和 [回归检查](usb_check.py) 为准。D− 和 D+ 分别经过 (128.65, 110.60) 与 (128.65, 111.82) 的信号孔，两个接地孔位于 (128.42, 109.70) 和 (128.65, 112.72)，单位 mm。逐孔检查两面连通。脚本只检查平面铜线长度、极性、通路次序和回流孔。还须按实际叠层检查参考平面、阻抗和差分信号质量。试验前复核 D1 对地路径、USB 两线跨越处的参考铜皮及插头空间。

### J3 与板边

按 [Molex 67643-3910 图纸](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/676/67643/676433910_sd.pdf)和封装，左板边 X=100.00，固定孔 X=107.04，距板边 7.04。按孔至口面 10.28 参考尺寸，口面 X≈96.76，外伸约 3.24。两只固定孔节距 13.14，孔径 2.30。SW1 调整至 (119.55,109.25)，C11 调整至 (114,110.20)，R4 调整至 (115.65,105.75)。实际插拔空间须结合面板试装。

按 0.01 mm 或更小间隔对差分线分段采样，R6 至 J3.2 和 R7 至 J3.3 的对侧中心线接地覆盖分别约为 68% 和 73%，有约 2.26 mm 的缺口。该数值包含焊盘退让，不能代替回流和阻抗验证。见[测量输出](../reports/usb-ground.json)。若改为与机壳齐平，须重新设计板边、J3 定位与背面 D1 的间距。

### U3 订货与反向电流

DS31564 第 3、4、11 页给出的绝对最大输出、关断漏电测试和上电条件须区分。串电阻只能限制电流，不能限制空载电容最终电压。板上不复现 VIN 为零时外加 VBUS 的器件测试。500 mA 是本板分配给外设的预算。开关限流阈值高于此值，保护不能代替固件核查外设的电流请求。

- [Diodes 产品页](https://www.diodes.com/part/view/AP2171)与[原厂 DS31564 订货表](https://www.diodes.com/datasheet/download/AP2171.pdf#page=12)列出 **AP2171WG-7**。W 表示 SOT25，G 表示 Green，-7 为卷带包装。AP2171W 可用作库符号简称，本次查阅的订货表未列 AP2171W-7。BOM 采用 WG-7，不凭简称判断可替代性。
- [DS31564 反向电流说明](https://www.diodes.com/datasheet/download/AP2171.pdf#page=11)规定关断时阻断 OUT 向 IN 的反向电流。使能时不能依赖该保护。特别注意 EN 为低且 OUT 已由外部持续加压时，给 IN 上电有损坏风险。避免带回供的外设和双电源并接，确认 C12 放电后恢复 J2。若必须容忍带电回供和任意上电顺序，需另选明确支持这些工况的开关并重新验证。

## 供电与保护

| 项目 | 步骤和判据 | 状态 |
| --- | --- | --- |
| 空载 | J3 留空，限流电源按整板启动预算设上限，先保持复位确认无异常电流，再启动。示波器测 J2、3V3、J3.1 对 J3.4。GPIO4 默认低，VBUS 不应自行上电。GPIO5 配输入，正常约 3.3 V。使能后观察 C12 充电浪涌、VBUS 上升及关断放电。 | 待验收 |
| 带载 | 通过 USB 测试转接板接电子负载。预算允许时按 0、100、250、500 mA 分档，逐档测 J2、U3 输入、J3 端电压、电流及温升。以 J3 稳态 4.75–5.25 V 为筛查目标。记录插拔瞬态和 Wi-Fi、TF、功放并发时的最低电压。超预算、异常升温、掉电或复位立即停测。 | 待验收 |
| 故障处理 | 先空载用开漏夹具拉低 GPIO5，确认固件立即拉低 GPIO4、锁定关断并记录故障，撤除后只允许显式恢复。此项仅验证软件。 | 待验收 |
| 实际限流 | U3 连续上限 1 A，过载限流 1.1–1.9 A，典型 1.5 A，FLG 消隐 4–15 ms（手册测试条件）。确认输入、铜箔、夹具和瞬态热预算后，使用具备独立限流和超时切断的电子负载做受控短脉冲递增，禁止硬短路。同步抓取电流、VBUS、FLG 和 EN，区分电源限流与 U3 限流。安全上限内未触发则保留待验收。 | 待验收 |
| 防倒灌 | 不得从 J3 反向加压。先在脱离主板的状态下确认外设不会驱动 VBUS。正常供电时关闭端口，记录 C12 放电与残压，拔掉外设再断开 J2。该检查不能证明反向隔离。 | 禁止外加电压，反向漏电待厂商确认测试条件 |

## 固件与换插

在支持 `esp32s31` 的 ESP-IDF 中执行 `idf.py set-target esp32s31`。使用 OTG_HS 内置 PHY，初始化 USB Host Library 并持续处理事件。同一固件加载 `espressif/usb_host_uac` 1.5.1 和 `espressif/usb_host_hid` 1.3.0。记录 IDF 版本、依赖锁文件、固件版本和板号。

1. **录音（待验收）**。直插 UAC 1.0 麦克风，保存型号、VID/PID、总线速度、bMaxPower 和等时 IN 描述符。确认功耗符合预算，按实际支持的格式选档，优先单声道 16 位 PCM。录制静音及已知语音共 30 秒，保存 WAV 到 TF，核对采样率、声道、每样本容器字节数、时长和丢帧计数。回放应可辨、无断音。仅枚举成功不能通过。
2. **重插（待验收）**。分别正常停止后拔出及录音中拔出，释放设备句柄、保存有效数据并关闭文件。重复插拔 5 轮，每轮重新枚举并录放 10 秒，检查无复位、死锁、残留旧音频或持续内存下降。
3. **换插（待验收）**。不重启，换接低功耗 USB HID 键盘，记录型号、VID/PID 和按下、释放报告，核对 A、Enter，再换回麦克风复录。仅对通过的设备及格式标注兼容。UAC 2.0 专用设备不在本轮范围。

每项归档仪器限值、实测值、波形、串口日志及录音路径，记录通过、失败或待验收和原因。

## 官方依据

- [Diodes AP2171](https://www.diodes.com/part/view/AP2171) · [DS31564，第 2–4、11–12 页](https://www.diodes.com/datasheet/download/AP2171.pdf#page=4) · [ST DS4260，第 1、11 页](https://www.st.com/resource/en/datasheet/usblc6-2.pdf) · [Molex SD-67643-003 Rev H](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/676/67643/676433910_sd.pdf) · [USB-IF 供电测试](https://usb.org/sites/default/files/USB-IFTestProc1_3.pdf#page=25)
- [乐鑫 S31 布局指南](https://docs.espressif.com/projects/esp-hardware-design-guidelines/zh_CN/latest/esp32s31/pcb-layout-design.html) · [USB Host](https://docs.espressif.com/projects/esp-usb/en/latest/esp32s31/usb_host.html) · [UAC](https://components.espressif.com/components/espressif/usb_host_uac) · [HID](https://components.espressif.com/components/espressif/usb_host_hid/versions/1.3.0/readme?language=en)
