"""Build the VR Sierra cumulus and the wave's lens. Run python tools/make_sierra.py
with --preview FILE for a side view of both at steady feed. GPL-3.0-or-later.
"""

import argparse
import math
from pathlib import Path
from random import Random

import numpy as np
from PIL import Image

import make_cloud_objs as cloud
import make_vr_styles as vr

ASSETS = Path(cloud.REPO) / "xp_gliding" / "assets"
SIERRA = Path("clouds/vr-sierra")
LENS = Path("wave")
SEED = 2913


def sierra(seed=SEED):
    """Four overlapping cells, each narrowing to a different height. Three slices
    of an ellipsoid per tower, with a shared flat floor and a few low shoulders.
    Only positions carry direction. X-Plane rotates the whole cluster per thermal.
    """
    rng = Random(seed)
    layers = []

    def lobe(x, y, z, rx, ry, rz, size, count):
        box = (x - rx, x + rx, y - ry, y + ry, z - rz, z + rz)
        layers.append(cloud.Layer(f"cell_{len(layers)}", count, vr.SOFT_CELLS, size, (0.83, 1.17),
                                  box, vr._tint(y), vr.ALPHA))

    for x, z in ((-115, 0), (85, 90), (60, -95)):
        lobe(x, 35, z, 146, 16, 116, 165, 20)
    for x, z, top in ((-190, 62, 260), (-42, -92, 450), (105, 102, 330), (197, -65, 210)):
        top += rng.uniform(-18, 18)
        r = rng.uniform(130, 163)
        for h, count in ((0.18, 28), (0.52, 24), (0.83, 16)):
            radius = r * math.sqrt(1.0 - h * h)
            y = 76 + h * (top - 76)
            lobe(x + 42 * h, y, z + rng.uniform(-22, 22), 0.69 * radius,
                 0.15 * (top - 76), 0.75 * radius, 126 + 0.39 * radius, count)
    for i in range(4):
        angle = i * math.pi / 2 + rng.uniform(-0.28, 0.28)
        lobe(297 * math.cos(angle), rng.uniform(90, 124), 234 * math.sin(angle),
             62, 27, 62, 142, 12)
    return sorted(layers, key=lambda layer: (layer.box[2] > 50, -layer.box[2]))


def lens():
    """A smooth lens about 2400 m across. X along the ridge, Z across it.
    Chords taper in both depth and thickness. A slight arch lifts the centre.
    """
    layers = []
    for i in range(-6, 7):
        chord = math.sqrt(1 - (i / 6.5) ** 2)
        x, y = i * 170, 80 * chord - cloud.EMITTER_Y_M
        dy, dz = 85 * chord, 480 * chord
        box = (x - 85, x + 85, y - dy, y + dy, -dz, dz)
        layers.append(cloud.Layer(f"lens_{i + 6}", round(52 * chord ** 2), vr.SOFT_CELLS,
                                  220 + 95 * chord, (0.9, 1.1), box, (0.97, 0.98, 1.0), 0.58))
    return layers


def outputs():
    files = {}
    for folder, name, layers, texture, drag, ttl in (
            (SIERRA, "cumulus", sierra(), "vr-grain", 1.0, cloud.TTL_S),
            (LENS, "lenticular", lens(), "vr-smooth", 0.0, 20.0)):
        rows = [(0.0, 0.0), (1.0, 1.0), (cloud.RATE_TOP, cloud.RATE_TOP)]
        emitters = cloud.emitter(name, rows, 0, 1, [cloud.RATE_DATAREF, cloud.SCALE_DATAREF],
                                 layers, rotation=vr.ROTATION_DEG, ttl_s=ttl)
        pss = cloud.system(name, cloud.particles(layers, drag=drag), emitters)
        files[folder / f"{name}.pss"] = pss.encode("ascii")
        files[folder / f"{name}.obj"] = cloud.object_text(name, name, layers).encode("ascii")
        files[folder / f"{name}.png"] = (ASSETS / "clouds" / texture / "cumulus.png").read_bytes()
    files[SIERRA / "style.txt"] = b"name: VR Sierra (trial)\nlicense: GPL-3.0-or-later\n"
    return files


def preview(path):
    rows = []
    for layers, step, width, height in ((sierra(), 3, 1400, 700), (lens(), 1, 2800, 1050)):
        parts = vr._particles(np.random.default_rng(SEED), layers)
        if step == 1:
            parts = [(x, y + 340, *rest) for x, y, *rest in parts]
        side = vr._render(vr.texture(step), parts, "side", width, height)
        row = Image.fromarray((side * 255 + 0.5).astype(np.uint8))
        rows.append(row.resize((700, int(700 * height / width)), Image.Resampling.LANCZOS))
    sheet = Image.new("RGB", (700, sum(row.height for row in rows) + 2), "white")
    sheet.paste(rows[0])
    sheet.paste(rows[1], (0, rows[0].height + 2))
    sheet.save(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview")
    args = parser.parse_args()
    for relative, data in outputs().items():
        path = ASSETS / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    if args.preview:
        preview(args.preview)
