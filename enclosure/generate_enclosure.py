"""USB-CANFD-RS485-RS232-TTL (v3.0 / Rev C) – industrial-design two-piece case.

Units: mm. All coordinates are in PCB1's top view (origin at left PCB edge
midpoint, +X toward CN7, +Y toward CN7 pin 10, Z=0 on PCB underside).

Key v3.3.0 upgrades:
  - Slimmer body: 84.8 x 54.3 x 21.4 mm (2.5 mm thinner than v3.2.1).
  - Support-free 45-deg chamfers (1.5 mm top, 1.2 mm bottom), split-line shadow
    V-groove, and subtle vertical side-wall grip flutes on both long edges.
  - Two-stage stepped Type-C (J1) bezel: 9.60 x 3.96 mm inner collar (0.33 mm
    side / 0.35 mm top-bottom gap hugging the metal shell) + shallow 12.8 x 7.0 mm
    outer plug recess (1.28 mm deep, flared entry bevel) to hide PCB voids.
  - Tight CN7 (10P green terminal) window: 36.80 x 8.05 mm (0.40 mm side,
    0.35 mm bottom, 0.40 mm top gap) with 0.40 mm outer chamfer.
  - Refined pill-shaped LED, SW4, and TP1 (SWD) windows with outer entry bevels.
  - TrueType DejaVu Sans Bold debossed (0.40 mm) faceplate with vertical pinout
    divider and isolation barrier marker between AGND (1-7) and TTLR (8-10).
  - Composite preview with orthographic views + shaded 3D isometric hero render.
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
from shapely import box
from build123d import (
    Align, BuildPart, BuildSketch, Circle, Compound, Face, FontStyle,
    Locations, Mode, Plane, Rectangle, RectangleRounded, Text, Wire,
    export_step, export_stl, extrude, import_step, loft,
)

OUT_DIR = Path(__file__).resolve().parent

# PCB & cavity dimensions (mm)
PCB_L = 80.0
PCB_W = 49.5
PCB_T = 1.6
PCB_R = 3.81
CX, CY = PCB_L / 2.0, 0.0  # (40.0, 0.0)

CLEAR_XY = 0.30
WALL = 2.10
CAV_L = PCB_L + 2 * CLEAR_XY       # 80.60
CAV_W = PCB_W + 2 * CLEAR_XY       # 50.10
CAV_R = PCB_R + CLEAR_XY           # 4.11
OUT_L = CAV_L + 2 * WALL           # 84.80 (X: -2.40 .. +82.40)
OUT_W = CAV_W + 2 * WALL           # 54.30 (Y: -27.15 .. +27.15)
OUT_R = CAV_R + WALL               # 6.21

# Z = 0 on PCB underside. Slimmer 21.4 mm total height (-6.60 .. +14.80).
Z_BOT_EXT, Z_BOT_INT = -6.60, -3.10
Z_SPLIT, LIP_H, LIP_T, LIP_CLEAR = 5.00, 1.20, 1.00, 0.20
Z_TOP_INT, Z_TOP_EXT = PCB_T + 11.40, PCB_T + 13.20  # 13.00 / 14.80
TOP_CHAMFER = 1.50
BOT_CHAMFER = 1.20
GROOVE_DEPTH = 0.40
GROOVE_HALF_H = 0.40

SEAT = Z_BOT_EXT + 2.30            # -4.30 (2.30 mm counterbore depth)
BOSS_Z = 1.70
TAP_H = 8.50
PILOT_R = 1.025                    # M2.5 x 0.45, finish-drill and tap
HOLE_R = 3.175 / 2

# Port geometry (derived directly from J1 & CN7 physical envelopes)
# J1 shell: X=-1.084..6.266, Y=-4.47..+4.47 (8.94), Z=1.60..4.86 (3.26)
# TYPE-C-31-M-12 metal front shell is a rounded stadium (R≈1.10 mm).
J1_INNER_W, J1_INNER_H, J1_INNER_R = 9.64, 3.96, 1.35
J1_OUTER_W, J1_OUTER_H, J1_OUTER_R = 12.80, 7.00, 3.30
J1_Z_MID = 3.23                    # (1.60 + 4.86) / 2
J1_STEP_X = -1.12                  # inner collar stops just ahead of J1 face
J1_OUTER_BEVEL = 0.45

# CN7 header: X=73.8..83.0, Y=-18.0..+18.0 (36.0), Z=1.60..8.90 (7.30)
CN7_WIN_W, CN7_WIN_H, CN7_WIN_R = 36.80, 8.05, 0.45
CN7_Z0, CN7_Z1 = 1.25, 9.30
CN7_Z_MID = (CN7_Z0 + CN7_Z1) / 2.0  # 5.275
CN7_OUTER_BEVEL = 0.40
BOSS_FLAT = 18.55

# Top windows (refined pill/rounded slots with 0.40 mm outer bevel)
SW_X, SW_Y = 64.008, -9.144
SW_WIN = (SW_X, SW_Y, 7.20, 4.80, 0.80)
TP_WIN = (16.51, -19.05, 13.20, 3.20, 1.45)
LED_WINDOWS = [(3.175, cy, 2.20, 4.20, 1.05) for cy in (-13.462, 13.462)]

# LZTEC / Mornsun IB0505S-2W: pin 1 reference (top view)
U37_X, U37_Y = 35.560, 17.272
U37_PINS = {1: 'ISO_IN', 2: 'GND', 4: 'AGND', 5: 'N/C', 6: 'A5V'}
U37_RECT = (U37_X - 2.21 + 19.65 / 2, U37_Y + 0.90 - 7.05 / 2, 19.65, 7.05)
U37_H = 10.16

MOUNT_PTS = [
    (4.0, -20.75),
    (4.0, +20.75),
    (76.0, -20.75),
    (76.0, +20.75),
]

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

# Debossed faceplate styling
DEBOSS_DEPTH = 0.40
FONT_NAME = "DejaVu Sans"
FONT_STYLE = FontStyle.BOLD


# ==============================================================================
# Primitive Helpers
# ==============================================================================

def _make_rounded_plate(length: float, width: float, radius: float, z0: float, height: float):
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((CX, CY)):
                RectangleRounded(length, width, radius)
        extrude(amount=height)
    return p.part


def _make_beveled_frustum_z(l0: float, w0: float, r0: float, z0: float,
                            l1: float, w1: float, r1: float, z1: float):
    """Support-free lofted rounded rectangle between two XY planes."""
    with BuildPart() as p:
        with BuildSketch(Plane.XY.offset(z0)):
            with Locations((CX, CY)):
                RectangleRounded(l0, w0, r0)
        with BuildSketch(Plane.XY.offset(z1)):
            with Locations((CX, CY)):
                RectangleRounded(l1, w1, r1)
        loft()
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


def _make_yz_capsule(x0: float, x1: float, y_center: float, z_center: float,
                     w: float, h: float, r: float):
    with BuildPart() as p:
        with BuildSketch(Plane.YZ.offset(x0)):
            with Locations((y_center, z_center)):
                RectangleRounded(w, h, r)
        extrude(amount=x1 - x0)
    return p.part


def _make_yz_loft(x0: float, w0: float, h0: float, r0: float,
                  x1: float, w1: float, h1: float, r1: float,
                  z_center: float, y_center: float = 0.0):
    with BuildPart() as p:
        with BuildSketch(Plane.YZ.offset(x0)):
            with Locations((y_center, z_center)):
                RectangleRounded(w0, h0, r0)
        with BuildSketch(Plane.YZ.offset(x1)):
            with Locations((y_center, z_center)):
                RectangleRounded(w1, h1, r1)
        loft()
    return p.part


# ==============================================================================
# Enclosure Solid Builders
# ==============================================================================

def _cut_shadow_groove(part, is_lid: bool):
    """Subtle 0.40 mm deep x 0.80 mm tall 45-deg V-groove along the split line."""
    in_l = OUT_L - 2 * GROOVE_DEPTH
    in_w = OUT_W - 2 * GROOVE_DEPTH
    in_r = max(1.0, OUT_R - GROOVE_DEPTH)
    if is_lid:
        # Upper half of V-groove: Z_SPLIT .. Z_SPLIT + GROOVE_HALF_H
        outer = _make_beveled_frustum_z(
            OUT_L + 0.4, OUT_W + 0.4, OUT_R + 0.2, Z_SPLIT - 0.02,
            OUT_L + 0.4, OUT_W + 0.4, OUT_R + 0.2, Z_SPLIT + GROOVE_HALF_H,
        )
        inner = _make_beveled_frustum_z(
            in_l, in_w, in_r, Z_SPLIT - 0.02,
            OUT_L, OUT_W, OUT_R, Z_SPLIT + GROOVE_HALF_H,
        )
        return part - (outer - inner)
    else:
        # Lower half of V-groove: Z_SPLIT - GROOVE_HALF_H .. Z_SPLIT
        outer = _make_beveled_frustum_z(
            OUT_L + 0.4, OUT_W + 0.4, OUT_R + 0.2, Z_SPLIT - GROOVE_HALF_H,
            OUT_L + 0.4, OUT_W + 0.4, OUT_R + 0.2, Z_SPLIT + 0.02,
        )
        inner = _make_beveled_frustum_z(
            OUT_L, OUT_W, OUT_R, Z_SPLIT - GROOVE_HALF_H,
            in_l, in_w, in_r, Z_SPLIT + 0.02,
        )
        return part - (outer - inner)


def _cut_grip_flutes(lid):
    """5 subtle vertical pill-shaped grip flutes on each long wall of the lid."""
    cutters = []
    flute_depth = 0.38
    flute_w = 1.20
    flute_h = 5.60
    flute_r = 0.55
    z_mid = 9.30  # Z = 6.50 .. 12.10, cleanly between groove and top chamfer
    x_positions = [CX + (i - 2) * 3.20 for i in range(5)]
    y_bot_outer = CY - OUT_W / 2.0
    y_top_outer = CY + OUT_W / 2.0
    for x in x_positions:
        with BuildPart() as c_neg:
            with BuildSketch(Plane.XZ.offset(-y_bot_outer)):
                with Locations((x, z_mid)):
                    RectangleRounded(flute_w, flute_h, flute_r)
            extrude(amount=-flute_depth)
        cutters.append(c_neg.part)
        with BuildPart() as c_pos:
            with BuildSketch(Plane.XZ.offset(-y_top_outer)):
                with Locations((x, z_mid)):
                    RectangleRounded(flute_w, flute_h, flute_r)
            extrude(amount=flute_depth)
        cutters.append(c_pos.part)
    return lid - Compound(children=cutters)


def cut_ports(part):
    """Tight stepped Type-C (J1) bezel on left wall and snug CN7 window on right wall."""
    x_left_ext = CX - OUT_L / 2.0     # -2.40
    x_right_ext = CX + OUT_L / 2.0    # 82.40

    # 1. Left wall: J1 Type-C stepped bezel
    # 1a. Inner tight collar hugging J1 metal shell (0.35 mm side / 0.35 mm Z gap).
    #     Rounded bottom follows J1; vertical upper cheeks up to Z_SPLIT allow
    #     straight drop-in PCB assembly without pinching J1 during installation.
    part -= _make_yz_capsule(
        J1_STEP_X - 0.10, 0.50,
        0.0, J1_Z_MID,
        J1_INNER_W, J1_INNER_H, J1_INNER_R,
    )
    part -= _make_yz_capsule(
        J1_STEP_X - 0.10, 0.50,
        0.0, (J1_Z_MID + 5.05) / 2.0,
        J1_INNER_W, 5.05 - J1_Z_MID, 0.25,
    )
    # 1b. Shallow outer plug recess (1.28 mm deep from outer left face)
    part -= _make_yz_capsule(
        x_left_ext - 0.50, J1_STEP_X,
        0.0, J1_Z_MID,
        J1_OUTER_W, J1_OUTER_H, J1_OUTER_R,
    )
    # 1c. Flared 45-deg entry bevel on outer left face
    part -= _make_yz_loft(
        x_left_ext - 0.05, J1_OUTER_W + 2 * (J1_OUTER_BEVEL + 0.05), J1_OUTER_H + 2 * (J1_OUTER_BEVEL + 0.05), J1_OUTER_R + J1_OUTER_BEVEL,
        x_left_ext + J1_OUTER_BEVEL, J1_OUTER_W, J1_OUTER_H, J1_OUTER_R,
        J1_Z_MID,
    )

    # 2. Right wall: snug CN7 (10P green terminal) window
    part -= _make_yz_capsule(
        79.40, x_right_ext + 0.60,
        0.0, CN7_Z_MID,
        CN7_WIN_W, CN7_WIN_H, CN7_WIN_R,
    )
    # Outer 45-deg chamfer around CN7 window
    part -= _make_yz_loft(
        x_right_ext - CN7_OUTER_BEVEL, CN7_WIN_W, CN7_WIN_H, CN7_WIN_R,
        x_right_ext + 0.05, CN7_WIN_W + 2 * (CN7_OUTER_BEVEL + 0.05), CN7_WIN_H + 2 * (CN7_OUTER_BEVEL + 0.05), CN7_WIN_R + CN7_OUTER_BEVEL,
        CN7_Z_MID,
    )
    return part


def build_bottom_tray():
    # Outer shell with 1.20 mm x 45-deg bottom chamfer
    part = _make_beveled_frustum_z(
        OUT_L - 2 * BOT_CHAMFER, OUT_W - 2 * BOT_CHAMFER, max(1.0, OUT_R - BOT_CHAMFER), Z_BOT_EXT,
        OUT_L, OUT_W, OUT_R, Z_BOT_EXT + BOT_CHAMFER,
    )
    part += _make_rounded_plate(OUT_L, OUT_W, OUT_R, Z_BOT_EXT + BOT_CHAMFER, Z_SPLIT - (Z_BOT_EXT + BOT_CHAMFER))
    # Hollow interior cavity
    part -= _make_rounded_plate(CAV_L, CAV_W, CAV_R, Z_BOT_INT, Z_SPLIT - Z_BOT_INT + 0.10)
    # Interlocking alignment lip
    part += _make_ring(
        OUT_L, OUT_W, OUT_R,
        OUT_L - 2 * LIP_T, OUT_W - 2 * LIP_T, max(1.0, OUT_R - LIP_T),
        Z_SPLIT, LIP_H,
    )
    # Subtle lower shadow V-groove along outer split seam
    part = _cut_shadow_groove(part, is_lid=False)
    # Integral PCB support bosses + M2.5 pan-head counterbores
    for x, y in MOUNT_PTS:
        part += _make_cyl(x, y, 2.90, Z_BOT_INT, -Z_BOT_INT)
        part -= _make_cyl(x, y, 1.55, Z_BOT_EXT - 0.10, -Z_BOT_EXT + 0.20)
        part -= _make_cyl(x, y, 2.85, Z_BOT_EXT - 0.10, SEAT - Z_BOT_EXT + 0.10)
    return cut_ports(part)


def build_top_lid():
    # Outer shell with 1.50 mm x 45-deg top chamfer
    part = _make_rounded_plate(OUT_L, OUT_W, OUT_R, Z_SPLIT, (Z_TOP_EXT - TOP_CHAMFER) - Z_SPLIT)
    part += _make_beveled_frustum_z(
        OUT_L, OUT_W, OUT_R, Z_TOP_EXT - TOP_CHAMFER,
        OUT_L - 2 * TOP_CHAMFER, OUT_W - 2 * TOP_CHAMFER, max(1.0, OUT_R - TOP_CHAMFER), Z_TOP_EXT,
    )
    # Hollow interior cavity
    part -= _make_rounded_plate(CAV_L, CAV_W, CAV_R, Z_SPLIT - 0.10, Z_TOP_INT - Z_SPLIT + 0.10)
    # Interlocking lip recess
    t = LIP_T + LIP_CLEAR
    part -= _make_ring(
        OUT_L + 0.50, OUT_W + 0.50, OUT_R + 0.25,
        OUT_L - 2 * t, OUT_W - 2 * t, OUT_R - t,
        Z_SPLIT - 0.10, LIP_H + 0.30,
    )
    # Split-line shadow groove & grip flutes
    part = _cut_shadow_groove(part, is_lid=True)
    part = _cut_grip_flutes(part)
    # Stepped Type-C and tight CN7 ports
    part = cut_ports(part)
    # Integral tap bosses (right pair flattened cleanly away from CN7)
    relief = _make_rounded_box(77.0, 0.0, 12.0, 2 * BOSS_FLAT, 0.30, 1.0, Z_TOP_INT)
    for x, y in MOUNT_PTS:
        boss = _make_cyl(x, y, 2.65, BOSS_Z, Z_TOP_INT - BOSS_Z + 0.10)
        part += boss - relief if x > 40 else boss
        part -= _make_cyl(x, y, PILOT_R, BOSS_Z - 0.10, TAP_H + 0.10)
    # Refined top windows + crisp 0.40 mm outer bevel
    bev = 0.40
    for cx, cy, w, h, r in [SW_WIN, TP_WIN, *LED_WINDOWS]:
        part -= _make_rounded_box(cx, cy, w, h, r, Z_TOP_INT - 0.20, Z_TOP_EXT - Z_TOP_INT + 0.40)
        with BuildPart() as win_bev:
            with BuildSketch(Plane.XY.offset(Z_TOP_EXT - bev)):
                with Locations((cx, cy)):
                    RectangleRounded(w, h, r)
            with BuildSketch(Plane.XY.offset(Z_TOP_EXT + 0.05)):
                with Locations((cx, cy)):
                    RectangleRounded(w + 2 * (bev + 0.05), h + 2 * (bev + 0.05), r + bev)
            loft()
        part -= win_bev.part
    return part


# ==============================================================================
# TrueType Faceplate Engraving (0.40 mm Deboss)
# ==============================================================================

def _faceplate_items():
    """Return list of (kind, payload, bbox) for clash checks and deboss cutting.

    kind='text': (text, x, y, font_size, align_x)
    kind='line': (x_center, y_center, width, height, radius)
    """
    items = [
        # Brand block (left-center, clean hierarchy)
        ('text', ('USB-CANFD', 11.2, 6.9, 3.65, Align.MIN)),
        ('text', ('v3.0', 40.6, 6.9, 2.25, Align.MIN)),
        ('line', (29.4, 4.05, 36.4, 0.48, 0.20)),
        ('text', ('RS485 · RS232 · TTL', 11.2, 0.85, 2.35, Align.MIN)),

        # Functional indicators
        ('text', ('UART', 6.0, 13.462, 2.30, Align.MIN)),
        ('text', ('CAN', 6.0, -13.462, 2.30, Align.MIN)),
        ('text', ('SWD', 15.1, -22.85, 2.15, Align.CENTER)),
        ('text', ('R', 21.59, -22.85, 2.15, Align.CENTER)),

        # SW4 termination block
        ('text', ('SW4', SW_X, SW_Y + 4.90, 2.15, Align.CENTER)),
        ('text', ('2  485', 58.95, SW_Y + 2.85, 2.00, Align.MAX)),
        ('text', ('◀ ON', 58.95, SW_Y, 2.00, Align.MAX)),
        ('text', ('1  CAN', 58.95, SW_Y - 2.85, 2.00, Align.MAX)),

        # Vertical divider separating faceplate from CN7 pinout table
        ('line', (69.35, 0.0, 0.42, 34.4, 0.18)),

        # Isolation boundary marker between AGND (pin 7, +5.25) and TTLR (pin 8, +8.75)
        ('line', (74.85, 7.00, 9.6, 0.42, 0.18)),
    ]
    # CN7 right-aligned pinout labels + alignment ticks
    for y, txt in CN7_LABELS:
        items.append(('text', (txt, 78.20, y, 2.12, Align.MAX)))
        items.append(('line', (79.45, y, 1.30, 0.44, 0.18)))
    return items


def engrave(lid):
    avoid = [box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
             for x, y, w, h, _ in [SW_WIN, TP_WIN, *LED_WINDOWS]]
    # Add outer bevel clearance check against flat top region
    flat_x0, flat_x1 = CX - OUT_L / 2 + TOP_CHAMFER, CX + OUT_L / 2 - TOP_CHAMFER
    flat_y0, flat_y1 = CY - OUT_W / 2 + TOP_CHAMFER, CY + OUT_W / 2 - TOP_CHAMFER

    cutters = []
    text_boxes = []
    z0 = Z_TOP_EXT - DEBOSS_DEPTH
    cut_h = DEBOSS_DEPTH + 0.15

    for kind, spec in _faceplate_items():
        if kind == 'text':
            txt, x, y, fs, ax = spec
            with BuildSketch(Plane.XY.offset(z0)) as sk:
                with Locations((x, y)):
                    Text(txt, font_size=fs, font=FONT_NAME, font_style=FONT_STYLE,
                         align=(ax, Align.CENTER))
            bb = sk.sketch.bounding_box()
            b2d = box(bb.min.X, bb.min.Y, bb.max.X, bb.max.Y)
            text_boxes.append((txt, b2d))
            assert bb.min.X > flat_x0 + 0.5 and bb.max.X < flat_x1 - 0.5, (txt, bb)
            assert bb.min.Y > flat_y0 + 0.5 and bb.max.Y < flat_y1 - 0.5, (txt, bb)
            with BuildPart() as cp:
                with BuildSketch(Plane.XY.offset(z0)):
                    with Locations((x, y)):
                        Text(txt, font_size=fs, font=FONT_NAME, font_style=FONT_STYLE,
                             align=(ax, Align.CENTER))
                extrude(amount=cut_h)
            cutters.append(cp.part)
        else:
            cx, cy, w, h, r = spec
            b2d = box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            text_boxes.append((f"line@{cx:.1f},{cy:.1f}", b2d))
            assert b2d.bounds[0] > flat_x0 + 0.3 and b2d.bounds[2] < flat_x1 - 0.3, spec
            assert b2d.bounds[1] > flat_y0 + 0.3 and b2d.bounds[3] < flat_y1 - 0.3, spec
            cutters.append(_make_rounded_box(cx, cy, w, h, r, z0, cut_h))

    d_win = min(b.distance(a) for _, b in text_boxes for a in avoid)
    d_pair_min = min(
        b1.distance(b2)
        for i, (_, b1) in enumerate(text_boxes)
        for _, b2 in text_boxes[:i]
    )
    print(f'Faceplate bbox clearances: window {d_win:.3f}, other element {d_pair_min:.3f} mm')
    assert d_win > 0.70, f'Label too close to window: {d_win:.3f}'
    assert d_pair_min > 0.45, f'Labels too close: {d_pair_min:.3f}'

    result = lid - Compound(children=cutters)
    removed = lid.volume - result.volume
    assert removed > 15.0 and result.is_valid and len(result.solids()) == 1
    print(f'TrueType Deboss ({FONT_NAME} Bold, {DEBOSS_DEPTH:.2f} mm deep): {len(text_boxes)} elements, {removed:.3f} mm3 removed')
    return result


# ==============================================================================
# PCB Reference Envelopes & Fabrication Cross-Checks
# ==============================================================================

BOTTOM = {
    'D15': (5.537, 0, 3.40, 3.20, 1.70),
    'D17': (68.529, -6.833, 3.40, 3.20, 1.70),
    'R40': (63.246, -7.468, 2.30, 1.30, 1.30),
    'R45': (66.802, -14.605, 1.30, 2.30, 1.30),
    'R54': (51.816, -1.575, 2.30, 1.30, 1.30),
    'C56': (13.335, -12.700, 1.30, 2.30, 1.40),
    'C57': (23.495, -3.302, 1.30, 2.30, 1.40),
    'C58': (15.240, -7.620, 2.30, 1.30, 1.40),
    **{f'R{55+i}': (x * 0.0254, 12.70, 1.30, 2.30, 1.30)
       for i, x in enumerate((1770, 1850, 1930, 2010, 2090))},
}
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
    raw = path.read_bytes().startswith((b'\xff\xfe', b'\xfe\xff'))
    with path.open(encoding='utf16' if raw else 'utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t' if raw else ','))
    data = {row['Designator']: row for row in rows}
    assert len(data) == len(rows)
    bottom = {ref for ref, r in data.items() if r['Layer'].lower() in ('bottom', 'b')}
    assert bottom == set(BOTTOM), ('Update bottom reserves', bottom ^ set(BOTTOM))
    top = {'J1': (4, 0), 'CN7': (75, 0), 'SW4': (SW_X, SW_Y),
           'U37': (U37_X + 2.5 * 2.54, U37_Y), **POWER}
    top.update({f'LED{n}': p for n, p in enumerate(LEDS, 8)})
    for ref, (x, y, *_) in {**BOTTOM, **top}.items():
        row = data[ref]
        if ref in top:
            assert row['Layer'].lower() in ('top', 't'), ref
        xy = [float(row[c].removesuffix('mm')) for c in ['Mid X', 'Mid Y']]
        assert np.allclose(xy, [x, y], atol=0.002, rtol=0), (ref, xy, x, y)
    angles = {'SW4': 90, 'J1': 270, 'CN7': 90, 'U37': 0, 'U39': 180,
              'C41': 90, 'C56': 90, 'C57': 90, 'C58': 180, 'C59': 270, 'C60': 270, 'C61': 0,
              'R40': 180, 'R45': 270, 'R54': 0, 'D15': 0, 'D17': 0,
              **{f'R{i}': 270 for i in range(55, 60)}}
    for ref, angle in angles.items():
        assert float(data[ref]['Rotation']) % 360 == angle, ref
    print(f'{path.name}: {len(top)} top-level reserves, {len(angles)} rotations, all {len(bottom)} underside centres OK')


def check_ipc(path):
    expected = {}
    def add(ref, pin, net, x, y):
        expected[ref, str(pin)] = (net, x, y)
    for i, (x, net) in enumerate(zip(SWD_X, ['VCC', 'SWDIO', 'SWCLK', 'GND', 'NRST']), 1):
        add('TP1', i, net, x, -19.05)
    for i, net in U37_PINS.items():
        add('U37', i, net, U37_X + 2.54 * (i - 1), U37_Y)
    labels = {'TTLR': 'TTL_RX', 'TTLT': 'TTL_TX', '232T': '232_TX', '232R': '232_RX'}
    for i, (y, label) in enumerate(CN7_LABELS, 1):
        add('CN7', i, labels.get(label, label), 75, y)
    for i, (net, signx, signy) in enumerate([('CAN_RT', 1, -1), ('RT_B', 1, 1),
                                             ('485A', -1, 1), ('CANH', -1, -1)], 1):
        add('SW4', i, net, SW_X + signx * 3.810, SW_Y + signy * 0.635)
    for line in path.read_text(encoding='ascii').splitlines():
        if line[:3] not in ('317', '327'):
            continue
        ref, pin = line[20:26].strip(), line[27:31].strip()
        if ref not in ('CN7', 'U37', 'SW4', 'TP1'):
            continue
        net, x, y = expected.pop((ref, pin))
        assert line[3:20].strip() == net, (ref, pin, net)
        actual = np.array([int(line[42:49]), int(line[50:57])]) * 0.00254
        assert np.allclose(actual, [x, y], atol=0.003, rtol=0), (ref, pin, actual, x, y)
    assert not expected, expected
    print(f'{path.name}: CN7, TP1, U37, SW4 (24 pad positions and nets) OK')


def check_gerber(path):
    with ZipFile(path) as z:
        drill = z.read('Drill_NPTH_Through.DRL').decode('ascii')
        plated = z.read('Drill_PTH_Through.DRL').decode('ascii')
        gko = z.read('Gerber_BoardOutlineLayer.GKO').decode('ascii')
    assert '%FSLAX45Y45*%' in gko and '%MOMM*%' in gko
    def by_diameter(src, diameter):
        assert 'METRIC,' in src
        sizes = {}
        holes = []
        active = 0.0
        for row in src.splitlines():
            if row.startswith('T') and 'C' in row:
                tool, d = row.split('C')
                sizes[tool] = float(d)
            elif row.startswith('T'):
                active = sizes[row]
            elif row.startswith('X') and abs(active - diameter) < 0.001:
                holes.append(tuple(map(float, row[1:].split('Y'))))
        return holes
    holes = by_diameter(drill, 2 * HOLE_R)
    assert sorted(holes) == sorted(MOUNT_PTS), holes
    plated_holes = by_diameter(plated, 1.0)
    for pin in U37_PINS:
        xy = U37_X + (pin - 1) * 2.54, U37_Y
        assert sum(np.allclose(h, xy, atol=0.002, rtol=0) for h in plated_holes) == 1, ('U37', pin, xy)
    coords = np.array([(int(x), int(y)) for x, y in re.findall(
        r'G0[12]X(-?\d+)Y(-?\d+)', gko)]) * 0.00001
    a, b, c = PCB_L, PCB_W / 2, PCB_R
    outline = [(0, c - b), (0, b - c), (c, b), (a - c, b), (a, b - c), (a, c - b), (a - c, -b), (c, -b), (0, c - b)]
    assert np.allclose(coords, outline, atol=0.001, rtol=0)
    ij = [(int(i), int(j)) for i, j in re.findall(r'G02X-?\d+Y-?\d+I(-?\d+)J(-?\d+)', gko)]
    assert np.allclose(np.array(ij) * 0.00001, [(c, 0), (0, -c), (-c, 0), (0, c)], atol=0.001, rtol=0)
    print(f'{path.name}: GKO, 4 NPTH mounts D{HOLE_R*2:.3f} and 5 U37 PTH D1.000 mm OK')


def named(part, name):
    part.label = name
    return part


def reference():
    board = _make_rounded_plate(PCB_L, PCB_W, PCB_R, 0, PCB_T)
    for x, y in MOUNT_PTS:
        board -= _make_cyl(x, y, HOLE_R, -0.1, PCB_T + 0.2)
    refs = {'PCB': board}
    for ref, dim in {
        'CN7': (78.4, 0, 9.20, 36.0, 7.30),
        'U37': (*U37_RECT, U37_H),
        **POWER,
        'SW4': (SW_X, SW_Y, 6.20, 3.67, 2.50),
        **{f'LED{n}': (*p, 1.60, 0.90, 1.2) for n, p in enumerate(LEDS, 8)},
    }.items():
        refs[ref] = _make_rounded_box(*dim[:4], 0.05, PCB_T, dim[-1])
    # TYPE-C-31-M-12 metal shell: stadium profile in YZ plane (R≈1.05 mm)
    refs['J1'] = _make_yz_capsule(-1.084, 6.266, 0.0, J1_Z_MID, 8.94, 3.26, 1.05)
    for n, x in enumerate(SWD_X, 1):
        refs[f'Probe{n}'] = _make_cyl(x, -19.05, 0.65, PCB_T, 0.035)
    for ref, (x, y, w, l, h) in BOTTOM.items():
        refs[ref] = _make_rounded_box(x, y, w, l, 0.10, -h, h)
    for n, (x, y) in enumerate([(75, y) for y, _ in CN7_LABELS] +
                               [(U37_X + (i - 1) * 2.54, U37_Y) for i in U37_PINS]):
        refs[f'Tail{n+1}'] = _make_cyl(x, y, 0.65, -2.50, 2.50)
    for x in (1.516, 5.716):
        for y in (-4.325, 4.325):
            refs[f'J1_stake_{x}_{y}'] = _make_rounded_box(x, y, 2.1, 1.05, 0.1, -1.2, 1.2)
    return refs


def no_clash(note, a, b):
    collision = a & b
    volume = 0.0 if not collision else collision.volume
    print(f'{note}: common volume {volume:.6f} mm3')
    assert volume < 1e-5, note


def verify_geometry(bot, top, parts):
    refs = Compound(children=list(parts.values()))
    no_clash('Tray / lid', bot, top)
    no_clash('Tray / reference stack', bot, refs)
    no_clash('Lid / reference stack', top, refs)
    no_clash('Tray / J1 descent', bot, _make_yz_capsule(-1.084, 6.266, 0.0, PCB_T + 6.0, 8.94, 12.0, 1.05))
    no_clash('Lid / J1 ascent', top, _make_yz_capsule(-1.084, 6.266, 0.0, (PCB_T + 3.26 - 3.0) / 2, 8.94, 3.0 + PCB_T + 3.26, 1.05))
    no_clash('Tray / CN7 descent', bot, _make_rounded_box(78.4, 0, 9.20, 36.0, 0.05, PCB_T, 12.0))
    no_clash('Lid / CN7 ascent', top, _make_rounded_box(78.4, 0, 9.20, 36.0, 0.05, -3.0, 3.0 + PCB_T + 7.30))
    # Updated gauges matching stepped USB-C capsule plug bay and external CN7 mating plug
    usb_gauge = _make_yz_capsule(-4.0, -1.14, 0.0, J1_Z_MID, 12.40, 6.60, 3.00)
    cn7_gauge = _make_rounded_box((82.6 + 85.0) / 2, 0, 2.40, 37.20, 0.05, 0.90, 9.20)
    for ref, gauge in [('USB plug', usb_gauge), ('CN7 plug', cn7_gauge)]:
        for part in (bot, top):
            no_clash(f'{ref} / {part.label}', part, gauge)
    # Tool / probe / LED sightline checks
    sliders = _make_rounded_box(SW_X, SW_Y, 6.60, 4.10, 0.08, PCB_T + 2.5, 17.0)
    no_clash('SW4 access gauge / lid', sliders, top)
    no_clash('Five probe axes / lid',
             Compound(children=[_make_cyl(x, -19.05, 0.75, PCB_T, 18.0) for x in SWD_X]), top)
    no_clash('Four LED axes / lid',
             Compound(children=[_make_cyl(x, y, 0.85, PCB_T, 18.0) for x, y in LEDS]), top)

    # Exact port gaps
    j1_side_gap = (J1_INNER_W - 8.94) / 2.0
    j1_z_gap = (J1_INNER_H - 3.26) / 2.0
    cn7_side_gap = (CN7_WIN_W - 36.0) / 2.0
    cn7_bot_gap = 1.60 - CN7_Z0
    cn7_top_gap = CN7_Z1 - 8.90
    print(f'J1 inner collar gap: {j1_side_gap:.2f} mm side, {j1_z_gap:.2f} mm top/bottom (outer recess {J1_OUTER_W:.1f}x{J1_OUTER_H:.1f} mm, {abs(J1_STEP_X - (CX - OUT_L/2)):.2f} mm deep)')
    print(f'CN7 tight window gap: {cn7_side_gap:.2f} mm side, {cn7_bot_gap:.2f} mm bottom, {cn7_top_gap:.2f} mm top (window {CN7_WIN_W:.2f}x{CN7_WIN_H:.2f} mm)')

    gap = top.distance_to(parts['CN7'])
    assert gap > 0.34, gap
    print(f'CN7 / lid min gap {gap:.3f} mm')
    roof = top.distance_to(parts['U37'])
    assert abs(roof - (Z_TOP_INT - PCB_T - U37_H)) < 0.001
    print(f'Roof / U37 {roof:.3f} mm; PCB XY allowance {CLEAR_XY:.2f} each; total case {OUT_L:.1f} x {OUT_W:.1f} x {Z_TOP_EXT - Z_BOT_EXT:.1f} mm')

    # Underside SMDs & trimmed leads
    tails = Compound(children=[body for r, body in parts.items() if r.startswith('Tail')])
    no_clash('Trimmed tails / underside SMDs', tails,
             Compound(children=[parts[r] for r in BOTTOM]))
    smd = min(bot.distance_to(parts[x]) for x in BOTTOM)
    print(f'Tray / {len(BOTTOM)} underside SMDs min {smd:.3f} mm; trimmed lead gap {-Z_BOT_INT - 2.5:.2f} mm')
    assert smd > 1.35

    # M2.5 x 12 nylon fastener engagement
    engagement = SEAT + 12.0 - BOSS_Z
    assert 5.0 < engagement < TAP_H - 1.5
    print(f'M2.5x12: thread engagement {engagement:.2f} mm, remaining bore {TAP_H - engagement:.2f} mm')
    for n, (x, y) in enumerate(MOUNT_PTS, 1):
        gauge = _make_cyl(x, y, 2.50, SEAT - 2.1, 2.1) + _make_cyl(x, y, 1.25, SEAT, -SEAT + PCB_T)
        no_clash(f'Fastener {n} / tray + board', gauge,
                 Compound(children=[bot, parts['PCB']]))


def emit(part, key):
    root = OUT_DIR / f'USB_CANFD_RS485_RS232_TTL_{key}'
    step, stl = root.with_suffix('.step'), root.with_suffix('.stl')
    assert part.is_valid and len(part.solids()) == 1
    export_step(part, str(step))
    export_stl(part, str(stl), tolerance=0.030, angular_tolerance=0.10)
    reloaded = import_step(str(step))
    assert reloaded.is_valid and len(reloaded.solids()) == 1
    assert abs(reloaded.volume - part.volume) < 0.002
    mesh = trimesh.load_mesh(str(stl))
    assert mesh.is_volume and mesh.is_watertight and mesh.body_count == 1
    assert abs(mesh.volume - part.volume) / part.volume < 0.001
    print(f'{key}: STEP valid 1 solid {reloaded.volume:.3f} mm3; '
          f'STL watertight {mesh.is_watertight}, {mesh.body_count} body '
          f'{mesh.volume:.3f} mm3, bounds {np.round(mesh.bounds, 3).tolist()}')
    return mesh


# ==============================================================================
# High-Resolution Orthographic + Shaded 3D Isometric Preview Renderer
# ==============================================================================

def _render_iso_shaded(meshes_colors, width: int, height: int) -> Image.Image:
    """Fast pure-numpy z-buffer Lambert-shaded isometric render of STL meshes."""
    all_v = np.vstack([m.vertices for m, _ in meshes_colors])
    center = 0.5 * (all_v.min(axis=0) + all_v.max(axis=0))

    # View direction looking from front-left-top (shows Type-C stepped bezel, top faceplate, shadow groove, grip flutes!)
    az = np.deg2rad(-132.0)
    el = np.deg2rad(30.0)
    cam_dir = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    up_world = np.array([0.0, 0.0, 1.0])
    right = np.cross(up_world, cam_dir)
    right /= np.linalg.norm(right)
    up = np.cross(cam_dir, right)
    up /= np.linalg.norm(up)

    light1 = np.array([-0.55, -0.45, 0.70])
    light1 /= np.linalg.norm(light1)
    light2 = np.array([0.65, 0.45, 0.55])
    light2 /= np.linalg.norm(light2)

    # Project all vertices once to compute framing scale
    def proj(v):
        dv = v - center
        return np.stack([dv @ right, dv @ up, dv @ cam_dir], axis=-1)

    pv_all = proj(all_v)
    span_x = pv_all[:, 0].max() - pv_all[:, 0].min()
    span_y = pv_all[:, 1].max() - pv_all[:, 1].min()
    scale = min((width * 0.86) / span_x, (height * 0.82) / span_y)
    mid_x = 0.5 * (pv_all[:, 0].min() + pv_all[:, 0].max())
    mid_y = 0.5 * (pv_all[:, 1].min() + pv_all[:, 1].max())

    bg = np.array([223, 235, 236], dtype=np.uint8)
    img = np.broadcast_to(bg, (height, width, 3)).copy()
    zbuf = np.full((height, width), -1e9, dtype=np.float32)

    for mesh, base_rgb in meshes_colors:
        base = np.array(base_rgb, dtype=np.float32)
        tris = mesh.triangles
        normals = mesh.face_normals
        # Back-face cull
        vis = (normals @ cam_dir) > 0.0
        tris = tris[vis]
        normals = normals[vis]
        if len(tris) == 0:
            continue

        # Shading per face (ambient + key Lambert + rim fill)
        nd1 = np.clip(normals @ light1, 0.0, 1.0)
        nd2 = np.clip(normals @ light2, 0.0, 1.0)
        # Extra contrast on flat top debossed floors
        lum = 0.34 + 0.58 * nd1 + 0.22 * nd2
        is_deboss = (np.abs(normals[:, 2] - 1.0) < 0.05) & (np.abs(tris[:, :, 2].mean(axis=1) - (Z_TOP_EXT - DEBOSS_DEPTH)) < 0.05)
        cols = np.clip(base[None, :] * lum[:, None], 0, 255).astype(np.uint8)
        cols[is_deboss] = np.array([232, 244, 246], dtype=np.uint8)

        # Project triangles to screen space
        pt = proj(tris.reshape(-1, 3)).reshape(-1, 3, 3)
        sx = (pt[:, :, 0] - mid_x) * scale + width * 0.5
        sy = height * 0.5 - (pt[:, :, 1] - mid_y) * scale
        sz = pt[:, :, 2]

        # Vectorized bounding-box rasterizer per triangle
        for i in range(len(tris)):
            x0, x1, x2 = sx[i]
            y0, y1, y2 = sy[i]
            z0, z1, z2 = sz[i]
            min_x = max(0, int(np.floor(min(x0, x1, x2))))
            max_x = min(width - 1, int(np.ceil(max(x0, x1, x2))))
            min_y = max(0, int(np.floor(min(y0, y1, y2))))
            max_y = min(height - 1, int(np.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue
            denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
            if abs(denom) < 1e-6:
                continue
            xs = np.arange(min_x, max_x + 1, dtype=np.float32) + 0.5
            ys = np.arange(min_y, max_y + 1, dtype=np.float32) + 0.5
            gx, gy = np.meshgrid(xs, ys)
            w0 = ((y1 - y2) * (gx - x2) + (x2 - x1) * (gy - y2)) / denom
            w1 = ((y2 - y0) * (gx - x2) + (x0 - x2) * (gy - y2)) / denom
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if not np.any(inside):
                continue
            zz = w0 * z0 + w1 * z1 + w2 * z2
            sub_z = zbuf[min_y:max_y + 1, min_x:max_x + 1]
            upd = inside & (zz > sub_z)
            if np.any(upd):
                sub_z[upd] = zz[upd]
                img[min_y:max_y + 1, min_x:max_x + 1][upd] = cols[i]

    return Image.fromarray(img)


def preview(bot, top, parts):
    """Composite preview: top faceplate + shaded 3D iso hero + side port fit + tray."""
    scale = 2
    W, H = 1800, 1140
    img = Image.new('RGB', (W * scale, H * scale), '#F2F6F7')
    d = ImageDraw.Draw(img)
    dark, mid, teal, gold = '#132C3B', '#547886', '#0A7E82', '#EFAB3B'
    font_cache = {}

    def _font(sz, bold=True):
        key = (sz, bold)
        if key not in font_cache:
            fp = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
            font_cache[key] = ImageFont.truetype(fp, sz * scale)
        return font_cache[key]

    def rect(pts, fill):
        d.rectangle(tuple(round(v * scale) for v in pts), fill=fill)

    def rrect(pts, r, fill):
        d.rounded_rectangle(tuple(round(v * scale) for v in pts), radius=round(r * scale), fill=fill)

    def title(x, y, s, size=22, col=dark, bold=True):
        d.text((x * scale, y * scale), s, fill=col, font=_font(size, bold))

    def plane(mesh, color, x0, y0, k, axis=2, sign=1, limit=None, deboss=False):
        tri = mesh.triangles
        depth = sign * tri[:, :, axis].mean(axis=1)
        for i in np.argsort(depth):
            if mesh.face_normals[i, axis] * sign < 0.999:
                continue
            if limit is not None and depth[i] < limit:
                continue
            pts = tri[i][:, [0, 1] if axis == 2 else [1, 2]].copy()
            if axis == 0:
                pts[:, 0] *= sign
            xy = np.rint((pts * [k, -k] + [x0, y0]) * scale)
            shade = color(depth[i]) if callable(color) else color
            if deboss and abs(depth[i] - (Z_TOP_EXT - DEBOSS_DEPTH)) < 0.01:
                shade = '#EDF6F7'
            d.polygon([tuple(p) for p in xy], fill=shade)

    # Header bar
    rect((0, 0, W, 98), dark)
    title(52, 24, 'USB-CANFD-RS485-RS232-TTL   /   v3.3.0 ENCLOSURE', 31, 'white')
    title(1080, 34, f'CASE {OUT_L:.1f} x {OUT_W:.1f} x {Z_TOP_EXT - Z_BOT_EXT:.1f} mm  ·  SLIM CHAMFERED', 20, '#BCE5DE', bold=False)

    # Row 1 Left: 01 Lid / outside faceplate
    title(52, 122, '01  Top Faceplate   /   0.40 mm DejaVu Bold deboss + 1.5 mm chamfer', 20)
    rrect((52, 162, 868, 668), 14, '#DCE9EB')
    plane(top, dark, 92, 415, 8.70, limit=Z_TOP_EXT - DEBOSS_DEPTH - 0.15, deboss=True)
    title(54, 678, 'Tight pills · Isolation line (AGND | TTLR) · SW4 ON toward USB · R = NRST', 17, teal, bold=False)

    # Row 1 Right: Shaded 3D Isometric Hero View (assembled)
    title(910, 122, '02  Assembled 3D   /   Stepped Type-C · flutes · shadow groove', 20)
    rrect((910, 162, 1748, 668), 14, '#DFEBEC')
    iso_w, iso_h = 816, 484
    iso_img = _render_iso_shaded(
        [
            (bot, (90, 130, 146)),
            (top, (28, 56, 74)),
        ],
        iso_w * 2, iso_h * 2,
    ).resize((iso_w * scale, iso_h * scale), Image.Resampling.LANCZOS)
    img.paste(iso_img, (921 * scale, 173 * scale))
    title(912, 678, '2.5 mm slimmer · 1.5/1.2 mm 45° bevels · 4 × M2.5×12 nylon screws', 17, teal, bold=False)

    # Divider
    rect((52, 728, 1748, 730), '#BDD3D7')

    # Row 2 Left: USB-C left wall close-up with J1 reference silhouette
    title(52, 748, '03  USB-C Left Wall   /   0.35 mm inner gap', 20)
    rrect((52, 786, 610, 1086), 12, '#E4EEF0')
    x0, y0, k = 331, 956, 8.8
    rrect((x0 - 4.47 * k, y0 - 4.86 * k, x0 + 4.47 * k, y0 - 1.60 * k), 1.05 * k, gold)
    for m, c in [(bot, mid), (top, dark)]:
        plane(m, c, x0, y0, k, axis=0, sign=-1, limit=1.0)
    # Draw crisp J1 shell contour
    d.rounded_rectangle(
        (round((x0 - 4.47 * k) * scale), round((y0 - 4.86 * k) * scale),
         round((x0 + 4.47 * k) * scale), round((y0 - 1.60 * k) * scale)),
        radius=round(1.05 * k * scale), outline='#C88416', width=2 * scale,
    )
    title(66, 1052, 'Inner collar 9.64×3.96  |  Outer recess 12.8×7.0', 15, dark, bold=False)

    # Row 2 Middle: CN7 right wall close-up with CN7 reference silhouette
    title(638, 748, '04  CN7 Right Wall   /   0.35–0.40 mm gap', 20)
    rrect((638, 786, 1218, 1086), 12, '#E4EEF0')
    x0, y0, k = 928, 956, 8.8
    rrect((x0 - 18.0 * k, y0 - 8.90 * k, x0 + 18.0 * k, y0 - 1.60 * k), 0.3 * k, '#3EA86B')
    for m, c in [(bot, mid), (top, dark)]:
        plane(m, c, x0, y0, k, axis=0, sign=1, limit=82.25)
    d.rounded_rectangle(
        (round((x0 - 18.0 * k) * scale), round((y0 - 8.90 * k) * scale),
         round((x0 + 18.0 * k) * scale), round((y0 - 1.60 * k) * scale)),
        radius=round(0.3 * k * scale), outline='#1E6D40', width=2 * scale,
    )
    title(652, 1052, 'Window 36.80×8.05  |  Header protrudes 0.60 mm', 15, dark, bold=False)

    # Row 2 Right: Bottom tray interior
    title(1246, 748, '05  Bottom Tray   /   3.1 mm SMD cavity', 20)
    rrect((1246, 786, 1748, 1086), 12, '#E4EEF0')
    def tray_col(z):
        return dark if z > -1.0 else '#6E95A3'
    plane(bot, tray_col, 1308, 922, 4.70)
    title(1260, 1052, '4 integral bosses · 1.2 mm bottom chamfer', 15, dark, bold=False)

    out_path = OUT_DIR / 'preview_enclosure.png'
    img.resize((W, H), Image.Resampling.LANCZOS).save(out_path)
    print(f'Preview saved: {out_path}')


def main():
    if not __debug__:
        raise RuntimeError('Assertions must be enabled: do not use -O')
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--cpl', type=Path, help='Optional v3.0 placement CSV cross-check')
    cli.add_argument('--ipc', type=Path, help='Optional v3.0 IPC-D-356A cross-check')
    cli.add_argument('--gerber', type=Path, help='Optional v3.0 Gerber ZIP for GKO and drills')
    cli.add_argument('--check-only', action='store_true', help='Validate existing export files without rewriting them')
    args = cli.parse_args()
    print('v3.3.0 enclosure: python', sys.version.split()[0],
          *(f'{p}={version(p)}' for p in ('build123d', 'trimesh', 'shapely', 'numpy', 'pillow')))
    if args.cpl:
        check_cpl(args.cpl)
    if args.ipc:
        check_ipc(args.ipc)
    if args.gerber:
        check_gerber(args.gerber)
    print('Body boxes: U37 x33.350..53.000 y11.122..18.172; CN7 x73.8..83 y+/-18; SW4 x64.008 y-9.144')

    if args.check_only:
        bot = named(import_step(str(OUT_DIR / 'USB_CANFD_RS485_RS232_TTL_Bottom.step')), 'Tray')
        top = named(import_step(str(OUT_DIR / 'USB_CANFD_RS485_RS232_TTL_Top.step')), 'Lid')
    else:
        bot = named(build_bottom_tray(), 'Tray')
        top = named(engrave(build_top_lid()), 'Lid')

    parts = reference()
    verify_geometry(bot, top, parts)

    if args.check_only:
        for part, key in [(bot, 'Bottom'), (top, 'Top')]:
            assert part.is_valid and len(part.solids()) == 1
            mesh = trimesh.load_mesh(str(OUT_DIR / f'USB_CANFD_RS485_RS232_TTL_{key}.stl'))
            assert mesh.is_volume and mesh.is_watertight and mesh.body_count == 1
            assert abs(mesh.volume - part.volume) / part.volume < 0.001
            print(f'{key}: STEP 1 solid, STL 1 body watertight, volumes {part.volume:.3f} / {mesh.volume:.3f} mm3')
    else:
        bottom_mesh = emit(bot, 'Bottom')
        top_mesh = emit(top, 'Top')

    asm = Compound(children=[bot, top] + [named(p, k) for k, p in parts.items()])
    asm_path = OUT_DIR / 'USB_CANFD_RS485_RS232_TTL_Assembly.step'
    if not args.check_only:
        export_step(asm, str(asm_path))
    check = import_step(str(asm_path))
    assert check.is_valid and len(check.solids()) == len(parts) + 2
    reload = {body.label: body for body in check.children}
    spec = {'Tray': bot, 'Lid': top, **parts}
    assert reload.keys() == spec.keys()
    for ref, body in spec.items():
        a, b = body.bounding_box(), reload[ref].bounding_box()
        assert np.allclose([tuple(a.min), tuple(a.max)], [tuple(b.min), tuple(b.max)],
                           atol=0.002, rtol=0), ref
        assert abs(body.volume - reload[ref].volume) < 0.005, ref
    print(f'Assembly STEP valid ({len(check.solids())} solids; labels, bounds, volumes verified)')

    if not args.check_only:
        preview(bottom_mesh, top_mesh, parts)
    print('PASS: model-level checks only. Trial print and populated-board fit test required.')


if __name__ == '__main__':
    main()
