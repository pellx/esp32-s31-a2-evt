#!/usr/bin/env python3
"""离线复核 S31 A0。需要 Python 3.9+、KiCad 10.0 和标准符号、封装库。

    python verify_bundle.py "/path/to/kicad-cli"
    python verify_bundle.py --kicad-cli kicad-cli --root . --output checks

默认在脚本所在目录查找 s31.kicad_pro。仅运行可信包内的三个配套脚本。
每次新建结果目录，保留日志、摘要和 ERC/DRC JSON，自动清理临时副本。
退出码 0 通过，1 存在差异或违规，2 缺件或运行失败。只核对项目模型文件存在性，
未检查三维几何、标准 3D 库、制造文件及实物。
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime

FILES = """s31.kicad_pro s31.kicad_sch s31.kicad_pcb s31.kicad_dru
sym-lib-table fp-lib-table S31.kicad_sym check_module.py check_nets.py pin_table.py pins.csv
S31.pretty/ESP32-S31-WROOM-1.kicad_mod S31.pretty/USB_A_67643_Edge.kicad_mod""".split()
DEFAULT_IGNORED = {
    "erc": {"single_global_label", "four_way_junction", "simulation_model_issue", "footprint_filter"},
    "drc": {"missing_courtyard", "track_not_centered_on_via", "tuning_profile_track_geometries",
            "footprint_filters_mismatch", "footprint_type_mismatch"},
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def prepare(root, work, summary):
    files = set(FILES)
    pcb = (root / "s31.kicad_pcb").read_text(encoding="utf-8-sig")
    for fp in re.findall(r'\(footprint\s+"S31:([^"]+)"', pcb):
        if "/" in fp or "\\" in fp or ":" in fp:
            raise ValueError(f"不支持的本地封装路径 {fp}")
        files.add(f"S31.pretty/{fp}.kicad_mod")
    for model in re.findall(r'\(model\s+"([^"]+)"', pcb):
        if model.startswith("$" + "{KICAD10_3DMODEL_DIR}/"):
            continue
        match = re.fullmatch(r'\$\{KIPRJMOD\}/(3dmodels/[\w.-]+\.(?:step|stp|wrl))', model, re.I)
        if not match:
            raise ValueError(f"非便携或未知模型路径 {model}")
        files.add(match[1])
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
    for key, subdir in (("KICAD10_SYMBOL_DIR", "symbols"), ("KICAD10_FOOTPRINT_DIR", "footprints")):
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


def inspect_report(path, kind):
    data = read_json(path)
    if not {"error", "warning"}.issubset(data["included_severities"]):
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
        # 包内若附常用命名的 KiCad JSON，比较计数、严重性与忽略项。
        found = False
        for folder in (root, root / "reports", root / "logs"):
            for name in (kind, kind + "-s31", "s31-" + kind, "s31_" + kind):
                saved = folder / (name + ".json")
                if saved.is_file():
                    found = True
                    log(f"对照随包报告 {saved.relative_to(root)}")
                    if inspect_report(saved, kind) != result:
                        issues.append(f"{saved.name} 与本次检查统计不符")
        if not found:
            log(f"未附可对照的 {kind.upper()} JSON，采用本次实跑报告")

    run(cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", "net.xml", "s31.kicad_sch")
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cli", nargs="?", help="kicad-cli 路径，默认从 PATH 查找")
    parser.add_argument("--kicad-cli", help="与位置参数二选一")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent, help="含 s31.kicad_pro 的目录")
    parser.add_argument("--share", type=Path, help="KiCad 数据目录，含 template、symbols 和 footprints")
    parser.add_argument("--output", type=Path, help="结果父目录，默认使用系统临时目录")
    args = parser.parse_args()
    if args.cli and args.kicad_cli:
        parser.error("请只传一次 kicad-cli")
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
            with tempfile.TemporaryDirectory(dir=output, prefix="project-") as temp:
                verify(args, Path(temp), output, summary, log)
            code = int(bool(summary["issues"]))
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError,
                csv.Error, ET.ParseError) as exc:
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
    sys.exit(main())
