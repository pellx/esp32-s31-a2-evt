"""Verify the seven connected nets of this example against a KiCad XML export."""
from pathlib import Path
from xml.etree import ElementTree as ET
import sys


EXPECTED = {
    "+3V3": "U1.2 J1.1 C1.1 C2.1 R1.1 R2.1",
    "GND": "U1.1 U1.40 U1.41 J1.2 J2.3 C1.2 C2.2 C3.2 SW1.1 SW2.1",
    "EN": "U1.3 R1.2 C3.1 SW1.2",
    "GPIO0": "U1.27 R2.2 SW2.2",
    "U0TXD": "U1.37 R3.1",
    "TX_TO_RX": "R3.2 J2.1",
    "U0RXD": "U1.36 J2.2",
}


def check(path):
    xml = ET.parse(path)
    got = {}
    for net in xml.findall("./nets/net"):
        nodes = {f"{n.get('ref')}.{n.get('pin')}" for n in net.findall("node")}
        name = net.get("name").removeprefix("/")
        if name.startswith("unconnected-") and len(nodes) == 1:
            continue
        got[name] = nodes
    errors = []
    for name in sorted(set(EXPECTED) | set(got)):
        expected = set(EXPECTED.get(name, "").split())
        found = got.get(name, set())
        if found != expected:
            errors.append(f"{name}: missing {sorted(expected-found)}, unexpected {sorted(found-expected)}")
    if errors:
        raise SystemExit("\n".join(errors))
    print(f"Verified {len(got)} nets and {sum(map(len, got.values()))} pin connections.")


if __name__ == "__main__":
    default = Path(__file__).resolve().parents[2] / "build/examples/esp32s3_uart/netlist.xml"
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
