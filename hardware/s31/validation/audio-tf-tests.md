# ESP32-S31 A2-EVT 功放与 TF 联测

**未实测。** 试验前核对[原理图](../s31.kicad_sch)、[PCB](../s31.kicad_pcb)、网表和文末资料。未编译测试固件。以下参数与判据为建议，结果待样板验证。

## 装配与上电前

- 天线朝上看正面。检查 J4 的 TF 箭头和 J5 极性丝印。J5 下方 1 脚为正，上方 2 脚为负，`SPK 8R` 表示负载。
- J5 采用 JST B2B-PH-K-S(LF)(SN)，按 [JST PH 通孔针座说明](https://www.jst.com/zh/resources/faq/) 核对玻纤环氧板两针镀通孔的成品孔径 0.80–0.85 mm。工程孔径已改为 0.825 mm，投板前确认板厂成品公差。试装时不得强压针脚。
- J4 为 Molex `104031-0811`，正面 (134, 157.8) mm、180°，卡口朝下。真卡直插直拔，确认可捏住卡尾，遇阻勿硬插。
- U4 用 NS4168 ESOP-8L，勿混装 DFN 版 NS4168D。EP 约 2.41 × 3.30 mm，工程脚号 9 接地，原厂仅列 1–8 脚。装配前确认 EP 接法及回流条件。断电查 3.3 V 对地、J5 空载端间及各端对地无短路。
- 断电将同一只 8 Ω 无源扬声器接在 J5.1（U4.8 VoP）与 J5.2（U4.5 VoN）之间。桥接输出禁止接地、共负极或接示波器地夹。用差分探头配低通滤波。3.3 V、8 Ω 功率待测，2.5 W 仅对应 5 V、4 Ω、10% THD+N。
- J2.1 接限流稳压 5 V，J2.2 接地。先保持 GPIO7 低，分别确认 U4.6（U7，+3V3_AUD）、J4.4（U6，+3V3_SD_LCD）均约 3.3 V，禁止短接两路。记录测试板版次、固件与 ESP-IDF 版本、负载型号。

## J4 机械复核

下表为 PCB 名义尺寸，单位 mm，板边 Y=165。按 Molex SD-104031-001 Rev B2 第 1 页，座长 11.40 ± 0.15，卡尾伸出座口 4.0 ± 0.2，焊盘超出座口 PRODUCT LINE 0.30。

| 中心 Y | 座口 Y | 卡尾 Y | 卡尾超出板边 | 最外焊盘边 Y | 焊盘至板边 |
| --- | --- | --- | --- | --- | --- |
| 157.8 | 163.5 | 167.5 | 2.5 | 163.8 | 1.2 |

- 前排及两侧前壳焊盘距板边 1.20，工程下限 0.30。仅计卡尾尺寸公差时伸出 2.3–2.7，实装另核贴装偏差、铣边和外壳壁厚。
- 卡口朝 +Y，向 −Y 插入。F.Fab 卡宽 11，X=128.405–139.405。卡底参考高度 0.62 ± 0.20。座口到板外留直线插拔和抓取空间，避开元件、凸起焊点与露铜测试点。
- 正面按 F.CrtYd 的 X=127.16–140.84、Y=151.25–164.30 留空。检查 R9–R14、R26 与插卡路径的间隙。原图未规定整区禁铜或两侧额外禁布。弹片及壳下避开露铜、开窗过孔和焊锡凸起，保留背面地回流。检查壳体 G1–G4 接地及对信号绝缘，勿与检测脚 9、10 混淆。

### J4 背面贴装检查

- C13（10 µF、10 V、0805）和 C14（100 nF、0402）背面阻焊及钢网均开窗，B.CrtYd 间距 0.43 mm。C14 焊盘距下板边最近 2.64 mm。检查贴片坐标、夹具与外壳间隙。
- 核查 J4.4 至 C14 的供电与回流、过孔盖油和两面焊盘开窗。双面回流后检查立碑、偏移、连锡及插拔板弯。持续写卡时测 J4.4 对 J4.6 的最低电压。

## 单项验证

### 功放播放

1. S31 作 Philips I²S 主机，U4 作从机。GPIO1 → U4.3 BCLK，GPIO6 → U4.2 LRCLK，GPIO0 → U4.4 SDATA。建议首测 48 kHz，左右各 16 位有效数据、16 位槽宽，BCLK 为 48 kHz × 32 = 1.536 MHz。逻辑分析仪核对二补码、MSB 先发、WS 低左高右、翻转后延迟 1 个 BCLK 发送新槽 MSB、上升沿采样。
2. 先送零，再拉高 GPIO7 → U4.1 CTRL。1.5 V 至 VDD 选右，0.9–1.15 V 选左，0–0.4 V 关断，R15 默认下拉。保持高电平，以 1 kHz、−30 dBFS 正弦为 x，按左右槽发送 `[0, x]` 应出声，换成 `[x, 0]` 应听不到测试音。结束先送零、拉低 GPIO7，再停时钟。

### TF 检测与单线 SDMMC

**插卡前检查固件。** 所查 S31 旧接口默认选 Slot 0，宽度 0 取槽最大值。仅改成 Slot 1 会选四线，初始化时 D3（GPIO38）可能输出高电平，与插卡接地冲突。首次初始化、重试及重挂前均锁定 **Slot 1、1 位、3.3 V**，禁用四线、UHS-I、1.8 V 切换及挂载失败自动格式化。

- 旧接口设 `host.slot = SDMMC_HOST_SLOT_1`、`slot_config.width = 1`，新接口设 `slot_id = 1`、`io_config.width = 1`。GPIO36–38 不作数据线。驱动 CD 设为未连接，应用独立读 GPIO38，低有效。
- GPIO39 经 R8 22 Ω → J4.5 CLK，GPIO40 ↔ J4.3 CMD，GPIO35 ↔ J4.7 DAT0。CMD 和 DAT0–3 各有 10 kΩ 上拉，J4.8/1/2 的 DAT1/2/3 仅上拉。

1. **检测**　按 Molex 图第 1 页，断电测 J4.9 与接地的 J4.10，空座开路、插卡闭合、拔出开路。J4.9（CD_SW）经 R26 1 kΩ 接 GPIO38（SD_CD_N），后者经 R14 10 kΩ 上拉至 +3V3_SD_LCD。关闭内部上下拉时，GPIO38 在空座、插卡、拔出时预计为 3.3 V、0.30 V、3.3 V。插卡时 J4.9 约为 0 V，GPIO38 分压约为 3.3 × 1 / 11 V。实测并核对输入低电平裕量。重复 5 轮，消抖后每次插、拔各触发一次。
2. **读写**　用已备份的测试卡，检出稳定低电平再挂载。初始化后确认 GPIO38 仍为输入且为低。低速探测后请求上限 20 MHz，记录实际频率与位宽。新建 16 MiB 已知内容文件，同步关闭、卸载重挂后逐字节比对。仅在卸载后拔卡，确认 GPIO38 回高，重插再读。

## 并发验证

先按 [USB 主机测试](host-tests.md) 验证 J3 的 UAC 1.0 麦克风，确认语音可辨。按设备能力选档，优先单声道 16 位 PCM。记录型号、实际采样率、声道数、有效位数和每样本容器字节数。

| 任务 | 数据流 |
| --- | --- |
| 低音量循环播放 | TF 只读源文件 → 读缓冲 → 双槽 I²S TX → U4 右声道 → J5 |
| 同卡录音 | J3 USB 等时 IN → UAC 接收缓冲 → 同卡另一新 WAV 文件 |

1. 两路独立缓冲、计数，不实时回送麦克风。建议由一个存储任务交替读写，避免阻塞 USB 回调。先并发 10 分钟，再加 Wi-Fi 持续传输重复 10 分钟，每轮另建文件。
2. 记录 U4.6、J4.4 最低电压、温升、最长读写及同步延迟、缓冲水位、欠载、溢出、丢帧、SD 超时或 CRC 错误、误报拔卡和复位次数。过热、掉电或保护动作时立即停测。
3. 停采后排空缓冲，回填 WAV 头并同步关闭。停止播放、关闭源文件、静音关断，卸载重挂。源文件与试验前逐字节比对。比对录音 PCM 写入前与重读后的校验值，核对帧数、时长及丢帧日志。
4. 回听已知语音，按需重采样、转换位深，将单声道送入右槽，保留原录音。卸载后重插 TF，重插麦克风，再录放一次。

**建议判据**　无复位、误检测、丢帧、断音、读写错误或校验差异，重插可恢复。单项、两轮并发及重插分别记录实测值、判定、异常时刻和日志位置。**当前全部未测。**

## 复核依据

- 纳芯威 NS4168 Apr.2023 V1.2 第 2、4、6–10 页及[纳芯威 NS4168 July 2024 V1.3 官网原文](https://www.nsiway.com.cn/list_40/138.html)。原厂逐页图见[第 2 页引脚](https://nsiway.com.cn/static/upload/image/20250414/1744612342689097.jpg)、[第 3 页极限参数](https://nsiway.com.cn/static/upload/image/20250414/1744612342149488.jpg)、[第 4 页电气特性](https://nsiway.com.cn/static/upload/image/20250414/1744612342197238.jpg)、[第 6 页格式](https://nsiway.com.cn/static/upload/image/20250414/1744612342190524.jpg)、[第 7 页时序](https://nsiway.com.cn/static/upload/image/20250414/1744612343831531.jpg)、[第 8 页表 3](https://nsiway.com.cn/static/upload/image/20250414/1744612343522454.jpg)、[第 10 页 ESOP-8L 尺寸](https://nsiway.com.cn/static/upload/image/20250414/1744612343129644.jpg)。V1.3 第 3 页将极限电压上限由 5.0 V 改为 5.5 V。两版表 2 的 44.1 kHz × 32 应算得 1.4112 MHz，表列 1.422 MHz，首测采用 48 kHz。
- [Molex 1040310811 销售图](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/104/104031/1040310811_sd.pdf) 第 1–2 页，乐鑫 [S31 SDMMC 引脚定义](https://github.com/espressif/esp-idf/blob/master/components/esp_hal_sd/esp32s31/include/soc/sdmmc_pins.h) 与 [SDMMC 驱动](https://github.com/espressif/esp-idf/blob/master/components/esp_driver_sdmmc/src/sd_host_sdmmc.c)。
- ESP-IDF [旧接口默认值](https://github.com/espressif/esp-idf/blob/master/components/esp_driver_sdmmc/legacy/include/driver/sdmmc_default_configs.h#L25-L35)、[宽度与 D3 初始化](https://github.com/espressif/esp-idf/blob/master/components/esp_driver_sdmmc/src/sd_host_sdmmc.c#L1305-L1474)。测试前按实际版本复核 master 所示行为。
