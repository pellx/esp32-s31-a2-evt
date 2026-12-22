"""只读检查 display-gate.md 的资料完整性。只使用 Python 标准库。"""

import argparse
from collections import Counter
from pathlib import Path
import re
import sys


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


def check_pins(body, issues):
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
    expected = [str(i) for i in range(1, 19)]
    if ids != expected:
        counts = Counter(ids)
        issues.append(f"FPC 应为 1–18 脚各一行并顺序排列，实际 {len(ids)} 行")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT_FILE,
                        help="UTF-8 核对表，默认读取脚本同一目录的 display-gate.md")
    path = parser.parse_args(argv).file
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
