"""Validate the current S31 XML netlist and the revised power/interface contract."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

INTERFACES = {
    "J12": {"1": "/+3V3_EXT", "2": "GND"},
    "J13": {"1": "+3V3", "2": "GND", "3": "/IO15", "4": "/IO16", "5": "/IO17"},
}


def check(filename):
    tree = ET.parse(filename)
    actual = defaultdict(set)
    nc = set()
    for node in tree.findall("nets/net"):
        name = node.get("name")
        endpoints = {p.get("ref") + "." + p.get("pin") for p in node.findall("node")}
        if name.startswith("unconnected-"):
            assert len(endpoints) == 1, (name, endpoints)
            nc.update(endpoints)
        else:
            actual[name.lstrip("/")].update(endpoints)

    components = {p.get("ref"): p for p in tree.findall("components/comp")}
    assert components["U1"].findtext("value") == "ESP32-S31-WROOM-1-N16R16V"
    assert "U6" not in components and "U7" not in components
    for ref, value in {
        "U2": "MP1584EN-LF-Z", "U8": "TPS22910AYZVT", "J4": "104031-0811",
        "J11": "USB4105-GF-A", "U50": "TXU0202DCUR", "U5": "CH340C",
        "D1": "USBLC6-2SC6", "D2": "USBLC6-2SC6", "R3": "0R",
    }.items():
        assert components[ref].findtext("value") == value, (ref, components[ref].findtext("value"))

    for ref, pins in INTERFACES.items():
        for pin, net in pins.items():
            assert f"{ref}.{pin}" in actual[net.lstrip("/")], (ref, pin, net, actual.get(net.lstrip("/")))
    for rail in ("+3V3", "+5V", "GND", "+3V3_EXT"):
        assert rail in actual, rail

    assert len(components) == 105, len(components)
    # KiCad XML contains 95 named nets plus 17 explicit unconnected nets.
    # Keep both counts visible so NC markers are not mistaken for signal nets.
    assert len(actual) == 95, len(actual)
    assert len(tree.findall("nets/net")) == 112, len(tree.findall("nets/net"))
    assert len(nc) == 17, len(nc)
    print(f"{len(components)} components, {len(actual)} named nets / {len(tree.findall('nets/net'))} XML nets, {sum(map(len, actual.values()))} endpoints, {len(nc)} NCs OK")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
