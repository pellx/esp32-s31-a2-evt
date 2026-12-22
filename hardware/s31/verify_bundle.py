#!/usr/bin/env python3
"""离线复核 S31 A0。需要 Python 3.9+、KiCad 10.0 和标准符号、封装、3D 库。

    python verify_bundle.py "/path/to/kicad-cli"
    python verify_bundle.py --kicad-cli kicad-cli --root . --output checks

默认在脚本所在目录查找 s31.kicad_pro。仅运行可信包内的三个配套脚本。
每次新建结果目录，保留日志、摘要和 ERC/DRC JSON，自动清理临时副本。
退出码 0 通过，1 存在差异或违规，2 缺件或运行失败。逐件读回 STL，比对 48 个 A0 板上包围盒及五个项目包络的哈希与体积。
--release 另核对发行文件完整性。不能证明来源可靠、可制造、机械兼容或实物功能。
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
from pathlib import PurePosixPath
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime

FILES = """s31.kicad_pro s31.kicad_sch s31.kicad_pcb s31.kicad_dru
sym-lib-table fp-lib-table S31.kicad_sym check_module.py check_nets.py pin_table.py pins.csv
bom.csv reports/s31.xml reports/erc.json reports/drc.json reports/usb-ground.json reports/usb.txt
validation/audio-tf-tests.md validation/check_display.py validation/display-gate.md
validation/hx28005/j1-j6.csv validation/hx28005/sym-lib-table
validation/hx28005/hx28005.kicad_sch validation/hx28005/hx28005.kicad_pro
validation/host-tests.md validation/signal-check.py validation/usb_check.py
3dmodels/README.md S31.pretty/JST_PH_2P_PTH_0825.kicad_mod
S31.pretty/ESP32-S31-WROOM-1.kicad_mod S31.pretty/USB_A_67643_Edge.kicad_mod""".split()
DEFAULT_IGNORED = {
    "erc": {"single_global_label", "four_way_junction", "simulation_model_issue", "footprint_filter"},
    "drc": {"missing_courtyard", "track_not_centered_on_via", "tuning_profile_track_geometries",
            "footprint_filters_mismatch", "footprint_type_mismatch"},
}


# A0-WIP 的已发行文件，另加本地 STEP 与板上自定义封装。
RELEASE_FILES = """README.md ESP32-S31-用户手册-A0-WIP.pdf manual.py
rebuild-manual.ps1 validation/assembly.md verify_bundle.py""".split()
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


def verify_zip_archive(archive, expected, checksum=None):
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
        parsed = [PurePosixPath(name) for name in names]
        if any(name.is_absolute() or "\\" in raw or ".." in name.parts or len(name.parts) < 2
               for raw, name in zip(names, parsed)):
            raise ValueError("ZIP 含绝对路径、反斜杠或越界路径")
        roots = {name.parts[0] for name in parsed}
        if roots != {"ESP32-S31-A0-WIP"}:
            raise ValueError(f"ZIP 顶层目录不符 {sorted(roots)}")
        rel = {"/".join(name.parts[1:]) for name in parsed}
        if rel != expected | {"SHA256SUMS.txt"}:
            raise ValueError(f"ZIP 文件集合不符，缺少 {sorted(expected | {'SHA256SUMS.txt'} - rel)}，多出 {sorted(rel - (expected | {'SHA256SUMS.txt'}))}")
        prefix = "ESP32-S31-A0-WIP/"
        hashes = parse_manifest(z.read(prefix + "SHA256SUMS.txt"), expected)
        for name, digest in hashes.items():
            if hashlib.sha256(z.read(prefix + name)).hexdigest() != digest:
                raise ValueError(f"ZIP 内文件内容已变化 {name}")
    return len(names)


def verify_release(root, summary):
    """只校验约定的发行文件。不会把清单里的任意路径作为读文件的指令。"""
    expected = expected_release_files()
    manifest = root / "SHA256SUMS.txt"
    if not manifest.is_file() or root not in manifest.resolve().parents:
        raise ValueError("缺少发行清单 SHA256SUMS.txt 或其指向包外")
    hashes = {}
    for line in manifest.read_text(encoding="utf-8-sig").splitlines():
        digest, sep, name = line.partition("  ")
        if not sep or name not in expected or name in hashes or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError(f"无效或重复的发行清单条目 {name!r}")
        hashes[name] = digest
    if hashes.keys() != expected:
        raise ValueError(f"清单缺项 {sorted(expected - hashes.keys())}")
    for name, digest in hashes.items():
        path = root / name
        if not path.is_file() or not path.stat().st_size or root not in path.resolve().parents:
            raise ValueError(f"发行文件缺失、为空或指向包外 {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"发行文件内容已变化 {name}")
    summary["release_files"] = len(hashes)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def prepare(root, work, summary):
    files = set(FILES)
    pcb = (root / "s31.kicad_pcb").read_text(encoding="utf-8-sig")
    for fp in re.findall(r'\(footprint\s+"S31:([^"]+)"', pcb):
        if "/" in fp or "\\" in fp or ":" in fp:
            raise ValueError(f"不支持的本地封装路径 {fp}")
        files.add(f"S31.pretty/{fp}.kicad_mod")
    files.update(f"3dmodels/{ref}.step" for ref in LOCAL)
    for name in sorted(files):
        src = root / name
        if not src.is_file() or not src.stat().st_size or root not in src.resolve().parents:
            raise ValueError(f"文件缺失、为空或指向包外 {name}")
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
    for part in ("ESP32-S31-WROOM-1", "NS4168"):
        if f'(symbol "{part}"' not in sym:
            raise ValueError(f"缺少本地符号 S31:{part}")
    project = read_json(work / "s31.kicad_pro")
    if project["board"]["design_settings"].get("drc_exclusions") or project.get("erc", {}).get("erc_exclusions"):
        summary["issues"].append("工程含检查豁免，请逐项核对")


def environment(cli, work, share, log):
    """使用临时配置和安装目录标准库表，不要求运行过 KiCad GUI。"""
    env = os.environ.copy()
    env.update(PYTHONUTF8="1", KICAD_CONFIG_HOME=str(work / "settings"),
               TMPDIR=str(work), TMP=str(work), TEMP=str(work))
    env.pop("KIPRJMOD", None)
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
    expected = {("U1", str(i)) for i in range(1, 62)} | {("J3", "SH"), ("J4", "SH")}
    for n, count in enumerate((3, 2, 4, 10, 2, 14, 14, 16), 1):
        expected.update((f"J{n}", str(i)) for i in range(1, count + 1))
    if len(old) != 129 or any(len(row) != 14 or not all(row) for row in old):
        raise ValueError("逐针表应有表头和 128 行完整的 14 列数据")
    rows = {(r[0], r[3]): r for r in old[1:]}
    if set(rows) != expected:
        raise ValueError("逐针表脚号有重复或遗漏")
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
            if row[8] != net.attrib["name"] or set(row[9].split("、")) != peers:
                raise ValueError(f"逐针表网络或对端不符 {key}")
            if key[0] == "J6" and "实验排针" not in row[1]:
                raise ValueError("J6 未标为实验排针")
    if expected - seen:
        raise ValueError(f"XML 缺少 {sorted(expected - seen)}")
    if rows["U1", "22"][8:10] != ["/JTAG_SEL", "R16.2"] or "已接 10 kΩ 上拉" not in rows["U1", "22"][11]:
        raise ValueError("GPIO37 上拉不符")
    if xml.findtext("components/comp[@ref='U3']/value") != "AP2171WG-7":
        raise ValueError("U3 型号不符")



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


def compare_xml(work, summary, log):
    parts, nets, pins = netlist(ET.parse(work / "net.xml"))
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
    if (len(parts), len(nets), len(pins), nc) != (48, 72, 224, ["U1.21", "U1.26"]):
        summary["issues"].append("实时 XML 与 A0 预期规模或 NC 不符")
    if re.search(r'(?i)[a-z]:[\\/](?!/)|>(?:/[^<]+/|\\\\)[^<]*<', saved.read_text(encoding="utf-8-sig")):
        summary["issues"].append("reports/s31.xml 含疑似本机绝对路径")
    with (work / "bom.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, strict=True))
    bom = {r["位号"]: (r["网表原值"], r["网表封装"]) for r in rows}
    summary["bom_rows"] = len(rows)
    if bom != parts or len(bom) != len(rows) or any(r["单板数量"] != "1" for r in rows):
        summary["issues"].append("bom.csv 位号、数量、原值或封装与实时网表不符")
    return parts


# A0 机械基准取自 3dmodels/README.md 和项目 STEP 实体。
# 封装原点与角度，局部包围盒，实体体积 mm³，文本换行规范化后的 SHA-256。
LOCAL = {
    "J2": ((104.25, 158.6, 0), (-1.95, -4.8, -3.7, 5.91, 3.7, 10.9), 287.91528,
           "32e5c28a89db791ad8796b09dce1a2bddaaa4367cabf07e35310765226d24559"),
    "J4": ((134, 157.8, 180), (-5.955, -5.7, 0, 5.995, 5.7, 1.42), 193.4466,
           "3ca872bffe7cec9c90c93be8a19dbed00e211ce46f5253454d806b6d5996d707"),
    "L1": ((116.75, 153.1, 0), (-3.15, -3.15, 0, 3.15, 3.15, 4.5), 178.605,
           "0b754594e6532f1814dbcc1ac746b65d8117375550c81205009e0882962537b9"),
    "U1": ((134, 106.75, 0), (-9, -12.75, 0, 9, 12.75, 3.1351), 1025.791653,
           "963e504b088fb19b8a2c39be39e1db6cbd8962544f0c5b54d78eb01be37155a8"),
    "U4": ((114, 132, 180), (-3.1, -2.55, 0, 3.1, 2.55, 1.7), 37.165984,
           "e96da4200eaf2549b1f68fda673d1215ed416d22d953139a3052becf6ce60540"),
}
SPECIAL = {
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
            at, = children(fp, "at")
            pose = list(map(float, at[1:]))
            if len(pose) == 2:
                pose.append(0)
            if tuple(pose) != LOCAL[ref][0] or children(fp, "layer") != [["layer", "F.Cu"]]:
                raise ValueError(f"{ref} 面别、坐标或角度与模型基准不符")
        else:
            name = SPECIAL.get(ref, fp[1].replace(":", ".3dshapes/") + ".step")
            if not re.fullmatch(r"[\w.-]+\.3dshapes/[\w.-]+\.step", name):
                raise ValueError(f"{ref} 非标准模型路径 {name}")
            uri = "$" + "{KICAD10_3DMODEL_DIR}/" + name
            path = library / name
        check_binding(fp, ref, uri)
        if fp[1].startswith("S31:"):
            check_binding(sexpr(work / "S31.pretty" / (fp[1][4:] + ".kicad_mod")), ref, uri)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"{ref} 缺少 STEP {path}")
        digest = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        if ref in LOCAL and digest != LOCAL[ref][3]:
            raise ValueError(f"{ref} 项目 STEP 与已核包络 SHA-256 不符")
        result[ref] = dict(uri=uri, sha256_lf=digest)
    if seen != parts.keys() | holes or not LOCAL.keys() <= result.keys():
        raise ValueError("装配元件、项目模型或安装孔有遗漏")
    return result


# KiCad 10.0.9 对 A0 标准器件逐件导出所得板上包围盒，单位 mm。
# 这是装配回归基准，不代表厂商尺寸。改布局或更换标准库时须复核。
STANDARD_BOUNDS = {
    "C1": (117.4, -103.56, 1.595, 120.6, -101.96, 3.195),
    "C10": (115.15, -104.6, 1.595, 116.15, -104.1, 2.095),
    "C11": (113.5, -110.45, 1.595, 114.5, -109.95, 2.095),
    "C12": (101.65, -107.22, 1.595, 109.45, -100.62, 9.295),
    "C13": (132.4, -160.805, -1.335, 134.4, -159.555, -0.085),
    "C14": (133.2, -162.3, -0.585, 134.2, -161.8, -0.085),
    "C15": (107.1, -142.7, 1.595, 114.9, -136.1, 6.995),
    "C16": (107.8, -131.765, 1.595, 109.4, -130.965, 2.395),
    "C2": (122.7, -102.55, 1.595, 123.2, -101.55, 2.095),
    "C3": (121.4, -105.9, 1.595, 123.0, -105.1, 2.395),
    "C4": (108.4, -152.6, 1.595, 111.6, -151.0, 3.195),
    "C5": (108.15, -149.25, 1.595, 109.15, -148.75, 2.095),
    "C6": (114.9, -147.3, 1.595, 115.9, -146.8, 2.095),
    "C7": (115.85, -158.65, 1.595, 119.05, -157.05, 3.195),
    "C8": (115.85, -161.5, 1.595, 119.05, -159.9, 3.195),
    "C9": (112.5, -102.13, 1.595, 115.7, -100.53, 3.195),
    "D1": (112.6, -118.6, -1.635, 115.4, -115.7, -0.085),
    "J1": (146.73, -104.77, -1.405, 154.35, -102.23, 10.135),
    "J3": (96.76, -125.2008, -2.201418, 112.02, -109.0992, 9.325),
    "J5": (101.5, -133.45, -1.805, 106.05, -127.55, 7.595),
    "J6": (121.58, -159.29, -1.405, 124.12, -123.73, 10.135),
    "J7": (144.48, -159.29, -1.405, 147.02, -123.73, 10.135),
    "J8": (159.58, -151.37, -1.405, 162.12, -110.73, 10.135),
    "R1": (122.25, -104.3, 1.595, 123.25, -103.8, 1.945),
    "R10": (128.9, -149.75, 1.595, 129.4, -148.75, 1.945),
    "R11": (136.85, -149.75, 1.595, 137.35, -148.75, 1.945),
    "R12": (135.55, -149.75, 1.595, 136.05, -148.75, 1.945),
    "R13": (134.25, -149.75, 1.595, 134.75, -148.75, 1.945),
    "R14": (141.9, -154.5, 1.595, 142.4, -153.5, 1.945),
    "R15": (118.7, -134.25, 1.595, 119.7, -133.75, 1.945),
    "R16": (135.25, -122.6, 1.595, 135.75, -121.6, 1.945),
    "R2": (145.15, -118.35, 1.595, 146.15, -117.85, 1.945),
    "R3": (145.5, -106.4, 1.595, 146.5, -105.9, 1.945),
    "R4": (115.15, -106.0, 1.595, 116.15, -105.5, 1.945),
    "R5": (112.0, -107.7, 1.595, 113.0, -107.2, 1.945),
    "R6": (126.0, -110.85, -0.435, 127.0, -110.35, -0.085),
    "R7": (126.0, -112.07, -0.435, 127.0, -111.57, -0.085),
    "R8": (140.55, -122.55, 1.595, 141.05, -121.55, 1.945),
    "R9": (130.35, -149.75, 1.595, 130.85, -148.75, 1.945),
    "SW1": (116.35, -111.85, 1.595, 122.75, -106.65, 2.395),
    "SW2": (149.8, -121.1, 1.595, 156.2, -115.9, 2.395),
    "U2": (110.6, -149.45, 1.595, 113.4, -146.55, 2.545),
    "U3": (111.15, -105.9, 1.595, 113.95, -103.0, 3.145),
}


def mesh(path, ref):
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
    result = dict(triangles=len(vertices)//3, bounds_mm=low + high)
    if ref in LOCAL:
        (x, y, angle), (a, b, c, d, e, f), expected, _ = LOCAL[ref]
        if angle == 180:
            a, b, d, e = -d, -e, -a, -b
        # A0 在 KiCad 10.0 导出坐标中的 F.Cu 安装面为 +1.595 mm。
        target = (x+a, -y+b, 1.595+c, x+d, -y+e, 1.595+f)
        err = max(abs(u-v) for u, v in zip(target, low + high))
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
        err = max(abs(u-v) for u, v in zip(STANDARD_BOUNDS[ref], low + high))
        result["bounds_error_mm"] = round(err, 7)
        if err > .001:
            raise ValueError(f"{ref} 标准模型板上包络偏差 {err:.6f} mm，请核对库版本、方向和位置")
    return result


def check_models(work, parts, env, cli, run, summary, log):
    models = bindings(work, parts, Path(env["KICAD10_3DMODEL_DIR"]))
    summary["models"] = models
    for ref, info in sorted(models.items()):
        name = ref + ".stl"
        run(cli, "pcb", "export", "stl", "--no-board-body", "--component-filter", ref,
            "--user-origin", "0x0mm", "-o", name, "s31.kicad_pcb")
        info.update(mesh(work / name, ref))
        (work / name).unlink()
    log(f"3D 通过，逐件读回 {len(models)} 个模型，含 {len(LOCAL)} 个项目包络和 3 个本地封装绑定")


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
        check_csv(work, ET.parse(work / "net.xml"))
        log("逐针表与实时 XML 一致，128 脚、GPIO37、U3、J6 均通过")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cli", nargs="?", help="kicad-cli 路径，默认从 PATH 查找")
    parser.add_argument("--kicad-cli", help="与位置参数二选一")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent, help="含 s31.kicad_pro 的目录")
    parser.add_argument("--share", type=Path, help="KiCad 数据目录，含 template、symbols、footprints 和 3dmodels")
    parser.add_argument("--output", type=Path, help="结果父目录，默认使用系统临时目录")
    parser.add_argument("--release", action="store_true", help="先逐项核对 A0-WIP 发行包 SHA256SUMS.txt")
    parser.add_argument("--zip", type=Path, help="直接核对 A0-WIP ZIP 的顶层目录、文件集合和内部清单")
    parser.add_argument("--sha256", type=Path, help="与 --zip 配套的外部 SHA256 文件")
    args = parser.parse_args()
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
                count = verify_zip_archive(args.zip, expected_release_files(), args.sha256)
                summary["zip_entries"] = count
                log(f"ZIP 级清单核对通过，共 {count} 个文件条目")
            with tempfile.TemporaryDirectory(dir=output, prefix="project-") as temp:
                verify(args, Path(temp), output, summary, log)
            code = int(bool(summary["issues"]))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError,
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
