"""Build the mountain wave's lenticular cloud: xp_gliding/assets/wave/lenticular.{obj,pss,png}.
Run python tools/make_lenticular.py from the repository root; --preview FILE also writes offline
views of it at steady feed. GPL-3.0-or-later.

First written by Astra 6.3 (ChatGPT) on the cloud-lab branch, finished in XP-Gliding.
"""

import argparse
import math
from pathlib import Path

import numpy as np
from PIL import Image

import make_cloud_objs as cloud
import make_vr_styles as vr

ASSETS = Path(cloud.REPO) / "xp_gliding" / "assets"
LENS = Path("wave")
NAME = "lenticular"
SEED = 2913
TTL_S = 20.0  # a particle's mean life; the lens is fed count / TTL_S per second per type


BASE_TINT = (0.93, 0.94, 0.96)  # the bottom sheet at its thickest: a faint shade, white at the lip


def lens():
    """Two staggered sheets of a stationary lens about 6 km long and 2 km wide, in draw order.

    The same particle budget is spread over 16 stations per sheet, with alternating chords
    across the flow and the sheets staggered by half a station; the outer boxes are narrow, so
    a single puff rarely sets the whole outline.

    X-Plane draws the particle types in the order of the .pss, whatever the view, and a later
    type covers an earlier one. So the bottom sheet comes last, its thinnest boxes first and its
    thickest last: from below its smooth, tapered outline is what shows, without the row of
    bumps the top sheet's puffs made along the far edge, and at level the top sheet shows as a
    rim over it. Its faint shade, darkest in the middle, is the same from straight above. A
    greyer base (0.72 and 0.82) was flown and read too dark (Juan Luis, 2026-12-13).
    """
    sheets = {}
    pitch = 5300.0 / 15
    for sign, shade in ((-1, BASE_TINT), (1, (1.0, 1.0, 1.0))):
        sheet = sheets[sign] = []
        for i in range(16):
            x = pitch * (i - 7.5 + 0.25 * sign)
            chord = math.sqrt(1.0 - (x / 2950.0) ** 2)
            samples = 4 + (i + int(sign > 0)) % 2
            for j in range(samples):
                part = (2 * j + 1) / samples - 1
                # Break up rows seen end-on, mostly in the interior.
                part += 0.11 * math.sin(2.4 * i + sign) * (1.0 - part * part)
                z = part * 940.0 * chord
                thickness = (chord * chord * (1.0 - part * part)) ** 0.78
                y = (15.0 + sign * 96.0) * thickness - cloud.EMITTER_Y_M
                dx, dy, dz = pitch * 0.44, 22.0 * thickness, 0.36 * 940.0 * chord / samples
                box = (x - dx, x + dx, y - dy, y + dy, z - dz, z + dz)
                size = 410.0 + 275.0 * math.sqrt(thickness)
                count = round(606 / 144 * (0.71 + 0.52 * thickness))
                alpha = 0.39 + 0.40 * thickness
                # Keep the lip light as each shaded sheet tapers into it.
                tint = tuple(1.0 - (1.0 - channel) * (0.35 + 0.65 * thickness) for channel in shade)
                sheet.append((thickness, cloud.Layer("", count, (0, 1), size, (0.96, 1.04), box, tint, alpha)))
    sheets[-1].sort(key=lambda item: item[0])  # stable: the thinnest first, the thickest last
    layers = [layer for _, layer in sheets[1] + sheets[-1]]
    for k, layer in enumerate(layers):
        layer.name = f"lens_{k}"
    return layers


def lens_texture():
    """A dense centre with a shorter, smooth falloff for the lens rim. White: the shade comes
    from each particle type's tint, never from the texture, so nothing turns with the head in VR."""
    x, y = cloud._grid(vr.CELL_PX)
    radius = np.hypot(x, y)
    alpha = np.exp(-3.6 * radius ** 3.2) * (1.0 - cloud._smooth((radius - 0.68) / 0.20))
    cell = np.dstack((np.ones((vr.CELL_PX, vr.CELL_PX, 3)), alpha))
    return np.tile(cell, (cloud.CELLS, cloud.CELLS, 1))


def outputs():
    """Path under xp_gliding/assets -> bytes, everything this script writes."""
    layers = lens()
    rows = [(0.0, 0.0), (1.0, 1.0), (cloud.RATE_TOP, cloud.RATE_TOP)]
    # Each particle starts turned at random by up to 180 degrees either way, as the VR styles'.
    emitters = cloud.emitter(NAME, rows, 0, 1, [cloud.RATE_DATAREF, cloud.SCALE_DATAREF], layers,
                             rotation=vr.ROTATION_DEG, ttl_s=TTL_S)
    # No drag: the wind leaves the particles where they formed.
    pss = cloud.system(NAME, cloud.particles(layers, drag=0.0), emitters)
    png = Image.fromarray((lens_texture() * 255 + 0.5).astype(np.uint8), "RGBA")
    return {LENS / f"{NAME}.pss": pss.encode("ascii"),
            LENS / f"{NAME}.obj": cloud.object_text(NAME, NAME, layers).encode("ascii"),
            LENS / f"{NAME}.png": cloud.png_bytes(png)}


def preview(path):
    """Side, end and top views at one scale, the particles splatted in the order X-Plane draws them."""
    parts = vr._particles(np.random.default_rng(SEED), lens())
    atlas = lens_texture()
    views = [
        vr._render(atlas, [(x, z, y, *rest) for x, y, z, *rest in parts], "below", 6800, 1000),
        vr._render(atlas, [(z, x, y, *rest) for x, y, z, *rest in parts], "below", 6800, 1000),
        vr._render(atlas, parts, "below", 6800, 2600),
    ]
    rows = []
    for pixels in views:
        row = Image.fromarray((np.clip(pixels, 0, 1) * 255 + 0.5).astype(np.uint8))
        rows.append(row.resize((700, round(700 * row.height / row.width)), Image.Resampling.LANCZOS))
    sheet = Image.new("RGB", (700, sum(row.height for row in rows) + 2 * (len(rows) - 1)), "white")
    top = 0
    for row in rows:
        sheet.paste(row, (0, top))
        top += row.height + 2
    sheet.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--preview", help="also write offline views of the lens to this file")
    args = parser.parse_args()
    for relative, data in outputs().items():
        path = ASSETS / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if relative.suffix == ".png" and path.exists() and same_pixels(path.read_bytes(), data):
            continue  # zlib builds differ between machines: keep the committed bytes for the same picture
        path.write_bytes(data)
        print(f"wrote {path}")
    if args.preview:
        preview(args.preview)
        print(f"wrote {args.preview}")


def same_pixels(a, b):
    from io import BytesIO
    with Image.open(BytesIO(a)) as x, Image.open(BytesIO(b)) as y:
        return x.mode == y.mode and x.size == y.size and x.tobytes() == y.tobytes()


if __name__ == "__main__":
    main()
