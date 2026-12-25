"""Read-only USB routing regression check for the S31 A2-EVT two-layer PCB.

KiCad 10 python.exe -B usb_check.py path/to/s31.kicad_pcb
Lengths are planar trace centerlines, excluding via barrels and resistor bodies.
The A2 regression baselines are D- 21.557291 mm and D+ 22.112338 mm,
with a pair-length difference ceiling of 0.556 mm. These are regression
limits for this PCB, not USB 90-ohm impedance or eye-diagram compliance.
Exit 0 for pass, 1 for failed checks, 2 for input errors.
"""

import argparse
from collections import defaultdict
import math
from pathlib import Path

import pcbnew as k


LAYERS = (k.F_Cu, k.B_Cu)
# Polarity, module pin, resistor, ESD pins in route order, socket pin, via Y, GND Y.
PAIRS = (
    ("-", "54", "R6", "1", "6", "2", 110.60, 109.70),
    ("+", "55", "R7", "3", "4", "3", 111.82, 112.72),
)


def point(pos, layer):
    return pos.x, pos.y, layer


def pad_id(pad):
    return pad.GetParentFootprint().GetReference() + "." + pad.GetNumber()


def ordered_path(tracks, pads):
    """Walk one unbranched trace. D1 pads may lie inside a long segment."""
    edges = defaultdict(list)
    for index, item in enumerate(tracks):
        if isinstance(item, k.PCB_VIA):
            a, b = (point(item.GetPosition(), layer) for layer in LAYERS)
        else:
            a = point(item.GetStart(), item.GetLayer())
            b = point(item.GetEnd(), item.GetLayer())
        edges[a].append((index, b))
        edges[b].append((index, a))
    ends = [v for v, links in edges.items() if len(links) == 1]
    if len(ends) != 2 or any(len(links) > 2 for links in edges.values()):
        return False

    def on_pad(node, pad):
        x, y, layer = node
        return pad.IsOnLayer(layer) and pad.HitTest(k.VECTOR2I(x, y))

    start = [v for v in ends if on_pad(v, pads[0])]
    if len(start) != 1:
        return False
    here = start[0]
    used = set()
    hits = []
    while len(used) < len(tracks):
        next_edges = [(i, v) for i, v in edges[here] if i not in used]
        if len(next_edges) != 1:
            return False
        i, dest = next_edges[0]
        used.add(i)
        track = tracks[i]
        if not isinstance(track, k.PCB_VIA):
            # Sort multiple pad hits in the direction of traversal.
            along = []
            for j, pad in enumerate(pads[1:-1]):
                pos = pad.GetPosition()
                if pad.IsOnLayer(here[2]) and track.HitTest(pos):
                    along.append((math.hypot(pos.x - here[0], pos.y - here[1]), j))
            for _, j in sorted(along):
                if not hits or hits[-1] != j:
                    hits.append(j)
        here = dest
    return on_pad(here, pads[-1]) and hits == list(range(len(pads) - 2))


def check(board, max_length, max_skew):
    conn = board.GetConnectivity()
    routes = defaultdict(list)
    terminals = defaultdict(list)
    failures = []
    lengths = []
    for item in board.GetTracks():
        routes[item.GetNetname()].append(item)
    for pad in board.GetPads():
        ref = pad.GetParentFootprint().GetReference()
        terminals[ref + "." + pad.GetNumber()].append(pad)

    def require(ok, message):
        if not ok:
            failures.append(message)

    def check_run(net, names):
        tracks = routes[net]
        vias = [t for t in tracks if isinstance(t, k.PCB_VIA)]
        length = sum(t.GetLength() for t in tracks if not isinstance(t, k.PCB_VIA)) / 1e6
        print(f"  {net}  {' -> '.join(names)}  {length:.6f} mm  vias={len(vias)}")
        actual = sorted(n for n, ps in terminals.items() for p in ps if p.GetNetname() == net)
        require(actual == sorted(names), f"{net} unexpected pad list: {actual}")
        if any(len(terminals[n]) != 1 for n in names):
            failures.append(f"{net} missing or duplicate pad in {names}")
            return length, vias
        pads = [terminals[n][0] for n in names]
        for name, pad in zip(names, pads):
            require(pad.GetNetname() == net, f"{name} expected {net}, got {pad.GetNetname()}")
        connected = {i.m_Uuid.AsString() for i in conn.GetConnectedItems(pads[0])}
        require(all(i.m_Uuid.AsString() in connected for i in pads + tracks),
                f"{net} disconnected pad or copper")
        require(ordered_path(tracks, pads), f"{net} broken, branched or out-of-order path")
        return length, vias

    def via_at(net, vias, y):
        x = 128.42 if net == 'GND' and y == 109.70 else 128.65
        matches = [v for v in vias if isinstance(v, k.PCB_VIA)
                   and point(v.GetPosition(), 0) == (round(x * 1_000_000), round(y * 1_000_000), 0)]
        connected = {pad_id(p) for p in conn.GetConnectedItems(matches[0]) if isinstance(p, k.PAD)} if len(matches) == 1 else set()
        ground_ok = net != "GND" or {"J3.4", "U1.41"}.issubset(connected)
        ok = len(matches) == 1 and all(
            matches[0].IsOnLayer(layer) and conn.IsConnectedOnLayer(matches[0], layer)
            for layer in LAYERS
        ) and ground_ok
        print(f"  {net} via ({x:.2f}, {y:.2f}) mm  {'OK' if ok else 'FAIL'}")
        require(ok, f"{net} via at ({x:.2f}, {y:.2f}) missing, duplicated or not connected on both layers")

    for sign, pin, r, first, second, socket, sig_y, gnd_y in PAIRS:
        phy = "/PHY_D" + sign
        a, av = check_run(phy, ["U1." + pin, r + ".1"])
        b, bv = check_run("/USB_D" + sign, [r + ".2", "D1." + first, "D1." + second, "J3." + socket])
        total = a + b
        lengths.append(total)
        print(f"D{sign} total={total:.6f} mm  vias={len(av) + len(bv)}")
        require(0 < total <= max_length, f"D{sign} length outside (0, {max_length}] mm")
        require(len(av) == 1 and not bv, f"D{sign} expected one PHY via and zero socket-side vias")
        via_at(phy, av, sig_y)
        via_at("GND", routes["GND"], gnd_y)

    skew = abs(lengths[0] - lengths[1])
    print(f"Delta={skew:.6f} mm  limits: delta<={max_skew} mm, each<={max_length} mm")
    require(skew <= max_skew, "length mismatch exceeds regression limit")
    for failure in failures:
        print("FAIL:", failure)
    print(f"FAIL ({len(failures)} checks)" if failures else "PASS")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("pcb", type=Path)
    parser.add_argument("--max-length-mm", type=float, default=22.113)
    parser.add_argument("--max-skew-mm", type=float, default=0.556)
    args = parser.parse_args()
    if not args.pcb.is_file() or args.pcb.suffix.lower() != ".kicad_pcb":
        parser.error("expected an existing .kicad_pcb file")
    if not all(math.isfinite(x) and x >= 0 for x in (args.max_length_mm, args.max_skew_mm)):
        parser.error("limits must be finite and nonnegative")
    try:
        board = k.LoadBoard(str(args.pcb.resolve()))
    except (OSError, RuntimeError) as exc:
        parser.error(str(exc))
    if not board:
        parser.error("could not load PCB")
    print(f"KiCad {k.GetBuildVersion()}  {args.pcb}")
    return check(board, args.max_length_mm, args.max_skew_mm)


if __name__ == "__main__":
    raise SystemExit(main())
