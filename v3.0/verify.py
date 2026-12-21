"""Check the isolated Rev C build. Run python verify.py (Python 3.10+).

A standard-library check of released data, not a replacement for EDA DRC.
"""
import csv
import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
FAB = ROOT / 'fab'
REPORT = ROOT / 'validation'
OMIT = set('TP1 X3 C51 C52'.split())


def load(name):
    return json.loads((REPORT / name).read_bytes())


def table(name):
    with (FAB / name).open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def check_files():
    entries = (ROOT / 'SHA256SUMS.txt').read_text(encoding='utf8').splitlines()
    assert len(entries) == len({row.split('  ', 1)[-1] for row in entries}) == 42
    for line in entries:
        digest, name = line.split('  ', 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    drc = load('pcb-drc.json')
    assert drc['state'] == 'passed' and not drc['violations']
    assert drc['failedItems'] == drc['totalCount'] == 0
    assert load('ratlines.json') == {'items': [], 'hasMore': False, 'total': 0}
    warnings = load('schematic-erc.json')
    assert [(x['type'], x['rule']) for x in warnings] == [('warn', 'ATTRMATCHCODE')]
    print('SHA-256 OK; saved PCB DRC clean, no ratlines; 1 ERC catalog warning group')


def check_assembly(pins):
    bom, cpl = table('BOM.csv'), table('CPL.csv')
    fitted = set()
    item_by_ref = {}
    for item in bom:
        names = item['Designator'].split(',')
        assert len(names) == len(set(names)) == int(item['Quantity'])
        assert not fitted.intersection(names)
        if names == ['U37']:
            assert item['Manufacturer Part'] == 'IB0505S-2W' and item['LCSC Part #'] == 'C20608846'
            assert item['Footprint'] == 'SIP_LZTEC_IB0505S-2W_P2.54'
        else:
            assert re.fullmatch(r'C\d+', item['LCSC Part #'])
        fitted.update(names)
        item_by_ref.update(dict.fromkeys(names, item))
    assert len(cpl) == len(fitted) == 92
    assert len(bom) == 34
    for filename, data in [('BOM', bom), ('CPL', cpl)]:
        smt = table(filename+'-SMT.csv')
        assert smt == [item for item in data if item['Designator'] not in {'CN7', 'U37'}]
        assert len(smt) == (32 if filename == 'BOM' else 90)
    assert item_by_ref['C60']['Comment'] == '10uF'
    for r in ['C31', 'C59', 'C61']:
        assert item_by_ref[r]['Comment'] == '4.7uF' and item_by_ref[r]['LCSC Part #'] == 'C19666'
    for r, code in {'U5':'C529355', 'U39':'C2149796', 'R59':'C4190', 'U17':'C82942',
                    'U22':'C82942', 'U32':'C12500', 'U33':'C12500', 'D13':'C668931',
                    'D14':'C668931', 'D15':'C668931'}.items():
        assert item_by_ref[r]['LCSC Part #'] == code, r
    for i in range(55, 60):
        r = 'R'+str(i)
        assert item_by_ref[r]['Comment'] == ('2.2K' if i == 59 else '470R')
        assert pins[r] == {'1':'A5V', '2':'AGND'}
        c, = (x for x in cpl if x['Designator'] == r)
        assert abs(float(c['Mid X'].removesuffix('mm')) - (1770+80*(i-55))*.0254) < 0.001
        assert float(c['Mid Y'].removesuffix('mm')) == 12.7
    assert item_by_ref['CN7']['LCSC Part #'] == 'C430562'
    assert item_by_ref['U8']['LCSC Part #'] == item_by_ref['U35']['LCSC Part #'] == 'C428884'
    assert {r for r in pins if r.startswith('SW')} == {'SW4'}
    assert item_by_ref['SW4']['Manufacturer Part'] == 'TDA02H0SB1R'
    for ref, value in {'R40':'120R', 'R45':'120R', 'R41':'470R', 'R42':'470R',
                       'R54':'10K', 'R32':'100R', 'R33':'100R', 'R38':'22R', 'R39':'22R'}.items():
        assert item_by_ref[ref]['Comment'] == value, (ref, value)
    assert all(item['Layer'] in ('Top', 'Bottom') for item in cpl)
    switch, = (item for item in cpl if item['Designator'] == 'SW4')
    assert switch['Layer'] == 'Top' and float(switch['Rotation']) == 90
    assert float(switch['Mid X'].removesuffix('mm')) == 64.008
    assert float(switch['Mid Y'].removesuffix('mm')) == -9.144
    assert {item['Designator'] for item in cpl} == fitted == set(pins) - OMIT
    assert {item['Designator'] for item in table('Not_fitted.csv')} == OMIT
    bottom = {x['Designator'] for x in cpl if x['Layer'] == 'Bottom'}
    assert bottom == set('C56 C57 C58 D15 D17 R40 R45 R54 R55 R56 R57 R58 R59'.split())
    print(f'BOM/CPL: {len(bom)} rows, {len(fitted)} fitted ({len(bottom)} bottom)')


def check_nets(pins):
    expected = {
        'CN7': 'CANL CANH 485A 485B 232_RX 232_TX AGND TTL_RX TTL_TX GND',
        'SW4': 'CAN_RT RT_B 485A CANH',
        'R40': 'RT_B 485B', 'R45': 'CAN_RT CANL', 'R54': 'OR_485 A5V',
        'R41': 'AGND BB', 'R42': 'BA A5V', 'F2': 'BB 485B', 'F3': 'BA 485A',
        'D15': 'USB_HOST_DM USB_HOST_DP GND', 'D16': '232_RX 232_TX AGND',
        'D17': '485B 485A AGND', 'TP1': 'VCC SWDIO SWCLK GND NRST',
        'C59': 'ISO_IN GND', 'C61': '5V GND', 'C31': '3.3V GND', 'C60': 'A5V AGND',
        'C56': 'VCC GND', 'C57': 'VCC GND', 'C58': 'VCC GND',
        'U24': 'CC_RX GND 3.3V TTL_RX TTL_TX 3.3V 5V CH340C_TX',
        'U8': '5V CH340C_TX ADUM_RX GND AGND A_RX A_TX A5V',
        'U35': 'VCC CAN_TX CAN_RX GND AGND B_RX B_TX A5V',
        'U32': 'OR_232 OR_485 AGND A_RX A5V',
        'U33': 'ADUM_RX CC_RX GND CH340C_RX 5V',
        'U4': 'B_TX AGND A5V B_RX A5V CANL CANH STB',
    }
    assert pins['U37'] == {'1':'ISO_IN','2':'GND','4':'AGND','6':'A5V'}
    assert pins['U39'] == {'1':'5V','2':'GND','3':'5V','6':'ISO_IN'}
    assert pins['U5']['7'] == 'NRST'
    deleted = set('SW1 SW2 SW3 R48 R49 R50 R51 R52 R53 K1 K2 K3 K4'.split())
    assert not deleted.intersection(pins)
    for ref, labels in expected.items():
        assert pins[ref] == {str(i): n for i, n in enumerate(labels.split(), 1)}, ref
    assert pins['U5']['37'] == 'SWDIO' and pins['U5']['38'] == 'SWCLK'
    assert pins['U5']['45'] == 'CAN_RX' and pins['U5']['46'] == 'CAN_TX'
    # CH340C TX fans out to TTL and the isolated pair; RX is the two AND stages.
    assert (pins['U27']['2'], pins['U27']['3']) == ('CH340C_TX', 'CH340C_RX')
    assert (pins['U20']['10'], pins['U26']['4'], pins['R35']['2']) == ('A_TX',)*3
    assert (pins['U20']['9'], pins['U26']['1']) == ('OR_232', 'OR_485')
    assert (pins['R32']['1'], pins['R33']['1']) == ('232_RX', '232_TX')
    assert (pins['R38']['1'], pins['R39']['1']) == ('BB', 'BA')

    # A generated anonymous net can change its name on schematic import.
    # Check its actual endpoints instead, rejecting shorts and extra taps.
    for endpoints in [('R32.2', 'U20.8'), ('R33.2', 'U20.7'),
                      ('R38.2', 'U26.7'), ('R39.2', 'U26.6'),
                      ('U26.2', 'U26.3', 'Q7.3', 'R34.1'), ('Q7.1', 'R35.1'),
                      ('R40.1', 'SW4.2'), ('R45.1', 'SW4.1')]:
        part, pin = endpoints[0].split('.')
        net = pins[part][pin]
        taps = {f'{ref}.{i}' for ref, group in pins.items()
                for i, name in group.items() if name == net}
        assert taps == set(endpoints), (net, taps)

    ipc = {}
    sip = set()
    probes = set()
    switch_pads = {'1': (26700, -3850), '2': (26700, -3350),
                   '3': (23700, -3350), '4': (23700, -3850)}  # 0.1 mil
    (ipc_file,) = REPORT.glob('*.356a')
    for row in ipc_file.read_text(encoding='utf8').splitlines():
        if not row.startswith(('317', '327')):
            continue
        net, ref, num = row[3:20].strip(), row[20:26].strip(), row[27:31].strip()
        assert ref not in deleted, row
        if ref == 'U37':
            assert num in '12456' and len(num) == 1 and num not in sip
            assert row.startswith('317') and 'D0394PA00' in row and 'X0630' in row
            assert (int(row[42:49]), int(row[50:57])) == (14000 + 1000*(int(num)-1), 6800)
            assert net == pins['U37'].get(num, 'N/C')
            sip.add(num)
        if ref == 'TP1':
            assert row.startswith('327') and row[39:41] == '01' and num not in probes
            assert (int(row[42:49]), int(row[50:57])) == (4500 + 1000*(int(num)-1), -7500)
            probes.add(num)
        if ref == 'SW4':
            assert row[39:41] == '01', row
            assert (int(row[42:49]), int(row[50:57])) == switch_pads[num], row
        if ref != 'VIA' and net != 'N/C':
            assert ipc.setdefault((ref, num), net) == net
    assert sip == set("12456") and probes == set("12345")
    flat = {(r, p): n for r, mapping in pins.items() for p, n in mapping.items()}
    assert (len(pins), len(flat), len(set(flat.values()))) == (96, 316, 73)
    assert flat == ipc, (flat.items() ^ ipc.items())
    print(f'IPC-D-356A: {len(flat)} pin keys, {len(set(flat.values()))} nets OK')


def check_fab():
    with ZipFile(FAB / 'Gerber.zip') as z:
        assert z.testzip() is None
        files = {Path(s).suffix: s for s in z.namelist()}
        assert {s for s in z.namelist() if s.endswith('.DRL')} == {
            'Drill_PTH_Through.DRL', 'Drill_NPTH_Through.DRL'}
        for suffix in 'GTL GBL GTS GBS GTO GBO GKO GTP GBP'.split():
            data = z.read(files['.' + suffix])
            assert b'%MOMM*%' in data and b'M02*' in data
            if suffix in ('GTP', 'GBP'):
                count = data.count(b'G36*') + data.count(b'D03*')
                assert count == (311 if suffix == 'GTP' else 28), (suffix, count)
        npth = z.read('Drill_NPTH_Through.DRL').decode('ascii').split('T02\n')[-1]
        assert set(npth.splitlines()[:4]) == {f'X{x}Y{y}' for x in (4.0, 76.0) for y in (20.75,-20.75)}
        assert b'T02C3.17500' in z.read('Drill_NPTH_Through.DRL')
    print('Gerber: both sides, outline, PTH + NPTH, 311 + 28 paste apertures')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Use Python without -O')
    check_files()
    report = load('clearance.json')
    for file in (FAB/'Gerber.zip', REPORT/'RevC.356a'):
        assert hashlib.sha256(file.read_bytes()).hexdigest() == report['input_sha256'][file.name]
    assert not report['unknown_refs'] and report['probe_count'] == 576
    for k in 'TB':
        level = report['layers'][k]
        assert level['counts']['?'] == 0 and level['UF'][0]['mm'] >= 1.0
        print(k, 'saved minimum cross-domain gap (mm):', level['UF'][0]['mm'])
    netlist = load('pins.json')
    check_assembly(netlist)
    check_nets(netlist)
    check_fab()
