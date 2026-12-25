"""Verify module identity, pin order and top-view land coordinates against v0.5."""
from pathlib import Path
from collections import Counter
import re
ROOT = Path(__file__).resolve().parent
names = """GND 3V3 EN IO2 IO3 IO4 IO5 IO0 IO1 IO6 IO7 IO35 IO33 IO34
IO20 IO21 IO22 IO23 IO24 IO25 IO36 IO37 IO38 IO39 IO40 IO60
IO61 IO42 IO43 IO44 IO45 IO46 IO47 IO54 IO55 RX0 TX0 IO56 IO57 GND
GND IO8 IO9 IO10 IO11 IO12 IO13 IO14 IO15 IO16 IO17 IO18 IO19
DM DP IO48 IO49 IO50 IO51 IO52 IO53""".split()


def check():
    sym = (ROOT / 'S31.kicad_sym').read_text(encoding='utf8')
    fp = (ROOT / 'S31.pretty/ESP32-S31-WROOM-1.kicad_mod').read_text(encoding='utf8')
    sym = sym.split('\n\t(symbol "ESP32-S31-WROOM-1"', 1)[1].split('\n\t(symbol "', 1)[0]
    pins = re.findall(r'\(pin \w+ line.*?\(name "([^"]+)".*?\(number "(\d+)"', sym, re.S)
    assert sorted((int(n), p) for p, n in pins) == list(enumerate(names, 1))
    pads = re.findall(r'\(pad "(\d+)" smd rect\s+\(at ([-.\d]+) ([-.\d]+)\)\s+\(size ([.\d]+) ([.\d]+)\)', fp)
    assert Counter(int(p[0]) for p in pads) == Counter([*range(1, 62)] + [41]*8)
    for number, *xywh in pads:
        n = int(number)
        x, y, w, h = map(float, xywh)
        if n == 41:
            assert (w,h) == (.9,.9)
            continue
        if n < 15:
            expected = (-8.75, -5.26 + (n-1)*1.27, 1.5, .9)
        elif n <= 26:
            expected = (6.985 - (26-n)*1.27, 12.5, .9, 1.5)
        elif n <= 40:
            expected = (8.75, 11.25 - (n-27)*1.27, 1.5, .9)
        elif n <= 49:
            expected = (-4.3 + (49-n)*.8, -.14, .4, .8)
        elif n <= 55:
            expected = (-4.1, 4.86 - (55-n)*.8, .8, .4)
        else:
            expected = (1.1, 4.86 - (n-56)*.8, .8, .4)
        assert max(abs(a-b) for a,b in zip((x,y,w,h),expected)) < .0001, n
    ep = {(float(x),float(y)) for n,x,y,*_ in pads if n == '41'}
    assert ep == {(x,y) for x in (-2.9,-1.5,-.1) for y in (1.06,2.46,3.86)}
    assert all(f'({k} not_allowed)' in fp for k in ('tracks','vias','pads','copperpour','footprints'))
    print('U1 OK: 61 terminals, 69 lands incl. nine EP lands, antenna keepout')


if __name__ == '__main__':
    check()
