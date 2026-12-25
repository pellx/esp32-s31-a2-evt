"""Check KiCad's XML export against the intended pin groups, including NCs.

kicad-cli sch export netlist --format kicadxml -o s31.xml s31.kicad_sch
python check_nets.py s31.xml
"""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict

EXPECTED = '''
+3V3 C1.1 C2.1 C24.1 C31.1 J12.1 J13.1 J7.1 J8.1 R1.1 R16.1 R2.1 R33.1 R34.1 R40.1 R5.1 U1.2 U2.2 U50.7
+3V3_AUD C15.1 C16.1 C33.1 R42.1 U4.6 U7.2
+3V3_SD_LCD C13.1 C14.1 C17.1 C18.1 C19.1 C32.1 J10.1 J4.4 J6.1 J9.10 J9.9 R10.1 R11.1 R12.1 R13.1 R14.1 R17.1 R18.1 R25.1 R28.1 R29.1 R41.1 R9.1 U6.2
+5V C10.1 C30.1 C4.1 C5.1 C6.1 C7.1 C8.1 C9.1 J2.1 U2.3 U3.5 U6.3 U7.3
AMP_EN R15.1 U1.11 U4.1
BL_D Q1.3 R21.2 R22.2 R23.2 R24.2
BL_G Q1.1 R19.2 R20.1
BOOT R2.2 SW2.1 U1.27
CD_SW J4.9 R26.2
CH_RX U5.3 U50.4
CH_TX U5.2 U50.5
CH_V3 C22.1 U5.4
EN C3.1 R1.2 SW1.1 U1.3
GND C1.2 C10.2 C11.2 C12.2 C13.2 C14.2 C15.2 C16.2 C17.2 C18.2 C19.2 C2.2 C20.2 C21.2 C22.2 C23.2 C24.2 C3.2 C30.2 C31.2 C32.2 C33.2 C4.2 C5.2 C6.2 C7.2 C8.2 C9.2 D1.2 D2.2 J1.3 J10.6 J11.A1 J11.A12 J11.B1 J11.B12 J11.SH J12.2 J13.2 J2.2 J3.4 J3.SH J4.10 J4.6 J4.SH J6.14 J7.14 J8.16 J9.1 J9.8 Q1.2 R15.2 R20.2 R30.2 R31.2 R4.2 R40.2 R41.2 R42.2 SW1.2 SW2.2 U1.1 U1.40 U1.41 U2.1 U3.2 U4.7 U4.9 U5.1 U50.2 U6.1 U7.1
HOST_5V C11.1 C12.1 D1.5 J3.1 U3.1
I2S_BCK U1.9 U4.3
I2S_DO U1.8 U4.4
I2S_WS U1.10 U4.2
IO10 J10.5 J6.6 R28.2 U1.44
IO11 J10.4 J6.7 U1.45
IO12 J7.2 U1.46
IO13 J7.3 U1.47
IO14 J7.4 U1.48
IO15 J13.3 J7.5 U1.49
IO16 J13.4 J7.6 U1.50
IO17 J13.5 J7.7 U1.51
IO18 J7.8 U1.52
IO19 J7.9 U1.53
IO2 J6.2 R19.1 U1.4
IO20 J6.8 J9.3 R27.2
IO21 J6.9 J9.6 U1.16
IO22 J6.10 J9.7 U1.17
IO23 J6.11 J9.5 R25.2 U1.18
IO24 J6.12 J9.4 U1.19
IO25 J6.13 J9.2 R29.2 U1.20
IO3 J6.3 U1.5
IO33 J8.2 U1.13
IO34 J8.3 U1.14
IO42 J8.4 U1.28
IO43 J8.5 U1.29
IO44 J8.6 U1.30
IO45 J8.7 U1.31
IO46 J8.8 U1.32
IO47 J8.9 U1.33
IO48 J7.10 U1.56
IO49 J7.11 U1.57
IO50 J7.12 U1.58
IO51 J7.13 U1.59
IO52 J8.10 U1.60
IO53 J8.11 U1.61
IO54 J8.12 U1.34
IO55 J8.13 U1.35
IO56 J8.14 U1.38
IO57 J8.15 U1.39
IO8 J10.3 J6.4 R18.2 U1.42
IO9 J10.2 J6.5 R17.2 U1.43
JTAG_SEL R16.2 U1.22
K1 J9.11 R21.1
K2 J9.12 R22.1
K3 J9.13 R23.1
K4 J9.14 R24.1
LCD_CK0 R27.1 U1.15
PHY_D+ R7.1 U1.55
PHY_D- R6.1 U1.54
PROG_CC1 J11.A5 R30.1
PROG_CC2 J11.B5 R31.1
PROG_D+ D2.3 D2.4 J11.A6 J11.B6 U5.5
PROG_D- D2.1 D2.6 J11.A7 J11.B7 U5.6
PROG_TX R32.1 U50.8
PROG_VBUS C20.1 C21.1 C23.1 D2.5 J11.A4 J11.A9 J11.B4 J11.B9 U5.16 U50.3 U50.6
SD_CD_N R14.2 R26.1 U1.23
SD_CK0 R8.1 U1.24
SD_CLK J4.5 R8.2
SD_CMD J4.3 R13.2 U1.25
SD_D0 J4.7 R9.2 U1.12
SD_D1 J4.8 R10.2
SD_D2 J4.1 R11.2
SD_D3 J4.2 R12.2
SPK+ J5.1 U4.8
SPK- J5.2 U4.5
TX0 R3.1 U1.37
UART_RX J1.2 R32.2 R33.2 U1.36
UART_TX J1.1 R3.2 R34.2 U50.1
USB_D+ D1.3 D1.4 J3.3 R7.2
USB_D- D1.1 D1.6 J3.2 R6.2
USB_EN R4.1 U1.6 U3.4
USB_OC_N R5.2 U1.7 U3.3
'''
NC = set('U1.21 U1.26 J9.15 J9.16 J9.17 J9.18 J11.A8 J11.B8 U5.7 U5.8 U5.9 U5.10 U5.11 U5.12 U5.13 U5.14 U5.15'.split())


def check(filename):
    actual = defaultdict(set)
    tree = ET.parse(filename)
    nc = set()
    for node in tree.findall('nets/net'):
        name = node.get('name').lstrip('/')
        endpoints = {p.get('ref')+'.'+p.get('pin') for p in node.findall('node')}
        if name.startswith('unconnected-'):
            assert len(endpoints) == 1, (name, endpoints)
            nc.update(endpoints)
        else:
            actual[name].update(endpoints)
    assert nc == NC, ('NC', nc ^ NC)
    expected = {n: set(pins) for n, *pins in (s.split() for s in EXPECTED.strip().splitlines())}
    assert sorted(actual) == sorted(expected), set(actual) ^ set(expected)
    for net, pins in expected.items():
        assert actual[net] == pins, (net, actual[net] ^ pins)
    components = {p.get('ref'): p for p in tree.findall('components/comp')}
    assert set(components) == {x.split('.')[0] for k in expected.values() for x in k}
    assert components['U1'].findtext('value') == 'ESP32-S31-WROOM-1-N16R16V'
    assert components['J4'].findtext('value') == '104031-0811'
    assert components['R3'].findtext('value') == '0R'
    for ref, value in dict(U2="AMS1117-3.3", U6="AMS1117-3.3", U7="AMS1117-3.3",
                           J11="USB4105-GF-A", U50="TXU0202DCUR", U5="CH340C", D2="USBLC6-2SC6",
                           R30="5k1", R31="5k1", R32="1k", R33="10k", R34="10k",
                           R40="301R", R41="301R", R42="301R", Q1="AO3400A", R17="4k7", R18="4k7", R19="1k", R20="10k",
                           R25="10k", R26="1k", R27="22R", R28="10k", R29="10k").items():
        assert components[ref].findtext("value") == value, ref
    for ref, count in (("J9", 18), ("J10", 6)):
        assert components[ref].findtext("footprint") == (
            f"Connector_FFC-FPC:Hirose_FH12-{count}S-0.5SH_1x{count:02d}-1MP_P0.50mm_Horizontal")
    for ref, part in components.items():
        fp = part.findtext('footprint')
        assert fp, ref
        if ref in {"R21", "R22", "R23", "R24"}:
            assert fp == "Resistor_SMD:R_0805_2012Metric" and part.findtext("value") == "150R", ref
        elif ref.startswith('R') or part.findtext('value').startswith('100n'):
            assert '0402_1005Metric' in fp, ref
    print(len(components), 'components,', len(actual), 'nets,',
          sum(map(len, actual.values())), 'endpoints,', len(nc), 'NCs OK')


if __name__ == '__main__':
    check(Path(sys.argv[1]))
