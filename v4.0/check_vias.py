"""Check Rev C via bore edges against both mask and paste opening layers.

Run python check_vias.py in the release (Python 3.10+, Gerbonara 1.6.3,
Shapely 2). Uses the same artwork renderer as check_layers.py. These are
nominal CAM gaps, not a guarantee of mask registration or via tenting.
"""
import argparse
import math
from pathlib import Path
import warnings
from zipfile import ZipFile

from gerbonara import ExcellonFile
from gerbonara.graphic_objects import Flash, Line
from gerbonara.utils import MM
from shapely import Point

from check_layers import artwork


def via_holes(archive, ipc):
    """Match every PTH hit to IPC, excluding plated component holes and slots."""
    source = archive.read('Drill_PTH_Through.DRL').decode('ascii')
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', '.*G90 header statement found after end of header',
                                SyntaxWarning)
        drills = ExcellonFile.from_string(source)
    holes = []
    for hit in drills.objects:
        if hit.unit != MM or hit.aperture.unit != MM or not hit.aperture.plated:
            raise ValueError('Expected metric plated drill file')
        if isinstance(hit, Flash):
            xy = hit.x, hit.y
        elif isinstance(hit, Line):
            xy = (hit.x1 + hit.x2) / 2, (hit.y1 + hit.y2) / 2
        else:
            raise ValueError(f'Unsupported drill object: {hit}')
        holes.append((xy, hit.aperture.diameter, isinstance(hit, Line)))

    rows = ipc.read_text(encoding='ascii').splitlines()
    if not any('UNITS' in row and 'CUST 0' in row for row in rows):
        raise ValueError('Expected IPC-D-356A coordinates in tenths of a mil')
    vias = []
    for row in rows:
        if row[:3] != '317':
            continue
        xy = int(row[42:49]) * .00254, int(row[50:57]) * .00254
        matches = [h for h in holes if math.dist(h[0], xy) < .004]
        if len(matches) != 1 or row[37:41] != 'PA00':
            raise ValueError(f'Unmatched or ambiguous plated hole: {row}')
        centre, diameter, slot = matches[0]
        holes.remove(matches[0])
        if abs(diameter - int(row[33:37]) * .00254) > .002:
            raise ValueError(f'Drill diameter mismatch: {row}')
        if row[20:26].strip() == 'VIA':
            if slot:
                raise ValueError(f'Unexpected slotted via: {row}')
            vias.append((Point(centre), diameter / 2, row[3:20].strip()))
    if holes or not vias:
        raise ValueError(f'{len(holes)} unmatched drills, {len(vias)} vias')
    return vias


def check(root):
    with ZipFile(root / 'fab/Gerber.zip') as archive:
        vias = via_holes(archive, root / 'validation/RevD.356a')
        for side in 'TB':
            for layer, name in [('S', 'mask'), ('P', 'paste')]:
                openings = artwork(archive, '.G' + side + layer, eps=.00005)
                if side == 'B' and layer == 'P' and openings.is_empty:
                    print('B paste: empty (single-sided Top SMT)')
                    continue
                if openings.is_empty or not openings.is_valid:
                    raise ValueError(f'Invalid {side} {name} geometry')
                # Exact nominal drill radius, not the via copper annulus radius.
                gaps = [(point.distance(openings) - radius, point, net)
                        for point, radius, net in vias]
                gap, point, net = min(gaps, key=lambda item: item[0])
                print(f'{side} {name}: min bore-edge gap {gap:.5f} mm '
                      f'at ({point.x:.5f}, {point.y:.5f}) mm, {net}')
                if gap <= .0001:
                    raise ValueError(f'{side} {name}: overlap or gap within curve tolerance')
    print(f'PASS: {len(vias)} via bores clear of all four nominal opening layers')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', nargs='?', type=Path, default=Path(__file__).resolve().parent)
    check(parser.parse_args().root)
