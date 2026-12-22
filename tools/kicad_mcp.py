"""Project-local KiCad tools. No arguments starts a stdio MCP server."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT.parent / "KiCad" / "10.0" / "bin" / "kicad-cli.exe"
SETTINGS = ROOT.parent / "KiCad" / "settings"
server = FastMCP("esp32-kicad")


def project_base(project: str) -> Path:
    """Keep every schematic in a dedicated folder under the repository."""
    if not re.fullmatch(r"(hardware|examples)/[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project):
        raise ValueError("Use hardware/<name> or examples/<name>")
    folder = ROOT / project
    if folder.resolve() != folder or folder.is_reserved():
        raise ValueError("Invalid project directory")
    return folder / folder.name


def run_cli(*args: str | Path) -> str:
    if not CLI.is_file():
        raise FileNotFoundError(f"KiCad is missing at {CLI}")
    result = subprocess.run(
        [CLI, *args], cwd=ROOT, capture_output=True, encoding="utf-8",
        errors="replace", timeout=120, env={**os.environ, "KICAD_CONFIG_HOME": str(SETTINGS)},
    )
    if result.returncode:
        raise RuntimeError(f"KiCad error {result.returncode}: {result.stderr or result.stdout}")
    return result.stdout.strip()


@server.tool()
def version() -> str:
    """Identify the workspace's KiCad executable and version."""
    return f"{CLI}  {run_cli('version')}"


@server.tool()
def create(project: str, schematic: str) -> str:
    """Create a new editable KiCad project after KiCad parses its native schematic.

    Use examples/<name> or hardware/<name>. Never replaces an existing directory.
    """
    base = project_base(project)
    if base.parent.exists():
        raise FileExistsError(base.parent)
    if not schematic.lstrip().startswith("(kicad_sch"):
        raise ValueError("Expected a native KiCad schematic")
    base.parent.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=base.parent.parent) as tmp:
        stage = Path(tmp)
        sch = stage / base.with_suffix(".kicad_sch").name
        sch.write_text(schematic, encoding="utf-8", newline="\n")
        pro = sch.with_suffix(".kicad_pro")
        meta = {"meta": {"filename": pro.name, "version": 1}}
        pro.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
        with TemporaryDirectory(dir=stage) as check:
            net = Path(check) / "check.xml"
            run_cli("sch", "export", "netlist", "--format", "kicadxml", "-o", net, sch)
            if not net.is_file() or not net.stat().st_size:
                raise ValueError("No netlist was produced")
        stage.rename(base.parent)
    return str(base.with_suffix(".kicad_pro"))


def review_paths(project: str) -> tuple[Path, Path]:
    base = project_base(project)
    sch = base.with_suffix(".kicad_sch")
    if not sch.is_file() or sch.resolve() != sch:
        raise FileNotFoundError(sch)
    out = ROOT / "build" / project
    if out.resolve() != out:
        raise ValueError("Invalid build directory")
    out.mkdir(parents=True, exist_ok=True)
    return sch, out


@server.tool()
def check(project: str) -> str:
    """Run schematic ERC and export XML netlist and SVG preview to build/."""
    sch, out = review_paths(project)
    erc = out / "erc.json"
    run_cli("sch", "erc", "--format", "json", "-o", erc, sch)
    run_cli("sch", "export", "netlist", "--format", "kicadxml", "-o", out / "netlist.xml", sch)
    run_cli("sch", "export", "svg", "-o", out, sch)
    return f"{out}\n{erc.read_text(encoding='utf-8')}"


def drc(board: Path, out: Path, *, save: bool = False) -> str:
    report = out / "drc.json"
    run_cli("pcb", "drc", "--format", "json", "--schematic-parity", "--refill-zones",
            *(["--save-board"] if save else []), "-o", report, board)
    return report.read_text(encoding="utf-8")


@server.tool()
def add_board(project: str, board: str) -> str:
    """Fill zones and check a new native PCB against its schematic before adding it."""
    sch, out = review_paths(project)
    dest = sch.with_suffix(".kicad_pcb")
    if dest.exists():
        raise FileExistsError(dest)
    if not board.lstrip().startswith("(kicad_pcb"):
        raise ValueError("Expected a native KiCad PCB")
    with TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        for source in (sch, sch.with_suffix(".kicad_pro")):
            shutil.copyfile(source, stage / source.name)
        # The candidate lives in build/, but its local libraries stay with the project.
        for name in ("sym-lib-table", "fp-lib-table"):
            table = sch.parent / name
            if table.is_file() and table.resolve() == table:
                content = table.read_text(encoding="utf-8")
                (stage / name).write_text(
                    content.replace("${KIPRJMOD}", sch.parent.as_posix()), encoding="utf-8"
                )
        candidate = stage / dest.name
        candidate.write_text(board, encoding="utf-8", newline="\n")
        report = drc(candidate, out, save=True)
        result = json.loads(report)
        if (result["unconnected_items"] or result["schematic_parity"] or
                any(v["severity"] == "error" for v in result["violations"])):
            raise ValueError(f"PCB did not pass KiCad checks. See {out / 'drc.json'}")
        with dest.open("xb") as stream:
            stream.write(candidate.read_bytes())
    return f"{dest}\n{report}"


@server.tool()
def check_board(project: str) -> str:
    """Check connectivity, copper zones, design rules and schematic parity without saving."""
    sch, out = review_paths(project)
    board = sch.with_suffix(".kicad_pcb")
    if not board.is_file() or board.resolve() != board:
        raise FileNotFoundError(board)
    return drc(board, out)


async def call(tool: str, arguments: dict) -> str:
    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve())])
    async with stdio_client(params) as io, ClientSession(*io) as session:
        await session.initialize()
        if tool == "list":
            return ", ".join(t.name for t in (await session.list_tools()).tools)
        result = await session.call_tool(tool, arguments)
        text = "\n".join(item.text for item in result.content if item.type == "text")
        if result.isError:
            raise RuntimeError(text)
        return text


if __name__ == "__main__":
    if len(sys.argv) == 1:
        server.run(transport="stdio")
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        commands = parser.add_subparsers(dest="tool", required=True)
        commands.add_parser("list")
        commands.add_parser("version")
        commands.add_parser("check").add_argument("project")
        commands.add_parser("check_board").add_argument("project")
        board_cmd = commands.add_parser("add_board")
        board_cmd.add_argument("project")
        board_cmd.add_argument("board", type=lambda p: Path(p).read_text(encoding="utf-8"))
        create_cmd = commands.add_parser("create")
        create_cmd.add_argument("project")
        create_cmd.add_argument("schematic", type=lambda p: Path(p).read_text(encoding="utf-8"))
        options = vars(parser.parse_args())
        print(asyncio.run(call(options.pop("tool"), options)))
