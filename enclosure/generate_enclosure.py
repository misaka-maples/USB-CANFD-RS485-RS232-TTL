"""USB-CANFD-RS485-RS232-TTL (v3.0 / Rev C) – industrial-design two-piece case.

Units: mm. All coordinates are in PCB1's top view (origin at left PCB edge
midpoint, +X toward CN7, +Y toward CN7 pin 10, Z=0 on PCB underside).

Key v3.4.0 upgrades (0.40 mm FDM printability):
  - Thicker structural walls: WALL = 2.40 mm (outer body 85.4 x 54.9 x 21.4 mm),
    LIP_T = 1.20 mm, GROOVE_DEPTH = 0.30 mm -> bottom lip tip = 0.90 mm
    (> 2 x 0.40 mm), top inner lip wall = 1.00 mm (2.5 x 0.40 mm).
  - Deeper side grip flutes (0.48 mm > 0.40 mm) with 1.92 mm remaining wall.
  - Analytical FDM-native rounded-capsule stroke font (zero TrueType thin stems):
    all text strokes >= 0.50 mm, divider bars >= 0.60 mm, deboss depth 0.45 mm,
    all row/letter/island clearances designed to print cleanly on a 0.40 mm nozzle.
  - Self-tapping screw friendly mount: bottom through-hole D2.90 mm (wider
    bearing shoulder for M2.5/M2.6 pan/round heads) + 0.40 mm x 45-deg lead-in
    chamfer on top boss D2.05 mm pilot holes (fits M2.5x12 nylon or PB2.6x12).
  - Built-in 0.40 mm FDM printability audit slicing the debossed faceplate.
"""
from __future__ import annotations

import argparse
import csv
from importlib.metadata import version
import math
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
import trimesh
from shapely import box
from shapely.geometry import Polygon as ShPolygon
from shapely.ops import unary_union
from build123d import (
    Align, BuildPart, BuildSketch, Circle, Compound, Face, FontStyle,
    Locations, Mode, Plane, Rectangle, RectangleRounded, Rot, Text, Wire,
    export_step, export_stl, extrude, import_step, loft, section,
)

OUT_DIR = Path(__file__).resolve().parent

# PCB & cavity dimensions (mm)
PCB_L = 80.0
PCB_W = 49.5
PCB_T = 1.6
PCB_R = 3.81
CX, CY = PCB_L / 2.0, 0.0  # (40.0, 0.0)

CLEAR_XY = 0.30
WALL = 2.40
CAV_L = PCB_L + 2 * CLEAR_XY       # 80.60
CAV_W = PCB_W + 2 * CLEAR_XY       # 50.10
CAV_R = PCB_R + CLEAR_XY           # 4.11
OUT_L = CAV_L + 2 * WALL           # 85.40 (X: -2.70 .. +82.70)
OUT_W = CAV_W + 2 * WALL           # 54.90 (Y: -27.45 .. +27.45)
OUT_R = CAV_R + WALL               # 6.51

# Z = 0 on PCB underside. Slimmer 21.4 mm total height (-6.60 .. +14.80).
Z_BOT_EXT, Z_BOT_INT = -6.60, -3.10
Z_SPLIT, LIP_H, LIP_T, LIP_CLEAR = 5.00, 1.20, 1.20, 0.20
Z_TOP_INT, Z_TOP_EXT = PCB_T + 11.40, PCB_T + 13.20  # 13.00 / 14.80
TOP_CHAMFER = 1.50
BOT_CHAMFER = 1.20
GROOVE_DEPTH = 0.30
GROOVE_HALF_H = 0.30

SEAT = Z_BOT_EXT + 2.30            # -4.30 (2.30 mm counterbore depth)
BOSS_Z = 1.70
TAP_H = 8.50
PILOT_R = 1.025                    # M2.5 x 0.45 / PB2.6 self-tapping pilot
PILOT_CHAMFER = 0.40               # 45-deg lead-in chamfer at boss mouth
BOT_THRU_R = 1.45                  # D2.90 mm (wider shoulder for M2.5/M2.6 heads)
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

# Debossed faceplate styling (FDM-native >= 0.50 mm rounded-capsule strokes)
DEBOSS_DEPTH = 0.45
MIN_GROOVE_STROKE = 0.50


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
    flute_depth = 0.48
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
    # Integral PCB support bosses + M2.5/M2.6 pan/round-head counterbores
    for x, y in MOUNT_PTS:
        part += _make_cyl(x, y, 2.90, Z_BOT_INT, -Z_BOT_INT)
        part -= _make_cyl(x, y, BOT_THRU_R, Z_BOT_EXT - 0.10, -Z_BOT_EXT + 0.20)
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
        # 0.40 mm x 45-deg lead-in chamfer at boss mouth for easier self-tapping entry
        with BuildPart() as lead_in:
            with BuildSketch(Plane.XY.offset(BOSS_Z - 0.05)):
                with Locations((x, y)):
                    Circle(PILOT_R + PILOT_CHAMFER + 0.05)
            with BuildSketch(Plane.XY.offset(BOSS_Z + PILOT_CHAMFER)):
                with Locations((x, y)):
                    Circle(PILOT_R)
            loft()
        part -= lead_in.part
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
# Analytical FDM-Native Rounded-Capsule Faceplate Engraving (0.45 mm Deboss)
# ==============================================================================

# Normalized centerline polylines in [0, 1] x [0, 1].
# Wide open counters ensure >= 0.50 mm solid plastic islands on 0.40 mm nozzles.
FDM_GLYPHS = {
    '0': [[(0.16, 0.0), (0.84, 0.0), (1.0, 0.18), (1.0, 0.82), (0.84, 1.0), (0.16, 1.0), (0.0, 0.82), (0.0, 0.18), (0.16, 0.0)]],
    '1': [[(0.24, 0.80), (0.55, 1.0), (0.55, 0.0)], [(0.20, 0.0), (0.90, 0.0)]],
    '2': [[(0.02, 0.82), (0.18, 1.0), (0.82, 1.0), (1.0, 0.82), (1.0, 0.62), (0.82, 0.50), (0.18, 0.50), (0.0, 0.38), (0.0, 0.0), (1.0, 0.0)]],
    '3': [[(0.02, 1.0), (0.82, 1.0), (1.0, 0.84), (1.0, 0.62), (0.82, 0.50), (0.26, 0.50)], [(0.82, 0.50), (1.0, 0.38), (1.0, 0.16), (0.82, 0.0), (0.02, 0.0)]],
    '4': [[(0.04, 1.0), (0.04, 0.44), (1.0, 0.44)], [(0.80, 1.0), (0.80, 0.0)]],
    '5': [[(0.98, 1.0), (0.0, 1.0), (0.0, 0.50), (0.82, 0.50), (1.0, 0.38), (1.0, 0.16), (0.82, 0.0), (0.02, 0.0)]],
    '8': [[(0.18, 0.50), (0.0, 0.62), (0.0, 0.84), (0.18, 1.0), (0.82, 1.0), (1.0, 0.84), (1.0, 0.62), (0.82, 0.50), (0.18, 0.50), (0.0, 0.38), (0.0, 0.16), (0.18, 0.0), (0.82, 0.0), (1.0, 0.16), (1.0, 0.38), (0.82, 0.50)]],
    'A': [[(0.0, 0.0), (0.0, 0.74), (0.22, 1.0), (0.78, 1.0), (1.0, 0.74), (1.0, 0.0)], [(0.0, 0.40), (1.0, 0.40)]],
    'B': [[(0.0, 0.0), (0.0, 1.0), (0.78, 1.0), (0.96, 0.84), (0.96, 0.62), (0.78, 0.50), (0.0, 0.50)], [(0.78, 0.50), (1.0, 0.38), (1.0, 0.16), (0.82, 0.0), (0.0, 0.0)]],
    'C': [[(0.98, 0.84), (0.82, 1.0), (0.18, 1.0), (0.0, 0.82), (0.0, 0.18), (0.18, 0.0), (0.82, 0.0), (0.98, 0.16)]],
    'D': [[(0.0, 0.0), (0.0, 1.0), (0.72, 1.0), (1.0, 0.74), (1.0, 0.26), (0.72, 0.0), (0.0, 0.0)]],
    'F': [[(0.0, 0.0), (0.0, 1.0), (1.0, 1.0)], [(0.0, 0.50), (0.80, 0.50)]],
    'G': [[(0.98, 0.84), (0.82, 1.0), (0.18, 1.0), (0.0, 0.82), (0.0, 0.18), (0.18, 0.0), (0.84, 0.0), (1.0, 0.16), (1.0, 0.46), (0.54, 0.46)]],
    'H': [[(0.0, 0.0), (0.0, 1.0)], [(1.0, 0.0), (1.0, 1.0)], [(0.0, 0.50), (1.0, 0.50)]],
    'L': [[(0.0, 1.0), (0.0, 0.0), (1.0, 0.0)]],
    'N': [[(0.0, 0.0), (0.0, 1.0)], [(0.0, 1.0), (1.0, 0.0)], [(1.0, 0.0), (1.0, 1.0)]],
    'O': [[(0.18, 0.0), (0.82, 0.0), (1.0, 0.18), (1.0, 0.82), (0.82, 1.0), (0.18, 1.0), (0.0, 0.82), (0.0, 0.18), (0.18, 0.0)]],
    'R': [[(0.0, 0.0), (0.0, 1.0), (0.80, 1.0), (1.0, 0.82), (1.0, 0.62), (0.80, 0.48), (0.0, 0.48)], [(0.62, 0.48), (1.0, 0.0)]],
    'S': [[(0.98, 1.0), (0.18, 1.0), (0.0, 0.84), (0.0, 0.62), (0.18, 0.50), (0.82, 0.50), (1.0, 0.38), (1.0, 0.16), (0.82, 0.0), (0.02, 0.0)]],
    'T': [[(0.0, 1.0), (1.0, 1.0)], [(0.50, 1.0), (0.50, 0.0)]],
    'U': [[(0.0, 1.0), (0.0, 0.18), (0.18, 0.0), (0.82, 0.0), (1.0, 0.18), (1.0, 1.0)]],
    'V': [[(0.0, 1.0), (0.44, 0.0), (0.56, 0.0), (1.0, 1.0)]],
    'W': [[(0.0, 1.0), (0.16, 0.0), (0.50, 0.56), (0.84, 0.0), (1.0, 1.0)]],
    '-': [[(0.10, 0.50), (0.90, 0.50)]],
    '.': [[(0.49, 0.0), (0.51, 0.0)]],
    '/': [[(0.18, 0.0), (0.82, 1.0)]],
    '<': [[(0.86, 0.94), (0.14, 0.50), (0.86, 0.06)]],
}

FDM_CHAR_SCALE_X = {
    '.': 0.30,
    '-': 0.72,
    '/': 0.62,
    '<': 0.75,
    ' ': 0.50,
    '1': 0.78,
}


def _glyph_advance(ch: str, char_w: float, stroke: float) -> float:
    scale = FDM_CHAR_SCALE_X.get(ch, 1.0)
    if ch == '.':
        return stroke
    return (char_w - stroke) * scale + stroke


def _text_width(txt: str, char_w: float, stroke: float, gap: float) -> float:
    if not txt:
        return 0.0
    return sum(_glyph_advance(ch, char_w, stroke) for ch in txt) + gap * (len(txt) - 1)


def _build_fdm_text_parts(txt: str, x: float, y: float, h_tot: float, char_w: float,
                          stroke: float, gap: float, align_x: Align, z0: float, cut_h: float):
    """Build analytical rounded-capsule extrusion solids and 2D bounding box for a string."""
    assert stroke >= MIN_GROOVE_STROKE, (txt, stroke)
    tot_w = _text_width(txt, char_w, stroke, gap)
    if align_x == Align.MIN:
        x_start = x
    elif align_x == Align.MAX:
        x_start = x - tot_w
    else:
        x_start = x - tot_w / 2.0

    hc = h_tot - stroke
    yc = y - hc / 2.0
    rad = stroke * 0.499  # avoid degenerate coincident seam in OCC

    segs = []
    cx_cur = x_start
    for ch in txt:
        adv = _glyph_advance(ch, char_w, stroke)
        if ch != ' ':
            if ch == '.':
                wc = 0.0
                x0_ch = cx_cur + stroke / 2.0
            else:
                wc = adv - stroke
                x0_ch = cx_cur + stroke / 2.0
            for poly in FDM_GLYPHS[ch]:
                for (ux0, uy0), (ux1, uy1) in zip(poly, poly[1:]):
                    p0x = x0_ch + ux0 * wc
                    p0y = yc + uy0 * hc
                    p1x = x0_ch + ux1 * wc
                    p1y = yc + uy1 * hc
                    dx, dy = p1x - p0x, p1y - p0y
                    slen = math.hypot(dx, dy)
                    mx, my = (p0x + p1x) / 2.0, (p0y + p1y) / 2.0
                    ang = math.degrees(math.atan2(dy, dx)) if slen > 1e-6 else 0.0
                    with BuildPart() as cp:
                        with BuildSketch(Plane.XY.offset(z0)):
                            with Locations((mx, my)):
                                with Locations((0, 0)):
                                    RectangleRounded(slen + stroke, stroke, rad, rotation=ang)
                        extrude(amount=cut_h)
                    segs.append(cp.part)
        cx_cur += adv + gap

    bbox = box(x_start, y - h_tot / 2.0, x_start + tot_w, y + h_tot / 2.0)
    return segs, bbox


def _faceplate_items():
    """Return list of (kind, spec) for clash checks and deboss cutting.

    kind='text': (text, x, y, h_tot, char_w, stroke, gap, align_x)
    kind='line': (x_center, y_center, width, height, radius)
    """
    items = [
        # Brand block (left-center, clean hierarchy, all strokes >= 0.50 mm)
        ('text', ('USB-CANFD', 11.2, 6.80, 4.20, 2.55, 0.70, 0.72, Align.MIN)),
        ('text', ('V3.0', 40.9, 6.80, 2.60, 1.85, 0.50, 0.60, Align.MIN)),
        ('line', (30.5, 3.25, 38.6, 0.60, 0.28)),
        ('text', ('RS485/232/TTL', 11.2, -0.35, 2.55, 1.72, 0.50, 0.55, Align.MIN)),

        # Functional indicators next to LED windows
        ('text', ('UART', 6.2, 13.462, 2.55, 1.85, 0.50, 0.58, Align.MIN)),
        ('text', ('CAN', 6.2, -13.462, 2.55, 1.85, 0.50, 0.58, Align.MIN)),
        ('text', ('SWD', 15.1, -23.35, 2.50, 1.80, 0.50, 0.58, Align.CENTER)),
        ('text', ('R', 21.59, -23.35, 2.50, 1.80, 0.50, 0.58, Align.CENTER)),

        # SW4 termination block
        ('text', ('SW4', SW_X, SW_Y + 5.20, 2.50, 1.75, 0.50, 0.55, Align.CENTER)),
        ('text', ('2 485', 58.6, SW_Y + 3.45, 2.50, 1.75, 0.50, 0.55, Align.MAX)),
        ('text', ('< ON', 58.6, SW_Y, 2.50, 1.75, 0.50, 0.55, Align.MAX)),
        ('text', ('1 CAN', 58.6, SW_Y - 3.45, 2.50, 1.75, 0.50, 0.55, Align.MAX)),

        # Split vertical divider & isolation barrier marker between AGND (1-7) and TTLR (8-10)
        # Avoids squeezing any thin plastic strip between AGND (+5.25) and TTLR (+8.75).
        ('line', (69.35, -5.60, 0.60, 22.80, 0.28)),   # Y = -17.0 .. +5.80 (isolated 1-7)
        ('line', (69.35, 12.60, 0.60, 8.80, 0.28)),    # Y = +8.20 .. +17.00 (non-isolated 8-10)
        ('line', (67.925, 7.00, 3.45, 0.60, 0.28)),    # X = 66.20 .. 69.65 (barrier notch)
    ]
    # CN7 right-aligned pinout labels (4-char max width = 9.05 mm -> X=70.65..79.70)
    for y, txt in CN7_LABELS:
        items.append(('text', (txt, 79.70, y, 2.55, 1.85, 0.50, 0.55, Align.MAX)))
    return items


def engrave(lid):
    avoid = [box(x - w / 2 - 0.40, y - h / 2 - 0.40, x + w / 2 + 0.40, y + h / 2 + 0.40)
             for x, y, w, h, _ in [SW_WIN, TP_WIN, *LED_WINDOWS]]
    flat_x0, flat_x1 = CX - OUT_L / 2 + TOP_CHAMFER, CX + OUT_L / 2 - TOP_CHAMFER
    flat_y0, flat_y1 = CY - OUT_W / 2 + TOP_CHAMFER, CY + OUT_W / 2 - TOP_CHAMFER

    cutters = []
    text_boxes = []
    z0 = Z_TOP_EXT - DEBOSS_DEPTH
    cut_h = DEBOSS_DEPTH + 0.15

    for kind, spec in _faceplate_items():
        if kind == 'text':
            txt, x, y, h_tot, char_w, stroke, gap, ax = spec
            segs, b2d = _build_fdm_text_parts(txt, x, y, h_tot, char_w, stroke, gap, ax, z0, cut_h)
            text_boxes.append((txt, b2d))
            assert b2d.bounds[0] > flat_x0 + 0.5 and b2d.bounds[2] < flat_x1 - 0.5, (txt, b2d.bounds, flat_x0, flat_x1)
            assert b2d.bounds[1] > flat_y0 + 0.5 and b2d.bounds[3] < flat_y1 - 0.5, (txt, b2d.bounds, flat_y0, flat_y1)
            cutters.extend(segs)
        else:
            cx, cy, w, h, r = spec
            b2d = box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
            text_boxes.append((f"line@{cx:.1f},{cy:.1f}", b2d))
            assert b2d.bounds[0] > flat_x0 + 0.5 and b2d.bounds[2] < flat_x1 - 0.5, spec
            assert b2d.bounds[1] > flat_y0 + 0.5 and b2d.bounds[3] < flat_y1 - 0.5, spec
            cutters.append(_make_rounded_box(cx, cy, w, h, r, z0, cut_h))

    d_win = min(b.distance(a) for _, b in text_boxes for a in avoid)
    d_pair_min = min(
        b1.distance(b2)
        for i, (_, b1) in enumerate(text_boxes)
        for _, b2 in text_boxes[:i]
    )
    print(f'Faceplate bbox clearances: window_bevel {d_win:.3f}, other element {d_pair_min:.3f} mm')
    assert d_win > 0.70, f'Label too close to window bevel: {d_win:.3f}'
    assert d_pair_min > 0.50, f'Labels too close: {d_pair_min:.3f}'

    result = lid - Compound(children=cutters)
    removed = lid.volume - result.volume
    assert removed > 25.0 and result.is_valid and len(result.solids()) == 1
    print(f'FDM-Native Deboss (>= {MIN_GROOVE_STROKE:.2f} mm strokes, {DEBOSS_DEPTH:.2f} mm deep): '
          f'{len(text_boxes)} elements, {len(cutters)} capsule segments, {removed:.3f} mm3 removed')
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
    cn7_gauge = _make_rounded_box((82.9 + 85.3) / 2, 0, 2.40, 37.20, 0.05, 0.90, 9.20)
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

    # M2.5 x 12 nylon / PB2.6 x 12 self-tapping fastener engagement
    engagement = SEAT + 12.0 - BOSS_Z
    assert 5.0 < engagement < TAP_H - 1.5
    print(f'M2.5x12 / PB2.6x12: thread engagement {engagement:.2f} mm, remaining bore {TAP_H - engagement:.2f} mm')
    for n, (x, y) in enumerate(MOUNT_PTS, 1):
        gauge = _make_cyl(x, y, 2.50, SEAT - 2.1, 2.1) + _make_cyl(x, y, 1.35, SEAT, -SEAT + PCB_T)
        no_clash(f'Fastener {n} / tray + board', gauge,
                 Compound(children=[bot, parts['PCB']]))


def _face_to_shapely(face):
    def wire_pts(w):
        pts = []
        for e in w.edges():
            steps = max(4, min(32, int(e.length / 0.15)))
            for k in range(steps):
                p = e.position_at(k / steps)
                pts.append((p.X, p.Y))
        return pts
    return ShPolygon(wire_pts(face.outer_wire()), [wire_pts(w) for w in face.inner_wires()]).buffer(0)


def audit_fdm_printability(top):
    """Verify minimum structural walls and 0.40 mm nozzle survivability of faceplate."""
    lip_tip = LIP_T - GROOVE_DEPTH
    lid_lip_wall = WALL - (LIP_T + LIP_CLEAR)
    j1_inner_wall = (CX - CAV_L / 2.0) - J1_STEP_X
    flute_remain = WALL - 0.48
    walls = {
        'WALL': WALL,
        'bottom_lip_at_groove': lip_tip,
        'top_inner_lip_wall': lid_lip_wall,
        'j1_inner_collar_depth': j1_inner_wall,
        'flute_remaining_wall': flute_remain,
    }
    print('FDM 0.40 mm structural wall audit:',
          ', '.join(f'{k}={v:.2f} mm' for k, v in walls.items()))
    for k, v in walls.items():
        assert v >= 0.80, f'Wall {k} too thin for 0.40 mm nozzle: {v:.2f} mm'

    # Slice debossed top faceplate at Z = Z_TOP_EXT - 0.15, excluding outer 45-deg
    # chamfer ring and window bevels so only engraved text/lines are evaluated.
    sec_top = section(top, Plane.XY.offset(Z_TOP_EXT - 0.15))
    solid_u = unary_union([_face_to_shapely(f) for f in sec_top.faces()])
    flat_box = box(
        CX - OUT_L / 2.0 + TOP_CHAMFER + 0.30,
        CY - OUT_W / 2.0 + TOP_CHAMFER + 0.30,
        CX + OUT_L / 2.0 - TOP_CHAMFER - 0.30,
        CY + OUT_W / 2.0 - TOP_CHAMFER - 0.30,
    )
    win_boxes = unary_union([
        box(x - w / 2.0 - 0.50, y - h / 2.0 - 0.50, x + w / 2.0 + 0.50, y + h / 2.0 + 0.50)
        for x, y, w, h, _ in [SW_WIN, TP_WIN, *LED_WINDOWS]
    ])
    grooves_u = flat_box.difference(solid_u).difference(win_boxes).buffer(0)

    groove_lost = grooves_u.difference(grooves_u.buffer(-0.20).buffer(+0.20)).area
    groove_loss_pct = 100.0 * groove_lost / max(grooves_u.area, 1e-9)

    # Check every enclosed solid island (counters inside A/B/D/O/R/0/4/8, etc.)
    solid_parts = [p for p in (list(solid_u.geoms) if hasattr(solid_u, 'geoms') else [solid_u]) if p.area > 0.05]
    islands = sorted(solid_parts, key=lambda p: p.area)[:-1]
    min_island_w = 99.0
    below_042 = 0
    for isl in islands:
        lo, hi = 0.0, 2.0
        for _ in range(18):
            mid = (lo + hi) / 2.0
            if isl.buffer(-mid).area > 1e-5:
                lo = mid
            else:
                hi = mid
        min_island_w = min(min_island_w, 2.0 * lo)
        if 2.0 * lo < 0.42:
            below_042 += 1

    print(f'FDM 0.40 mm faceplate audit (Z={Z_TOP_EXT - 0.15:.2f}): '
          f'groove_area={grooves_u.area:.1f} mm2, groove_loss@0.40mm={groove_loss_pct:.3f}%, '
          f'enclosed_islands={len(islands)}, min_island_width={min_island_w:.3f} mm, below_0.42mm={below_042}')
    assert groove_loss_pct < 2.0, f'Groove strokes too thin for 0.40 mm nozzle: {groove_loss_pct:.2f}%'
    assert below_042 == 0 and min_island_w >= 0.45, f'Solid counter island too thin: min={min_island_w:.3f} mm, count={below_042}'
    print('FDM 0.40 mm printability audit: PASS')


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
    title(52, 24, 'USB-CANFD-RS485-RS232-TTL   /   v3.4.0 ENCLOSURE', 31, 'white')
    title(1080, 34, f'CASE {OUT_L:.1f} x {OUT_W:.1f} x {Z_TOP_EXT - Z_BOT_EXT:.1f} mm  ·  0.4mm FDM READY', 20, '#BCE5DE', bold=False)

    # Row 1 Left: 01 Lid / outside faceplate
    title(52, 122, '01  Top Faceplate   /   0.50 mm FDM-native capsule font (0.45 mm deboss)', 20)
    rrect((52, 162, 868, 668), 14, '#DCE9EB')
    plane(top, dark, 92, 415, 8.65, limit=Z_TOP_EXT - DEBOSS_DEPTH - 0.15, deboss=True)
    title(54, 678, 'All strokes >= 0.50 mm · Isolation notch (AGND | TTLR) · SW4 ON toward USB', 17, teal, bold=False)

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
    title(912, 678, 'WALL 2.4 mm · LIP 1.2 mm · 4 × M2.5×12 nylon or PB2.6×12 self-tap', 17, teal, bold=False)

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
        plane(m, c, x0, y0, k, axis=0, sign=1, limit=82.55)
    d.rounded_rectangle(
        (round((x0 - 18.0 * k) * scale), round((y0 - 8.90 * k) * scale),
         round((x0 + 18.0 * k) * scale), round((y0 - 1.60 * k) * scale)),
        radius=round(0.3 * k * scale), outline='#1E6D40', width=2 * scale,
    )
    title(652, 1052, 'Window 36.80×8.05  |  Header protrudes 0.30 mm', 15, dark, bold=False)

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
    print('v3.4.0 enclosure: python', sys.version.split()[0],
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
    audit_fdm_printability(top)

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
