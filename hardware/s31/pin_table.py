#!/usr/bin/env python3
"""ESP32-S31 A2-EVT 逐针表。用法: python pin_table.py netlist.xml pins.csv

输入为 KiCad sch export netlist --format kicadxml。只用 Python 3.9+ 标准库。
网络、同网对端及电阻路径来自 XML，功能和限制依据本板设计及手册。
U1 的方向相对模组，连接器的方向相对板卡。每个逻辑脚只列一次。
表内连接仅指原理图。J9/J10 是试配设计，不能据此判定实物排线或 PCB 已核验。
"""
import argparse
import csv
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

PORTS = {
    "U1": ("主控模组", 61), "J1": ("UART0 下载", 3),
    "J2": ("5 V 电源输入", 2), "J3": ("USB-A 主机", 4),
    "J4": ("TF 卡座", 10), "J5": ("扬声器", 2),
    "J6": ("SPI2 / GPIO 实验排针", 14), "J7": ("GPIO 排针 A", 14),
    "J8": ("GPIO 排针 B", 16),
    "J9": ("LCD 18 针 FPC（暂定）", 18),
    "J10": ("电容触摸 6 针 FPC（暂定）", 6),
    "J11": ("Type-C 烧录口", 16),
    "J12": ("3.3 V 独立输入", 2),
    "J13": ("INMP441 麦克风模块", 5),
}
U1_NAMES = """GND 3V3 EN IO2 IO3 IO4 IO5 IO0 IO1 IO6 IO7 IO35 IO33 IO34
IO20 IO21 IO22 IO23 IO24 IO25 IO36 IO37 IO38 IO39 IO40 IO60 IO61 IO42
IO43 IO44 IO45 IO46 IO47 IO54 IO55 RX0 TX0 IO56 IO57 GND GND IO8 IO9
IO10 IO11 IO12 IO13 IO14 IO15 IO16 IO17 IO18 IO19 DM DP IO48 IO49 IO50
IO51 IO52 IO53""".split()
HEADER = ("位号", "接口", "型号或标称值", "脚号", "符号引脚", "信号或功能", "方向（U1或板端）",
          "电压或电平", "网络", "同网对端", "经电阻连接", "状态", "限制与说明", "依据与页码")
MODULE = "乐鑫 ESP32-S31-WROOM-1 v0.5"
AMP = "NS4168 V1.2 第2、3、8页"
LOGIC = "3.3 V 逻辑"
PHY = "USB 2.0 PHY 差分"
SD = "SDMMC Slot 1，挂载前设单线 3.3 V，禁止切换至四线"
AUDIO = "I²S 主机输出，NS4168 取右声道"
USB = "专用 OTG 主机差分线，勿接 5 V"
UART = "J11 经 CH340C 和 U50，手动 BOOT/EN。若从 J1 外接 3.3 V USB-UART，先断开 J11，交叉收发并共地"
# 按板上用途标注方向，区别于符号的通用 bidirectional 或 passive。
# 每项为功能、方向、限制、模组规格书补充页码。
FUNCTIONS = {
    "EN": ("EN / RESET", "输入", "低有效，电源稳定后至少 1 ms 再拉高，复位低脉冲至少 1 ms", "22–23"),
    "IO0": ("GPIO0 / I²S SDATA", "输出", AUDIO + "，占用 XTAL_32K_N", "31–32"),
    "IO1": ("GPIO1 / I²S BCLK", "输出", AUDIO + "，占用 XTAL_32K_P", "31–32"),
    "IO6": ("GPIO6 / I²S LRCLK", "输出", AUDIO, "31–32"),
    "IO7": ("GPIO7 / AMP_EN", "输出", "低电平关断，高电平选右声道", ""),
    "IO4": ("GPIO4 / USB_EN", "输出", "高有效，默认关断 VBUS", ""),
    "IO5": ("GPIO5 / USB_OC_N", "输入", "开漏故障反馈，低有效，固件应关闭 VBUS", ""),
    "IO35": ("GPIO35 / DAT0", "双向", SD, "36"),
    "IO36": ("GPIO36 / VDD_SPI 绑带", "绑带输入", "模组 R10 已上拉，勿外拉低，电压选择受 eFuse 影响", "15、18、21、60"),
    "IO37": ("GPIO37 / JTAG 绑带", "绑带输入", "无片内上下拉，须外部定电平，默认 eFuse 忽略该脚", "18、22"),
    "IO38": ("GPIO38 / SD_CD_N", "输入", "仅作输入，R14 上拉，经 R26 1 kΩ 接 J4.9，插卡低有效，勿作 DAT3，电平待测", "36"),
    "IO39": ("GPIO39 / SD_CLK", "输出", SD, "36"),
    "IO40": ("GPIO40 / SD_CMD", "双向", SD, "36"),
    "IO60": ("GPIO60 / 启动及 ROM 日志", "绑带输入", "片内弱上拉，下载时保持高，禁止与 GPIO61 同时为低", "18–21"),
    "IO61": ("GPIO61 / BOOT", "绑带输入", "高为 SPI 启动，低且 GPIO60 高为联合下载，EN 拉高后保持至少 3 ms", "18–20"),
    "RX0": ("GPIO59 / UART0 RX", "输入", UART + "，接适配器 TX", "28"),
    "TX0": ("GPIO58 / UART0 TX", "输出", UART + "，接适配器 RX，模组 R6 已串 499 Ω", "28、60"),
    "DM": ("USB_DM / D−", "双向", USB, "32–33"),
    "DP": ("USB_DP / D+", "双向", USB, "32–33"),
}
# 四线 SPI 模式下，DC 与 RESET 用普通输出。方向按本板的显示用途填写。
DISPLAY = {
    "IO2": ("GPIO2 / BL_PWM", "输出", "高亮低灭，初始低。经 R19 驱动 Q1，R20 下拉栅极，禁止直驱 LED", ""),
    "IO8": ("GPIO8 / TP_SCL", "开漏", "I²C 时钟，R18 上拉 4.7 kΩ，从 100 kHz 起测上升时间", ""),
    "IO9": ("GPIO9 / TP_SDA", "双向开漏", "I²C 数据，R17 上拉 4.7 kΩ，从 100 kHz 起测上升时间", ""),
    "IO10": ("GPIO10 / TP_RST", "输出", "触摸复位低有效，R28 上拉", ""),
    "IO11": ("GPIO11 / TP_INT", "输入", "触摸中断，禁止驱动，极性及输出形式待核", ""),
    "IO20": ("GPIO20 / SPI2 SCK", "输出", "U1.15 经 R27 22 Ω 至 J9.3 与 J6.8", "29–30"),
    "IO21": ("GPIO21 / SPI2 MOSI", "输出", "主机发送至屏 SDI", "29–30"),
    "IO22": ("GPIO22 / SPI2 MISO", "输入", "接屏 SDO，禁止主机驱动", "29–30"),
    "IO23": ("GPIO23 / SPI2 CS", "输出", "低有效，R25 上拉，初始化保持高", "29–30"),
    "IO24": ("GPIO24 / LCD_DC", "输出", "普通 GPIO，低为命令，高为数据", ""),
    "IO25": ("GPIO25 / LCD_RST", "输出", "显示复位低有效，R29 上拉", ""),
}
FUNCTIONS.update(DISPLAY)
FUNCTIONS["IO15"] = ("GPIO15 / I2S_BCLK", "双向可配置", "复用 INMP441 麦克风模块位时钟，J13.3。使用麦克风时 J7.5 不作独立 GPIO", "")
FUNCTIONS["IO16"] = ("GPIO16 / I2S_WS", "双向可配置", "复用 INMP441 麦克风模块字选择，J13.4。使用麦克风时 J7.6 不作独立 GPIO", "")
FUNCTIONS["IO17"] = ("GPIO17 / I2S_SD", "双向可配置", "复用 INMP441 麦克风模块数据，J13.5。使用麦克风时 J7.7 不作独立 GPIO", "")
FLEX = "J9/J10 与 J6 外接模块二选一。断电插拔，须核实裸屏料号、针序、间距、触点面、厚度和背光额定值"
FLEX_SOURCE = "鸿讯 28005 V1.1 第4页内部电路仅供参考，裸屏规格待核"
JTAG = {54: "MTDO", 55: "MTCK", 56: "MTDI", 57: "MTMS"}
RAILS = {"GND", "+3V3", "+5V", "/HOST_5V", "+3V3_SD_LCD", "+3V3_AUD", "/PROG_VBUS"}
NC = {("J11", "A8"), ("J11", "B8"), ("U1", "21"), ("U1", "26")} | {("J9", str(i)) for i in range(15, 19)}

# 仅核对本表依赖的板端分配。完整元件与网络检查由 check_nets.py 负责。
# 每行按脚号排列，J3/J4 的最后一项是 SH。NC 必须同时有 KiCad 未连接标记。
PIN_NETS = {
    "U1": """GND +3V3 /EN /IO2 /IO3 /USB_EN /USB_OC_N /I2S_DO /I2S_BCK /I2S_WS
             /AMP_EN /SD_D0 /IO33 /IO34 /LCD_CK0 /IO21 /IO22 /IO23 /IO24 /IO25
             NC /JTAG_SEL /SD_CD_N /SD_CK0 /SD_CMD NC /BOOT /IO42 /IO43 /IO44
             /IO45 /IO46 /IO47 /IO54 /IO55 /UART_RX /TX0 /IO56 /IO57 GND GND
             /IO8 /IO9 /IO10 /IO11 /IO12 /IO13 /IO14 /IO15 /IO16 /IO17 /IO18
             /IO19 /PHY_D- /PHY_D+ /IO48 /IO49 /IO50 /IO51 /IO52 /IO53""",
    "J1": "/UART_TX /UART_RX GND",
    "J2": "+5V GND",
    "J3": "/HOST_5V /USB_D- /USB_D+ GND GND",
    "J4": "/SD_D2 /SD_D3 /SD_CMD +3V3_SD_LCD /SD_CLK GND /SD_D0 /SD_D1 /CD_SW GND GND",
    "J5": "/SPK+ /SPK-",
    "J6": "+3V3_SD_LCD /IO2 /IO3 /IO8 /IO9 /IO10 /IO11 /IO20 /IO21 /IO22 /IO23 /IO24 /IO25 GND",
    "J7": "+3V3 /IO12 /IO13 /IO14 /IO15 /IO16 /IO17 /IO18 /IO19 /IO48 /IO49 /IO50 /IO51 GND",
    "J8": "+3V3 /IO33 /IO34 /IO42 /IO43 /IO44 /IO45 /IO46 /IO47 /IO52 /IO53 /IO54 /IO55 /IO56 /IO57 GND",
    "J9": "GND /IO25 /IO20 /IO24 /IO23 /IO21 /IO22 GND +3V3_SD_LCD +3V3_SD_LCD /K1 /K2 /K3 /K4 NC NC NC NC",
    "J10": "+3V3_SD_LCD /IO9 /IO8 /IO11 /IO10 GND",
    "J12": "+3V3 GND",
    "J13": "+3V3 GND /IO15 /IO16 /IO17",
}


J11_SIDE = "GND /PROG_VBUS /PROG_CC{} /PROG_D+ /PROG_D- NC /PROG_VBUS GND"
PIN_NETS["J11"] = " ".join((J11_SIDE.format(1), J11_SIDE.format(2), "GND"))


def check_paths(components, at):
    """阻值、串接方向、上拉和低侧开关应与说明一致。"""
    paths = {
        "R1": ("10k", "+3V3", "/EN"), "R2": ("10k", "+3V3", "/BOOT"),
        "R3": ("0R", "/TX0", "/UART_TX"), "R4": ("10k", "/USB_EN", "GND"),
        "R5": ("10k", "+3V3", "/USB_OC_N"), "R6": ("0R", "/PHY_D-", "/USB_D-"),
        "R7": ("0R", "/PHY_D+", "/USB_D+"), "R8": ("22R", "/SD_CK0", "/SD_CLK"),
        "R13": ("10k", "+3V3_SD_LCD", "/SD_CMD"), "R14": ("10k", "+3V3_SD_LCD", "/SD_CD_N"),
        "R15": ("10k", "/AMP_EN", "GND"), "R16": ("10k", "+3V3", "/JTAG_SEL"),
        "R17": ("4k7", "+3V3_SD_LCD", "/IO9"), "R18": ("4k7", "+3V3_SD_LCD", "/IO8"),
        "R19": ("1k", "/IO2", "/BL_G"), "R20": ("10k", "/BL_G", "GND"),
        "R25": ("10k", "+3V3_SD_LCD", "/IO23"), "R26": ("1k", "/SD_CD_N", "/CD_SW"),
        "R27": ("22R", "/LCD_CK0", "/IO20"), "R28": ("10k", "+3V3_SD_LCD", "/IO10"),
        "R29": ("10k", "+3V3_SD_LCD", "/IO25"), "Q1": ("AO3400A", "/BL_G", "GND", "/BL_D"),
    }
    paths.update({
        "R30": ("5k1", "/PROG_CC1", "GND"), "R31": ("5k1", "/PROG_CC2", "GND"),
        "R32": ("1k", "/PROG_TX", "/UART_RX"), "R33": ("10k", "+3V3", "/UART_RX"),
        "R34": ("10k", "+3V3", "/UART_TX"),
    })
    for i in range(4):
        paths[f"R{9+i}"] = ("10k", "+3V3_SD_LCD", f"/SD_D{i}")
        paths[f"R{21+i}"] = ("150R", f"/K{i+1}", "/BL_D")
    for ref, (value, *expected) in paths.items():
        comp = components[ref]
        actual = [at.get((ref, str(i))) for i in range(1, len(expected) + 1)]
        if (comp.findtext("value") != value or actual != expected or
                any(p.get("name", "").lower() == "dnp" for p in comp.findall("property"))):
            raise ValueError(f"{ref} 应装 {value}，依次接 {expected}")


def pin_ids(ref):
    if ref == "J11":
        return [side + str(i) for side in "AB" for i in (1, 4, 5, 6, 7, 8, 9, 12)] + ["SH"]
    pins = [str(i) for i in range(1, PORTS[ref][1] + 1)]
    return pins + (["SH"] if ref in ("J3", "J4") else [])


def index(root):
    """防止误用其他型号或把不完整导出当作显式 NC。"""
    if root.findtext("design/sheet/title_block/rev") != "A2-EVT":
        raise ValueError("需要 A2-EVT 原理图网表")
    parts = {(p.get("lib"), p.get("part")): p for p in root.findall("libparts/libpart")}
    components = {c.attrib["ref"]: c for c in root.findall("components/comp")}
    if len(components) != len(root.findall("components/comp")):
        raise ValueError("重复器件位号")
    if components["U1"].findtext("value") != "ESP32-S31-WROOM-1-N16R16V":
        raise ValueError("U1 型号与 A2-EVT 不符")
    symbols = {}
    for ref in PORTS:
        if ref not in components:
            raise ValueError(f"缺少器件 {ref}")
        source = components[ref].find("libsource")
        if source is None or (source.get("lib"), source.get("part")) not in parts:
            raise ValueError(f"{ref} 缺少 KiCad 库引脚定义")
        lib = parts[source.get("lib"), source.get("part")]
        pins = lib.findall("pins/pin")
        if sorted(p.attrib["num"] for p in pins) != sorted(pin_ids(ref)):
            raise ValueError(f"{ref} 符号脚号与 S31 设计不符")
        for p in pins:
            symbols[ref, p.attrib["num"]] = p.get("name", "")
    if [symbols["U1", k] for k in pin_ids("U1")] != U1_NAMES:
        raise ValueError("U1 引脚与 ESP32-S31-WROOM-1 表 3-1 不符")
    nets, at = {}, {}
    for net in root.findall("nets/net"):
        name = net.attrib["name"]
        if not name or name in nets:
            raise ValueError(f"网络名为空或重复 {name!r}")
        nets[name] = []
        for node in net.findall("node"):
            key = node.attrib["ref"], node.attrib["pin"]
            if key in at:
                raise ValueError("重复端点 " + ".".join(key))
            if key[0] in PORTS:
                if key not in symbols:
                    raise ValueError("未知端点 " + ".".join(key))
                nc = key in NC
                if (name.startswith("unconnected-") != nc or
                        ("no_connect" in node.get("pintype", "").split("+")) != nc):
                    raise ValueError("NC 标记不符 " + ".".join(key))
            nets[name].append(key)
            at[key] = name
    missing = sorted(set(symbols) - set(at))
    if missing:
        raise ValueError("网表缺少端点 " + ", ".join(map(".".join, missing)))
    for ref in PORTS:
        pins, expected = pin_ids(ref), PIN_NETS[ref].split()
        if len(pins) != len(expected):
            raise ValueError(f"{ref} 接口定义不完整")
        for pin, target in zip(pins, expected):
            name = at[ref, pin]
            if (target == "NC") != (len(nets[name]) == 1) or (target != "NC" and name != target):
                raise ValueError(f"{ref}.{pin} 应接 {target}，实际为 {name}，请核对对端")
    check_paths(components, at)
    return components, symbols, nets, at


def module_info(pin):
    name = U1_NAMES[int(pin) - 1]
    page = "14" if int(pin) <= 33 or pin in ("40", "41") else "15"
    source = f"{MODULE} 表3-1 第{page}页"
    voltage = LOGIC
    if name == "GND":
        note = "裸露焊盘，九块铜焊盘共用脚号 41" if pin == "41" else "接公共地"
        return name, "地", "0 V", note, source + "，图11-1 第67页"
    if name == "3V3":
        return name, "电源输入", "3.3 V（3.0–3.6 V）", "模组供电能力至少 600 mA，近端去耦", source + "，表6-2 第44页"
    if name in FUNCTIONS:
        signal, direction, note, extra = FUNCTIONS[name]
        if extra:
            source += f"，第{extra}页"
        if name in ("DM", "DP"):
            voltage = PHY
        if name in DISPLAY:
            note += "。J9/J10 与 J6 外接模块二选一"
            source += "，A2-EVT 原理图 07–10 区"
    else:
        gpio = int(name[2:])
        signal, direction, note = f"GPIO{gpio}", "双向可配置", "引出供扩展，避免外部驱动冲突"
        if gpio in JTAG:
            signal += " / " + JTAG[gpio]
            note = "使用引脚 JTAG 时保留，选择受 eFuse 和 GPIO37 影响"
            source += "，第22页"
        elif gpio in (33, 34):
            signal += " / USB1P1_" + ("N0" if gpio == 33 else "P0")
            note = "与 USB Serial/JTAG 复用，调试期间勿占用"
            source += "，第34页"
    if voltage == LOGIC:
        note += "，勿接 5 V"
        source += "，表6-3 第44页"
    if name in ("IO0", "IO1", "IO6", "IO7"):
        source += "，" + AMP
    return signal, direction, voltage, note, source


def port_info(ref, pin, name, net, module_pin):
    if ref == "U1":
        return module_info(pin)
    if pin == "SH":
        return "屏蔽壳", "地", "0 V", "同号固定焊盘合并为一行，接板地", ""
    if ref == "J4" and pin == "10":
        return "DET_A", "开关公共端", "0 V", "接地，9、10 脚空座断开、插卡闭合，通断待实测", ""
    if net == "GND":
        return "GND", "地", "0 V", "公共地", ""
    if ref == "J2":
        return "5V IN", "电源输入", "5 V", "接稳压 5 V，注意极性，禁止从 USB 主机口供电", ""
    if ref == "J12":
        return "3V3 IN", "电源输入", "3.3 V", "独立 3.3 V 直供入口。与 J2 的 5 V 输入互斥，禁止同时接入或向稳压器反灌", "本轮目标图；A2-EVT 原理图"
    if ref == "J13":
        mic = {"1": ("3V3", "电源输入", "3.3 V", "INMP441 模块供电，禁止接 5 V"),
               "2": ("GND", "地", "0 V", "INMP441 模块共地"),
               "3": ("I2S_BCLK", "主控输出", LOGIC, "INMP441 模块 I²S 位时钟，复用 GPIO15"),
               "4": ("I2S_WS", "主控输出", LOGIC, "INMP441 模块 I²S 字选择，复用 GPIO16"),
               "5": ("I2S_SD", "主控输入", LOGIC, "INMP441 模块 I²S 数据，复用 GPIO17")}
        signal, direction, voltage, note = mic[pin]
        return signal, direction, voltage, note + "。这是模块接口，不等同于已焊接裸 MEMS 麦克风", "本轮目标图；A2-EVT 原理图"
    if ref == "J3" and pin == "1":
        return "VBUS", "电源输出", "5 V（使能后）", "500 mA 为设计预算，禁止反向供电", ""
    if ref == "J5":
        return ("VoP" if pin == "1" else "VoN"), "桥接输出", "3.3 V 供电的开关波形", "接 8 Ω 无源扬声器，两端均不得接地。JST B2B-PH-K-S(LF)(SN)，镀后成品孔径目标 Ø0.825 mm（0.80–0.85 mm），待确认板厂公差及试装。U4 EP（工程脚号 9）现接 GND，原厂接法未核实", AMP
    if ref == "J11":
        if pin.endswith("8"):
            return "SBU" + ("1" if pin == "A8" else "2"), "NC", "无", "USB 2.0 模式，悬空", ""
        if net == "/PROG_VBUS":
            return "VBUS", "电源输入", "5 V", "仅供烧录电路，主板另接 J2。两路共地，禁止并接 5 V", ""
        if net.startswith("/PROG_CC"):
            return net[-3:], "受电端下拉", "CC 检测", "各自经 5.1 kΩ 接地，禁止短接两路 CC", ""
        return net[-2:], "双向", PHY, "正反插同名数据脚相连，经 D2 到 CH340C。独立于 J3 主机口", ""
    if ref == "J9" and int(pin) >= 15:
        return ("XL", "YU", "XR", "YD")[int(pin)-15], "NC", "无", "电阻触摸电极，电容款悬空，禁止接 I²C", FLEX_SOURCE
    if ref == "J9" and 11 <= int(pin) <= 14:
        return "LED" + net[1:], "低侧吸电流", "3.3 V 背光域", f"经 R{int(pin)+10} 150 Ω 接 Q1。LED 正向压降及允许电流待核", FLEX_SOURCE
    if net == "+3V3_SD_LCD":
        return ("LEDA" if (ref, pin) == ("J9", "10") else "3V3 SD/LCD"), "电源输出", "3.3 V", "U6 独立供电，勿与 J7/J8 并联或反灌", "A2-EVT U6"
    if net == "+3V3":
        note = "卡电源，近端去耦" if ref == "J4" else "U2 供电，禁止外部反灌或与 J6.1 并联"
        return "3V3", "电源输出", "3.3 V", note, MODULE + " 表6-2 第44页"
    if ref == "J4" and pin in ("1", "2", "8"):
        return name, "未驱动", LOGIC, "单线模式，仅保留上拉，未接 U1 数据线", MODULE + " 第36页"
    if module_pin:
        signal, direction, voltage, note, source = module_info(module_pin)
        if ref == "J4":
            signal = name + " / " + signal
        return signal, direction, voltage, note, source
    return name, "待复核", "待复核", "未找到直连或经单个串阻相连的 U1 信号", ""


def resistor_paths(net, nets, at, components):
    """只跨一级电阻，区分上拉、下拉和串联，不穿越电源总线。"""
    if net in RAILS:
        return
    for ref, pin in nets[net]:
        if not re.fullmatch(r"R\d+", ref) or pin not in ("1", "2"):
            continue
        other = at.get((ref, "2" if pin == "1" else "1"))
        if not other or other == net:
            continue
        component = components[ref]
        value = component.findtext("value", "").strip()
        dnp = any(p.get("name", "").lower() == "dnp" for p in component.findall("property"))
        label = f"{ref}({value})"
        if dnp:
            yield label + " 不装", None, value
        elif other in RAILS:
            mode = "下拉" if other == "GND" else "上拉"
            yield f"{label} {mode}至 {other}", other, value
        else:
            peers = [".".join(k) for k in nets[other] if k[0] != ref]
            yield f"{label} → {other} " + "、".join(peers), other, value


def make_rows(root):
    components, symbols, nets, at = index(root)
    sheets = {s.get("name"): s.get("number") for s in root.findall("design/sheet")}
    rows = []
    harness = Path(__file__).resolve().parent / "validation/hx28005/j1-j6.csv"
    with harness.open(encoding="utf-8-sig", newline="") as stream:
        display = {r[2]: r for r in list(csv.reader(stream, strict=True))[1:] if r[2] != "-"}
    if set(display) != {str(i) for i in range(1, 15) if i != 3}:
        raise ValueError("28005 应使用除 J6.3 外的 13 根线")
    for ref, (port, _) in PORTS.items():
        comp = components[ref]
        sheet = comp.find("sheetpath")
        page = sheets.get(sheet.get("names")) if sheet is not None else None
        if not page:
            raise ValueError(f"{ref} 缺少图纸页码")
        for pin in pin_ids(ref):
            key = ref, pin
            net = at[key]
            peers = [k for k in nets[net] if k != key]
            paths = list(resistor_paths(net, nets, at, components))
            candidates = [p for r, p in nets[net] if r == "U1"]
            for _, other, _ in paths:
                if other and other not in RAILS:
                    candidates.extend(p for r, p in nets[other] if r == "U1")
            module_pin = candidates[0] if len(candidates) == 1 else None
            signal, direction, voltage, note, source = port_info(
                ref, pin, symbols[key], net, module_pin)
            if ref in ("J9", "J10"):
                note += "。" + FLEX
                if FLEX_SOURCE not in source:
                    source = (source + "，" if source else "") + FLEX_SOURCE
            if ref == "J6":
                note += "。禁止直插屏幕或同序线"
                if pin == "3":
                    note += "。接 28005 时此脚空置"
                else:
                    jack, name, _, expected, mode, _ = display[pin]
                    if expected != net:
                        raise ValueError(f"J6.{pin} 网络与 28005 线表不符")
                    note += f"。外接 28005 电容款 J1.{jack} {name}，主板{mode}"
                source = (source + "，" if source else "") + "鸿讯 28005 V1.1 第3、4页及本项目线表"
            if ref == "J4":
                note += "。已按 Molex SD-104031-001 Rev B2 复核焊盘几何、脚号、方向和检测开关，卡口朝下，插拔待实测"
            status = "网表已连接" if peers else "NC"
            if direction == "待复核" or (not peers and key not in NC):
                status += "，待处理"
            if key == ("U1", "22"):
                pulls = [(other, value) for _, other, value in paths if other in RAILS]
                if len(pulls) == 1 and pulls[0][0] == "+3V3" and re.fullmatch(
                        r"10(?:\.0+)?k(?:0+)?(?:Ω|ohm)?|10000(?:Ω|ohm|R)?",
                        pulls[0][1].replace(" ", ""), re.I):
                    status = "已接 10 kΩ 上拉"
                else:
                    status = ("NC" if not peers else "偏置待核") + "，待处理"
                    note += "。未确认 10 kΩ 上拉至 +3V3"
            board = f"KiCad 原理图第{page}页 {ref}.{pin}"
            rows.append((ref, port, comp.findtext("value", ""), pin, symbols[key],
                         signal, direction, voltage, net,
                         "、".join(map(".".join, peers)) or "无",
                         "、".join(desc for desc, _, _ in paths) or "无",
                         status, note, board + ("，" + source if source else "")))
    return rows


def main():
    parser = argparse.ArgumentParser(description="从 KiCad XML 网表导出 S31 逐针表")
    parser.add_argument("netlist", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.output.exists() and args.output.samefile(args.netlist):
            raise ValueError("输入和输出不能是同一文件")
        rows = make_rows(ET.parse(args.netlist).getroot())
        with args.output.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(HEADER)
            writer.writerows(rows)
    except (ET.ParseError, OSError, KeyError, ValueError) as exc:
        parser.error(str(exc))
    print(f"{len(rows)} pins exported. U1.22 GPIO37: {rows[21][11]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
