"""默认检查裸屏资料。--module 另核对 28005 电容模块的错序线表。"""

import argparse
from collections import Counter
from pathlib import Path
import re
import sys
import csv
import xml.etree.ElementTree as ET


DEFAULT_FILE = Path(__file__).resolve().parent / "display-gate.md"
ITEM = "747310093220"
HEADER = ["FPC 脚", "信号名", "方向", "电压 (V)", "板侧网络或未用脚处理", "图号 / 页码"]
IDENTITY = ("屏幕完整料号", "排线丝印", "图号及版次", "复核人及日期")
MECHANICAL = ("观察面", "1 脚位置", "触点面", "间距", "插接端厚度", "插座料号")
CHECKS = {
    "显示": ("驱动及分辨率", "SPI 线制与模式选择", "片选、命令/数据、复位与时序依据",
           "供电、峰值电流及逻辑电平"),
    "电容触摸": ("共用排线的脚号或独立插座型号", "控制器、总线及上拉",
              "供电、电平、复位与中断", "图号 / 页码"),
    "背光": ("正极脚", "负极脚", "LED 串并联", "正向电压", "额定电流",
           "限流、驱动及调光方式", "图号 / 页码"),
    "复核结论": ("遗留事项及处理结果",),
}
# 仅对明确标为图号或料号的复合编号保留前缀，如“图号 TBD-128”。
DRAWING_PREFIX = re.compile(
    r"(?:图号|料号|图|型号|DWG\.?|P/N)\s*[:：]?\s*(?:J6|TBD)(?=-[0-9])", re.I)


# 限定英文标记的边界，使其紧邻中文时也能匹配，长料号内的片段除外。
UNRESOLVED = re.compile(
    r"待\s*(?:厂商|厂家|供应商|原厂|卖家)\s*(?:确认|核实|提供|回复)|"
    r"_{2,}|[?？]|待(?:核|查|定|补|填|确认|提供|验证|完善)|未知|不详|未(?:知|核|定|填|确认|提供|解决)"
    r"|(?a:\b(?:TBD|TODO|TBC|UNKNOWN|N/?A|TBA|FIXME)\b)", re.I)


def missing(value):
    value = value.strip(" \t" + chr(96) + "*")
    return (not re.search(r"[a-zA-Z0-9\u3400-\u9fff]", value)
            or value in {"待", "空", "略", "同上", "见上"}
            or bool(UNRESOLVED.search(DRAWING_PREFIX.sub("", value))))


def citation(value):
    """定位到图号或页码。商品号、板侧排针和笼统的资料名称不能作为脚位证据。"""
    if missing(value) or re.search(r"淘宝|taobao|e\.tb\.cn|(?a:\bJ6\b)|" + ITEM,
                                   DRAWING_PREFIX.sub("", value), re.I):
        return False
    return bool(re.search(r"\d|第[一二三四五六七八九十百]+页", value))


def section(text, title, issues):
    parts = re.split(r"(?m)^##[ \t]+(.+?)[ \t]*$", text)
    matches = [body for heading, body in zip(parts[1::2], parts[2::2]) if heading == title]
    if len(matches) != 1:
        issues.append(f"章节“{title}”应有 1 处，实际 {len(matches)} 处")
        return ""
    return matches[0]


def check_fields(line, names, label, issues):
    # 原表用全角空格隔开各字段。去掉单位及触摸行的固定说明，避免误报已填。
    line = line.partition("。若有独立排线")[0]
    fields = [part.strip() for part in line.split("\u3000")]
    gaps = []
    for name in names:
        values = [part[len(name):].strip() for part in fields if part.startswith(name)]
        value = values[0] if len(values) == 1 else ""
        value = re.sub(r"\s*(?:mm|mA|V)$", "", value) if name in {
            "间距", "插接端厚度", "正向电压", "额定电流"} else value
        if missing(value) or (name in {"图号及版次", "图号 / 页码", "片选、命令/数据、复位与时序依据"}
                              and not citation(value)):
            gaps.append(name)
    if gaps:
        issues.append(f"{label}缺失或待核：" + "、".join(gaps))


def cells(line):
    return [v.strip() for v in re.split(r"(?<!\\)\|", line.strip()[1:-1])]


def check_pins(body, issues, count=18):
    lines = [line.strip() for line in body.splitlines() if line.strip().startswith("|")]
    if len(lines) < 2 or not all(line.endswith("|") for line in lines):
        issues.append("FPC 表缺失或存在不完整的行边界")
        return
    divider = cells(lines[1])
    if (cells(lines[0]) != HEADER or len(divider) != len(HEADER)
            or not all(re.fullmatch(r":?-{3,}:?", v) for v in divider)):
        issues.append("FPC 表头或分隔行与原格式不符")
    rows = [cells(line) for line in lines[2:]]
    ids = [row[0] if row else "" for row in rows]
    expected = [str(i) for i in range(1, count+1)]
    if ids != expected:
        counts = Counter(ids)
        issues.append(f"FPC 应为 1–{count} 脚各一行并顺序排列，实际 {len(ids)} 行")
        for label, numbers in [
            ("缺号", [i for i in expected if i not in counts]),
            ("重复", [i for i in counts if counts[i] > 1]),
            ("非法编号", [i or "空" for i in counts if i not in expected]),
        ]:
            if numbers:
                issues.append(f"FPC {label}：" + "、".join(numbers))
    for pos, row in enumerate(rows, 1):
        if len(row) != len(HEADER):
            issues.append(f"FPC 数据第 {pos} 行应为 6 列，实际 {len(row)} 列")
            continue
        gaps = [name for name, value in zip(HEADER[1:-1], row[1:-1]) if missing(value)]
        if not citation(row[-1]):
            gaps.append("图号 / 页码证据")
        if gaps:
            issues.append(f"FPC {row[0]} 脚待核：" + "、".join(gaps))


def review(text):
    """返回所有待核项，空列表仅表示表内资料通过格式检查。"""
    issues = []
    proof = section(text, "已核实的证据与适用范围", issues)
    if (not re.search(r"淘宝商品\s*[\x60]?" + ITEM + r"(?!\d)", proof)
            or not re.search(r"https://e\.tb\.cn/[\w.]+", proof)
            or not re.search(r"https://pages-g\.m\.taobao\.com/[^\s\x60]*[?&]id=" + ITEM
                             + r"(?=&|\s|\x60|$)", proof)):
        issues.append("商品证据缺失或不一致，核对项目商品号、淘宝短链与原始目标地址")
    version = re.findall(r"(?m)^- \*\*版本[^*]*\*\*(.*)$", proof)
    if (len(version) != 1 or missing(version[0])
            or re.search(r"版本待核|尚无对应发货版本|未取得.*(?:规格书|排线图)", proof)):
        issues.append("发货版本仍待核，取得对应规格书后更新版本说明")
    body = section(text, "屏端 18 针 FPC 待填表", issues)
    for names, label in [(IDENTITY, "屏幕版本"), (MECHANICAL, "排线及插座")]:
        lines = [s for s in body.splitlines() if s.strip().startswith(names[0])]
        check_fields(lines[0] if len(lines) == 1 else "", names, label, issues)
    check_pins(body, issues)
    touch = section(text, "屏端独立触摸排线待填表", issues)
    lines = [s for s in touch.splitlines() if s.strip().startswith(MECHANICAL[0])]
    check_fields(lines[0] if len(lines) == 1 else "", MECHANICAL, "触摸排线及插座", issues)
    touch_issues = []
    check_pins(touch, touch_issues, 6)
    issues.extend("触摸 " + issue for issue in touch_issues)
    records = section(text, "接线前复核记录", issues)
    for label, names in CHECKS.items():
        matches = re.findall(r"(?m)^- \[([ xX])\] \*\*" + label + r"\*\*(.*)$", records)
        if len(matches) != 1:
            issues.append(f"{label}复核记录缺失或重复")
            continue
        mark, line = matches[0]
        if mark == " ":
            issues.append(f"{label}尚未勾选")
        if label == "复核结论":
            line = "".join(line.partition(names[0])[1:])
        check_fields(line, names, label, issues)
    return issues


def validate_reference(filename):
    root=ET.parse(filename)
    values={c.get("ref"):c.findtext("value") for c in root.findall("components/comp")}
    expected={"J1":"HOST 14P","J2":"TFT 18P","J3":"CTP 6P","Q1":"S8050 (J3Y)","R1":"1k","R2":"10k","R4":"10k","R5":"10k","R6":"4R33"}
    if values!=expected:
        raise ValueError(f"28005 parts: {values}")
    expected_nets=[
        "J1.1 J2.9 J2.10 J3.1 R4.1 R5.1","J1.2 J2.1 J2.8 J3.6 Q1.2 R2.2",
        "J1.3 J2.5","J1.4 J2.2","J1.5 J2.4","J1.6 J2.6","J1.7 J2.3",
        "J1.8 R1.1","J1.9 J2.7","J1.10 J3.3 R5.2","J1.11 J3.5",
        "J1.12 J3.2 R4.2","J1.13","J1.14 J3.4","J2.11 J2.12 J2.13 J2.14 R6.1",
        "J2.15","J2.16","J2.17","J2.18","Q1.1 R1.2 R2.1","Q1.3 R6.2"]
    expected={frozenset(row.split()) for row in expected_nets}
    nets={n.get("name"):[f"{p.get('ref')}.{p.get('pin')}" for p in n.findall("node")]
          for n in root.findall("nets/net")}
    if (len(nets)!=21 or sum(map(len,nets.values()))!=51
            or {frozenset(v) for v in nets.values()}!=expected
            or "J1.1" not in nets.get("+3V3",[]) or "J1.2" not in nets.get("GND",[])):
        raise ValueError(f"28005 netlist mismatch: {nets}")
    print("28005 reference: 9 parts, 51 terminals, 16 connected nets, 5 NC")


def validate_module(root):
    """Reconcile the harness, sheet 07 notes and the actual S31 pin table."""
    with (root / "validation/hx28005/j1-j6.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, strict=True))[1:]
    with (root / "pins.csv").open(encoding="utf-8-sig", newline="") as f:
        entries = [r for r in csv.reader(f) if r[0] in ("J6", "J9", "J10")]
    board = {r[3]: r[8] for r in entries if r[0] == "J6"}
    if len(entries) != 38:
        raise ValueError("J6 / J9 / J10 逐针表应为 38 行")
    for ref, signals in {
        "J9": "GND /IO25 /IO20 /IO24 /IO23 /IO21 /IO22 GND +3V3_SD_LCD +3V3_SD_LCD /K1 /K2 /K3 /K4 NC NC NC NC",
        "J10": "+3V3_SD_LCD /IO9 /IO8 /IO11 /IO10 GND",
    }.items():
        expected_pins = {str(i): n for i, n in enumerate(signals.split(), 1)}
        actual = {r[3]: "NC" if r[8].startswith("unconnected-(" + ref + "-") else r[8]
                  for r in entries if r[0] == ref}
        if actual != expected_pins:
            raise ValueError(f"{ref} 板侧针序与 A2 设计不符")
    # Hongxun V1.1 pp. 3-4. J1.13 is open only for the capacitive option.
    names = "+3V3 GND CS RESET DC MOSI SCK LED MISO SCL TP_RST SDA NC INT".split()
    pins = "1 14 11 13 12 9 8 2 10 4 6 5 - 7".split()
    nets = "+3V3_SD_LCD GND /IO23 /IO25 /IO24 /IO21 /IO20 /IO2 /IO22 /IO8 /IO10 /IO9 - /IO11".split()
    modes = "电源输出 共地 输出 输出 输出 输出 输出 输出 输入 开漏 输出 双向开漏 悬空 输入".split()
    if len(rows) != 14 or board.get("3") != "/IO3" or len(board) != 14:
        raise ValueError("28005 / J6 应各有 14 脚，J6.3 为 GPIO3 备用")
    schematic = (root / "s31.kicad_sch").read_text(encoding="utf-8-sig")
    notes = [s.split() for s in re.findall(r'\(text "(J1\.\d+ [^"]*|J6\.3 [^"]*)"', schematic)]
    expected = [["J6.3", "SPARE", "OPEN"]]
    for i, (row, name, pin, net, mode) in enumerate(zip(rows, names, pins, nets, modes), 1):
        if (len(row) != 6 or not row[5] or row[:5] != [str(i), name, pin, net, mode]
                or (pin != "-" and board.get(pin) != net)):
            raise ValueError(f"28005 J1.{i} 与电容款线表或主板不符")
        expected.append([f"J1.{i}", "3V3" if i == 1 else name, "OPEN" if pin == "-" else f"J6.{pin}"])
    if sorted(notes) != sorted(expected):
        raise ValueError("S31 原理图 07 区标注与线表不一致")
    print("28005 J1 / S31 J6 通过，13 根错序跳线，J1.13 和 J6.3 空置。未经实测。")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE,
                        help="UTF-8 核对表，默认读取脚本同一目录的 display-gate.md")
    parser.add_argument("--module", action="store_true", help="核对 28005 电容模块及主板接线标注")
    parser.add_argument("--reference-xml", type=Path, help="连同 --module 核对模块参考图导出的 XML")
    args = parser.parse_args(argv)
    if args.reference_xml and not args.module:
        parser.error("--reference-xml 需要 --module")
    path = args.file
    if args.module:
        try:
            validate_module(path.resolve().parents[1])
            if args.reference_xml:
                validate_reference(args.reference_xml)
        except (ValueError, OSError, csv.Error, ET.ParseError, IndexError) as exc:
            print(f"28005 核对失败，{exc}", file=sys.stderr)
            return 1
        return 0
    try:
        issues = review(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError) as exc:
        print(f"待核：无法读取 {path}（{exc}）", file=sys.stderr)
        return 2
    if issues:
        print(f"待核：{path.name} 存在 {len(issues)} 项问题，不能据此接线或上电。")
        for issue in issues:
            print(f"- {issue}")
        return 1
    print("表内资料齐备。仍须人工核对原图、针序和电气参数，未验证实物。")
    return 0


if __name__ == "__main__":
    # Windows 管道和重定向统一输出 UTF-8，控制台由 Python 自行处理。
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
