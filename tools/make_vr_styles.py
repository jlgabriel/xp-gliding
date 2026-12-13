"""Generate the VR cloud styles: xp_gliding/assets/clouds/vr-smooth, vr-ragged and vr-grain.

Usage:
    python tools/make_vr_styles.py [--out DIR] [--preview FILE]

Writes three cloud styles, the same cloud in each, only the texture differing, one step apart:
  vr-smooth  every particle a perfect circle: what turns cannot be seen at all
  vr-ragged  each circle's edge made uneven, with no side or direction of its own
  vr-grain   as vr-ragged, with a faint, even grain inside
The output is committed, and a test checks that it matches this script. --out writes them
somewhere else, a pilot's `xp-gliding-cloud-styles/` say, to try a change in X-Plane. With
--preview, also a picture of one cloud of each, drawn in Python from the side and from below,
to look at before the simulator.

Flown in VR by Juan Luis (2026-11-29), all three: none turns with the head, the grain included,
and the difference between them is subtle, so all three ship and the pilot chooses.

Why: particles are billboards (`BILLBOARD_MODE BILLBOARD`), each turned about its own centre
to face the camera. Their places stay fixed in the world, but whatever is painted inside a
texture turns with the viewer's head (in VR) or the glider's bank. Seen by Juan Luis in VR
(2026-11-27): the cloud puffs turn as the head tilts, Billow light most, white soft clouds
least. So here the texture carries nothing with a direction: RGB is pure white everywhere,
alpha alone is the shape, round, with no painted light. The cloud's shape comes from where the
particles are, which does not turn, and its shading from their height: each band of height is
a particle type of its own with its own tint, grey under the base to white at the top. Many
small, half-transparent particles, so the outline and the density come from their overlap.
Initial rotation is free (±180°): with no "up" in the texture, nothing lines up. Worked out
with Juan Luis, ChatGPT and Fable (2026-11-27/28).

Soft edges low down, firmer ones higher up: a cumulus needs some outline or it reads as fog,
and its tops are its crispest part.

Tried first as the pilot's styles soft-1-circles, soft-2-edge and soft-3-grain (2026-11-28).
License: GPL-3.0-or-later.
"""

import argparse
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import make_cloud_objs as cloud  # noqa: E402
from make_cloud_objs import Layer  # noqa: E402

SEED = 20261128
CELL_PX = cloud.CELL_PX
SOFT_CELLS = (0, 8)  # top two rows of the atlas
FIRM_CELLS = (8, 8)  # bottom two rows

# Radial edges, in a cell's half size (0 centre, 1 cell edge): alpha goes from 1 to 0 between
# inner and outer, through 0.5 at the same radius for both, so they are drawn the same size.
SOFT_EDGE = (0.36, 0.80)  # (0.28, 0.84) read as smoke in X-Plane
FIRM_EDGE = (0.40, 0.76)
EDGE_WOBBLE = 0.07  # how uneven an edge gets in step 2, as a fraction of the radius
GRAIN = 0.10  # how far the grain moves alpha either way in step 3

ALPHA = 0.70  # the most opaque a particle gets; 0.55 looked see-through in X-Plane
ROTATION_DEG = 180.0

# Tint by height (RGB): grey-blue up to GREY_M above the base, white from WHITE_M. Grey only
# low down: X-Plane does not sort particles, so a grey lobe drawn over the white body would grey
# it from the side.
BASE_TINT = np.array((0.88, 0.89, 0.92))  # 0.74 grey read as smoke in X-Plane
TOP_TINT = np.array((1.00, 1.00, 1.00))
GREY_M = 40.0
WHITE_M = 260.0

# The cloud is lobes: a particle type each, emitted in a box around the lobe's centre. An
# emitter's offsets are independent ranges (DX, DY, DZ), so one box per cloud gives a
# rectangular outline, square from below; many small boxes give a rounded, uneven one. Each
# lobe's tint is the tint at its centre's height, so the shading follows height without
# banding. Body lobes are wide low down and narrower up; small top lobes with firmer edges;
# a flat base of a few offset sheets, so the bottom is level and not square from below.
N_BODY = 12
N_TOP = 5
N_BASE = 3
TOTAL = 380  # particles alive at rate 1 (Standard: 183)
BODY_FLOOR_M = 70.0  # the lowest a body lobe's particle is emitted (base sheets: 15-55)
MIN_COUNT = 10  # a lobe with fewer shows as loose round puffs
SIZE_PER_RADIUS = 1.0  # a lobe's particle size (m) per m of its radius


def _tint(y):
    f = cloud._smooth((y - GREY_M) / (WHITE_M - GREY_M))
    return tuple(float(v) for v in BASE_TINT + (TOP_TINT - BASE_TINT) * f)


def _lobes():
    """(name, x, y, z, r, cells, flat) of each lobe, y above the cloud's base."""
    rng = np.random.default_rng(SEED)
    hw = cloud.HALF_WIDTH_M
    out = []
    for k in range(N_BASE):
        a = 2.0 * np.pi * (k / N_BASE + rng.uniform(-0.1, 0.1))
        # Narrower than the body, under its centre: a base wider than the body read as a
        # grey slab sticking out (here, and in v8, v13 and cu35).
        out.append((f"base_{k}", 0.12 * hw * np.cos(a) - 50.0, 35.0, 0.12 * hw * np.sin(a),
                    rng.uniform(0.28, 0.34) * hw, SOFT_CELLS, True))
    for k in range(N_BODY):
        f = k / (N_BODY - 1)  # low to high
        y = 110.0 + 200.0 * f + rng.uniform(-20.0, 20.0)
        reach = (0.52 - 0.28 * f) * hw  # 0.42: drawn narrower than Standard
        a = 2.0 * np.pi * rng.random()
        d = reach * np.sqrt(rng.random())
        r = (165.0 - 45.0 * f) * rng.uniform(0.85, 1.15)  # upper lobes not under ~100 m: smaller read as loose bubbles
        out.append((f"body_{k}", d * np.cos(a) - 30.0, y, d * np.sin(a), r, SOFT_CELLS, False))
    # Top lobes as large as the upper body's and as soft, close to the centre: small (70-100 m),
    # firmer ones read as a crown of loose bubbles from afar, and alone while a cloud formed
    # or faded (Juan Luis's captures, 2026-11-28).
    for k in range(N_TOP):
        a = 2.0 * np.pi * rng.random()
        d = 0.12 * hw * np.sqrt(rng.random())
        out.append((f"top_{k}", d * np.cos(a) - 50.0, rng.uniform(320.0, 380.0), d * np.sin(a),
                    rng.uniform(110.0, 145.0), SOFT_CELLS, False))
    return out


def _layers():
    lobes = _lobes()
    volume = []
    for _, _, _, _, r, _, flat in lobes:
        volume.append(r * r * 80.0 if flat else r ** 3)
    scale = TOTAL / sum(volume)
    layers = []
    # Draw order (X-Plane does not sort them): the base sheets first, then the lobes from the
    # highest down. Drawn last, the base showed from the side as a grey pad in front of the body;
    # drawn first, the body's lowest lobes cover its upper half and the grey shows underneath.
    def order(t):
        name, _, y = t[0][0], t[0][1], t[0][2]
        return (0 if name.startswith("base") else 1, -y)

    for (name, x, y, z, r, cells, flat), vol in sorted(zip(lobes, volume), key=order):
        if flat:
            box = (x - r, x + r, y - 20.0, y + 20.0, z - r, z + r)
            size = 170.0
        else:
            h = 0.60 * r  # a box small against its particles, so the lobe's corners round off
            # The body stays over the base sheets, so from the side the grey is at the bottom,
            # not a grey pad drawn over the body's lower lobes.
            box = (x - h, x + h, max(BODY_FLOOR_M, y - 0.50 * r), y + 0.50 * r, z - h, z + h)
            size = SIZE_PER_RADIUS * r
        layers.append(Layer(name, max(MIN_COUNT, int(round(vol * scale))), cells, size, (0.7, 1.3), box,
                            _tint(y), ALPHA))
    return tuple(layers)


LAYERS = _layers()

OUT_DIR = os.path.join(cloud.REPO, "xp_gliding", "assets", "clouds")
# (folder, what the menu shows, step).
STEPS = (
    ("vr-smooth", "VR Smooth (round puffs, steady in VR)", 1),
    ("vr-ragged", "VR Ragged (uneven edges, steady in VR)", 2),
    ("vr-grain", "VR Grain (faint texture, steady in VR)", 3),
)


def _ring_noise(rng, theta, harmonics=(3, 4, 5, 6, 7, 9)):
    """A wobble around a circle in [-1, 1], from a few harmonics with random phases: lumps all
    round, none of them in a preferred direction."""
    total = np.zeros_like(theta)
    norm = 0.0
    for k in harmonics:
        amp = 1.0 / k ** 0.5
        total += amp * np.cos(k * theta + rng.uniform(0.0, 2.0 * np.pi))
        norm += amp
    return total / norm


def puff(rng, edge, step):
    """One cell: RGB white, alpha a round puff with the step's edge and grain."""
    xs, ys = cloud._grid(CELL_PX)
    r = np.hypot(xs, ys)
    inner, outer = edge
    if step >= 2:
        theta = np.arctan2(ys, xs)
        r = r / (1.0 + EDGE_WOBBLE * _ring_noise(rng, theta))
    alpha = 1.0 - cloud._smooth((r - inner) / (outer - inner))
    if step >= 3:
        grain = cloud.noise2(rng, CELL_PX, octaves=4, base=6)
        alpha = alpha * (1.0 - GRAIN + 2.0 * GRAIN * grain)
    alpha = np.clip(alpha, 0.0, 1.0) * cloud._border(xs, ys)
    return np.dstack((np.ones((CELL_PX, CELL_PX, 3)), alpha))


def texture(step):
    """The atlas: soft puffs in the top two rows, firmer ones in the bottom two. In step 1 all
    cells of a kind are the same circle; later each cell has its own edge and grain."""
    rng = np.random.default_rng(SEED + step)
    size = CELL_PX * cloud.CELLS
    atlas = np.zeros((size, size, 4))
    for first, count, edge in ((*SOFT_CELLS, SOFT_EDGE), (*FIRM_CELLS, FIRM_EDGE)):
        for k in range(first, first + count):
            row, col = divmod(k, cloud.CELLS)
            atlas[row * CELL_PX:(row + 1) * CELL_PX, col * CELL_PX:(col + 1) * CELL_PX] = \
                puff(rng, edge, step)
    return atlas


def outputs(name, step):
    rows = [(0.0, 0.0), (1.0, 1.0), (cloud.RATE_TOP, cloud.RATE_TOP)]
    pss = cloud.system(cloud.NAME, cloud.particles(LAYERS),
                       cloud.emitter(cloud.NAME, rows, 0, 1, [cloud.RATE_DATAREF, cloud.SCALE_DATAREF],
                                     LAYERS, rotation=ROTATION_DEG))
    image = Image.fromarray((texture(step) * 255.0 + 0.5).astype(np.uint8), "RGBA")
    style = f"name: {name}\nlicense: GPL-3.0-or-later\n"
    return {f"{cloud.NAME}.png": cloud.png_bytes(image),
            f"{cloud.NAME}.pss": pss.encode("ascii"),
            f"{cloud.NAME}.obj": cloud.object_text(cloud.NAME, cloud.NAME, LAYERS).encode("ascii"),
            "style.txt": style.encode("ascii")}


# --- preview -------------------------------------------------------------------------

SKY = np.array((0.42, 0.60, 0.86))
M_PER_PX = 2.0


def _particles(rng, layers=LAYERS):
    """(x, y, z, size, cell, tint, alpha) of one steady cloud at scale 1, in draw order."""
    out = []
    for layer in layers:
        x0, x1, y0, y1, z0, z1 = layer.box
        for _ in range(layer.count):
            out.append((rng.uniform(x0, x1), rng.uniform(y0, y1) + cloud.EMITTER_Y_M,
                        rng.uniform(z0, z1), layer.size_m * rng.uniform(*layer.spread) * 1.05,
                        layer.cells[0] + int(rng.integers(layer.cells[1])), layer.tint, layer.alpha))
    return out


def _render(atlas, parts, view, width_m=1400.0, height_m=700.0):
    """Particles splatted over a sky, in draw order. view: 'side' (x across, y up) or 'below'
    (x across, z up, looking up at the base)."""
    w, h = int(width_m / M_PER_PX), int(height_m / M_PER_PX)
    img = np.tile(SKY, (h, w, 1))
    for x, y, z, size, cell, tint, alpha in parts:
        u = x
        v = y if view == "side" else z
        row, col = divmod(cell, cloud.CELLS)
        tile = atlas[row * CELL_PX:(row + 1) * CELL_PX, col * CELL_PX:(col + 1) * CELL_PX]
        n = max(2, int(size / M_PER_PX))
        sprite = np.asarray(Image.fromarray((tile * 255).astype(np.uint8), "RGBA")
                            .resize((n, n), Image.BILINEAR)) / 255.0
        cx = int(w / 2 + u / M_PER_PX)
        cy = int(h - 40 - v / M_PER_PX) if view == "side" else int(h / 2 - v / M_PER_PX)
        x0, y0 = cx - n // 2, cy - n // 2
        xa, ya = max(0, x0), max(0, y0)
        xb, yb = min(w, x0 + n), min(h, y0 + n)
        if xa >= xb or ya >= yb:
            continue
        s = sprite[ya - y0:yb - y0, xa - x0:xb - x0]
        a = s[..., 3:4] * alpha
        img[ya:yb, xa:xb] = img[ya:yb, xa:xb] * (1.0 - a) + s[..., :3] * np.array(tint) * a
    return img


def preview(path):
    rows = []
    for _, _, step in STEPS:
        atlas = texture(step)
        parts = _particles(np.random.default_rng(SEED))
        side = _render(atlas, parts, "side")
        below = _render(atlas, parts, "below")
        rows.append(np.concatenate((side, below), axis=1))
    sheet = np.concatenate(rows, axis=0)
    Image.fromarray((np.clip(sheet, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB").save(path)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", default=OUT_DIR, help="where the style folders go (default: the plugin's)")
    p.add_argument("--preview", help="also write a picture of one cloud of each step")
    args = p.parse_args()
    for folder, name, step in STEPS:
        out = os.path.join(args.out, folder)
        os.makedirs(out, exist_ok=True)
        for file, data in outputs(name, step).items():
            with open(os.path.join(out, file), "wb") as f:
                f.write(data)
        print(f"wrote {out}")
    if args.preview:
        preview(args.preview)
        print(f"wrote {args.preview}")


if __name__ == "__main__":
    main()
