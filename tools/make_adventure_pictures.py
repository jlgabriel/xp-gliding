"""Build the pictures of the Soaring Adventures window: in each adventure's folder under
xp_gliding/assets/adventures/, cover.jpg, banner.jpg, map.jpg and map.json.
Run from the repository root, with X-Plane 12 installed (its terrain is read, nothing is changed there):

    .venv/Scripts/python.exe tools/make_adventure_pictures.py [--xplane "D:/.../X-Plane 12"]

The map and the profile under it are drawn from the elevation raster of X-Plane's own scenery (a DSF
file is a 7z archive with one LZMA stream; the raster has 3 arc-seconds a post, about 90 m). What is
drawn over the ground comes from the plugin's own code: the glide home is the Glide Computer's
(`nav/glide.py`), and the air's way over the Sierra is our wave's (`engine/wave_terrain.py`), worked out
for the adventure's place, wind and strength. The photos are crops of docs/images.

map.json: the map's edges in degrees, and the profile as things to draw, each in km along it and metres
above the sea (`web/adventures.js` draws them; `adapter/cards.py` checks them). GPL-3.0-or-later.
"""

import argparse
import json
import lzma
import math
import os
import struct
import sys

import numpy as np
from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
from xp_gliding.adapter.adventure import read_adventure  # noqa: E402
from xp_gliding.engine import wave_terrain as wt  # noqa: E402
from xp_gliding.nav import glide  # noqa: E402
from xp_gliding.nav.polar import ASK21_LAMINAR  # noqa: E402

ADVENTURES = os.path.join(REPO, "xp_gliding", "assets", "adventures")
DEFAULT_XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
SCENERY = os.path.join("Global Scenery", "X-Plane 12 Global Scenery", "Earth nav data")
KT_TO_MS = 0.514444
M_PER_DEG = 111132.0
MAP_PX = 1600  # wide
# The ground's colour by its height over the lowest on the map, as on a printed chart.
TINT = ((0, (221, 224, 206)), (200, (232, 230, 208)), (400, (222, 218, 182)), (700, (205, 195, 150)),
        (1100, (184, 163, 122)), (1800, (158, 131, 104)), (2800, (196, 184, 176)))
SHADOW = np.array((38, 52, 92.0))


class Ground:
    """Heights MSL of X-Plane's Global Scenery, tile by tile as they are asked for."""

    def __init__(self, xplane):
        self.folder = os.path.join(xplane, SCENERY)
        self.tiles = {}

    def tile(self, lat, lon):
        if (lat, lon) not in self.tiles:
            name = f"{lat:+03d}{lon:+04d}.dsf"
            block = f"{lat // 10 * 10:+03d}{lon // 10 * 10:+04d}"
            self.tiles[lat, lon] = read_elevation(os.path.join(self.folder, block, name))
            print("read", name, self.tiles[lat, lon].shape)
        return self.tiles[lat, lon]

    def at(self, lat, lon):
        """Bilinear, for arrays of the same shape."""
        lat, lon = np.atleast_1d(np.asarray(lat, float)), np.atleast_1d(np.asarray(lon, float))
        out = np.empty(np.broadcast(lat, lon).shape)
        lat, lon = np.broadcast_to(lat, out.shape), np.broadcast_to(lon, out.shape)
        tile_lat, tile_lon = np.floor(lat).astype(int), np.floor(lon).astype(int)
        for la, lo in sorted(set(zip(tile_lat.ravel().tolist(), tile_lon.ravel().tolist()))):
            here = (tile_lat == la) & (tile_lon == lo)
            z = self.tile(la, lo)
            y, x = (lat[here] - la) * (z.shape[0] - 1), (lon[here] - lo) * (z.shape[1] - 1)
            a, c = np.minimum(y.astype(int), z.shape[0] - 2), np.minimum(x.astype(int), z.shape[1] - 2)
            t, u = y - a, x - c
            out[here] = ((1 - t) * ((1 - u) * z[a, c] + u * z[a, c + 1])
                         + t * ((1 - u) * z[a + 1, c] + u * z[a + 1, c + 1]))
        return out


def read_elevation(path):
    """The elevation raster of a DSF, rows from the south."""
    with open(path, "rb") as f:
        b = f.read()
    if b[:6] == b"7z\xbc\xaf'\x1c":
        size = struct.unpack_from("<Q", b, 12)[0]  # the packed stream lies between the two headers
        # What X-Plane's own files have: lc 3, lp 0, pb 2, a dictionary of 16 MB.
        lzma1 = {"id": lzma.FILTER_LZMA1, "dict_size": 1 << 24, "lc": 3, "lp": 0, "pb": 2}
        b = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[lzma1]).decompress(b[32:32 + size])
    if b[:8] != b"XPLNEDSF":
        raise SystemExit(f"{path}: not a DSF file")

    def atoms(at, end):
        while at + 8 <= end:
            n = struct.unpack_from("<I", b, at + 4)[0]
            if n < 8:
                return
            yield b[at:at + 4][::-1].decode("latin-1"), at + 8, at + n
            at += n

    top = {name: (at, end) for name, at, end in atoms(12, len(b) - 16)}
    names = next(b[at:end].split(b"\0") for name, at, end in atoms(*top["DEFN"]) if name == "DEMN")
    which = names.index(b"elevation")
    parts = [(name, at) for name, at, _ in atoms(*top["DEMS"])]
    info = [at for name, at in parts if name == "DEMI"][which]
    data = [at for name, at in parts if name == "DEMD"][which]
    _, post, flags, wide, high, scale, offset = struct.unpack_from("<BBHIIff", b, info)
    kind = {(0, 4): "<f4", (1, 2): "<i2", (2, 2): "<u2"}[flags & 3, post]
    return np.frombuffer(b, kind, wide * high, data).reshape(high, wide) * float(scale) + offset


def blur(h, sigma):
    reach = int(3 * sigma)
    w = np.exp(-0.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
    for axis in (0, 1):
        h = np.apply_along_axis(lambda v: np.convolve(np.pad(v, reach, mode="edge"), w / w.sum(), "valid"), axis, h)
    return h


def draw_map(ground, west, east, south, north, path):
    """The shaded relief. Light from the north-west, as on printed charts: from elsewhere hills read as hollows."""
    across = (east - west) * M_PER_DEG * math.cos(math.radians((south + north) / 2))
    step = across / MAP_PX
    rows = int(round((north - south) * M_PER_DEG / step))
    lon, lat = np.meshgrid(np.linspace(west, east, MAP_PX), np.linspace(north, south, rows))
    h = blur(ground.at(lat, lon), max(1.0, 45.0 / step))
    dn, de = np.gradient(h, -step, step)
    az, up = math.radians(315), math.radians(42)
    sun = math.sin(az) * math.cos(up), math.cos(az) * math.cos(up), math.sin(up)
    k = 1.7 * min(1.0, 24.0 / across * 1000.0 + 0.35)  # a wider map has its slopes less stretched
    lit = (-k * de * sun[0] - k * dn * sun[1] + sun[2]) / np.sqrt(1 + (k * de) ** 2 + (k * dn) ** 2)
    shade = np.clip(lit / sun[2], 0.35, 1.32)[..., None]
    over = h - np.percentile(h, 1)
    tint = np.stack([np.interp(over, [a for a, _ in TINT], [c[i] for _, c in TINT]) for i in range(3)], -1)
    rgb = np.where(shade < 1, SHADOW + (tint - SHADOW) * (0.25 + 0.75 * shade), tint + (255 - tint) * (shade - 1) * 0.9)
    Image.fromarray(np.clip(rgb, 0, 255).astype("u1")).save(path, quality=88)
    print(os.path.basename(path), f"{MAP_PX} x {rows}, {across / 1000:.0f} km wide")


def photo(source, path, box, width):
    im = Image.open(os.path.join(REPO, "docs", "images", source)).convert("RGB").crop(box)
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(path, quality=88)
    print(os.path.relpath(path, REPO), im.size)


def write(folder, edges, profile, **more):
    west, east, south, north = edges
    with open(os.path.join(folder, "map.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"west": west, "east": east, "south": south, "north": north, **more, "profile": profile}, f,
                  separators=(",", ":"))
        f.write("\n")


def pairs(xs, ys):
    return [[round(float(x), 2), int(round(float(y)))] for x, y in zip(xs, ys)]


# --- the adventures ---------------------------------------------------------------------------


def santiago(ground, folder):
    a = read_adventure(folder)
    photo("climbing-among-cumulus.jpg", os.path.join(folder, "cover.jpg"), (160, 0, 1920, 1080), 1600)
    photo("clouds-ahead.jpg", os.path.join(folder, "banner.jpg"), (170, 60, 1920, 760), 1400)
    edges = (-70.7137, -70.4554, -33.5042, -33.3152)
    draw_map(ground, *edges, os.path.join(folder, "map.jpg"))

    km, h, at, points = [], [], 0.0, a.task.points
    for p, q, d in zip(points, points[1:], a.task.legs_m):
        s = np.arange(0.0, d, 100.0) / d
        km += ((at + s * d) / 1000.0).tolist()
        h += ground.at(p.lat + s * (q.lat - p.lat), p.lon + s * (q.lon - p.lon)).tolist()
        at += d
    # The day's decision: from this height over the first hill, MacCready 1, home with no other thermal.
    leave, mc, mass_kg, tas_per_ias = 1700.0, 1.0, 541.0, 1.08
    wind_kt, wind_from = a.wind[0][1:]
    legs = [(d, math.degrees(math.atan2((q.lon - p.lon) * math.cos(math.radians(p.lat)), q.lat - p.lat)) % 360.0)
            for p, q, d in zip(points, points[1:], a.task.legs_m)][1:]
    spent = glide.arrival(ASK21_LAMINAR, mc, None, legs, wind_from, wind_kt * KT_TO_MS, mass_kg, tas_per_ias).spent_m
    marks = np.cumsum([0.0] + a.task.legs_m) / 1000.0
    way = [[marks[1], leave]] + [[m, leave - s] for m, s in zip(marks[2:], spent)]
    spare = way[-1][1] - a.msl_m
    print(f"home from {leave:.0f} m: {way[-1][1]:.0f} m, {spare:.0f} over the field")
    write(folder, edges, {
        "low_m": 450, "high_m": 2250, "ground": pairs(km, h),
        "lines": [{"kind": "base", "points": pairs((0.0, marks[-1]), (2120, 2120))},
                  {"kind": "way", "points": pairs(*zip(*way))}],
        "labels": [{"km": 0, "m": 2120, "text": "Cloud base about 2100 m", "side": "right", "up": True},
                   {"km": round(marks[1], 2), "m": leave, "text": f"Leave at {leave:.0f} m", "side": "left", "strong": True},
                   {"km": round(marks[-1], 2), "m": int(way[-1][1]), "text": f"{round(spare, -1):.0f} m above home",
                    "side": "left", "up": False, "strong": True}],
        "names": [{"km": round(float(m), 2), "text": p.name.replace("Cerro ", "")} for m, p in zip(marks, points)],
        "asked_km": round(float(marks[1]), 2)})


def bishop(ground, folder):
    a = read_adventure(folder)
    photo("wave-approach.jpg", os.path.join(folder, "cover.jpg"), (300, 0, 1620, 1013), 1500)
    photo("lenticular.jpg", os.path.join(folder, "banner.jpg"), (60, 30, 1180, 470), 1120)
    edges = (-118.86, -118.22, 37.08, 37.50)
    draw_map(ground, *edges, os.path.join(folder, "map.jpg"))

    toward_e, toward_n = a.wind_at(a.msl_m)
    speed = math.hypot(toward_e, toward_n)
    plan = wt.Plan(1, a.lat, a.lon, toward_e, toward_n)
    survey = wt.Survey(plan)
    while not survey.step(lambda lat, lon: float(ground.at(lat, lon)[0]), 10000):
        pass
    wave = wt.TerrainWave()
    wave.set_terrain(plan, survey.strips)
    wave.set_air(None, [0.0, 20000.0], [toward_e] * 2, [toward_n] * 2, a.sky["wave_weather"])
    wave.advance(1e6)
    peak, level = a.sky["wave_ms"], max(wave.crest_msl_m + 500.0, wave.layer_top_msl_m())
    print(wave.describe(), f"; its lenses at {level:.0f} m")

    # Each band's best line on the strips, from the nearest of the band before.
    bands, quarter = [], wave.wavelength_m / 4.0
    marks = []
    for s in plan.offsets:
        for _, e, n, w in wave.band_marks(s, a.msl_m, peak):
            x, across = e * plan.down_e + n * plan.down_n, e * plan.axis_e + n * plan.axis_n
            if abs(across - s) < 1.0 and x > 0.0:
                marks.append((across, x, w))
    for across, x, w in sorted(marks):
        near = [b for b in bands if across - b[-1][0] <= 1.1 * wt.STRIP_SPACING_M and abs(x - b[-1][1]) < 3000.0]
        if near:
            near[0].append((across, x, w))
        else:
            bands.append([(across, x, w)])
    bands = sorted((b for b in bands if len(b) >= 4), key=lambda b: np.mean([x for _, x, _ in b]))
    for b in bands:
        print("band", " ".join(f"{s / 1000:+.1f}:{x / 1000:.1f}km:{w:.1f}" for s, x, w in b))
    lines = [[[round(v, 5) for v in plan.frame.to_latlon(x * plan.down_e + s * plan.axis_e, x * plan.down_n + s * plan.axis_n)]
              for s, x, _ in b] for b in bands]

    # The section along the wind through the start: the ground, and our wave's lift at the start's height.
    xs = np.arange(-14000.0, wt.DOWNWIND_M + 1.0, 250.0)
    lat, lon = zip(*(plan.frame.to_latlon(x * plan.down_e, x * plan.down_n) for x in xs))
    h = ground.at(lat, lon)
    lift = np.array([wave.w_at(x, 0.0, a.msl_m, a.msl_m - z, peak) for x, z in zip(xs, h)])
    km, first = (xs - xs[0]) / 1000.0, (xs > 1500.0) & (xs < 10000.0)
    top, low = np.where(first, lift, -9.0).argmax(), np.where(xs > 4000.0, lift, 9.0).argmin()
    print(f"on the section: best lift {lift[top]:.1f} m/s {xs[top] / 1000:.1f} km downwind of the start")
    start_km, climb_km = -xs[0] / 1000.0, float(km[top])
    tall = 260.0  # metres of the drawing for 1 m/s
    write(folder, edges, {
        "low_m": 900, "high_m": 5700, "ground": pairs(km, h), "lines": [],
        "wave": {"m": int(a.msl_m), "points": [[round(float(x), 2), int(round(tall * w))] for x, w in zip(km, lift)]},
        "lens": {"km": round(climb_km + quarter / 1000.0, 2), "half_km": 1.0, "m": int(round(level))},
        "dot": {"km": round(start_km, 2), "m": int(a.msl_m)},
        "labels": [{"km": round(start_km, 2), "m": int(a.msl_m) + 420, "text": "You start here", "side": "left", "strong": True},
                   {"km": round(climb_km, 2), "m": int(a.msl_m + tall * lift[top]), "text": "Climb here", "side": "middle", "up": True,
                    "strong": True},
                   {"km": round(float(km[low]), 2), "m": int(a.msl_m + tall * lift[low]), "text": "Sink", "side": "middle", "up": False}],
        "names": [{"km": round(float(km[h.argmax()]), 2), "text": "Sierra Nevada"},
                  {"km": round(float(km[-1]), 2), "text": "Owens Valley"}],
    }, bands=lines, names=[{"lat": 37.3635, "lon": -118.3951, "text": "Bishop"}])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--xplane", default=DEFAULT_XPLANE)
    heights = Ground(parser.parse_args().xplane)
    santiago(heights, os.path.join(ADVENTURES, "santiago-first-triangle"))
    bishop(heights, os.path.join(ADVENTURES, "bishop-first-wave"))
