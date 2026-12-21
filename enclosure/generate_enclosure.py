"""USB-CANFD-RS485-RS232-TTL (v3.0 / Rev C) – printable two-piece case, right-angle CN7; units mm.

Adapted from v2.0/enclosure/generate_enclosure.py. All coordinates are in PCB1's
top view. The board is a clearance model, not an electrical or assembly BOM.
The two printable parts are individually exported, then re-imported and tested.
See README.md for scope, source drawings and fastener/tolerance notes.
"""
from __future__ import annotations
import argparse
import csv
from importlib.metadata import version
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import trimesh
from shapely import LineString, box, unary_union, set_precision
from build123d import (
    BuildPart, BuildSketch, Circle, Compound, Face, Locations, Mode, Plane,
    RectangleRounded, Wire, export_step, export_stl, extrude, import_step,
)
OUT_DIR = Path(__file__).resolve().parent

# PCB & cavity dimensions (mm)
PCB_L = 80.0
PCB_W = 49.5
PCB_T = 1.6
PCB_R = 3.81
CX, CY = PCB_L / 2.0, 0.0  # (40.0, 0.0)

CLEAR_XY = 0.35
WALL = 2.2
CAV_L = PCB_L + 2 * CLEAR_XY       # 80.7
CAV_W = PCB_W + 2 * CLEAR_XY       # 50.2
CAV_R = PCB_R + CLEAR_XY           # 4.16
OUT_L = CAV_L + 2 * WALL           # 85.1
OUT_W = CAV_W + 2 * WALL           # 54.6
OUT_R = CAV_R + WALL               # 6.36


# Z = 0 on PCB underside. Recesses leave 1.4 mm of solid floor.
Z_BOT_EXT, Z_BOT_INT = -7.3, -3.4
Z_SPLIT, LIP_H, LIP_T, LIP_CLEAR = 5.0, 1.2, 1.0, 0.22
Z_TOP_INT, Z_TOP_EXT = PCB_T + 13.0, PCB_T + 15.0
SEAT = Z_BOT_EXT + 2.50
BOSS_Z = 1.70
TAP_H = 8.5
PILOT_R = 1.025   # M2.5 x 0.45, finish-drill and tap
HOLE_R = 3.175/2
CN7_Y_CLEAR = 19.15
BOSS_FLAT = 18.70
SW_X, SW_Y = 64.008, -9.144
SW_WIN = (SW_X, SW_Y, 8.0, 6.0)
TP_WIN = (16.51, -19.05, 13.80, 4.00)
LED_WINDOWS = [(3.175, cy, 3.10, 5.00) for cy in (-13.462,13.462)]
# LZTEC IB0505S-2W: pin 1, NOT the CPL origin or the case centre.
# Manufacturer's bottom view: the pins are 0.90 mm from the +Y edge
# in our top view. Pad 5 is reserved; model a tail there conservatively.
U37_X, U37_Y = 35.560, 17.272
U37_PINS = {1:'ISO_IN', 2:'GND', 4:'AGND', 5:'N/C', 6:'A5V'}
U37_RECT = (U37_X-2.21+19.65/2, U37_Y+.90-7.05/2, 19.65, 7.05)
U37_H = 10.16
MOUNT_PTS = [
    (4.0, -20.75),
    (4.0, +20.75),
    (76.0, -20.75),
    (76.0, +20.75),
]

# Exact CN7 pin centers (Pin 1 @ bottom -Y -> Pin 10 @ top +Y)
CN7_LABELS = [
    (-15.75, "CANL"),
    (-12.25, "CANH"),
    (-8.75,  "485A"),
    (-5.25,  "485B"),
    (-1.75,  "232R"),
    (+1.75,  "232T"),
    (+5.25,  "AGND"),
    (+8.75,  "TTLR"),
    (+12.25, "TTLT"),
    (+15.75, "GND"),
]


def _make_rounded_plate(length: float, width: float, radius: float, z0: float, height: float):
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((CX, CY)):
                RectangleRounded(length, width, radius)
        extrude(amount=height)
    return p.part


def _make_ring(outer_l: float, outer_w: float, outer_r: float,
               inner_l: float, inner_w: float, inner_r: float,
               z0: float, height: float):
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((CX, CY)):
                RectangleRounded(outer_l, outer_w, outer_r)
                RectangleRounded(inner_l, inner_w, inner_r, mode=Mode.SUBTRACT)
        extrude(amount=height)
    return p.part


def _make_cyl(cx: float, cy: float, radius: float, z0: float, height: float):
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((cx, cy)):
                Circle(radius)
        extrude(amount=height)
    return p.part


def _make_rounded_box(cx: float, cy: float, length: float, width: float, radius: float, z0: float, height: float):
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((cx, cy)):
                RectangleRounded(length, width, radius)
        extrude(amount=height)
    return p.part


def build_bottom_tray():
    # 1. Outer shell minus inner hollow cavity
    part = _make_rounded_plate(OUT_L, OUT_W, OUT_R, Z_BOT_EXT, Z_SPLIT - Z_BOT_EXT)
    part = part - _make_rounded_plate(CAV_L, CAV_W, CAV_R, Z_BOT_INT, Z_SPLIT - Z_BOT_INT + 0.1)

    # 2. Interlocking outer step lip rising from Z_SPLIT to Z_SPLIT + LIP_H
    part = part + _make_ring(
        OUT_L, OUT_W, OUT_R,
        OUT_L - 2 * LIP_T, OUT_W - 2 * LIP_T, max(1.0, OUT_R - LIP_T),
        Z_SPLIT, LIP_H,
    )
    # No edge rails under USB stakes or underside parts. The four bosses
    # are integral to the floor, not rings separated by their counterbores.
    for x, y in MOUNT_PTS:
        part += _make_cyl(x, y, 2.90, Z_BOT_INT, -Z_BOT_INT)
        part -= _make_cyl(x, y, 1.60, Z_BOT_EXT - .1, -Z_BOT_EXT + .2)
        part -= _make_cyl(x, y, 2.85, Z_BOT_EXT - .1, SEAT - Z_BOT_EXT + .1)
    return cut_ports(part)


def cut_ports(part):
    # Both slots cross the split line. J1 and CN7 project beyond the PCB,
    # so closed holes in a single half would trap a populated board.
    for x0, span, z0, z1 in [(-4, 15.60, -1.25, 7.85),
                             (79, 2*CN7_Y_CLEAR, .30, 10.70)]:
        with BuildPart() as cutter:
            with BuildSketch(Plane.YZ.offset(x0)):
                with Locations((0, (z0+z1)/2)):
                    RectangleRounded(span, z1-z0, .70)
            extrude(amount=5)
        part -= cutter.part
    return part


def build_top_lid():
    part = _make_rounded_plate(OUT_L, OUT_W, OUT_R, Z_SPLIT, Z_TOP_EXT-Z_SPLIT)
    part -= _make_rounded_plate(CAV_L, CAV_W, CAV_R, Z_SPLIT-.1, Z_TOP_INT-Z_SPLIT+.1)
    t = LIP_T + LIP_CLEAR
    part -= _make_ring(OUT_L+.5, OUT_W+.5, OUT_R+.25,
                       OUT_L-2*t, OUT_W-2*t, OUT_R-t, Z_SPLIT-.1, LIP_H+.30)
    part = cut_ports(part)
    # Flat on each of the two right pillars for the *horizontal* header.
    relief = _make_rounded_box(77, 0, 12, 2*BOSS_FLAT, .3, 1, Z_TOP_INT)
    for x, y in MOUNT_PTS:
        boss = _make_cyl(x, y, 2.65, BOSS_Z, Z_TOP_INT-BOSS_Z+.1)
        part += boss - relief if x > 40 else boss
        part -= _make_cyl(x, y, PILOT_R, BOSS_Z-.1, TAP_H+.1)
    for opening in [SW_WIN, TP_WIN, *LED_WINDOWS]:
        part -= _make_rounded_box(*opening, .85, Z_TOP_INT-.2, 2.4)
    return part


# Simple original single-stroke legends, no dependency on CAD fonts. Encoding:
# each point is XY, X=0..4 and Y=0..6, with '/' separating disjoint strokes.
STROKES = {
    'A':'000516364540/0242', 'B':'00063645443303/3342413000',
    'C':'46060040', 'D':'00062645412000', 'E':'46060040/0333',
    'F':'000646/0333', 'G':'460600404323', 'H':'0006/0343/4640',
    'L':'060040', 'N':'00064046', 'O':'0040460600', 'P':'0006464303',
    'R':'0006464303/1340', 'S':'460603434000', 'T':'0646/2620',
    'U':'06004046', 'V':'062046', 'W':'0600234046',
    '0':'103041453616050110', '1':'052620/0040', '2':'064643030040', '3':'06464000/1343',
    '4':'060242/4640', '5':'460603434000', '8':'0006464000/0343',
    '.':'2021', '<':'460340', '-':'0343',
}


def legends():
    # x, y, centerline height, stroke width. CN7 pin 1 faces -Y.
    yield 'USB-CANFD', 23.1, 6.8, 2.60, .48
    yield 'V3.0 C', 49.0, 6.8, 2.05, .42
    yield 'RS485-RS232-TTL', 29.9, 1.6, 2.35, .45
    yield 'UART', 10.8, 13.462, 2.00, .42
    yield 'CAN', 10.0, -13.462, 2.00, .42
    yield 'SWD', 15.2, -23.4, 1.90, .42
    yield 'R', 21.59, -23.4, 1.90, .42
    yield 'SW4', SW_X, SW_Y+5.7, 2.10, .42
    yield '2 485', 52, SW_Y+3.20, 1.95, .42
    yield '< ON', 53, SW_Y, 1.95, .42
    yield '1 CAN', 52, SW_Y-3.20, 1.95, .42
    for y, txt in CN7_LABELS:
        yield txt, 74.05, y, 2.05, .42
        yield '-', 80.30, y, 1.90, .42


def lettering(txt, x, y, h, stroke):
    paths = []
    for i, char in enumerate(txt):
        if char == ' ':
            continue
        cx = x + (i-(len(txt)-1)/2) * h * 1.15
        for path in STROKES[char].split('/'):
            line = LineString([(cx+(int(a)-2)*h/6, y+(int(b)-3)*h/6)
                               for a, b in zip(path[::2], path[1::2])])
            paths.append(line.buffer(stroke/2, cap_style='square', join_style='bevel'))
    return set_precision(unary_union(paths), .001)


def engrave(lid):
    avoid = [box(x-w/2, y-h/2, x+w/2, y+h/2)
             for x, y, w, h in [SW_WIN, TP_WIN, *LED_WINDOWS]]
    blanks, cutters = [], []
    for spec in legends():
        glyphs = lettering(*spec)
        blanks.append(box(*glyphs.bounds))
        def ring(coords):
            return Wire.make_polygon([(x, y, Z_TOP_EXT-.45) for x,y in list(coords)[:-1]])
        for shape in getattr(glyphs, 'geoms', [glyphs]):
            face = Face(ring(shape.exterior.coords), [ring(i.coords) for i in shape.interiors])
            cutters.append(extrude(face, amount=.60, dir=(0,0,1)))
    d_win = min(a.distance(b) for a in blanks for b in avoid)
    d_text = min(a.distance(b) for i,a in enumerate(blanks) for b in blanks[:i])
    print(f'Legend bbox clearances: window {d_win:.3f}, other legend {d_text:.3f} mm')
    assert d_win > .75 and d_text > .55
    result = lid - Compound(children=cutters)
    removed = lid.volume-result.volume
    assert abs(removed-.45*sum(lettering(*s).area for s in legends())) < .01
    print(f'Deboss: {len(blanks)} labels/marks, {removed:.3f} mm3 removed')
    return result


# x, y, X span, Y span, height (including allowance for joining).
# Rectangles are mechanical reserves, not package or land-pattern drawings.
BOTTOM = {
    'D15': (5.537, 0, 3.40, 3.20, 1.70),
    'D17': (68.529, -6.833, 3.40, 3.20, 1.70),
    'R40': (63.246, -7.468, 2.30, 1.30, 1.30),
    'R45': (66.802, -14.605, 1.30, 2.30, 1.30),
    'R54': (51.816, -1.575, 2.30, 1.30, 1.30),
    'C56': (13.335, -12.700, 1.30, 2.30, 1.40),
    'C57': (23.495, -3.302, 1.30, 2.30, 1.40),
    'C58': (15.240, -7.620, 2.30, 1.30, 1.40),
    **{f'R{55+i}': (x*.0254, 12.70, 1.30, 2.30, 1.30)
       for i,x in enumerate((1770,1850,1930,2010,2090))},
}
# Power-section envelopes, including an allowance for the solder joint in Z.
POWER = {
    'U39': (30.734, 16.612, 2.40, 2.15, 1.30),
    'C41': (53.467, 8.890, 1.30, 2.30, 1.40),
    'C59': (31.242, 13.589, 1.30, 2.30, 1.40),
    'C60': (44.704, 8.444, 1.30, 2.30, 1.40),
    'C61': (30.734, 11.532, 2.30, 1.30, 1.40),
}
LEDS = [(3.175, y) for y in (12.446, 14.478, -12.446, -14.478)]
SWD_X = [11.43, 13.97, 16.51, 19.05, 21.59]


def check_cpl(path):
    # Either the EasyEDA Pro UTF-16 raw PnP or our UTF-8 assembly CPL.
    raw = path.read_bytes().startswith((b'\xff\xfe',b'\xfe\xff'))
    with path.open(encoding='utf16' if raw else 'utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f,delimiter='\t' if raw else ','))
    data = {row['Designator']:row for row in rows}
    assert len(data) == len(rows)
    bottom = {ref for ref,r in data.items() if r['Layer'].lower() in ('bottom','b')}
    assert bottom == set(BOTTOM), ('Update bottom reserves', bottom ^ set(BOTTOM))
    top = {'J1':(4,0), 'CN7':(75,0), 'SW4':(SW_X,SW_Y),
           'U37':(U37_X+2.5*2.54,U37_Y), **POWER}   # midpoint of outer leads
    top.update({f'LED{n}':p for n,p in enumerate(LEDS, 8)})
    for ref,(x,y,*_) in {**BOTTOM,**top}.items():
        row = data[ref]
        if ref in top:
            assert row['Layer'].lower() in ('top','t'), ref
        xy = [float(row[c].removesuffix('mm')) for c in ['Mid X','Mid Y']]
        assert np.allclose(xy, [x,y], atol=.002, rtol=0), (ref, xy, x, y)
    angles = {'SW4':90,'J1':270,'CN7':90,'U37':0,'U39':180,
              'C41':90,'C56':90,'C57':90,'C58':180,'C59':270,'C60':270,'C61':0,
              'R40':180,'R45':270,'R54':0,'D15':0,'D17':0,
              **{f'R{i}':270 for i in range(55,60)}}
    for ref,angle in angles.items():
        assert float(data[ref]['Rotation'])%360 == angle, ref
    print(f'{path.name}: {len(top)} top-level reserves, {len(angles)} rotations, all {len(bottom)} underside centres OK')


def check_ipc(path):
    expected = {}
    def add(ref,pin,net,x,y):
        expected[ref,str(pin)] = (net,x,y)
    for i,(x,net) in enumerate(zip(SWD_X,['VCC','SWDIO','SWCLK','GND','NRST']),1):
        add('TP1',i,net,x,-19.05)
    for i,net in U37_PINS.items():
        add('U37',i,net,U37_X+2.54*(i-1),U37_Y)
    labels={'TTLR':'TTL_RX','TTLT':'TTL_TX','232T':'232_TX','232R':'232_RX'}
    for i,(y,label) in enumerate(CN7_LABELS,1):
        add('CN7',i,labels.get(label,label),75,y)
    for i,(net,signx,signy) in enumerate([('CAN_RT',1,-1), ('RT_B',1,1),
                                         ('485A',-1,1), ('CANH',-1,-1)],1):
        add('SW4',i,net,SW_X+signx*3.810,SW_Y+signy*.635)
    for line in path.read_text(encoding='ascii').splitlines():
        if line[:3] not in ('317','327'):
            continue
        ref,pin = line[20:26].strip(), line[27:31].strip()
        if ref not in ('CN7','U37','SW4','TP1'):
            continue
        net,x,y = expected.pop((ref,pin))
        assert line[3:20].strip() == net, (ref,pin,net)
        actual = np.array([int(line[42:49]),int(line[50:57])])*.00254
        assert np.allclose(actual,[x,y],atol=.003,rtol=0), (ref,pin,actual,x,y)
    assert not expected, expected
    print(f'{path.name}: CN7, TP1, U37, SW4 (24 pad positions and nets) OK')


def check_gerber(path):
    with ZipFile(path) as z:
        drill = z.read('Drill_NPTH_Through.DRL').decode('ascii')
        plated = z.read('Drill_PTH_Through.DRL').decode('ascii')
        gko = z.read('Gerber_BoardOutlineLayer.GKO').decode('ascii')
    assert '%FSLAX45Y45*%' in gko and '%MOMM*%' in gko
    def by_diameter(src,diameter):
        assert 'METRIC,' in src
        sizes = {}
        holes = []
        for row in src.splitlines():
            if row.startswith('T') and 'C' in row:
                tool,d = row.split('C')
                sizes[tool] = float(d)
            elif row.startswith('T'):
                active = sizes[row]
            elif row.startswith('X') and abs(active-diameter)<.001:
                holes.append(tuple(map(float,row[1:].split('Y'))))
        return holes
    holes = by_diameter(drill,2*HOLE_R)
    assert sorted(holes)==sorted(MOUNT_PTS), holes
    plated_holes = by_diameter(plated,1.0)
    for pin in U37_PINS:
        xy = U37_X+(pin-1)*2.54, U37_Y
        assert sum(np.allclose(h,xy,atol=.002,rtol=0) for h in plated_holes)==1, ('U37',pin,xy)
    coords = np.array([(int(x),int(y)) for x,y in re.findall(
        r'G0[12]X(-?\d+)Y(-?\d+)',gko)]) * .00001
    a,b,c=PCB_L,PCB_W/2,PCB_R
    outline = [(0,c-b),(0,b-c),(c,b),(a-c,b),(a,b-c),(a,c-b),(a-c,-b),(c,-b),(0,c-b)]
    assert np.allclose(coords,outline,atol=.001,rtol=0)
    ij = [(int(i),int(j)) for i,j in re.findall(r'G02X-?\d+Y-?\d+I(-?\d+)J(-?\d+)',gko)]
    assert np.allclose(np.array(ij)*.00001, [(c,0),(0,-c),(-c,0),(0,c)], atol=.001,rtol=0)
    print(f'{path.name}: GKO, 4 NPTH mounts D{HOLE_R*2:.3f} and 5 U37 PTH D1.000 mm OK')


def named(part, name):
    part.label = name
    return part


def reference():
    board = _make_rounded_plate(PCB_L, PCB_W, PCB_R, 0, PCB_T)
    for x,y in MOUNT_PTS:
        board -= _make_cyl(x,y,HOLE_R,-.1,PCB_T+.2)
    refs = {'PCB':board}
    # J1 shell x=-1.084..6.266; CN7 mating face x=83.0.
    for ref, dim in {
        'J1': (2.591, 0, 7.35, 8.94, 3.26),
        'CN7': (78.4, 0, 9.20, 36.0, 7.30),
        'U37': (*U37_RECT, U37_H),
        **POWER,
        'SW4': (SW_X, SW_Y, 6.20, 3.67, 2.50),
        **{f'LED{n}': (*p, 1.60, .90, 1.2) for n,p in enumerate(LEDS, 8)},
    }.items():
        refs[ref] = _make_rounded_box(*dim[:4], .05, PCB_T, dim[-1])
    for n,x in enumerate(SWD_X, 1):
        refs[f'Probe{n}'] = _make_cyl(x,-19.05,.65,PCB_T,.035)
    for ref, (x,y,w,l,h) in BOTTOM.items():
        refs[ref] = _make_rounded_box(x,y,w,l,.10,-h,h)
    for n,(x,y) in enumerate([(75,y) for y,_ in CN7_LABELS] +
                              [(U37_X+(i-1)*2.54,U37_Y) for i in U37_PINS]):
        refs[f'Tail{n+1}'] = _make_cyl(x,y,.65,-2.50,2.50)
    for x in (1.516, 5.716):
        for y in (-4.325, 4.325):
            refs[f'J1_stake_{x}_{y}'] = _make_rounded_box(x,y,2.1,1.05,.1,-1.2,1.2)
    return refs


def no_clash(note, a, b):
    collision = a & b
    volume = 0. if not collision else collision.volume
    print(f'{note}: common volume {volume:.6f} mm3')
    assert volume < 1e-5, note


def verify_geometry(bot, top, parts):
    # Check the two shell parts against the reference envelopes.
    refs = Compound(children=list(parts.values()))
    no_clash('Tray / lid', bot, top)
    no_clash('Tray / reference stack', bot, refs)
    no_clash('Lid / reference stack', top, refs)
    # Check the whole insertion sweep of both protruding bodies, not only
    # their seated positions. PCB periphery fits the vertical cavity.
    for ref,x,w,l,h in [('J1',2.591,7.35,8.94,3.26),('CN7',78.4,9.20,36.,7.30)]:
        no_clash(f'Tray / {ref} descent', bot, _make_rounded_box(x,0,w,l,.05,PCB_T,12))
        no_clash(f'Lid / {ref} ascent', top, _make_rounded_box(x,0,w,l,.05,-3,3+PCB_T+h))
    for ref,x0,x1,span,z0,z1 in [('USB plug',-4,-.5,14,-.2,6.8),
                                 ('CN7 access',80.4,85,37.2,.90,10.10)]:
        gauge = _make_rounded_box((x0+x1)/2,0,x1-x0,span,.05,z0,z1-z0)
        for part in (bot,top):
            no_clash(f'{ref} / {part.label}', part, gauge)
    # A clear tool path down to both sliders over the full stroke. Also
    # check probe cylinders aligned to the SWD + NRST positions.
    sliders = _make_rounded_box(SW_X,SW_Y,6.6,4.1,.08,PCB_T+2.5,17)
    no_clash('SW4 access gauge / lid', sliders, top)
    no_clash('Five probe axes / lid',
             Compound(children=[_make_cyl(x,-19.05,.75,PCB_T,18) for x in SWD_X]), top)
    no_clash('Four LED axes / lid',
             Compound(children=[_make_cyl(x,y,.85,PCB_T,18) for x,y in LEDS]), top)
    # Clearance from nominal CN7 to the right-hand flats (critical in Y).
    gap = top.distance_to(parts['CN7'])
    assert gap > .695
    print(f'CN7 / lid min gap {gap:.3f} mm; CN7 / side edges {CN7_Y_CLEAR-18:.2f} mm')
    roof = top.distance_to(parts['U37'])
    assert abs(roof - (Z_TOP_INT-PCB_T-U37_H)) < .001
    print(f'Roof / U37 {roof:.3f} mm; PCB XY allowance {CLEAR_XY:.2f} each')
    # Include the specified 2.21 +/- 0.50 mm pin-1 offset plus +/- 0.25
    # for unmarked body dimensions. Not an assembly tolerance stack-up.
    x,y,w,l = U37_RECT
    worst = box(x-w/2-.50, y-l/2-.50, x+w/2+.75, y+l/2+.25)
    gaps = {}
    for ref,(u,v,a,b,_) in POWER.items():
        gaps[ref] = worst.distance(box(u-a/2,v-b/2,u+a/2,v+b/2))
    assert min(gaps.values()) > 0, gaps
    print('U37 expanded XY envelope gap (mm):', *(f'{r}={d:.3f}' for r,d in gaps.items()))
    for group in [list(POWER),list(BOTTOM)]:
        for i,ref in enumerate(group):
            for other in group[:i]:
                assert parts[ref].distance_to(parts[other]) > 0, (ref,other)
    tails = Compound(children=[body for r,body in parts.items() if r.startswith('Tail')])
    no_clash('Trimmed tails / underside SMDs', tails,
             Compound(children=[parts[r] for r in BOTTOM]))
    smd = min(bot.distance_to(parts[x]) for x in BOTTOM)
    print(f'Tray / {len(BOTTOM)} underside SMDs min {smd:.3f} mm; trimmed lead gap {-Z_BOT_INT-2.5:.2f} mm')
    assert smd > 1.65
    engagement = SEAT+12-BOSS_Z
    assert 5 < engagement < TAP_H-1.5
    print(f'M2.5x12: thread engagement {engagement:.2f} mm, remaining bore {TAP_H-engagement:.2f} mm')
    # Verify an unbroken head seat and stem path through all four NPTHs.
    for n,(x,y) in enumerate(MOUNT_PTS, 1):
        gauge = _make_cyl(x,y,2.50,SEAT-2.1,2.1) + _make_cyl(x,y,1.25,SEAT,-SEAT+PCB_T)
        no_clash(f'Fastener {n} / tray + board', gauge,
                 Compound(children=[bot,parts['PCB']]))


def emit(part, key):
    root = OUT_DIR / f'USB_CANFD_RS485_RS232_TTL_{key}'
    step, stl = root.with_suffix('.step'), root.with_suffix('.stl')
    assert part.is_valid and len(part.solids()) == 1
    export_step(part, str(step))
    export_stl(part, str(stl), tolerance=.035, angular_tolerance=.12)
    reloaded = import_step(str(step))
    assert reloaded.is_valid and len(reloaded.solids()) == 1
    assert abs(reloaded.volume - part.volume) < .001
    mesh = trimesh.load_mesh(str(stl))
    assert mesh.is_volume and mesh.is_watertight and mesh.body_count == 1
    assert abs(mesh.volume - part.volume) / part.volume < .001
    print(f'{key}: STEP valid 1 solid {reloaded.volume:.3f} mm3; '
          f'STL watertight {mesh.is_watertight}, {mesh.body_count} body '
          f'{mesh.volume:.3f} mm3, bounds {np.round(mesh.bounds,3).tolist()}')
    return mesh


def compare_b2(folder, bot, top, parts):
    """Optional reuse check, comparing against exported v2.0 (Rev B.2) files."""
    def unique_verts(path, lid):
        m = trimesh.load_mesh(str(path))
        t = m.triangles
        if lid:
            # The coplanar outside skin is re-triangulated when its
            # engraving changes. Keep every edge wall and recess except
            # the title / version deboss block on the outside face.
            skin = np.all(np.abs(t[:,:,2]-Z_TOP_EXT)<.001, axis=1)
            mark = np.all((t[:,:,0]>5.0) & (t[:,:,0]<65.0)
                          & (t[:,:,1]>-1.0) & (t[:,:,1]<10.0)
                          & (t[:,:,2]>Z_TOP_EXT-.46), axis=1)
            t = t[~skin & ~mark]
        pts = np.unique(np.round(t.reshape(-1, 3), 4), axis=0)
        return len(t), pts
    def old_engraved_area():
        return (lettering('CANABLE FD',29.3,4.8,4.20,.80).area
                + lettering('B.2',60.6,5.0,2.40,.45).area)
    def new_engraved_area():
        return (lettering('USB-CANFD',23.1,6.8,2.60,.48).area
                + lettering('V3.0 C',49.0,6.8,2.05,.42).area
                + lettering('RS485-RS232-TTL',29.9,1.6,2.35,.45).area)
    ref = Compound(children=list(parts.values()))
    for key,new in [('Bottom',bot),('Top',top)]:
        old_name = f'CANable_CANFD_{key}'
        new_name = f'USB_CANFD_RS485_RS232_TTL_{key}'
        old = import_step(str(folder/(old_name+'.step')))
        assert old.is_valid and len(old.solids()) == 1
        delta = 0
        if key=='Top':
            delta = .45*(old_engraved_area()-new_engraved_area())
        assert abs(new.volume-old.volume-delta) < .005, (key, new.volume-old.volume, delta)
        n_old, v_old = unique_verts(folder/(old_name+'.stl'),key=='Top')
        n_new, v_new = unique_verts(OUT_DIR/(new_name+'.stl'),key=='Top')
        assert np.array_equal(v_old, v_new), (key, len(v_old), len(v_new))
        print(f'{key} vs v2.0 (B.2): {len(v_old)} unique vertices match (tris {n_old}/{n_new}) outside title block/outer lid plane; '
              f'STEP volume change {new.volume-old.volume:.3f} mm3 as expected')
        no_clash(f'v2.0 (B.2) {key} / v3.0 (Rev C) reference stack',old,ref)


def preview(bot, top):
    """Orthographic projections of exported STL triangles; no CAD font needed."""
    scale = 2
    img = Image.new('RGB', (1750*scale,1100*scale), '#F2F5F6')
    d = ImageDraw.Draw(img)
    dark, teal, gold = '#102F41', '#087D80', '#EFAB3B'
    def rect(points, fill):
        d.rectangle(tuple(round(x*scale) for x in points), fill=fill)
    def title(x,y,s,size=22,col=dark):
        d.text((x*scale,y*scale),s,fill=col,font=ImageFont.load_default(size*scale))
    def plane(mesh, color, x0,y0,k,axis=2,sign=1,limit=None,deboss=False):
        # Sort only front-facing planar faces by depth. For side views
        # display the exterior wall profiles, not the distant inside walls.
        tri = mesh.triangles
        depth = sign*tri[:,:,axis].mean(axis=1)
        for i in np.argsort(depth):
            if mesh.face_normals[i,axis]*sign < .99999:
                continue
            if limit is not None and depth[i] < limit:
                continue
            pts = tri[i][:,[0,1] if axis==2 else [1,2]].copy()
            if axis == 0:
                pts[:,0] *= sign
            xy = np.rint((pts*[k,-k]+[x0,y0])*scale)
            shade = color(depth[i]) if callable(color) else color
            if deboss and abs(depth[i] - (Z_TOP_EXT-.45)) < .001:
                shade = '#F1F8F9'
            d.polygon([tuple(p) for p in xy], fill=shade)
    rect((0,0,1750,104),dark)
    title(55,28,'USB-CANFD-RS485-RS232-TTL   /   V3.0 (REV C)',31,'white')
    title(1000,35,'CASE    85.1 x 54.6 x 23.9 mm    /    PCB    80 x 49.5 mm',24,'#BFE9DF')
    for x,s in [(55,'01    Lid   /   outside'),(913,'02    Tray   /   PCB removed')]:
        title(x,135,s,26)
    for x in (80,932):
        rect((x-23,197,x+739,685),'#AED2D0')
    def tray(z):
        return dark if z > -1 else '#6B93A0'
    plane(top, dark,80,441,8.92,deboss=True)
    plane(bot, tray,932,441,8.92)
    title(56,711,'SW4   /   ON toward USB    -    1 CAN, 2 RS485    -    R = NRST',22,teal)
    title(913,711,'Four integral supports    /    M2.5 x 12 nylon    /    3.4 mm cavity',22,teal)
    rect((55,772,1693,774),'#B4CED3')
    for x,sign,txt,limit in [(55,-1,'03    USB-C   /   left wall',2.54),
                              (913,1,'04    CN7   /   right wall',82.54)]:
        title(x,795,txt,26)
        x0,y0,k = x+375,985,8.2
        rect((x0-20.2*k,y0-Z_TOP_EXT*k, x0+20.2*k,y0-Z_BOT_EXT*k),gold)
        for m,c in [(bot,'#6B93A0'),(top,dark)]:
            plane(m,c,x0,y0,k,axis=0,sign=sign,limit=limit)
    img.resize((1750,1100),Image.Resampling.LANCZOS).save(OUT_DIR/'preview_enclosure.png')


def main():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled: do not use -O')
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--cpl',type=Path,help='Optional Rev C placement CSV cross-check')
    cli.add_argument('--ipc',type=Path,help='Optional Rev C IPC-D-356A cross-check')
    cli.add_argument('--gerber',type=Path,help='Optional Rev C Gerber ZIP for GKO and drills')
    cli.add_argument('--compare-b2',type=Path,help='Optional path to the previous B.2 enclosure folder')
    cli.add_argument('--check-only',action='store_true',help='Validate existing export files without rewriting them')
    args = cli.parse_args()
    print('Rev C enclosure: python',sys.version.split()[0],
          *(f'{p}={version(p)}' for p in ('build123d','trimesh','shapely','numpy','pillow')))
    if args.cpl:
        check_cpl(args.cpl)
    if args.ipc:
        check_ipc(args.ipc)
    if args.gerber:
        check_gerber(args.gerber)
    print('Body boxes: U37 x33.350..53.000 y11.122..18.172; '
          'CN7 x73.8..83 y+/-18; SW4 x64.008 y-9.144')
    if args.check_only:
        bot = named(import_step(str(OUT_DIR/'USB_CANFD_RS485_RS232_TTL_Bottom.step')),'Tray')
        top = named(import_step(str(OUT_DIR/'USB_CANFD_RS485_RS232_TTL_Top.step')),'Lid')
    else:
        bot = named(build_bottom_tray(),'Tray')
        top = named(engrave(build_top_lid()),'Lid')
    parts = reference()
    verify_geometry(bot,top,parts)
    if args.check_only:
        for part,key in [(bot,'Bottom'),(top,'Top')]:
            assert part.is_valid and len(part.solids()) == 1
            mesh = trimesh.load_mesh(str(OUT_DIR/f'USB_CANFD_RS485_RS232_TTL_{key}.stl'))
            assert mesh.is_volume and mesh.is_watertight and mesh.body_count==1
            assert abs(mesh.volume-part.volume)/part.volume < .001
            print(f'{key}: STEP 1 solid, STL 1 body watertight, volumes {part.volume:.3f} / {mesh.volume:.3f} mm3')
    else:
        bottom_mesh = emit(bot,'Bottom')
        top_mesh = emit(top,'Top')
    asm = Compound(children=[bot,top]+[named(p,k) for k,p in parts.items()])
    asm_path = OUT_DIR/'USB_CANFD_RS485_RS232_TTL_Assembly.step'
    if not args.check_only:
        export_step(asm,str(asm_path))
    check = import_step(str(asm_path))
    assert check.is_valid and len(check.solids()) == len(parts)+2
    reload = {body.label:body for body in check.children}
    spec = {'Tray':bot,'Lid':top,**parts}
    assert reload.keys() == spec.keys()
    for ref,body in spec.items():
        a,b = body.bounding_box(),reload[ref].bounding_box()
        assert np.allclose([tuple(a.min),tuple(a.max)],[tuple(b.min),tuple(b.max)],
                           atol=.001,rtol=0), ref
        assert abs(body.volume-reload[ref].volume) < .001, ref
    print(f'Assembly STEP valid ({len(check.solids())} solids; labels, bounds, volumes verified)')
    if args.compare_b2:
        compare_b2(args.compare_b2,bot,top,parts)
    if not args.check_only:
        preview(bottom_mesh,top_mesh)
    print('PASS: model-level checks only. Trial print and populated-board fit test required.')


if __name__ == '__main__':
    main()
