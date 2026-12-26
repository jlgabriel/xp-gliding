"""A flat-based cumulus for the cloud lab: the standard style with a flat, greyer belly.

Usage:
    python tools/cloudlab/make_flatbase.py OUT_DIR [--version N] [--grey G] [--width W] ...

With --version, writes cuN.png, cuN.pss and cuN_plugin.obj, placed by the lab as kind 11 (the
plugin's rate and scale datarefs, a heading per cloud), so it stands next to the standard
style written by `make_cloud.py --plugin`. Without it, writes a cloud style's folder
(cumulus.obj, .pss, .png and style.txt), to put in `xp-gliding-cloud-styles`. The defaults are
lab version cu43, the one Juan Luis chose (2026-11-14).

Earlier flat bases were a layer of their own, a thin sheet of wide puffs under the body, and
seen edge on near the base's height they read as a band sticking out under the cloud. Here
the bottom of the body itself is flat: the lowest lobes have a flat floor painted into their
cells, are grey towards it, are narrower than the body, and are emitted in a thin layer with
little spread in size, so their floors line up at one height. The towers and top are the
standard style's, white.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import make_cloud_objs as cloud  # noqa: E402
from make_cloud_objs import Layer, _square  # noqa: E402

BELLY_CELLS = (0, 4)  # where the standard atlas has its unused base puffs
FLOOR = -0.25  # the floor's height in a belly cell, from -1 (bottom) to 1 (top)
FLOOR_RAMP = 0.08  # how soft the floor is, in the same units
TOP = 0.55  # how high a belly cell's bulges reach
GRADIENT = 1.1  # from grey at the floor to white, in the same units
# What the menu shows for it, when written as a style.
STYLE_TEXT = """name: Flat base (trial)
license: GPL-3.0-or-later
"""


def belly(rng, size, dark):
    """A lobe with a flat, soft floor: grey at the floor, white towards its top."""
    xs, ys = cloud._grid(size)
    d = cloud.blobs(rng, size, int(rng.integers(4, 7)), 0.50, FLOOR + 0.14, TOP, (0.22, 0.30))
    bill = cloud.billow(rng, size, base=4)
    fine = cloud.noise2(rng, size, octaves=4, base=16)
    dd = d * (0.80 + 0.35 * bill)
    floor = cloud._smooth((ys - FLOOR) / FLOOR_RAMP)
    alpha = cloud._smooth((dd - 0.10 - 0.25 * (fine - 0.5)) / 0.60) * (0.92 + 0.08 * fine) * floor
    up = cloud._smooth((ys - FLOOR) / GRADIENT)
    lum = (dark + (1.0 - dark) * up) * (0.94 + 0.06 * cloud.lit(dd, size))
    lum = lum * (0.97 + 0.06 * (bill - 0.5))
    return cloud._rgba(lum, alpha * cloud._border(xs, ys), blue=0.06)


def texture(dark):
    atlas = np.asarray(cloud.texture(), dtype=np.float64) / 255.0
    rng = np.random.default_rng(20261114)
    px = cloud.CELL_PX
    for k in range(BELLY_CELLS[0], BELLY_CELLS[0] + BELLY_CELLS[1]):
        row, col = divmod(k, cloud.CELLS)
        atlas[row * px:(row + 1) * px, col * px:(col + 1) * px] = belly(rng, px, dark)
    return Image.fromarray((atlas * 255.0 + 0.5).astype(np.uint8), "RGBA")


def layers(tint, width, low_y):
    by = cloud.BY_NAME
    return (
        by["tower_a"], by["tower_b"], by["tower_c"], by["top"],
        # The standard style's low lobes, fewer, narrower and higher: over the belly.
        Layer("low", 45, cloud.LOBE_CELLS, 270.0, (0.7, 1.3), _square(0.66, *low_y),
              (1.00, 1.00, 1.00), 0.95),
        # Floors line up: a 300 m cell shows its floor about 0.21 x 150 m = 32 m under its
        # centre (a little more as the particle grows over its life), and
        # the emitter is 59 m above the object's origin, so the floors come 0-20 m above it.
        Layer("belly", 60, BELLY_CELLS, 300.0, (0.85, 1.15), _square(width, -25.0, -5.0),
              tint, 0.95),
    )


def write(out_dir, version, grey, tint, width, low_y):
    """Lab files cuN.* for N = version, or a cloud style's files when version is None."""
    name = f"cu{version}" if version is not None else cloud.NAME
    obj = f"{name}_plugin.obj" if version is not None else f"{name}.obj"
    os.makedirs(out_dir, exist_ok=True)
    texture(grey).save(os.path.join(out_dir, f"{name}.png"), optimize=True)
    lay = layers(tint, width, low_y)
    rate_rows = [(0.0, 0.0), (1.0, 1.0), (cloud.RATE_TOP, cloud.RATE_TOP)]
    pss = cloud.system(name, cloud.particles(lay),
                       cloud.emitter(name, rate_rows, 0, 1, [cloud.RATE_DATAREF, cloud.SCALE_DATAREF],
                                     layers=lay))
    with open(os.path.join(out_dir, f"{name}.pss"), "w", newline="\n") as f:
        f.write(pss)
    with open(os.path.join(out_dir, obj), "w", newline="\n") as f:
        f.write(cloud.object_text(name, name, lay))
    if version is None:
        with open(os.path.join(out_dir, "style.txt"), "w", newline="\n") as f:
            f.write(STYLE_TEXT)
    print(f"wrote {name} ({sum(l.count for l in lay)} particles) to {out_dir}")


def main(argv=None):
    global TOP, GRADIENT
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("out_dir")
    parser.add_argument("--version", type=int, help="lab files cuN.*; without it, a cloud style")
    parser.add_argument("--grey", type=float, default=0.78, help="the belly's grey at its floor")
    parser.add_argument("--tint", type=float, nargs=3, default=(0.94, 0.95, 0.98))
    parser.add_argument("--width", type=float, default=0.48, help="the belly's half width, of 500 m")
    parser.add_argument("--low-y", type=float, nargs=2, default=(80.0, 200.0))
    parser.add_argument("--top", type=float, default=TOP, help="how high belly bulges reach")
    parser.add_argument("--gradient", type=float, default=GRADIENT)
    args = parser.parse_args(argv)
    TOP, GRADIENT = args.top, args.gradient
    write(args.out_dir, args.version, args.grey, tuple(args.tint), args.width, tuple(args.low_y))


if __name__ == "__main__":
    main()
