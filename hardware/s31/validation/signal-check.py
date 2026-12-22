"""Read-only S31 two-layer USB geometry audit. Use KiCad 10 Python -B.

Example: python -B signal-check.py s31.kicad_pcb --step-mm 0.01 --json
Only saved GND zone fills are sampled. No changes, zone refill or DRC.
A hit is not proof of continuous ground, electrical performance or compliance.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys

import pcbnew as k

F, B = k.F_Cu, k.B_Cu
LAYER = {F: "F.Cu", B: "B.Cu"}
OTHER = {F: B, B: F}
NM = 1_000_000
# Each path has two endpoints and optionally inline protection pads.
PATHS = {
    "/PHY_D-": ("U1.54", "R6.1"),
    "/PHY_D+": ("U1.55", "R7.1"),
    "/USB_D-": ("R6.2", "J3.2", "D1.1", "D1.6"),
    "/USB_D+": ("R7.2", "J3.3", "D1.3", "D1.4"),
}
RETURNS = [(128.42, 109.70), (128.65, 112.72), (120.63, 115.12),
           (118.85, 112.55), (117.20, 112.55), (116.60, 117.15)]


def xy(p):
    return p.x, p.y


def mm(p):
    return [round(n / NM, 6) for n in p[:2]]


def pad_id(pad):
    return pad.GetParentFootprint().GetReference() + "." + pad.GetNumber()


def load_fills(board):
    if board.GetCopperLayerCount() != 2:
        raise ValueError("This audit requires a two-layer board")
    fills = {F: [], B: []}
    for z in board.Zones():
        if z.GetIsRuleArea() or z.GetNetname() != "GND":
            continue
        for layer in fills:
            if layer in z.GetLayerSet().Seq():
                if z.NeedRefill():
                    raise ValueError("GND zone needs refill on " + LAYER[layer])
                if not z.IsFilled() or not z.HasFilledPolysForLayer(layer):
                    raise ValueError("Unfilled GND zone on " + LAYER[layer])
                fills[layer].append(z)
    if not all(fills.values()):
        raise ValueError("Saved GND fills required on both sides")
    return fills


def chain(board, name, pins):
    """Simple endpoint graph in integer nm. A via joins coincident F/B nodes."""
    pads = {pad_id(p): p for p in board.GetPads() if p.GetNetname() == name}
    if set(pads) != set(pins):
        raise ValueError(f"{name} expected {pins}, saw {sorted(pads)}")
    graph = defaultdict(list)
    count = 0
    for t in board.GetTracks():
        if t.GetNetname() != name:
            continue
        if isinstance(t, k.PCB_ARC):
            raise ValueError(name + " has an unsupported arc")
        if isinstance(t, k.PCB_VIA):
            a = (*xy(t.GetPosition()), t.TopLayer())
            b = (*xy(t.GetPosition()), t.BottomLayer())
            if {a[2], b[2]} != {F, B}:
                raise ValueError(name + " has a non-through via")
            width = None
        else:
            a = (*xy(t.GetStart()), t.GetLayer())
            b = (*xy(t.GetEnd()), t.GetLayer())
            width = t.GetWidth()
            if a == b or width <= 0:
                raise ValueError(name + " has a degenerate track")
        graph[a].append((count, b, width))
        graph[b].append((count, a, width))
        count += 1
    ends = [a for a in graph if len(graph[a]) == 1]
    if len(ends) != 2 or any(len(v) > 2 for v in graph.values()):
        raise ValueError(name + " missing, branched or disconnected")
    ordered = []
    for pin in pins[:2]:
        pad = pads[pin]
        match = [a for a in ends if a[:2] == xy(pad.GetPosition()) and pad.IsOnLayer(a[2])]
        if len(match) != 1:
            raise ValueError(name + " requires endpoint at pad center " + pin)
        ordered.append(match[0])
    node, end = ordered
    used, edges, vias = set(), [], []
    while node != end:
        choices = [e for e in graph[node] if e[0] not in used]
        if len(choices) != 1:
            raise ValueError(name + " ambiguous path")
        idx, nxt, width = choices[0]
        used.add(idx)
        if width is None:
            vias.append(mm(node))
        else:
            edges.append((node, nxt, width))
        node = nxt
    if len(used) != count:
        raise ValueError(name + " has extra tracks")
    connected = {pad_id(p) for p in board.GetConnectivity().GetConnectedItems(pads[pins[0]])
                 if isinstance(p, k.PAD)}
    if not set(pins[1:]).issubset(connected):
        raise ValueError(name + " disconnected pads")
    return edges, vias


def summary(rows):
    keys = ("length_mm", "center_mm", "three_mm")
    d = {key: math.fsum(row[key] for row in rows) for key in keys}
    for mode in ("center", "three"):
        d[mode + "_pct"] = 100 * d[mode + "_mm"] / d["length_mm"]
    d["max_gap_mm"] = max(row["max_gap_mm"] for row in rows)
    return d


def measure(edges, fills, step):
    # Gaps continue through bends, but restart on layer and net changes.
    rows, gaps = {}, []
    active = None
    for a, b, width in edges:
        layer = a[2]
        side = LAYER[layer]
        ref = OTHER[layer]
        row = rows.setdefault(side, dict(length_mm=0., center_mm=0., three_mm=0.,
                                         max_gap_mm=0.))
        dx, dy = b[0] - a[0], b[1] - a[1]
        dist = math.hypot(dx, dy)
        n = math.ceil(dist / NM / step)
        delta = dist / NM / n
        sx, sy = width * dy / (2 * dist), -width * dx / (2 * dist)

        def point(i):
            return a[0] + dx * i / n, a[1] + dy * i / n

        def hit(x, y):
            p = k.VECTOR2I(round(x), round(y))
            return any(z.HitTestFilledArea(ref, p) for z in fills[ref])

        center = three = 0
        for i in range(n):
            x, y = point(i + 0.5)
            if hit(x, y):
                center += 1
                three += int(hit(x + sx, y + sy) and hit(x - sx, y - sy))
                active = None
            else:
                if active is None or active["signal"] != side:
                    active = dict(signal=side, ground=LAYER[ref],
                                  start_mm=mm(point(i)), length_mm=0.)
                    gaps.append(active)
                active["end_mm"] = mm(point(i + 1))
                active["length_mm"] += delta
                row["max_gap_mm"] = max(row["max_gap_mm"], active["length_mm"])
        row["length_mm"] += dist / NM
        row["center_mm"] += delta * center
        row["three_mm"] += delta * three
    return dict(by_signal_layer={side: summary([r]) for side, r in rows.items()},
                total=summary(rows.values()), gaps=gaps)


def returns(board):
    conn = board.GetConnectivity()
    holes = defaultdict(list)
    for track in board.GetTracks():
        if isinstance(track, k.PCB_VIA) and track.GetNetname() == "GND":
            holes[tuple(mm(xy(track.GetPosition())))].append(track)
    duplicates = {pos: len(items) for pos, items in holes.items() if len(items) != 1}
    if duplicates:
        raise ValueError(f"Duplicate GND via coordinates: {duplicates}")
    result = []
    for pos in RETURNS:
        matches = holes.get(pos, [])
        t = matches[0] if len(matches) == 1 else None
        connected = {pad_id(x) for x in conn.GetConnectedItems(t) if isinstance(x, k.PAD)} if t is not None else set()
        sides = [LAYER[l] for l in LAYER if t is not None and conn.IsConnectedOnLayer(t, l)]
        result.append(dict(xy_mm=pos, found=t is not None, layers=sides,
                           to_J3_4="J3.4" in connected,
                           to_U1_41="U1.41" in connected))
    return result


def audit(path, step):
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    board = k.LoadBoard(str(path.resolve()))
    if not board:
        raise ValueError("Cannot load board")
    fills = load_fills(board)
    nets, totals = {}, {}
    for name, pins in PATHS.items():
        edges, vias = chain(board, name, pins)
        nets[name] = dict(measure(edges, fills, step), vias_mm=vias)
    for label in ("D-", "D+", "pair"):
        group = [v for n, v in nets.items() if label == "pair" or n.endswith(label)]
        layers = {}
        for side in LAYER.values():
            rows = [v["by_signal_layer"][side] for v in group if side in v["by_signal_layer"]]
            if rows:
                layers[side] = summary(rows)
        totals[label] = dict(by_signal_layer=layers, total=summary(layers.values()))
    checks = returns(board)
    if sha != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError("Input changed during audit")
    return dict(pcb=path.name, sha256=sha, kicad=k.GetBuildVersion(), step_mm=step,
                method="Opposite saved GND zones only, length-weighted midpoint and "
                       "midpoint plus both edges. Gaps reset per net/layer. No SI verdict.",
                nets=nets, totals=totals, ground_vias=checks)


def print_report(data):
    print(data["pcb"], data["sha256"], "step_mm", data["step_mm"])
    print(data["method"])
    print("path       signal->GND   length_mm   center_%   three_%   max_gap_mm")
    for name, v in {**data["nets"], **data["totals"]}.items():
        for layer, row in {**v["by_signal_layer"], "total": v["total"]}.items():
            label = {"F.Cu": "F.Cu->B.Cu", "B.Cu": "B.Cu->F.Cu"}.get(layer, layer)
            print(f"{name:10} {label:12} {row['length_mm']:10.6f} {row['center_pct']:10.4f}"
                  f" {row['three_pct']:9.4f} {row['max_gap_mm']:12.6f}")
        for gap in v.get("gaps", []):
            print("  gap", gap["signal"], gap["start_mm"], "->", gap["end_mm"],
                  round(gap["length_mm"], 6), "mm")
    for check in data["ground_vias"]:
        print("GND", check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pcb", type=Path)
    parser.add_argument("--step-mm", type=float, default=0.01)
    parser.add_argument("--json", action="store_true", help="Print JSON to stdout")
    args = parser.parse_args()
    if not 0.000001 <= args.step_mm <= 0.1:
        parser.error("step-mm must be between 0.000001 and 0.1")
    try:
        result = audit(args.pcb, args.step_mm)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(result, indent=2, allow_nan=False))
    else:
        print_report(result)
    if any(len(v["layers"]) != 2 or not v["to_J3_4"] or not v["to_U1_41"]
           for v in result["ground_vias"]):
        print("Expected S31 GND via missing or disconnected from J3.4/U1.41", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
