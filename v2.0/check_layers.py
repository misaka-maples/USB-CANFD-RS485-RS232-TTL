"""Rev B.2 two-sided CAM checks against the released test netlist."""
import itertools
import math
import warnings
from pathlib import Path
from zipfile import ZipFile

from gerbonara import GerberFile
from shapely import Point, Polygon, box, union_all

from check_clearance import shape

ROOT = Path(__file__).resolve().parent


def gerber(z, ext):
    name, = [k for k in z.namelist() if k.endswith(ext)]
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return GerberFile.from_string(z.read(name).decode('ascii'))


def artwork(z, ext, eps=.0003):
    f = gerber(z, ext)
    atoms = (p for o in f.objects for p in o.to_primitives())
    out = Polygon()
    for dark, group in itertools.groupby(atoms, key=lambda p: p.polarity_dark):
        ink = union_all([shape(p, eps) for p in group])
        out = out.union(ink) if dark else out.difference(ink)
    return out


def targets():
    lands = {'T': [], 'B': []}
    omitted = []
    for row in (ROOT/'validation/RevB.356a').read_text(encoding='ascii').splitlines():
        ref = row[20:26].strip()
        if row[:3] != '327' and not (row[:3] == '317' and ref == 'J1'):
            continue
        xy = (int(row[42:49]) * .00254, int(row[50:57]) * .00254)
        if ref in {'TP1', 'X3', 'C51', 'C52'}:
            omitted.append(xy)
            continue
        # Type-C: two pairs per rail are represented by four shared openings.
        if ref == 'J1' and min(abs(abs(xy[1])-a) for a in (3.35, 2.55)) < .01:
            continue
        lands['B' if row[39:41] == '02' else 'T'].append((ref, xy))
    assert len(omitted) == 13
    return lands, omitted


def check():
    if not __debug__:
        raise SystemExit('Run without -O.')
    lands, skip = targets()
    resistors = 0
    with ZipFile(ROOT/'fab/Gerber.zip') as z:
        for side in 'TB':
            mask, silk, paste, copper = (artwork(z, '.G'+side+e) for e in 'SOPL')
            gap = silk.distance(mask)
            assert gap > .145 and not silk.intersects(mask), (side, gap)
            assert paste.difference(mask).area < 1e-6
            # The Type-C shell/slots have custom stencil geometry. Isolate
            # and report this exception instead of certifying those joints.
            spill = paste.difference(copper)
            assert spill.difference(box(.2, -5, 8.95, 5)).area < .00001
            assert spill.area < (.11 if side == 'T' else .00001)
            radii = [Point(x,y).distance(copper) for x in (4,76) for y in (-20.75,20.75)]
            assert min(radii) >= 3.39, radii
            if side == 'T':
                assert all(paste.distance(Point(xy)) > .4 for xy in skip)
            count = 0
            for o in gerber(z, '.G'+side+'P').objects:
                (x0,y0), (x1,y1) = o.bounding_box()
                mid = ((x0+x1)/2, (y0+y1)/2)
                dist, index = min((math.dist(mid, xy), i) for i, (_,xy) in enumerate(lands[side]))
                part, _ = lands[side].pop(index)
                assert dist < (.19 if part == 'J1' else .025), (part, dist)
                if part.startswith('R'):
                    assert dist < .003
                    assert all(abs(a-b) < .003 for a,b in zip(sorted([x1-x0, y1-y0]), [.766,.824]))
                    resistors += 1
                count += 1
            assert not lands[side] and count == (303 if side == 'T' else 18)
            print(f'{side}: {count} paste openings, silk/mask gap {gap:.5f} mm; '
                  f'min. bore-centre to copper {min(radii):.4f} mm; '
                  f'paste outside copper at J1: {spill.area:.5f} mm^2')
    assert resistors == 48
    print('48 resistor openings centred; 13 omitted lands clear. Review J1 shell slots with assembler.')


if __name__ == '__main__':
    check()
