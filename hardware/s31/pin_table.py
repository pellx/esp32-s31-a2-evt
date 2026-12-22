#!/usr/bin/env python3
"""ESP32-S31 A0 逐针表。用法: python pin_table.py netlist.xml pins.csv

输入为 KiCad sch export netlist --format kicadxml。只用 Python 3.9+ 标准库。
网络、同网对端及电阻路径来自 XML，功能和限制依据本板设计及手册。
U1 的方向相对模组，连接器的方向相对板卡。每个逻辑脚只列一次。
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
SD = "单线 SDMMC，禁止切换至四线"
AUDIO = "I²S 主机输出，NS4168 取右声道"
USB = "专用 OTG 主机差分线，勿接 5 V"
UART = "外接 3.3 V USB-UART，交叉收发并共地"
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
    "IO38": ("GPIO38 / SD_CD_N", "输入", "独立卡检测，空座高、插卡低有效，电平待实测", "36"),
    "IO39": ("GPIO39 / SD_CLK", "输出", SD, "36"),
    "IO40": ("GPIO40 / SD_CMD", "双向", SD, "36"),
    "IO60": ("GPIO60 / 启动及 ROM 日志", "绑带输入", "片内弱上拉，下载时保持高，禁止与 GPIO61 同时为低", "18–21"),
    "IO61": ("GPIO61 / BOOT", "绑带输入", "高为 SPI 启动，低且 GPIO60 高为联合下载，EN 拉高后保持至少 3 ms", "18–20"),
    "RX0": ("GPIO59 / UART0 RX", "输入", UART + "，接适配器 TX", "28"),
    "TX0": ("GPIO58 / UART0 TX", "输出", UART + "，接适配器 RX，模组 R6 已串 499 Ω", "28、60"),
    "DM": ("USB_DM / D−", "双向", USB, "32–33"),
    "DP": ("USB_DP / D+", "双向", USB, "32–33"),
}
SPI2 = dict(zip(range(20, 26), ("CK", "D", "Q", "CS", "HOLD", "WP")))
JTAG = {54: "MTDO", 55: "MTCK", 56: "MTDI", 57: "MTMS"}
RAILS = {"GND", "+3V3", "+5V", "/HOST_5V"}


def pin_ids(ref):
    pins = [str(i) for i in range(1, PORTS[ref][1] + 1)]
    return pins + (["SH"] if ref in ("J3", "J4") else [])


def index(root):
    """防止误用其他型号或把不完整导出当作显式 NC。"""
    parts = {(p.get("lib"), p.get("part")): p for p in root.findall("libparts/libpart")}
    components = {c.attrib["ref"]: c for c in root.findall("components/comp")}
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
            nets[name].append(key)
            at[key] = name
    missing = sorted(set(symbols) - set(at))
    if missing:
        raise ValueError("网表缺少端点 " + ", ".join(map(".".join, missing)))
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
    else:
        gpio = int(name[2:])
        signal, direction, note = f"GPIO{gpio}", "双向可配置", "引出供扩展，避免外部驱动冲突"
        if gpio in SPI2:
            signal += " / SPI2_" + SPI2[gpio]
            note = "外接鸿讯 28005 时，GPIO20–23 用 SPI2，24/25 作普通控制脚"
        elif gpio in JTAG:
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
    if ref == "J3" and pin == "1":
        return "VBUS", "电源输出", "5 V（使能后）", "500 mA 为设计预算，禁止反向供电", ""
    if ref == "J5":
        return ("VoP" if pin == "1" else "VoN"), "桥接输出", "3.3 V 供电的开关波形", "接 8 Ω 无源扬声器，两端均不得接地。JST B2B-PH-K-S(LF)(SN)，镀后成品孔径目标 Ø0.825 mm（0.80–0.85 mm），待确认板厂公差及试装。U4 EP（工程脚号 9）现接 GND，原厂接法未核实", AMP
    if net == "+3V3":
        note = "卡电源，近端去耦" if ref == "J4" else "板上供电输出，禁止外部反灌"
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
            if direction == "待复核" or (not peers and key not in {("U1", "21"), ("U1", "26")}):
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
