"""Check the single-sided isolated Rev D (v4.0.0) build. Run python3 -B verify.py (Python 3.10+).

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
    listed = [row.split('  ', 1)[-1] for row in entries]
    assert len(entries) == len(set(listed)) and len(entries) >= 40, len(entries)
    actual = sorted(
        str(p.relative_to(ROOT)).replace('\\', '/')
        for p in ROOT.rglob('*')
        if p.is_file() and p.name != 'SHA256SUMS.txt'
        and '__pycache__' not in p.parts and not p.name.endswith('.pyc')
    )
    assert sorted(listed) == actual, (set(listed) ^ set(actual))
    for line in entries:
        digest, name = line.split('  ', 1)
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    drc = load('pcb-drc.json')
    assert drc['state'] == 'passed' and not drc['violations']
    assert drc['failedItems'] == drc['totalCount'] == 0
    assert load('ratlines.json') == {'items': [], 'hasMore': False, 'total': 0}
    erc = load('schematic-erc.json')
    bad_erc = [x for x in erc if x.get('type') in ('error', 'fatalError')]
    assert not bad_erc, bad_erc
    print(f'SHA-256 OK ({len(entries)} files); saved PCB DRC clean, no ratlines; 0 schematic ERC errors ({len(erc)} info/warn)')


def check_assembly(pins):
    bom, cpl = table('BOM.csv'), table('CPL.csv')
    fitted = set()
    item_by_ref = {}
    for item in bom:
        names = [s.strip() for s in item['Designator'].split(',')]
        assert len(names) == len(set(names)) == int(item['Quantity'])
        assert not fitted.intersection(names)
        if names == ['U37']:
            assert item['Manufacturer Part'] == 'IB0505S-2W' and item['LCSC Part #'] == 'C20608846'
            assert item['Footprint'] == 'SIP_LZTEC_IB0505S-2W_P2.54'
        else:
            assert re.fullmatch(r'C\d+', item['LCSC Part #']), item
        fitted.update(names)
        item_by_ref.update(dict.fromkeys(names, item))
    assert len(cpl) == len(fitted) == 103, len(cpl)
    assert len(bom) == 38, len(bom)
    for filename, data in [('BOM', bom), ('CPL', cpl)]:
        smt = table(filename + '-SMT.csv')
        assert smt == [item for item in data if item['Designator'] not in {'CN7', 'U37'}]
        assert len(smt) == (36 if filename == 'BOM' else 101), (filename, len(smt))

    for r, code in {
        'U5': 'C529355', 'U39': 'C2149796', 'R59': 'C4190',
        'U17': 'C82942', 'U22': 'C82942', 'U32': 'C12512', 'U33': 'C12512',
        'U35': 'C428884', 'U8': 'C428886', 'U26': 'C601074', 'U27': 'C3035748',
        'SW4': 'C54955', 'D13': 'C668931', 'D14': 'C668931', 'D15': 'C668931',
        'D18': 'C151296', 'D19': 'C668931', 'D20': 'C909968', 'CN7': 'C430562',
        'C65': 'C57112', 'C66': 'C15849', 'C67': 'C14663', 'C68': 'C15849', 'C69': 'C15849',
    }.items():
        assert item_by_ref[r]['LCSC Part #'] == code, (r, item_by_ref[r]['LCSC Part #'])

    assert item_by_ref['C60']['Comment'] == '10uF'
    assert item_by_ref['C65']['Comment'] == '10nF' and item_by_ref['C65']['LCSC Part #'] == 'C57112'
    for r in ['C66', 'C68', 'C69']:
        assert item_by_ref[r]['Comment'] == '1uF' and item_by_ref[r]['LCSC Part #'] == 'C15849', r
    for r in ['C31', 'C54', 'C55', 'C59', 'C61']:
        assert item_by_ref[r]['Comment'] == '4.7uF' and item_by_ref[r]['LCSC Part #'] == 'C19666', r
    for r in ['C62', 'C63', 'C64', 'C67']:
        assert item_by_ref[r]['Comment'] == '100nF' and item_by_ref[r]['LCSC Part #'] == 'C14663', r
    for i in range(55, 60):
        r = 'R' + str(i)
        assert item_by_ref[r]['Comment'] == ('2.2K' if i == 59 else '470R')
        assert pins[r] == {'1': 'A5V', '2': 'AGND'}

    assert {r for r in pins if r.startswith('SW')} == {'SW4'}
    assert item_by_ref['SW4']['Manufacturer Part'] == 'DSHP05TSGET'
    for ref, value in {
        'R40': '120R', 'R45': '120R', 'R41': '470R', 'R42': '470R',
        'R54': '10K', 'R32': '100R', 'R33': '100R', 'R38': '22R', 'R39': '22R',
        'R60': '100R', 'R61': '100R', 'R62': '10K',
        'R28': '1K', 'R30': '1K', 'R29': '4.7K', 'R31': '4.7K',
    }.items():
        assert item_by_ref[ref]['Comment'] == value, (ref, value, item_by_ref[ref]['Comment'])

    # 100% single-sided Top assembly
    assert all(item['Layer'] == 'Top' for item in cpl), [x['Designator'] for x in cpl if x['Layer'] != 'Top']
    switch, = (item for item in cpl if item['Designator'] == 'SW4')
    assert switch['Layer'] == 'Top' and float(switch['Rotation']) == 90
    assert abs(float(switch['Mid X'].removesuffix('mm')) - 62.95) < 0.002
    assert abs(float(switch['Mid Y'].removesuffix('mm')) - (-9.14)) < 0.002
    assert {item['Designator'] for item in cpl} == fitted == set(pins) - OMIT
    not_fitted = {ref.strip() for item in table('Not_fitted.csv') for ref in item['Designator'].split(',')}
    assert not_fitted == OMIT, not_fitted
    print(f'BOM/CPL: {len(bom)} rows, {len(fitted)} fitted (Top={len(fitted)}, Bottom=0)')


def check_nets(pins):
    expected = {
        'CN7': 'CANL CANH 485A 485B 232_RX 232_TX AGND TTL_RX TTL_TX GND',
        'SW4': 'CAN_RT RT_B BIAS_A BIAS_B A_DE_RAW A_DE AGND A5V 485A CANH',
        'R40': 'RT_B 485B', 'R45': 'CAN_RT CANL', 'R54': 'OR_485 A5V',
        'R41': 'BIAS_B BB', 'R42': 'BA BIAS_A', 'F2': 'BB 485B', 'F3': 'BA 485A',
        'D15': 'USB_HOST_DM USB_HOST_DP GND', 'D16': '232_RX 232_TX AGND',
        'D17': '485B 485A AGND', 'D18': '5V GND', 'D19': 'TTL_RX TTL_TX GND',
        'D20': 'R62_PU 3.3V',
        'R60': 'UART_TX TTL_TX', 'R61': 'TTL_RX CC_RX', 'R62': 'CC_RX R62_PU',
        'TP1': 'VCC SWDIO SWCLK GND NRST',
        'C46': 'ISO_IN GND', 'C53': 'ISO_IN GND',
        'C59': 'ISO_IN GND', 'C61': '5V GND', 'C31': '3.3V GND', 'C60': 'A5V AGND',
        'C56': 'VCC GND', 'C57': 'VCC GND', 'C58': 'VCC GND',
        'C62': '5V GND', 'C63': 'VCC GND', 'C64': 'A5V AGND',
        'C65': 'VCC GND', 'C66': 'VCC GND', 'C67': 'VCC GND', 'C68': 'VCC GND', 'C69': '5V GND',
        'U35': 'VCC CAN_TX CAN_RX GND AGND B_RX B_TX A5V',
        'U32': 'OR_232 OR_485 AGND A_RX A5V',
        'U33': 'ADUM_RX CC_RX GND UART_RX 3.3V',
        'U4': 'B_TX AGND A5V B_RX A5V CANL CANH STB',
    }
    assert pins['U37'] == {'1': 'ISO_IN', '2': 'GND', '4': 'AGND', '6': 'A5V'}
    assert pins['U39'] == {'1': '5V', '2': 'GND', '3': '5V', '6': 'ISO_IN'}
    assert pins['U5']['7'] == 'NRST'
    # CH340X 3.3V native mode + hardware TNOW auto-direction (no external pull-down on Pin 6!)
    assert pins['U27']['6'] == 'UART_TNOW'
    assert pins['U27']['7'] == '3.3V' and pins['U27']['10'] == '3.3V'
    assert pins['U27']['8'] == 'UART_TX' and pins['U27']['9'] == 'UART_RX'
    # CA-IS3731LN 3-channel default-LOW isolator (Side A on 3.3V matching CH340X, EN1/EN2 tied HIGH)
    assert pins['U8']['1'] == '3.3V' and pins['U8']['2'] == 'GND' and pins['U8']['7'] == '3.3V' and pins['U8']['8'] == 'GND'
    assert pins['U8']['3'] == 'UART_TX' and pins['U8']['4'] == 'UART_TNOW' and pins['U8']['5'] == 'ADUM_RX'
    assert pins['U8']['9'] == 'AGND' and pins['U8']['10'] == 'A5V' and pins['U8']['15'] == 'AGND' and pins['U8']['16'] == 'A5V'
    assert pins['U8']['12'] == 'A_RX' and pins['U8']['13'] == 'A_DE_RAW' and pins['U8']['14'] == 'A_TX'
    assert pins['U20']['11'] == 'AGND'
    # Removed v3.0 parts
    deleted = set('SW1 SW2 SW3 R48 R49 R50 R51 R52 R53 K1 K2 K3 K4 U24 Q7 R35'.split())
    assert not deleted.intersection(pins)
    for ref, labels in expected.items():
        assert pins[ref] == {str(i): n for i, n in enumerate(labels.split(), 1)}, (ref, pins[ref])
    assert pins['U5']['37'] == 'SWDIO' and pins['U5']['38'] == 'SWCLK'
    assert pins['U5']['45'] == 'CAN_RX' and pins['U5']['46'] == 'CAN_TX'
    assert (pins['U20']['10'], pins['U26']['4']) == ('A_TX', 'A_TX')
    assert (pins['U26']['2'], pins['U26']['3'], pins['R34']['1']) == ('A_DE', 'A_DE', 'A_DE')
    assert (pins['U20']['9'], pins['U26']['1']) == ('OR_232', 'OR_485')
    assert (pins['R32']['1'], pins['R33']['1']) == ('232_RX', '232_TX')
    assert (pins['R38']['1'], pins['R39']['1']) == ('BB', 'BA')
    # Q5/Q6 PNP LED emitters must sit on 3.3V matching CH340X 3.3V logic
    assert pins['Q5']['2'] == '3.3V' and pins['Q6']['2'] == '3.3V'

    # Check exact endpoint sets for critical single-endpoint nets
    for endpoints in [
        ('R32.2', 'U20.8'), ('R33.2', 'U20.7'),
        ('R38.2', 'U26.7'), ('R39.2', 'U26.6'),
        ('U8.13', 'SW4.5'), ('SW4.6', 'U26.2', 'U26.3', 'R34.1'),
        ('R62.2', 'D20.1'),
        ('U27.6', 'U8.4'),
        ('R40.1', 'SW4.2'), ('R45.1', 'SW4.1'),
        ('R42.2', 'SW4.3'), ('R41.1', 'SW4.4'),
    ]:
        part, pin = endpoints[0].split('.')
        net = pins[part][pin]
        taps = {f'{ref}.{i}' for ref, group in pins.items()
                for i, name in group.items() if name == net}
        assert taps == set(endpoints), (net, taps)

    ipc = {}
    sip = set()
    probes = set()
    sw_seen = set()
    (ipc_file,) = REPORT.glob('*.356a')
    assert ipc_file.name == 'RevD.356a', ipc_file.name
    for row in ipc_file.read_text(encoding='utf8').splitlines():
        if not row.startswith(('317', '327')):
            continue
        net, ref, num = row[3:20].strip(), row[20:26].strip(), row[27:31].strip()
        assert ref not in deleted, row
        if ref == 'U37':
            assert num in '12456' and len(num) == 1 and num not in sip
            assert row.startswith('317') and 'D0394PA00' in row and 'X0630' in row
            assert (int(row[42:49]), int(row[50:57])) == (14000 + 1000 * (int(num) - 1), 6800)
            assert net == pins['U37'].get(num, 'N/C')
            sip.add(num)
        if ref == 'TP1':
            assert row.startswith('327') and row[39:41] == '01' and num not in probes
            assert (int(row[42:49]), int(row[50:57])) == (4500 + 1000 * (int(num) - 1), -7500)
            probes.add(num)
        if ref == 'SW4':
            assert row[39:41] == '01' and num not in sw_seen, row
            sw_seen.add(num)
        if ref != 'VIA' and net != 'N/C':
            assert ipc.setdefault((ref, num), net) == net
    assert sip == set('12456') and probes == set('12345') and sw_seen == set('1 2 3 4 5 6 7 8 9 10'.split())
    flat = {(r, p): n for r, mapping in pins.items() for p, n in mapping.items()}
    assert len(pins) == 107, len(pins)
    assert flat == ipc, (flat.items() ^ ipc.items())
    print(f'IPC-D-356A: {len(pins)} parts, {len(flat)} pin keys, {len(set(flat.values()))} nets OK')


def check_fab():
    with ZipFile(FAB / 'Gerber.zip') as z:
        assert z.testzip() is None
        names = set(z.namelist())
        assert not any(n.endswith('.GBP') for n in names), 'Unexpected .GBP on single-sided Top SMT!'
        files = {Path(s).suffix: s for s in names}
        assert {s for s in names if s.endswith('.DRL')} == {
            'Drill_PTH_Through.DRL', 'Drill_NPTH_Through.DRL'}
        for suffix in 'GTL GBL GTS GBS GTO GBO GKO GTP'.split():
            data = z.read(files['.' + suffix])
            assert b'%MOMM*%' in data and b'M02*' in data
            if suffix == 'GTP':
                count = data.count(b'G36*') + data.count(b'D03*')
                assert count == 363, (suffix, count)
        npth = z.read('Drill_NPTH_Through.DRL').decode('ascii').split('T02\n')[-1]
        assert set(npth.splitlines()[:4]) == {f'X{x}Y{y}' for x in (4.0, 76.0) for y in (20.75, -20.75)}
        assert b'T02C3.17500' in z.read('Drill_NPTH_Through.DRL')
    print('Gerber: 10 layers/drills (no .GBP!), 363 Top paste apertures, 4x Ø3.175 mm NPTH holes')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Use Python without -O')
    check_files()
    report = load('clearance.json')
    for file in (FAB / 'Gerber.zip', REPORT / 'RevD.356a'):
        assert hashlib.sha256(file.read_bytes()).hexdigest() == report['input_sha256'][file.name]
    assert not report['unknown_refs'] and report['probe_count'] == 538
    for k in 'TB':
        level = report['layers'][k]
        assert level['counts']['?'] == 0 and level['UF'][0]['mm'] >= 1.0
        print(k, 'saved minimum cross-domain gap (mm):', level['UF'][0]['mm'])
    netlist = load('pins.json')
    check_assembly(netlist)
    check_nets(netlist)
    check_fab()
