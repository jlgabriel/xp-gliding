"""Build the VR Sierra cumulus and the wave's lens. Run python tools/make_sierra.py
with --preview FILE for offline views at steady feed. GPL-3.0-or-later.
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
    """A lens about 6 km long, 2 km wide and 450 m thick."""
    layers = []
    # Three staggered sheets follow the same elliptical envelope. Their centres
    # don't line up in plan view, so opacity can build along a continuous rim.
    slices = (
        (-126.0, -185.0, (-0.73, -0.24, 0.24, 0.73), (0.65, 0.70, 0.78)),
        (16.0, 0.0, (-0.80, -0.42, 0.0, 0.42, 0.80), (0.91, 0.93, 0.96)),
        (154.0, 185.0, (-0.73, -0.24, 0.24, 0.73), (1.0, 1.0, 1.0)),
    )
    for height, offset, cross, shade in slices:
        for i in range(-5, 6):
            x = 505.0 * i + offset * (1.0 - (i / 5.5) ** 4)
            chord = math.sqrt(1.0 - (x / 2950.0) ** 2)
            for part in cross:
                z = part * 940.0 * chord
                thickness = (chord * chord * (1.0 - part * part)) ** 0.78
                y = height * thickness - cloud.EMITTER_Y_M
                dx, dy, dz = 210.0, 27.0 * thickness, 138.0 * chord
                box = (x - dx, x + dx, y - dy, y + dy, z - dz, z + dz)
                size = 400.0 + 285.0 * math.sqrt(thickness)
                count = round(2.7 * (1.0 + thickness))  # about 600 live particles at steady feed
                alpha = 0.42 + 0.37 * thickness
                # Keep the lip light as each shaded sheet tapers into it.
                tint = tuple(1.0 - (1.0 - channel) * (0.35 + 0.65 * thickness) for channel in shade)
                layers.append(cloud.Layer(f"lens_{len(layers)}", count, (0, 1), size, (0.96, 1.04),
                                          box, tint, alpha))
    return layers


def lens_texture():
    """A dense centre with a shorter, smooth falloff for the lens rim."""
    x, y = cloud._grid(vr.CELL_PX)
    radius = np.hypot(x, y)
    alpha = np.exp(-3.6 * radius ** 3.2) * (1.0 - cloud._smooth((radius - 0.68) / 0.20))
    cell = np.dstack((np.ones((vr.CELL_PX, vr.CELL_PX, 3)), alpha))
    return np.tile(cell, (cloud.CELLS, cloud.CELLS, 1))


def outputs():
    files = {}
    for folder, name, layers, texture, drag, ttl in (
            (SIERRA, "cumulus", sierra(), "vr-grain", 1.0, cloud.TTL_S),
            (LENS, "lenticular", lens(), None, 0.0, 20.0)):
        rows = [(0.0, 0.0), (1.0, 1.0), (cloud.RATE_TOP, cloud.RATE_TOP)]
        emitters = cloud.emitter(name, rows, 0, 1, [cloud.RATE_DATAREF, cloud.SCALE_DATAREF],
                                 layers, rotation=vr.ROTATION_DEG, ttl_s=ttl)
        pss = cloud.system(name, cloud.particles(layers, drag=drag), emitters)
        files[folder / f"{name}.pss"] = pss.encode("ascii")
        files[folder / f"{name}.obj"] = cloud.object_text(name, name, layers).encode("ascii")
        files[folder / f"{name}.png"] = (
            (ASSETS / "clouds" / texture / "cumulus.png").read_bytes() if texture else
            cloud.png_bytes(Image.fromarray((lens_texture() * 255 + 0.5).astype(np.uint8), "RGBA"))
        )
    files[SIERRA / "style.txt"] = b"name: VR Sierra (trial)\nlicense: GPL-3.0-or-later\n"
    return files


def preview(path):
    sierra_parts = vr._particles(np.random.default_rng(SEED), sierra())
    lens_parts = vr._particles(np.random.default_rng(SEED), lens())
    atlas = lens_texture()
    # Render three orthogonal views of the lens at the same scale.
    views = [
        vr._render(vr.texture(3), sierra_parts, "side"),
        vr._render(atlas, [(x, z, y, *rest) for x, y, z, *rest in lens_parts], "below", 6800, 1000),
        vr._render(atlas, [(z, x, y, *rest) for x, y, z, *rest in lens_parts], "below", 6800, 1000),
        vr._render(atlas, lens_parts, "below", 6800, 2600),
    ]
    rows = []
    for pixels in views:
        row = Image.fromarray((pixels * 255 + 0.5).astype(np.uint8))
        rows.append(row.resize((700, round(700 * row.height / row.width)), Image.Resampling.LANCZOS))
    sheet = Image.new("RGB", (700, sum(row.height for row in rows) + 2 * (len(rows) - 1)), "white")
    top = 0
    for row in rows:
        sheet.paste(row, (0, top))
        top += row.height + 2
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
