"""Rev D release. Finish an unmodified JLCEDA Pro Gerber export using its
matching IPC-D-356A file. Never run against the finished ZIP.
Usage: python finish_gerber.py raw.zip matching.356a new.zip
"""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import argparse
import re
from check_layers import artwork
from check_clearance import polygons


def clear_ink(data, mask):
    assert b'%FSLAX45Y45*%' in data and b'%MOMM*%' in data
    head, end, tail = data.partition(b'M02*')
    assert end and not tail.strip()
    regions = ['G04 D legend relief, positive mask plus 0.15 mm*', '%LPC*%', 'G01*']
    for poly in polygons(mask.buffer(.15, quad_segs=16).simplify(.00025)):
        if poly.interiors:
            raise ValueError('unexpected mask cavity')
        regions.append('G36*')
        prev = None
        for x, y in poly.exterior.coords:
            xy = (round(x*100000), round(y*100000))
            if xy != prev:
                regions.append('X%dY%dD0%d*' % (*xy, 2 if prev is None else 1))
            prev = xy
        regions.append('G37*')
    regions += ['%LPD*%', 'M02*', '']
    return head + '\n'.join(regions).encode('ascii')


def finish(src, ipc, dst):
    if not __debug__:
        raise SystemExit('Run without -O.')
    records = ipc.read_text(encoding='utf8').splitlines()
    targets = {l[20:31].strip(): (int(l[42:49])*.00254, int(l[50:57])*.00254)
               for l in records if l.startswith('327') and l[20:26].strip() in {'X3','C51','C52','TP1'}}
    assert len(targets) == 13, len(targets)
    # 7 newly placed LCSC R0603 resistors emit 0.90 x 0.90 mm shifted paste regions
    # that overhang the 0.808 x 0.864 mm pad/mask edge; match R18's 0.76648 x 0.82401 mm stencil.
    r0603_fix_refs = {'R28', 'R29', 'R30', 'R31', 'R60', 'R61', 'R62'}
    r0603_targets = {l[20:31].strip(): (int(l[42:49])*.00254, int(l[50:57])*.00254)
                     for l in records if l.startswith('327') and l[20:26].strip() in r0603_fix_refs}
    assert len(r0603_targets) == 14, len(r0603_targets)
    removed = []
    resized = []

    def trim_paste(match):
        pts = [(int(x)/1e5, int(y)/1e5) for x, y in re.findall(r'X(-?\d+)Y(-?\d+)',match[0])]
        x, y = [(min(axis)+max(axis))/2 for axis in zip(*pts)]
        hit = [ref for ref, (u,v) in targets.items() if abs(x-u) < .18 and abs(y-v) < .18]
        if hit:
            assert len(hit) == 1
            removed.append(hit[0])
            return ''
        rhit = [(ref, u, v) for ref, (u,v) in r0603_targets.items() if abs(x-u) < .10 and abs(y-v) < .10]
        if rhit and match[0].startswith('G36*'):
            assert len(rhit) == 1
            ref, u, v = rhit[0]
            resized.append(ref)
            hw, hh = 0.76648 / 2.0, 0.82401 / 2.0
            x0, x1 = round((u - hw) * 1e5), round((u + hw) * 1e5)
            y0, y1 = round((v - hh) * 1e5), round((v + hh) * 1e5)
            return '\n'.join([
                'G36*',
                f'X{x0}Y{y0}D02*',
                f'X{x1}Y{y0}D01*',
                f'X{x1}Y{y1}D01*',
                f'X{x0}Y{y1}D01*',
                f'X{x0}Y{y0}D01*',
                'G37*',
            ])
        return match[0]

    with ZipFile(src) as z:
        layers = {}
        for n in z.namelist():
            if not n.endswith(('.GTL','.GBL','.GTS','.GBS','.GTO','.GBO','.GTP','.GBP','.GKO','.DRL')):
                continue
            data = z.read(n)
            if n == 'Drill_PTH_Through_Via.DRL':
                all_pth = z.read('Drill_PTH_Through.DRL').splitlines()
                drill = [v for v in data.splitlines() if v.startswith((b'X',b'T'))]
                assert set(drill) <= set(all_pth)
                continue
            if n.endswith('.GTO'):
                data, _ = re.subn(rb'G01X(?:-108404|8300001)Y-?\d+D02\*\s+G01X-?\d+Y-?\d+D01\*',b'',data)
                data = data.replace(b'X8300001',b'X7400000')
            if n.endswith(('.GTO','.GBO')):
                data = clear_ink(data,artwork(z,'.G'+n[-2]+'S'))
            if n.endswith('.GTP'):
                data = re.sub(r'G36\*.*?G37\*|G01X-?\d+Y-?\d+D03\*',trim_paste,
                              data.decode('ascii'),flags=re.S).encode('ascii')
                assert sorted(removed) == sorted(targets), removed
                assert sorted(resized) == sorted(r0603_targets), resized
            layers[n] = data
        # Single-sided Top SMT: 10 layers (no .GBP!) or 11 if empty .GBP included
        assert len(layers) in (10, 11), sorted(layers.keys())
        assert all(layers[n] == z.read(n) for n in layers if not n.endswith(('.GBO','.GTO','.GTP')))
    with ZipFile(dst,'w',compression=ZIP_DEFLATED) as out:
        for name, data in layers.items():
            out.writestr(name, data)
    print(f'Retained {len(layers)} layers/drills (single-sided Top SMT); cleared 13 DNP stencil apertures, trimmed 14 R0603 paste apertures, and cleared both legends.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','ipc','destination'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    finish(args.source,args.ipc,args.destination)
