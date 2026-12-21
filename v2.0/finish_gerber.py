"""Rev B.2 release only. Finish an unmodified JLCEDA Pro 4.1.128 PCB1 Gerber
export using its matching IPC-D-356A file. Never run against the finished ZIP.
Usage: python finish_gerber.py raw.zip matching.356a new.zip
"""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import argparse
import re
from check_layers import artwork
from check_clearance import polygons


def clear_ink(data, mask):
    # Gerber negative-polarity regions, in millimetres at the source 4:5 scale.
    # Leave the positive text/strokes alone. Each mask aperture gets 0.15 mm relief.
    assert b'%FSLAX45Y45*%' in data and b'%MOMM*%' in data
    head, end, tail = data.partition(b'M02*')
    assert end and not tail.strip()
    regions = ['G04 B.2 legend relief, positive mask plus 0.15 mm*', '%LPC*%', 'G01*']
    for poly in polygons(mask.buffer(.15, quad_segs=16).simplify(.00025)):
        # Reject internal voids. Do not blanket-clear islands inside them.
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
    assert len(targets) == 13
    removed = []

    def trim_paste(match):
        pts = [(int(x)/1e5, int(y)/1e5) for x, y in re.findall(r'X(-?\d+)Y(-?\d+)',match[0])]
        x, y = [(min(axis)+max(axis))/2 for axis in zip(*pts)]
        hit = [ref for ref, (u,v) in targets.items() if abs(x-u) < .18 and abs(y-v) < .18]
        if hit:
            assert len(hit) == 1
            removed.append(hit[0])
            return ''
        return match[0]

    with ZipFile(src) as z:
        layers = {}
        for n in z.namelist():
            if not n.endswith(('.GTL','.GBL','.GTS','.GBS','.GTO','.GBO','.GTP','.GBP','.GKO','.DRL')):
                continue
            data = z.read(n)
            if n == 'Drill_PTH_Through_Via.DRL':
                # A via-only subset must not become a second drill program.
                all_pth = z.read('Drill_PTH_Through.DRL').splitlines()
                drill = [v for v in data.splitlines() if v.startswith((b'X',b'T'))]
                assert sum(v.startswith(b'X') for v in drill) == 201 and set(drill) <= set(all_pth)
                continue
            if n.endswith('.GTO'):
                data, count = re.subn(rb'G01X(?:-108404|8300001)Y-?\d+D02\*\s+G01X-?\d+Y-?\d+D01\*',b'',data)
                assert count == 4 and data.count(b'X8300001') == 2
                data = data.replace(b'X8300001',b'X7400000')
            if n.endswith(('.GTO','.GBO')):
                data = clear_ink(data,artwork(z,'.G'+n[-2]+'S'))
            if n.endswith('.GTP'):
                data = re.sub(r'G36\*.*?G37\*|G01X-?\d+Y-?\d+D03\*',trim_paste,
                              data.decode('ascii'),flags=re.S).encode('ascii')
                assert sorted(removed) == sorted(targets), removed
            layers[n] = data
        assert len(layers) == 11
        assert all(layers[n] == z.read(n) for n in layers if not n.endswith(('.GBO','.GTO','.GTP')))
    with ZipFile(dst,'x',compression=ZIP_DEFLATED) as out:
        for name, data in layers.items():
            out.writestr(name, data)
    print('Retained 11 layers/drills; original copper, mask, outline and drills; cleared 13 stencil apertures and both legends.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source','ipc','destination'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    finish(args.source,args.ipc,args.destination)
