#!/usr/bin/env python3
"""离线复核 S31 A2-EVT。需 Python 3.9+、KiCad 10.0.x 及标准库，手册检查需 PyMuPDF。

    python -X utf8 verify_bundle.py --kicad-cli kicad-cli --root . --output checks
    python -X utf8 verify_bundle.py kicad-cli --release --zip ESP32-S31-A2-EVT.zip --sha256 ESP32-S31-A2-EVT.sha256

仅对可信工程和 ZIP 使用。本工具会执行副本内的配套脚本，校验和不能证明来源。
--zip 从清单核准的成员新建解包副本并复验。显式传入 --root 时还会比对该目录。
--release 核对发行清单。普通工程可单独缺少尚未生成的手册和制造预览，摘要会注明。
退出码 0 通过，1 发现差异或违规，2 缺件或执行失败。结果不代表装配和实物功能。
"""
import argparse
import csv
import hashlib
import json
import math
import struct
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime

REVISION = "A2-EVT"
PACKAGE = f"ESP32-S31-{REVISION}"
MANUAL = f"ESP32-S31-用户手册-{REVISION}.pdf"
MANUAL_PAGES = 20
C15_FP = "CP_Elec_6.3x5.4_UWT"
REGULATORS = ("U2", "U6", "U7")
REGULATOR_FP = "Package_TO_SOT_SMD:SOT-223-3_TabPin2"
J11_FP = "S31:USB4105_16P_S31"
U50_FP = "S31:TXU0202_DCU"
CUSTOM_FP = {"C15": "S31:" + C15_FP, "J11": J11_FP, "U50": U50_FP}
ORIGINAL_STEP = {
    "C15": "46f919e715e7690f361feabe141d4bd6686ba8f411c7ff5092774b828dd02c71",
    "J11": "6338ce740fa231c2d3dcc6384e0576994a47240a312a21413cb85d76990a69a0",
    "U50": "353552981eef35cb93635057d4aeb89aef22648c77af6fd095e328bfe6b834bd",
}

FILES = """s31.kicad_pro s31.kicad_sch s31.kicad_pcb s31.kicad_dru
sym-lib-table fp-lib-table S31.kicad_sym check_module.py check_nets.py pin_table.py pins.csv
bom.csv reports/s31.xml reports/erc.json reports/drc.json reports/usb-ground.json reports/usb.txt
validation/audio-tf-tests.md validation/check_display.py validation/display-gate.md
validation/hx28005/j1-j6.csv validation/hx28005/sym-lib-table
validation/hx28005/hx28005.kicad_sch validation/hx28005/hx28005.kicad_pro
validation/host-tests.md validation/signal-check.py validation/usb_check.py
3dmodels/README.md S31.pretty/JST_PH_2P_PTH_0825.kicad_mod
S31.pretty/ESP32-S31-WROOM-1.kicad_mod S31.pretty/USB_A_67643_Edge.kicad_mod""".split() + [
    f"S31.pretty/{fp[4:]}.kicad_mod" for fp in CUSTOM_FP.values()]
DEFAULT_IGNORED = {
    "erc": {"single_global_label", "four_way_junction", "simulation_model_issue", "footprint_filter"},
    "drc": {"missing_courtyard", "track_not_centered_on_via", "tuning_profile_track_geometries",
            "footprint_filters_mismatch", "footprint_type_mismatch"},
}


RELEASE_FILES = """README.md manual.py rebuild-manual.ps1 validation/assembly.md
verify_bundle.py""".split() + [MANUAL]
FAB_FILES = """README.md s31-B_Cu.gbl s31-B_Mask.gbs s31-B_Paste.gbp s31-B_Silkscreen.gbo
s31-Edge_Cuts.gm1 s31-F_Cu.gtl s31-F_Mask.gts s31-F_Paste.gtp s31-F_Silkscreen.gto
s31-NPTH.drl s31-PTH.drl s31-job.gbrjob""".split()

def expected_release_files():
    expected = set(FILES) | set(RELEASE_FILES)
    expected.update(f"3dmodels/{ref}.step" for ref in LOCAL)
    expected.update(f"fabrication-review/{name}" for name in FAB_FILES)
    return expected


def parse_manifest(data, expected):
    hashes = {}
    for line in data.decode("utf-8-sig").splitlines():
        digest, sep, name = line.partition("  ")
        if not sep or name not in expected or name in hashes or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"无效或重复的发行清单条目 {name!r}")
        hashes[name] = digest
    if hashes.keys() != expected:
        raise ValueError(f"清单缺项 {sorted(expected - hashes.keys())}")
    return hashes


def verify_zip_archive(archive, expected, checksum=None, destination=None):
    archive = Path(archive).resolve()
    if not archive.is_file() or archive.suffix.lower() != ".zip":
        raise ValueError(f"ZIP 不存在或扩展名不符 {archive}")
    if checksum is not None:
        line = Path(checksum).read_text(encoding="utf-8-sig").strip()
        digest, sep, name = line.partition("  ")
        if not sep or name != archive.name or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("外部 ZIP SHA256 文件格式不符")
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            raise ValueError("外部 ZIP SHA256 与 ZIP 内容不符")
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("ZIP 含重复文件名")
        if any(info.is_dir() for info in infos):
            raise ValueError("ZIP 不应含目录条目")
        if not names:
            raise ValueError("ZIP 为空")
        prefix = PACKAGE + "/"
        members = expected | {"SHA256SUMS.txt"}
        wanted = {prefix + name for name in members}
        if set(names) != wanted:
            raise ValueError(f"ZIP 文件集合不符，缺少 {sorted(wanted - set(names))}，多出 {sorted(set(names) - wanted)}")
        for info in infos:
            # 严格匹配原始名称，拒绝反斜线、空字符等平台别名和非普通文件。
            mode = (info.external_attr >> 16) & 0o170000
            if info.orig_filename != info.filename or mode not in (0, 0o100000) or not info.file_size:
                raise ValueError(f"ZIP 非普通文件、空条目或别名 {info.orig_filename!r}")
        manifest = z.read(prefix + "SHA256SUMS.txt")
        hashes = parse_manifest(manifest, expected)
        if destination is not None:
            destination.mkdir()
        for name, digest in hashes.items():
            data = z.read(prefix + name)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"ZIP 内文件内容已变化 {name}")
            if destination is not None:
                path = destination / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        if destination is not None:
            (destination / "SHA256SUMS.txt").write_bytes(manifest)
    return len(names)


def checked_file(root, name):
    path = root / name
    if not path.is_file() or root not in path.resolve().parents or not path.stat().st_size:
        raise ValueError(f"文件缺失、为空或指向包外 {name}")
    return path


def verify_release(root, summary):
    expected = expected_release_files()
    manifest = checked_file(root, "SHA256SUMS.txt")
    hashes = parse_manifest(manifest.read_bytes(), expected)
    for name, digest in hashes.items():
        if hashlib.sha256(checked_file(root, name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"发行文件内容已变化 {name}")
    summary["release_files"] = len(hashes)
    return hashes


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def prepare(root, work, summary):
    files = set(FILES)
    pcb = checked_file(root, "s31.kicad_pcb").read_text(encoding="utf-8-sig")
    for fp in re.findall(r'\(footprint\s+"S31:([^"]+)"', pcb):
        if "/" in fp or "\\" in fp or ":" in fp:
            raise ValueError(f"不支持的本地封装路径 {fp}")
        files.add(f"S31.pretty/{fp}.kicad_mod")
    files.update(f"3dmodels/{ref}.step" for ref in LOCAL)
    if (root / "fabrication-review").exists():
        files.update(f"fabrication-review/{name}" for name in FAB_FILES)
    if (root / MANUAL).exists():
        files.add(MANUAL)
    for name in sorted(files):
        src = checked_file(root, name)
        dest = work / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        summary["sha256"][name] = hashlib.sha256(dest.read_bytes()).hexdigest()
    for name, var, ext in [("sym-lib-table", "KICAD10_SYMBOL_DIR", ".kicad_sym"),
                           ("fp-lib-table", "KICAD10_FOOTPRINT_DIR", ".pretty")]:
        text = (work / name).read_text(encoding="utf-8-sig")
        entries = re.findall(r'\(lib\s+\(name\s+"([^"]+)"\)\s+\(type\s+"KiCad"\)\s+'
                             r'\(uri\s+"([^"]+)"\)', text)
        if (len(entries) != len(re.findall(r'\(lib\s', text)) or len(dict(entries)) != len(entries)
                or "S31" not in dict(entries)):
            raise ValueError(f"{name} 缺少 S31 或存在重复或不支持的库条目")
        for lib, uri in entries:
            key = "KIPRJMOD" if lib == "S31" else var
            if not re.fullmatch(r"[\w.-]+", lib) or uri != "${%s}/%s%s" % (key, lib, ext):
                raise ValueError(f"{name} 的 {lib} 未通过 {key} 引用库文件")
    sym = (work / "S31.kicad_sym").read_text(encoding="utf-8-sig")
    for part in ("ESP32-S31-WROOM-1", "NS4168", "TXU0202DCU"):
        if f'(symbol "{part}"' not in sym:
            raise ValueError(f"缺少本地符号 S31:{part}")
    for ext in ("sch", "pcb"):
        title = children(sexpr(work / f"s31.kicad_{ext}"), "title_block")
        if len(title) != 1 or children(title[0], "rev") != [["rev", REVISION]]:
            summary["issues"].append(f"s31.kicad_{ext} 图签版本应为 {REVISION}")
    project = read_json(work / "s31.kicad_pro")
    if project["board"]["design_settings"].get("drc_exclusions") or project.get("erc", {}).get("erc_exclusions"):
        summary["issues"].append("工程含检查豁免，请逐项核对")


def environment(cli, work, share, log):
    """使用临时配置和安装目录标准库表，不要求运行过 KiCad GUI。"""
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", KICAD_CONFIG_HOME=str(work / "settings"),
               KICAD_CACHE_HOME=str(work / "cache"), PYTHONDONTWRITEBYTECODE="1",
               TMPDIR=str(work), TMP=str(work), TEMP=str(work))
    env.pop("KIPRJMOD", None)
    if os.name == "nt":
        env.update(LOCALAPPDATA=str(work / "local"), APPDATA=str(work / "roaming"))
    candidates = [share] if share else [
        cli.parent.parent / "share/kicad", cli.parent.parent / "Resources",
        Path("/usr/share/kicad"), Path("/usr/local/share/kicad"), Path("/opt/homebrew/share/kicad")]
    tables = ("sym-lib-table", "fp-lib-table")
    base = next((p for p in candidates if all((p / "template" / n).is_file() for n in tables)), None)
    if base is None:
        raise ValueError("找不到 KiCad 标准库表，请用 --share 指定含 template 的 KiCad 数据目录")
    settings = work / "settings/10.0"
    settings.mkdir(parents=True)
    for name in tables:
        shutil.copyfile(base / "template" / name, settings / name)
    for key, subdir in (("KICAD10_SYMBOL_DIR", "symbols"), ("KICAD10_FOOTPRINT_DIR", "footprints"),
                        ("KICAD10_3DMODEL_DIR", "3dmodels")):
        path = base / subdir
        if not path.is_dir() and env.get(key):
            path = Path(env[key])
        if not path.is_dir():
            raise ValueError(f"缺少标准库 {subdir}，请安装 KiCad 库或设置 {key}")
        env[key] = str(path.resolve())
        log(f"{key}={env[key]}")
    return env


def check_csv(work, xml):
    def load(name):
        with (work / name).open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle, strict=True))
    old, new = load("pins.csv"), load("generated.csv")
    if old != new:
        first = next((i for i, pair in enumerate(zip(old, new), 1) if pair[0] != pair[1]),
                     min(len(old), len(new)) + 1)
        raise ValueError(f"pins.csv 与实时重建表不同，首个差异在第 {first} 行")
    expected = {("U1", str(i)) for i in range(1, 62)} | {("J3", "SH"), ("J4", "SH"), ("J11", "SH")}
    for n, count in enumerate((3, 2, 4, 10, 2, 14, 14, 16, 18, 6), 1):
        expected.update((f"J{n}", str(i)) for i in range(1, count + 1))
    expected.update(("J11", side + str(i)) for side in "AB" for i in (1, 4, 5, 6, 7, 8, 9, 12))
    if len(old) != len(expected) + 1 or any(len(row) != 14 or not all(row) for row in old):
        raise ValueError(f"逐针表应有表头和 {len(expected)} 行完整的 14 列数据")
    rows = {(r[0], r[3]): r for r in old[1:]}
    if set(rows) != expected:
        raise ValueError(f"逐针表脚号有重复或遗漏 {sorted(set(rows) ^ expected)}")
    values = {c.get("ref"): c.findtext("value") for c in xml.findall("components/comp")}
    seen = set()
    for net in xml.findall("nets/net"):
        nodes = [(node.attrib["ref"], node.attrib["pin"]) for node in net.findall("node")]
        for key in nodes:
            if key in seen:
                raise ValueError(f"XML 重复端点 {key}")
            seen.add(key)
            if key not in rows:
                continue
            row = rows[key]
            peers = {".".join(node) for node in nodes if node != key} or {"无"}
            if (row[2] != values[key[0]] or row[8] != net.attrib["name"]
                    or sorted(row[9].split("、")) != sorted(peers)):
                raise ValueError(f"逐针表网络或对端不符 {key}")
            if key[0] == "J6" and "实验排针" not in row[1]:
                raise ValueError("J6 未标为实验排针")
    if expected - seen:
        raise ValueError(f"XML 缺少 {sorted(expected - seen)}")
    if rows["U1", "22"][8:10] != ["/JTAG_SEL", "R16.2"] or "已接 10 kΩ 上拉" not in rows["U1", "22"][11]:
        raise ValueError("GPIO37 上拉不符")
    if xml.findtext("components/comp[@ref='U3']/value") != "AP2171WG-7":
        raise ValueError("U3 型号不符")
    return len(rows)



def netlist(xml):
    parts, nets, pins = {}, set(), {}
    for c in xml.findall("components/comp"):
        ref = c.attrib["ref"]
        if ref in parts:
            raise ValueError(f"XML 重复位号 {ref}")
        parts[ref] = (c.findtext("value"), c.findtext("footprint"))
    for net in xml.findall("nets/net"):
        name = net.attrib["name"]
        if not name or name in nets or not net.findall("node"):
            raise ValueError(f"XML 空网或重复网络 {name!r}")
        nets.add(name)
        for node in net.findall("node"):
            key = node.attrib["ref"], node.attrib["pin"]
            if key in pins or key[0] not in parts:
                raise ValueError(f"XML 重复端点或未知元件 {key}")
            pins[key] = (name, node.get("pinfunction"), node.get("pintype"))
    return parts, nets, pins


# 独立于随包 XML、BOM 和 check_nets.py 的接线约束。网名可改，端点分组不能混接。
EXPECTED_NC = {"U1.21", "U1.26", "J11.A8", "J11.B8"}
EXPECTED_NC.update(f"J9.{i}" for i in range(15, 19))
EXPECTED_NC.update(f"U5.{i}" for i in range(7, 16))
NET_COUNTS = (91, 104, 372)  # 元件、含 NC 的网、含 NC 的端点


def check_a2(parts, pins):
    for ref, value in {"U1": "ESP32-S31-WROOM-1-N16R16V", "U3": "AP2171WG-7", "U5": "CH340C",
                       "D1": "USBLC6-2SC6", "D2": "USBLC6-2SC6", "R16": "10k"}.items():
        if parts[ref][0] != value:
            raise ValueError(f"{ref} 型号或阻值应为 {value}")
    if "L1" in parts or any("AP63203" in v for v, _ in parts.values()):
        raise ValueError("A2 不应保留降压电感 L1 或原降压芯片")
    for ref, fp in CUSTOM_FP.items():
        if parts[ref][1] != fp:
            raise ValueError(f"{ref} 应使用 {fp}")
    for ref in REGULATORS:
        if parts[ref] != ("AMS1117-3.3", REGULATOR_FP):
            raise ValueError(f"{ref} 型号或 SOT-223 封装不符")
    for ref in ("R30", "R31"):
        if parts[ref][0].lower() not in {"5k1", "5.1k", "5100r"}:
            raise ValueError(f"{ref} CC 下拉阻值不符")
    if not parts["U50"][0].startswith("TXU0202"):
        raise ValueError("U50 型号不符")
    groups = {
        "GND": "J2.2 U1.1 U2.1 U6.1 U7.1 J11.A1 J11.A12 J11.B1 J11.B12 J11.SH R30.2 R31.2 "
               "U5.1 D2.2 J3.4 J3.SH D1.2 U3.2 C15.2 R40.2 R41.2 R42.2 U50.2",
        "VIN": "J2.1 U2.3 U6.3 U7.3 U3.5 C4.1 C7.1 C8.1",
        "MCU": "U2.2 U1.2 R16.1 J7.1 J8.1 C31.1 R40.1 U50.7",
        "SD_LCD": "U6.2 J4.4 J6.1 J9.9 J9.10 J10.1 R14.1 C32.1 R41.1",
        "AUDIO": "U7.2 U4.6 C15.1 C16.1 C33.1 R42.1",
        "VBUS": "J11.A4 J11.A9 J11.B4 J11.B9 D2.5 U5.16 U50.3 U50.6",
        "CC1": "J11.A5 R30.1", "CC2": "J11.B5 R31.1",
        "PROG_D+": "J11.A6 J11.B6 U5.5 D2.3 D2.4",
        "PROG_D-": "J11.A7 J11.B7 U5.6 D2.1 D2.6",
        "CH_TX": "U5.2 U50.5", "CH_RX": "U5.3 U50.4", "PROG_TX": "U50.8 R32.1",
        "UART_RX": "R32.2 J1.2 U1.36", "UART_TX": "U50.1 J1.1 R3.2", "TX0": "R3.1 U1.37",
        "HOST": "U3.1 J3.1 D1.5", "HOST_D+": "J3.3 D1.3 D1.4 R7.2",
        "HOST_D-": "J3.2 D1.1 D1.6 R6.2", "PHY_D+": "R7.1 U1.55", "PHY_D-": "R6.1 U1.54",
    }
    result = {}
    for label, endpoints in groups.items():
        nets = {pins[tuple(p.split("."))][0] for p in endpoints.split()}
        if len(nets) != 1 or not nets.isdisjoint(result.values()):
            raise ValueError(f"{label} 网络断开或混接 {sorted(nets)}")
        result[label] = nets.pop()
    if (result["GND"], result["VIN"], result["MCU"], result["SD_LCD"], result["AUDIO"]) != (
            "GND", "+5V", "+3V3", "+3V3_SD_LCD", "+3V3_AUD"):
        raise ValueError("主电源网名不符")
    nc = {".".join(k) for k, v in pins.items() if "no_connect" in (v[2] or "")}
    if nc != EXPECTED_NC:
        raise ValueError(f"NC 差异 {sorted(nc ^ EXPECTED_NC)}")
    counts = Counter(v[0] for v in pins.values())
    if any((counts[v[0]] == 1) != ("no_connect" in (v[2] or "")) for v in pins.values()):
        raise ValueError("XML 单端网与 NC 标记不一致")
    if (len(parts), len(counts), len(pins)) != NET_COUNTS:
        raise ValueError(f"XML 规模与 {REVISION} 基准 {NET_COUNTS} 不符")
    return result


def compare_xml(work, summary, log):
    live = ET.parse(work / "net.xml")
    parts, nets, pins = netlist(live)
    saved = work / "reports/s31.xml"
    old, names, points = netlist(ET.parse(saved))
    diffs = {}
    for label, a, b in (("components", old, parts), ("endpoints", points, pins)):
        diffs[label] = [{"id": key, "saved": a.get(key), "live": b.get(key)}
                        for key in sorted(a.keys() | b.keys()) if a.get(key) != b.get(key)]
    diffs["nets"] = sorted(names ^ nets)
    nc = sorted(".".join(k) for k, v in pins.items() if "no_connect" in (v[2] or ""))
    summary["xml"] = dict(components=len(parts), nets=len(nets), endpoints=len(pins), nc=nc, differences=diffs)
    log(f"XML {len(parts)} 元件，{len(nets)} 网络，{len(pins)} 端点，含 NC {nc}")
    for name, differences in diffs.items():
        if differences:
            summary["issues"].append(f"reports/s31.xml {name} 差异 {len(differences)}，首项 {differences[0]}")
    try:
        summary["a2"] = check_a2(parts, pins)
    except (KeyError, ValueError) as exc:
        summary["issues"].append(f"A2 电路检查失败 {exc}")
    for source in (live, ET.parse(saved)):
        if source.findtext("design/sheet/title_block/rev") != REVISION:
            summary["issues"].append("XML 图签版本不符")
    if re.search(r'(?i)[a-z]:[\\/](?!/)|>(?:/[^<]+/|\\\\)[^<]*<', saved.read_text(encoding="utf-8-sig")):
        summary["issues"].append("reports/s31.xml 含疑似本机绝对路径")
    with (work / "bom.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, strict=True))
    bom = {r["位号"]: (r["网表原值"], r["网表封装"]) for r in rows}
    summary["bom_rows"] = len(rows)
    counts = Counter((r["厂商"], r["订货号或候选"]) for r in rows)
    summary["bom_unique"] = len(counts)
    if len(counts) != 35 or any(not maker.strip() or not mpn.strip() for maker, mpn in counts):
        summary["issues"].append("BOM 应包含 35 个有厂商和订货号的独立料项")
    for r in rows:
        if str(counts[r["厂商"], r["订货号或候选"]]) != r["同料单板合计_勿累加"]:
            summary["issues"].append(f"{r['位号']} 同料数量有误")
    if bom != parts or len(bom) != len(rows) or any(r["单板数量"] != "1" for r in rows):
        summary["issues"].append("bom.csv 位号、数量、原值或封装与实时网表不符")
    return parts


# 项目机械基准取自 3dmodels/README.md 和项目 STEP 实体。
# 封装原点与角度，局部包围盒，实体体积 mm³，文本换行规范化后的 SHA-256。
LOCAL = {
    "J2": ((104.25, 158.6, 0), (-1.95, -4.8, -3.7, 5.91, 3.7, 10.9), 287.91528,
           "32e5c28a89db791ad8796b09dce1a2bddaaa4367cabf07e35310765226d24559"),
    "J4": ((134, 157.8, 180), (-5.955, -5.7, 0, 5.995, 5.7, 1.42), 193.4466,
           "3ca872bffe7cec9c90c93be8a19dbed00e211ce46f5253454d806b6d5996d707"),
    "U1": ((134, 106.75, 0), (-9, -12.75, 0, 9, 12.75, 3.1351), 1025.791653,
           "963e504b088fb19b8a2c39be39e1db6cbd8962544f0c5b54d78eb01be37155a8"),
    "U4": ((114, 132, 180), (-3.1, -2.55, 0, 3.1, 2.55, 1.7), 37.165984,
           "e96da4200eaf2549b1f68fda673d1215ed416d22d953139a3052becf6ce60540"),
}
SPECIAL = {
    **{ref: "Package_TO_SOT_SMD.3dshapes/SOT-223.step" for ref in REGULATORS},
    "C15": "Capacitor_SMD.3dshapes/CP_Elec_6.3x5.4.step",
    "J11": "Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step",
    "U50": "Package_SO.3dshapes/VSSOP-8_2.3x2mm_P0.5mm.step",
    "J3": "Connector_USB.3dshapes/USB_A_Molex_67643_Horizontal.step",
    "J5": "Connector_JST.3dshapes/JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical.step",
}


def sexpr(path):
    """解析实际 KiCad S 表达式，避免把嵌套的 at 或字符串误当成封装属性。"""
    stack = [[]]
    for token in re.findall(r'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', path.read_text(encoding="utf-8-sig")):
        if token == "(":
            stack.append([])
        elif token == ")":
            if len(stack) == 1:
                raise ValueError(f"{path.name} 多余右括号")
            node = stack.pop()
            stack[-1].append(node)
        else:
            stack[-1].append(token[1:-1] if token.startswith('"') else token)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError(f"{path.name} 结构异常")
    return stack[0][0]


def children(node, tag):
    return [n for n in node if isinstance(n, list) and n and n[0] == tag]


def check_binding(fp, ref, uri):
    models = children(fp, "model")
    if len(models) != 1 or models[0][1] != uri:
        raise ValueError(f"{ref} 必须且仅绑定一个 {uri}，实际 {[m[1] for m in models]}")
    model = models[0]
    if len(model) != 5:
        raise ValueError(f"{ref} 存在隐藏、额外选项或缺失变换")
    for tag, value in (("offset", 0), ("rotate", 0), ("scale", 1)):
        entries = children(model, tag)
        if len(entries) != 1 or len(entries[0]) != 2 or entries[0][1][0] != "xyz" or \
                list(map(float, entries[0][1][1:])) != [value] * 3:
            raise ValueError(f"{ref} 模型 {tag} 异常")


def point(node, tag):
    entry, = children(node, tag)
    return tuple(map(float, entry[1:3]))


def pose_of(fp):
    at, = children(fp, "at")
    return (*point(fp, "at"), float(at[3]) % 360 if len(at) > 3 else 0.0)


def check_lands(fp, ref):
    pads = children(fp, "pad")
    if ref == "J11":
        grounds = [p for p in pads if p[1] in {"A1", "A12", "B1", "B12"}]
        if len(grounds) != 4 or any(point(p, "at")[1] != -3.76 or point(p, "size") != (.6, .99)
                                    for p in grounds):
            raise ValueError("J11 地焊盘位置或尺寸不符")
        return
    if ref == "U50":
        if len(pads) != 8 or any(abs(point(p, "at")[0]) != 1.55 or point(p, "size") != (.85, .3)
                                 for p in pads):
            raise ValueError("U50 DCU 焊盘位置或尺寸不符")
        return
    lands = {p[1]: (point(p, "at"), point(p, "size")) for p in pads}
    if len(pads) != 2 or lands != {"1": ((-2.7, 0), (3.5, 1.6)), "2": ((2.7, 0), (3.5, 1.6))}:
        raise ValueError("C15 UWT 焊盘位置或尺寸不符")


def check_layout(board):
    edges = [n for n in board if isinstance(n, list) and n and n[0].startswith("gr_")
             and children(n, "layer") == [["layer", "Edge.Cuts"]]]
    if len(edges) != 1 or edges[0][0] != "gr_rect" or {point(edges[0], k) for k in ("start", "end")} != {
            (100, 100), (165, 165)}:
        raise ValueError("板框应为 65 × 65 mm，左上角 (100, 100)")
    layers, = children(board, "layers")
    if [l[1] for l in layers[1:] if l[1].endswith(".Cu")] != ["F.Cu", "B.Cu"]:
        raise ValueError("应为 F.Cu、B.Cu 双面板")
    general, = children(board, "general")
    if float(children(general, "thickness")[0][1]) != 1.6:
        raise ValueError("应为 1.60 mm 板厚")
    title, = children(board, "title_block")
    if children(title, "rev") != [["rev", REVISION]]:
        raise ValueError("PCB 修订号不是 A2-EVT")
    holes, seen = [], set()
    for fp in children(board, "footprint"):
        ref, = [p[2] for p in children(fp, "property") if p[1] == "Reference"]
        if ref in seen:
            raise ValueError(f"PCB 位号重复 {ref}")
        seen.add(ref)
        x, y, angle = pose_of(fp)
        pads = children(fp, "pad")
        npth = [p for p in pads if p[2] == "np_thru_hole"]
        if ref in {"H1", "H2", "H3", "H4"}:
            if len(npth) != 1 or point(npth[0], "at") != (0, 0) or children(npth[0], "drill") != [["drill", "2.7"]]:
                raise ValueError(f"{ref} 应为 Ø2.70 mm 非镀孔")
            if ref == "H2" and (x, y) != (160.93, 155.14):
                raise ValueError("H2 坐标不符")
            holes.append((2.7, x, -y))
        elif ref == "J11":
            if fp[1] != J11_FP or (x, y, angle) != (152.98, 161.325, 0) or children(fp, "layer") != [["layer", "F.Cu"]]:
                raise ValueError("J11 应从正面朝下出线，(152.98, 161.325) mm")
            if (sorted(point(p, "at") for p in npth) != [(-2.89, -2.605), (2.89, -2.605)]
                    or any(children(p, "drill") != [["drill", "0.65"]] for p in npth)):
                raise ValueError("J11 定位孔位置或直径不符")
            for p in npth:
                dx, dy = point(p, "at")
                holes.append((.65, round(x + dx, 3), round(-y - dy, 3)))
            shield = [p for p in pads if p[1] == "SH"]
            if (len(shield) != 4 or any(children(p, "net") != [["net", "GND"]] for p in shield)
                    or sorted(children(p, "drill")[0][1:] for p in shield) !=
                    [["oval", "0.6", d] for d in ("1.4", "1.4", "1.7", "1.7")]):
                raise ValueError("J11 外壳镀槽或接地异常")
        elif npth:
            raise ValueError(f"额外非镀孔 {ref}")
        if ref in REGULATORS:
            rail = dict(zip(REGULATORS, ("+3V3", "+3V3_SD_LCD", "+3V3_AUD")))[ref]
            nets = sorted((p[1], children(p, "net")[0][1]) for p in pads)
            if fp[1] != REGULATOR_FP or nets != [("1", "GND"), ("2", rail), ("2", rail), ("3", "+5V")]:
                raise ValueError(f"{ref} 地、输入、输出或散热片接错")
        if ref in CUSTOM_FP:
            if fp[1] != CUSTOM_FP[ref]:
                raise ValueError(f"{ref} 应采用 {CUSTOM_FP[ref]}")
            check_lands(fp, ref)
    if len(holes) != 6 or not {"H1", "H2", "H3", "H4", *CUSTOM_FP, *REGULATORS} <= seen:
        raise ValueError("安装孔、定位孔、本地封装或稳压器缺失")
    return sorted(holes)


def bindings(work, parts, library):
    board = sexpr(work / "s31.kicad_pcb")
    holes = {"H1", "H2", "H3", "H4"}
    seen, result = set(), {}
    for fp in children(board, "footprint"):
        refs = [p[2] for p in children(fp, "property") if p[1] == "Reference"]
        if len(refs) != 1 or refs[0] in seen:
            raise ValueError(f"封装位号缺失或重复 {refs}")
        ref = refs[0]
        seen.add(ref)
        if ref in holes:
            if children(fp, "model") or not fp[1].startswith("MountingHole:"):
                raise ValueError(f"{ref} 安装孔或模型异常")
            continue
        if ref not in parts or fp[1] != parts[ref][1]:
            raise ValueError(f"{ref} 板上封装与 XML 不符")
        if ref in LOCAL:
            uri = "$" + "{KIPRJMOD}/3dmodels/" + ref + ".step"
            path = work / "3dmodels" / (ref + ".step")
            if pose_of(fp) != LOCAL[ref][0] or children(fp, "layer") != [["layer", "F.Cu"]]:
                raise ValueError(f"{ref} 面别、坐标或角度与模型基准不符")
        else:
            name = SPECIAL.get(ref, fp[1].replace(":", ".3dshapes/") + ".step")
            if not re.fullmatch(r"[\w.-]+\.3dshapes/[\w.-]+\.step", name):
                raise ValueError(f"{ref} 非标准模型路径 {name}")
            uri = "$" + "{KICAD10_3DMODEL_DIR}/" + name
            path = library / name
        check_binding(fp, ref, uri)
        if fp[1].startswith("S31:"):
            local_fp = sexpr(work / "S31.pretty" / (fp[1][4:] + ".kicad_mod"))
            check_binding(local_fp, ref, uri)
            if ref in CUSTOM_FP:
                if local_fp[1] != CUSTOM_FP[ref][4:]:
                    raise ValueError(f"{ref} 本地封装名称不符")
                check_lands(local_fp, ref)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"{ref} 缺少 STEP {path}")
        digest = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if ref in LOCAL and digest != LOCAL[ref][3]:
            raise ValueError(f"{ref} 项目 STEP 与已核包络 SHA-256 不符")
        if ref in ORIGINAL_STEP and digest != ORIGINAL_STEP[ref]:
            raise ValueError(f"{ref} 应沿用原版 STEP 模型")
        result[ref] = dict(uri=uri, sha256_lf=digest)
    if seen != parts.keys() | holes or not LOCAL.keys() <= result.keys():
        raise ValueError("装配元件、项目模型或安装孔有遗漏")
    return result


# KiCad 10.0.9 逐件导出装配基准，单位 mm；仅由独立复核后录入。
STANDARD_BOUNDS = {
    "C1": (117.4, -103.56, 1.595, 120.6, -101.96, 3.195),
    "C10": (115.15, -104.6, 1.595, 116.15, -104.1, 2.095),
    "C11": (113.5, -110.45, 1.595, 114.5, -109.95, 2.095),
    "C12": (101.65, -107.22, 1.595, 109.45, -100.62, 9.295),
    "C13": (132.4, -160.805, -1.335, 134.4, -159.555, -0.085),
    "C14": (133.2, -162.3, -0.585, 134.2, -161.8, -0.085),
    "C15": (110.35, -141.85, 1.595, 118.15, -135.25, 6.995),
    "C16": (107.8, -131.765, 1.595, 109.4, -130.965, 2.395),
    "C17": (116.7, -148.75, -0.585, 117.7, -148.25, -0.085),
    "C18": (108.75, -141.9, -0.585, 109.25, -140.9, -0.085),
    "C19": (110.2, -141.9, -0.885, 111.0, -140.3, -0.085),
    "C2": (122.7, -102.55, 1.595, 123.2, -101.55, 2.095),
    "C20": (150.1, -154.25, 1.595, 151.1, -153.75, 2.095),
    "C21": (150.3, -142.25, 1.595, 151.3, -141.75, 2.095),
    "C22": (151.9, -151.47, 1.595, 152.9, -150.97, 2.095),
    "C23": (155.85, -139.57, -0.585, 156.85, -139.07, -0.085),
    "C24": (148.75, -138.3, -0.585, 149.75, -137.8, -0.085),
    "C3": (121.4, -105.9, 1.595, 123.0, -105.1, 2.395),
    "C30": (107.45, -147.37, 1.595, 108.45, -146.87, 2.095),
    "C31": (116.0, -145.48, 1.595, 119.5, -142.68, 3.695),
    "C32": (117.15, -164.4, 1.595, 120.65, -161.6, 3.695),
    "C33": (106.45, -146.0, 1.595, 109.95, -143.2, 3.695),
    "C4": (107.2, -152.6, 1.595, 110.4, -151.0, 3.195),
    "C5": (109.3, -150.2, 1.595, 110.3, -149.7, 2.095),
    "C6": (110.99, -161.3, 1.595, 111.49, -160.3, 2.095),
    "C7": (112.22, -164.15, 1.595, 115.42, -162.55, 3.195),
    "C8": (101.15, -145.05, 1.595, 104.35, -143.45, 3.195),
    "C9": (112.5, -102.13, 1.595, 115.7, -100.53, 3.195),
    "D1": (112.6, -118.6, -1.635, 115.4, -115.7, -0.085),
    "D2": (152.45, -155.4, 1.595, 155.35, -152.6, 3.145),
    "J1": (146.73, -104.77, -1.405, 154.35, -102.23, 10.135),
    "J10": (101.0, -143.15, -2.085, 107.4, -136.05, -0.085),
    "J11": (148.51, -165.0, 0.645, 157.45, -157.22, 4.905),
    "J3": (96.76, -125.2008, -2.201418, 112.02, -109.0992, 9.325),
    "J5": (101.5, -133.45, -1.805, 106.05, -127.55, 7.595),
    "J6": (121.58, -159.29, -1.405, 124.12, -123.73, 10.135),
    "J7": (144.48, -159.29, -1.405, 147.02, -123.73, 10.135),
    "J8": (159.58, -151.37, -1.405, 162.12, -110.73, 10.135),
    "J9": (107.83, -156.75, -2.085, 120.93, -150.35, -0.085),
    "Q1": (112.7, -144.05, -1.285, 115.7, -141.55, -0.085),
    "R1": (122.25, -104.3, 1.595, 123.25, -103.8, 1.945),
    "R10": (128.9, -149.75, 1.595, 129.4, -148.75, 1.945),
    "R11": (136.85, -149.75, 1.595, 137.35, -148.75, 1.945),
    "R12": (135.55, -149.75, 1.595, 136.05, -148.75, 1.945),
    "R13": (134.25, -149.75, 1.595, 134.75, -148.75, 1.945),
    "R14": (141.9, -154.5, 1.595, 142.4, -153.5, 1.945),
    "R15": (118.7, -134.25, 1.595, 119.7, -133.75, 1.945),
    "R16": (135.25, -122.6, 1.595, 135.75, -121.6, 1.945),
    "R17": (108.75, -139.6, -0.435, 109.25, -138.6, -0.085),
    "R18": (110.35, -138.8, -0.435, 110.85, -137.8, -0.085),
    "R19": (116.65, -143.05, -0.435, 117.15, -142.05, -0.085),
    "R2": (145.15, -118.35, 1.595, 146.15, -117.85, 1.945),
    "R20": (113.25, -140.2, -0.435, 113.75, -139.2, -0.085),
    "R21": (114.6, -148.15, -0.535, 115.8, -146.15, -0.085),
    "R22": (112.5, -148.15, -0.535, 113.7, -146.15, -0.085),
    "R23": (110.4, -148.15, -0.535, 111.6, -146.15, -0.085),
    "R24": (108.3, -148.15, -0.535, 109.5, -146.15, -0.085),
    "R25": (119.3, -146.15, -0.435, 120.3, -145.65, -0.085),
    "R26": (141.55, -154.64, -0.435, 142.05, -153.64, -0.085),
    "R27": (127.1497, -122.4103, 1.595, 128.2103, -121.3497, 1.945),
    "R28": (111.65, -138.8, -0.435, 112.15, -137.8, -0.085),
    "R29": (119.0, -147.85, -0.435, 120.0, -147.35, -0.085),
    "R3": (145.5, -106.4, 1.595, 146.5, -105.9, 1.945),
    "R30": (149.85, -156.05, 1.595, 150.85, -155.55, 1.945),
    "R31": (155.95, -156.25, 1.595, 156.95, -155.75, 1.945),
    "R32": (149.75, -136.93, -0.435, 150.75, -136.43, -0.085),
    "R33": (149.75, -135.67, -0.435, 150.75, -135.17, -0.085),
    "R34": (155.25, -137.1, -0.435, 156.25, -136.6, -0.085),
    "R4": (115.15, -106.0, 1.595, 116.15, -105.5, 1.945),
    "R40": (111.5, -145.15, 1.595, 112.5, -144.65, 1.945),
    "R41": (110.99, -154.95, 1.595, 111.49, -153.95, 1.945),
    "R42": (102.55, -134.92, 1.595, 103.55, -134.42, 1.945),
    "R5": (112.0, -107.7, 1.595, 113.0, -107.2, 1.945),
    "R6": (126.0, -110.85, -0.435, 127.0, -110.35, -0.085),
    "R7": (126.0, -112.07, -0.435, 127.0, -111.57, -0.085),
    "R8": (140.55, -122.55, 1.595, 141.05, -121.55, 1.945),
    "R9": (130.35, -149.75, 1.595, 130.85, -148.75, 1.945),
    "SW1": (116.35, -111.85, 1.595, 122.75, -106.65, 2.395),
    "SW2": (149.8, -121.1, 1.595, 156.2, -115.9, 2.395),
    "U2": (112.45, -152.95, 1.595, 119.45, -146.45, 3.295),
    "U3": (111.15, -105.9, 1.595, 113.95, -103.0, 3.145),
    "U5": (148.53, -149.4, 1.595, 158.43, -143.4, 3.345),
    "U50": (151.25, -139.8, -0.935, 154.35, -137.8, -0.085),
    "U6": (112.7, -160.93, 1.595, 119.7, -154.43, 3.295),
    "U7": (101.3, -142.6, 1.595, 108.3, -136.1, 3.295),
}


def read_mesh(path, ref):
    data = path.read_bytes()
    if data.lstrip().startswith(b"solid"):
        vertices = [tuple(map(float, s.split())) for s in re.findall(rb"vertex\s+([^\r\n]+)", data)]
    else:
        if len(data) < 84 or len(data) != 84 + 50 * struct.unpack_from("<I", data, 80)[0]:
            raise ValueError(f"{ref} 二进制 STL 不完整")
        vertices = [t[i:i+3] for t in struct.iter_unpack("<12fH", data[84:]) for i in (3, 6, 9)]
    if not vertices or len(vertices) % 3 or any(len(v) != 3 or not all(map(math.isfinite, v)) for v in vertices):
        raise ValueError(f"{ref} KiCad 未读回有效模型")
    low = tuple(map(min, zip(*vertices)))
    high = tuple(map(max, zip(*vertices)))
    if any(a >= b for a, b in zip(low, high)):
        raise ValueError(f"{ref} 空几何")
    return vertices, low + high


def mesh(path, ref):
    vertices, bounds = read_mesh(path, ref)
    result = dict(triangles=len(vertices)//3, bounds_mm=bounds)
    if ref in LOCAL:
        (x, y, angle), (a, b, c, d, e, f), expected, _ = LOCAL[ref]
        if angle == 180:
            a, b, d, e = -d, -e, -a, -b
        # 在 KiCad 10.0 导出坐标中的 F.Cu 安装面为 +1.595 mm。
        target = (x+a, -y+b, 1.595+c, x+d, -y+e, 1.595+f)
        err = max(abs(u-v) for u, v in zip(target, bounds))
        volume = 0.0
        for i in range(0, len(vertices), 3):
            (a,b,c), (d,e,f), (g,h,j) = vertices[i:i+3]
            volume += (a*(e*j-f*h) + b*(f*g-d*j) + c*(d*h-e*g))/6
        result.update(bounds_error_mm=round(err, 7), volume_mm3=round(volume, 6))
        if err > .001 or abs(volume - expected) > .01:
            raise ValueError(f"{ref} 板上包络或体积不符 {result}")
    else:
        if ref not in STANDARD_BOUNDS:
            raise ValueError(f"{ref} 缺少标准模型装配基准")
        err = max(abs(u-v) for u, v in zip(STANDARD_BOUNDS[ref], bounds))
        result["bounds_error_mm"] = round(err, 7)
        if err > .001:
            raise ValueError(f"{ref} 标准模型板上包络偏差 {err:.6f} mm，请核对库版本、方向和位置")
    return result


def check_models(work, parts, env, cli, run, summary, log):
    board = sexpr(work / "s31.kicad_pcb")
    summary["npth"] = check_layout(board)
    summary["size_mm"] = [65, 65]
    summary["layers"] = 2
    models = bindings(work, parts, Path(env["KICAD10_3DMODEL_DIR"]))
    summary["models"] = models
    if models.keys() != LOCAL.keys() | STANDARD_BOUNDS.keys():
        summary["issues"].append(f"装配基准位号差异 {sorted(models.keys() ^ (LOCAL.keys() | STANDARD_BOUNDS.keys()))}")
    for ref, info in sorted(models.items()):
        name = ref + ".stl"
        run(cli, "pcb", "export", "stl", "--no-board-body", "--component-filter", ref,
            "--user-origin", "0x0mm", "-o", name, "s31.kicad_pcb")
        try:
            info.update(mesh(work / name, ref))
        except ValueError as exc:
            summary["issues"].append(str(exc))
        (work / name).unlink()
    log(f"3D 逐件检查 {len(models)} 个模型，含 {len(LOCAL)} 个项目包络和 6 个本地封装绑定")


def inspect_report(path, kind, project="s31"):
    data = read_json(path)
    source = project + (".kicad_sch" if kind == "erc" else ".kicad_pcb")
    if Path(data["source"]).name != source:
        raise ValueError(f"{path.name} 来源不符")
    if not {"error", "warning", "exclusion"}.issubset(data["included_severities"]):
        raise ValueError(f"{path.name} 未覆盖错误和警告")
    if kind == "erc":
        if not data["sheets"]:
            raise ValueError("ERC 没有图纸")
        groups = {"violations": [v for sheet in data["sheets"] for v in sheet["violations"]]}
    else:
        groups = {k: data[k] for k in ("violations", "unconnected_items", "schematic_parity")}
    if any(not isinstance(items, list) for items in groups.values()):
        raise ValueError(f"{path.name} 检查列表格式错误")
    counts = {k: len(v) for k, v in groups.items()}
    severity = Counter(v["severity"] for group in groups.values() for v in group)
    types = Counter(v["type"] for group in groups.values() for v in group)
    ignored = sorted(v["key"] for v in data.get("ignored_checks", []))
    return {"counts": counts, "severity": dict(severity), "types": dict(types), "ignored": ignored}


def check_manual(path):
    try:
        import pymupdf as pdf
    except ImportError:
        import fitz as pdf
    with pdf.open(path) as doc:
        if len(doc) != MANUAL_PAGES or [e[2] for e in doc.get_toc()] != list(range(1, MANUAL_PAGES + 1)):
            raise ValueError("手册应有 20 页和逐页书签")
        links = [link.get("page", -1) + 1 for link in doc[0].get_links()]
        if links != [2, 3, 4, 5, 6, 7, 9, 10, 13, 15, 16, 17, 18, 19, 20]:
            raise ValueError(f"手册目录目标不符 {links}")
        if "预览" in doc.metadata.get("title", "") or REVISION not in doc[0].get_text():
            raise ValueError("手册为预览或修订号不符")
        for num, page in enumerate(doc, 1):
            if not page.get_contents() or not page.get_text().strip():
                raise ValueError(f"手册第 {num} 页为空或缺少可读取的文字")
        return dict(pages=len(doc), bookmarks=len(doc.get_toc()), contents=links)


def check_fab(work, cli, run, summary):
    saved = work / "fabrication-review"
    out = work / "regenerated"
    out.mkdir()
    layers = "F.Cu,B.Cu,F.Mask,B.Mask,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,Edge.Cuts"
    run(cli, "pcb", "export", "gerbers", "--layers", layers, "-o", "regenerated/", "s31.kicad_pcb")
    run(cli, "pcb", "export", "drill", "--excellon-separate-th", "-o", "regenerated/", "s31.kicad_pcb")

    def content(path):
        if path.suffix == ".gbrjob":
            job = read_json(path)
            job["Header"].pop("CreationDate", None)
            return job
        return [line for line in path.read_text(encoding="utf-8-sig").splitlines()
                if not line.startswith(("%TF.CreationDate,", "; #@! TF.CreationDate,",
                                        "; DRILL file KiCad ", "G04 Created by KiCad (PCBNEW "))]

    for name in FAB_FILES:
        if name != "README.md" and content(saved / name) != content(out / name):
            summary["issues"].append(f"制造资料与本板重新导出不一致 {name}")
    job = content(saved / "s31-job.gbrjob")["GeneralSpecs"]
    if (job["ProjectId"]["Revision"] != REVISION or job["LayerNumber"] != 2
            or job["BoardThickness"] != 1.6 or job["Size"] != {"X": 65.05, "Y": 65.05}):
        summary["issues"].append("Gerber 作业文件版本、双层、板厚或外框尺寸不符（含 0.05 mm 线宽）")
    plated = content(saved / "s31-PTH.drl")
    slots = sum("G85" in line for line in plated)
    drills = sum(line.startswith("X") for line in plated)
    if slots != 4:
        summary["issues"].append("J11 应有 4 个镀槽")
    npth = content(saved / "s31-NPTH.drl")
    tools = {}
    actual = []
    tool = None
    for line in npth:
        if line.startswith("T") and "C" in line:
            number, diameter = line.split("C")
            tools[number] = float(diameter)
        elif line.startswith("T"):
            tool = tools[line]
        elif line.startswith("X"):
            x, y = map(float, line[1:].split("Y"))
            actual.append((tool, x, y))
    if sorted(actual) != summary["npth"]:
        summary["issues"].append("NPTH 与 4 个安装孔及 J11 两个定位孔不符")
    summary["fabrication"] = dict(pth_round=drills-slots, plated_slots=slots, npth=len(actual))


def verify(args, work, output, summary, log):
    root = args.root.resolve()
    issues = summary["issues"]
    if args.release:
        verify_release(root, summary)
        log(f"发行清单核对通过，共 {summary['release_files']} 个文件")
    prepare(root, work, summary)
    log("工程文件和 S31 本地库路径检查通过")
    binary = shutil.which(args.kicad_cli or args.cli or "kicad-cli")
    if not binary:
        raise ValueError("未找到 kicad-cli，请传入可执行文件路径")
    cli = Path(binary).resolve()
    env = environment(cli, work, args.share, log)

    def run(*cmd, allowed=(0,)):
        log("$ " + subprocess.list2cmdline(list(map(str, cmd))))
        proc = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        try:
            text = proc.stdout.decode("utf-8").strip()
        except UnicodeDecodeError:
            text = proc.stdout.decode("mbcs" if os.name == "nt" else "utf-8", "replace").strip()
        text = text.replace("\r\n", "\n")
        log(f"{text}\n[exit {proc.returncode}]")
        if proc.returncode not in allowed:
            raise RuntimeError(f"{cmd[0]} 返回 {proc.returncode}，详见 verify.log")
        return proc.returncode, text

    _, version = run(cli, "version")
    summary["kicad"] = version
    if not re.search(r"\b10\.0\.", version):
        raise ValueError("本版脚本要求 KiCad 10.0.x")
    # 保持工程规则，启用全部严重性，另查未连接项和图板一致性。
    for kind, target, extra in (
        ("erc", "sch", []),
        ("drc", "pcb", ["--all-track-errors", "--schematic-parity", "--refill-zones"]),
    ):
        path = output / (kind + ".json")
        rc, _ = run(cli, target, kind, "--format", "json", "--severity-all",
                    "--exit-code-violations", *extra, "-o", path, "s31.kicad_" + target,
                    allowed=(0, 5))
        result = summary[kind] = inspect_report(path, kind)
        log(f"{kind.upper()} {result}")
        if rc or any(result["counts"].values()):
            issues.append(f"{kind.upper()} {result['counts']}")
        skipped = set(result["ignored"]) - DEFAULT_IGNORED[kind]
        if skipped:
            issues.append(f"{kind.upper()} 额外忽略 {sorted(skipped)}")
        saved = work / "reports" / (kind + ".json")
        if inspect_report(saved, kind) != result:
            issues.append(f"reports/{saved.name} 与本次检查统计不符")
        else:
            log(f"reports/{saved.name} 检查统计与忽略项一致")

    usb_hash = read_json(work / "reports/usb-ground.json")["sha256"].lower()
    summary["usb_ground_sha256"] = usb_hash
    if usb_hash != summary["sha256"]["s31.kicad_pcb"]:
        pcb_lf = (work / "s31.kicad_pcb").read_bytes().replace(b"\r\n", b"\n")
        if usb_hash in {hashlib.sha256(x).hexdigest() for x in (pcb_lf, pcb_lf.replace(b"\n", b"\r\n"))}:
            log("USB 地铜报告对应相同 PCB 文本，换行符不同")
        else:
            issues.append("USB 地铜分析报告与 PCB 文件 SHA-256 不符")
    saved_usb = (work / "reports/usb.txt").read_text(encoding="utf-8-sig").strip()
    if not saved_usb.endswith("\nPASS"):
        issues.append("reports/usb.txt 未通过")
    ki_python = cli.with_name("python.exe")
    if not ki_python.is_file():
        issues.append(f"找不到 KiCad Python {ki_python}")
    else:
        _, live_usb = run(ki_python, "-B", "-X", "utf8",
                          "validation/usb_check.py", "s31.kicad_pcb")
        if live_usb.splitlines()[1:] != saved_usb.splitlines()[1:]:
            issues.append("validation/usb_check.py 实跑结果与 reports/usb.txt 不一致")
        _, live_signal = run(ki_python, "-B", "-X", "utf8",
                             "validation/signal-check.py", "s31.kicad_pcb", "--json")
        try:
            if json.loads(live_signal) != read_json(work / "reports/usb-ground.json"):
                issues.append("validation/signal-check.py 实跑 JSON 与 reports/usb-ground.json 不一致")
        except (json.JSONDecodeError, UnicodeError) as exc:
            issues.append(f"validation/signal-check.py 输出不是有效 JSON: {exc}")
    run(cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", "net.xml", "s31.kicad_sch")
    parts = compare_xml(work, summary, log)
    # -I 隔离用户路径和 PYTHONOPTIMIZE，确保配套脚本的 assert 实际执行。
    for script in (["check_module.py"], ["check_nets.py", "net.xml"],
                   ["pin_table.py", "net.xml", "generated.csv"]):
        rc, _ = run(sys.executable, "-I", "-B", "-X", "utf8", *script, allowed=(0, 1))
        if rc:
            issues.append(f"{script[0]} 检查失败")
    try:
        summary["pin_rows"] = check_csv(work, ET.parse(work / "net.xml"))
        log(f"逐针表与实时 XML 一致，{summary['pin_rows']} 脚，含 U1 与 J1–J11")
    except ValueError as exc:
        issues.append(str(exc))
    ref = "validation/hx28005/hx28005.kicad_sch"
    rpt = output / "hx28005-erc.json"
    run(cli, "sch", "erc", "--format", "json", "--severity-all", "--exit-code-violations",
        "-o", rpt, ref)
    summary["hx28005_erc"] = inspect_report(rpt, "erc", "hx28005")
    if (any(summary["hx28005_erc"]["counts"].values())
            or set(summary["hx28005_erc"]["ignored"]) - DEFAULT_IGNORED["erc"]
            or read_json(work / "validation/hx28005/hx28005.kicad_pro").get("erc", {}).get("erc_exclusions")):
        issues.append("28005 参考图 ERC 有违规或额外豁免")
    run(cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", "hx28005.xml", ref)
    run(sys.executable, "-I", "-B", "-X", "utf8", "validation/check_display.py",
        "--module", "--reference-xml", "hx28005.xml")
    check_models(work, parts, env, cli, run, summary, log)
    if (work / "fabrication-review").is_dir():
        check_fab(work, cli, run, summary)
    else:
        summary["fabrication"] = "未提供"
    if (work / MANUAL).is_file():
        summary["manual"] = check_manual(work / MANUAL)
    else:
        summary["manual"] = "未提供"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cli", nargs="?", help="kicad-cli 路径，默认从 PATH 查找")
    parser.add_argument("--kicad-cli", help="与位置参数二选一")
    parser.add_argument("--root", type=Path, help="含 s31.kicad_pro 的目录")
    parser.add_argument("--share", type=Path, help="KiCad 数据目录，含 template、symbols、footprints 和 3dmodels")
    parser.add_argument("--output", type=Path, help="结果父目录，默认使用系统临时目录")
    parser.add_argument("--release", action="store_true", help="先逐项核对 A2-EVT 发行包 SHA256SUMS.txt")
    parser.add_argument("--zip", type=Path, help="直接核对 A2-EVT ZIP 的顶层目录、文件集合和内部清单")
    parser.add_argument("--sha256", type=Path, help="与 --zip 配套的外部 SHA256 文件")
    args = parser.parse_args()
    explicit_root = args.root
    args.root = args.root or Path(__file__).resolve().parent
    if args.cli and args.kicad_cli:
        parser.error("请只传一次 kicad-cli")
    if args.sha256 and not args.zip:
        parser.error("--sha256 需要同时提供 --zip")
    if args.output:
        args.output.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="s31-check-", dir=args.output)).resolve()
    summary = {"started": datetime.now().astimezone().isoformat(), "sha256": {}, "issues": []}
    with (output / "verify.log").open("w", encoding="utf-8") as stream:
        def log(message):
            print(message, file=stream, flush=True)
            print(message, flush=True)

        log(f"开始 {summary['started']}\n工程 {args.root.resolve()}\n结果目录 {output}")
        try:
            if args.zip:
                extracted = output / PACKAGE
                count = verify_zip_archive(args.zip, expected_release_files(), args.sha256, extracted)
                if explicit_root:
                    for name in expected_release_files():
                        if checked_file(explicit_root.resolve(), name).read_bytes() != (extracted / name).read_bytes():
                            raise ValueError(f"ZIP 与指定工程内容不同 {name}")
                args.root = extracted
                args.release = True
                log(f"验收解包目录 {extracted}")
                summary["zip_entries"] = count
                log(f"ZIP 级清单核对通过，共 {count} 个文件条目")
            with tempfile.TemporaryDirectory(dir=output, prefix="project-") as temp:
                verify(args, Path(temp), output, summary, log)
            code = int(bool(summary["issues"]))
        except (OSError, ImportError, zipfile.BadZipFile, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError,
                IndexError, csv.Error, ET.ParseError) as exc:
            summary["issues"].append(str(exc))
            code = 2
        for issue in summary["issues"]:
            log("FAIL " + issue)
        summary["exit_code"] = code
        summary["finished"] = datetime.now().astimezone().isoformat()
        (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"完成 {summary['finished']}  exit={code}  {output}")
        return code


if __name__ == "__main__":
    # 管道和重定向使用 UTF-8，避免非中文 Windows 的控制台代码页丢失日志。
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
