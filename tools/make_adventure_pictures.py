"""Build the pictures of the Soaring Adventures window: in each adventure's folder under
xp_gliding/assets/adventures/, cover.jpg, banner.jpg, map.jpg and map.json.
Run from the repository root, with X-Plane 12 installed (its terrain is read, nothing is changed there):

    .venv/Scripts/python.exe tools/make_adventure_pictures.py [folder ...] [--xplane "D:/.../X-Plane 12"]

With folders named, only those adventures.

The map and the profile under it are drawn from the elevation raster of X-Plane's own scenery (a DSF
file is a 7z archive with one LZMA stream; the raster has 3 arc-seconds a post, about 90 m). What is
drawn over the ground comes from the plugin's own code: the glide home is the Glide Computer's
(`nav/glide.py`), and the air's way over the Sierra is our wave's (`engine/wave_terrain.py`), worked out
for the adventure's place, wind and strength. The photos of Bishop and Santiago are crops of docs/images;
the others' were taken in X-Plane, in the adventure itself, and are not made here.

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
from xp_gliding.engine import daycycle  # noqa: E402
from xp_gliding.engine import field as fields  # noqa: E402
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
WATER = np.array((168, 194, 208.0))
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


def draw_map(ground, west, east, south, north, path, lake_msl_m=None):
    """The shaded relief, with the ground at a lake's height in the colour of water. Light from the north-west, as on printed charts: from elsewhere hills read as hollows."""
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
    if lake_msl_m is not None:
        water = blur((np.abs(ground.at(lat, lon) - lake_msl_m) < 0.6).astype(float), 1.5)[..., None]
        rgb += (WATER - rgb) * np.clip(2.0 * water - 0.5, 0.0, 1.0)
    Image.fromarray(np.clip(rgb, 0, 255).astype("u1")).save(path, quality=88)
    print(os.path.basename(path), f"{MAP_PX} x {rows}, {across / 1000:.0f} km wide")


def photo(source, path, box, width):
    im = Image.open(os.path.join(REPO, "docs", "images", source)).convert("RGB").crop(box)
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(path, quality=88)
    print(os.path.relpath(path, REPO), im.size)


def round_the_task(places, ratio=1.2):
    """(west, east, south, north) of a map holding them all, a little wider than high, as its place on the card is."""
    lats, lons = zip(*places)
    mid_lat, mid_lon = (min(lats) + max(lats)) / 2.0, (min(lons) + max(lons)) / 2.0
    cos = math.cos(math.radians(mid_lat))
    high, wide = 1.3 * (max(lats) - min(lats)) + 0.03, 1.3 * (max(lons) - min(lons)) * cos + 0.03
    high, wide = max(high, wide / ratio), max(wide, ratio * high)
    return (round(mid_lon - wide / cos / 2.0, 4), round(mid_lon + wide / cos / 2.0, 4),
            round(mid_lat - high / 2.0, 4), round(mid_lat + high / 2.0, 4))


def along(ground, task):
    """(km, height of the ground, km of each point) along a task's straight lines."""
    marks, km, h = np.cumsum([0.0] + task.legs_m) / 1000.0, [], []
    for p, q, at, d in zip(task.points, task.points[1:], marks, task.legs_m):
        s = np.arange(0.0, d, max(100.0, task.total_m / 600.0)) / d
        km += (at + s * d / 1000.0).tolist()
        h += ground.at(p.lat + s * (q.lat - p.lat), p.lon + s * (q.lon - p.lon)).tolist()
    return np.array(km), np.array(h), marks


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

    points = a.task.points
    km, h, marks = along(ground, a.task)
    # The day's decision: from this height over the first hill, MacCready 1, home with no other thermal.
    leave, mc, mass_kg, tas_per_ias = 1700.0, 1.0, 541.0, 1.08
    wind_kt, wind_from = a.wind[0][1:]
    legs = [(d, math.degrees(math.atan2((q.lon - p.lon) * math.cos(math.radians(p.lat)), q.lat - p.lat)) % 360.0)
            for p, q, d in zip(points, points[1:], a.task.legs_m)][1:]
    spent = glide.arrival(ASK21_LAMINAR, mc, None, legs, wind_from, wind_kt * KT_TO_MS, mass_kg, tas_per_ias).spent_m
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


def standing_wave(ground, a, lat, lon):
    """(plan, wave): our wave as it stands round a place, in the adventure's wind."""
    toward_e, toward_n = a.wind_at(a.msl_m)
    plan = wt.Plan(1, lat, lon, toward_e, toward_n)
    survey = wt.Survey(plan)
    while not survey.step(lambda la, lo: float(ground.at(la, lo)[0]), 10000):
        pass
    wave = wt.TerrainWave()
    wave.set_terrain(plan, survey.strips)
    wave.set_air(None, [0.0, 20000.0], [toward_e] * 2, [toward_n] * 2, a.sky["wave_weather"])
    wave.advance(1e6)
    print(wave.describe())
    return plan, wave


def bands_of(plan, wave, msl, peak, from_m=0.0):
    """Each band's best line on the strips, from_m or more downwind of the plan's place, from the nearest of the band before, as [lat, lon]s."""
    bands, marks = [], []
    for s in plan.offsets:
        for _, e, n, w in wave.band_marks(s, msl, peak):
            x, across = e * plan.down_e + n * plan.down_n, e * plan.axis_e + n * plan.axis_n
            if abs(across - s) < 1.0 and x > from_m:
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
    return [[[round(v, 5) for v in plan.frame.to_latlon(x * plan.down_e + s * plan.axis_e, x * plan.down_n + s * plan.axis_n)]
             for s, x, _ in b] for b in bands]


def along_the_wind(ground, plan, wave, msl, peak):
    """(m downwind of the plan's place, the ground, the lift at msl) on the line of the wind through it."""
    xs = np.arange(-14000.0, wt.DOWNWIND_M + 1.0, 250.0)
    lat, lon = zip(*(plan.frame.to_latlon(x * plan.down_e, x * plan.down_n) for x in xs))
    h = ground.at(lat, lon)
    return xs, h, np.array([wave.w_at(x, 0.0, msl, msl - z, peak) for x, z in zip(xs, h)])


def bishop(ground, folder):
    a = read_adventure(folder)
    photo("wave-approach.jpg", os.path.join(folder, "cover.jpg"), (300, 0, 1620, 1013), 1500)
    photo("lenticular.jpg", os.path.join(folder, "banner.jpg"), (60, 30, 1180, 470), 1120)
    edges = (-118.86, -118.22, 37.08, 37.50)
    draw_map(ground, *edges, os.path.join(folder, "map.jpg"))

    wave_section(ground, a, folder, edges, 900, 5700, ("Sierra Nevada", "Owens Valley"),
                 [{"lat": 37.3635, "lon": -118.3951, "text": "Bishop"}])


def wave_section(ground, a, folder, edges, low_m, high_m, ground_names, names, told=True, at_start=False):
    """map.json of a wave flight with no task: the section along the wind through the start, with the ground, and
    our wave's lift at the start's height. Not told, only the ground and the start: the pilot finds the rest.
    ground_names: what lies at the highest ground, or under the start with at_start, and at the section's end."""
    plan, wave = standing_wave(ground, a, a.lat, a.lon)
    peak, level = a.sky["wave_ms"], max(wave.crest_msl_m + 500.0, wave.layer_top_msl_m())
    print(f"its lenses at {level:.0f} m")
    lines, quarter = bands_of(plan, wave, a.msl_m, peak), wave.wavelength_m / 4.0
    xs, h, lift = along_the_wind(ground, plan, wave, a.msl_m, peak)
    km, first = (xs - xs[0]) / 1000.0, (xs > 1500.0) & (xs < 10000.0)
    top, low = np.where(first, lift, -9.0).argmax(), np.where(xs > 4000.0, lift, 9.0).argmin()
    print(f"on the section: best lift {lift[top]:.1f} m/s {xs[top] / 1000:.1f} km downwind of the start")
    start_km, climb_km = -xs[0] / 1000.0, float(km[top])
    tall = 260.0  # metres of the drawing for 1 m/s
    profile = {
        "low_m": low_m, "high_m": high_m, "ground": pairs(km, h), "lines": [],
        "dot": {"km": round(start_km, 2), "m": int(a.msl_m)},
        "labels": [{"km": round(start_km, 2), "m": int(a.msl_m) + 420, "text": "You start here", "side": "left", "strong": True}],
        "names": [{"km": round(start_km if at_start else float(km[h.argmax()]), 2), "text": ground_names[0]},
                  {"km": round(float(km[-1]), 2), "text": ground_names[1]}]}
    if told:
        profile["wave"] = {"m": int(a.msl_m), "points": [[round(float(x), 2), int(round(tall * w))] for x, w in zip(km, lift)]}
        profile["lens"] = {"km": round(climb_km + quarter / 1000.0, 2), "half_km": 1.0, "m": int(round(level))}
        profile["labels"] += [
            {"km": round(climb_km, 2), "m": int(a.msl_m + tall * lift[top]), "text": "Climb here", "side": "middle", "up": True, "strong": True},
            {"km": round(float(km[low]), 2), "m": int(a.msl_m + tall * lift[low]), "text": "Sink", "side": "middle", "up": False}]
    write(folder, edges, profile, bands=lines if told else [], names=names)


def nahuel_huapi(ground, folder, told):
    a = read_adventure(folder)
    edges = (-71.66, -71.02, -41.32, -40.95)
    draw_map(ground, *edges, os.path.join(folder, "map.jpg"), lake_msl_m=769.0)
    wave_section(ground, a, folder, edges, 500, 4600, ("The northern shore", "The steppe"),
                 [{"lat": -41.1335, "lon": -71.3103, "text": "Bariloche"}], told, at_start=True)


def day_level(a, utc_offset, hours):
    """Where the climbs end so long after the start, over the start's own ground."""
    y = daycycle.DayCycle(a.day_of_year).depth_share(a.lat, a.lon, (a.hour - utc_offset + hours) * 3600.0)
    return a.ground_m + fields.sky_named(a.sky["sky"]).cloud_base_zzi * y * a.sky["zi_m"]


def round_and_home(ground, folder, utc_offset, over, leave, spare, top_text, way_text, names):
    """The map and the profile of a flight round a task: the day's level an hour after the start, and the glide
    home from the point `over` left at `leave` metres, over the field with `spare` left."""
    a = read_adventure(folder)
    points = a.task.points
    edges = round_the_task([(p.lat, p.lon) for p in points] + [(a.lat, a.lon)])
    draw_map(ground, *edges, os.path.join(folder, "map.jpg"))
    km, h, marks = along(ground, a.task)
    base = day_level(a, utc_offset, 1.0)
    # Over high ground our clouds are raised: 300 m over the highest under their drift.
    level = np.array([max(base, h[np.abs(km - x) < 2.0].max() + fields.BASE_MARGIN_M) for x in km])
    bottom = max(0.0, h.min() - 250.0)
    home = a.ground_m + spare
    print(f"{a.name}: climbs to {day_level(a, utc_offset, 0.0):.0f} m at the start, {base:.0f} an hour later")
    write(folder, edges, {
        "low_m": round(bottom), "high_m": round(max(level.max(), h.max()) + 0.14 * (level.max() - bottom)), "ground": pairs(km, h),
        "lines": [{"kind": "base", "points": pairs(km, level)[::4]},
                  {"kind": "way", "points": pairs((marks[over], marks[-1]), (leave, home))}],
        "labels": [{"km": 0, "m": round(level[0]), "text": top_text.format(round(base, -2)), "side": "right", "up": True},
                   {"km": round(float(marks[over]), 2), "m": leave, "text": way_text.format(leave), "side": "right", "up": True,
                    "strong": True}],
        "names": [{"km": round(float(m), 2), "text": n} for m, n in zip(marks, names)],
        "asked_km": round(float(marks[over]), 2)})


def omarama(ground, folder):
    a = read_adventure(folder)
    points = a.task.points
    edges = round_the_task([(p.lat, p.lon) for p in points] + [(a.lat, a.lon)])
    draw_map(ground, *edges, os.path.join(folder, "map.jpg"))
    home, turn = points[0], points[1]
    plan, wave = standing_wave(ground, a, (home.lat + turn.lat) / 2.0, (home.lon + turn.lon) / 2.0)
    peak = a.sky["wave_ms"]
    west, east, south, north = edges
    # The two of the flight, as its words count them: the one downwind of the start, then the one across the way.
    bands = [[p for p in b if south < p[0] < north and west < p[1] < east] for b in bands_of(plan, wave, a.msl_m, peak, -10000.0)][::-1]
    s = np.linspace(0.0, 1.0, 120)
    lat, lon = home.lat + s * (turn.lat - home.lat), home.lon + s * (turn.lon - home.lon)
    h = ground.at(lat, lon)
    lift = [wave.w_at(*wave.position(la, lo), a.msl_m, a.msl_m - z, peak) for la, lo, z in zip(lat, lon, h)]
    km, tall = s * a.task.legs_m[0] / 1000.0, 260.0  # metres of the drawing for 1 m/s
    low, top = int(np.argmin(lift)), int(np.argmax(lift))
    write(folder, edges, {
        "low_m": 200, "high_m": 4400, "ground": pairs(km, h), "lines": [],
        "wave": {"m": int(a.msl_m), "points": [[round(float(x), 2), int(round(tall * w))] for x, w in zip(km, lift)]},
        "labels": [{"km": round(float(km[low]), 2), "m": int(a.msl_m + tall * lift[low]), "text": "Sink on the straight line", "side": "middle",
                    "up": False, "strong": True},
                   {"km": round(float(km[top]), 2), "m": int(a.msl_m + tall * lift[top]), "text": "The next band", "side": "middle", "up": True}],
        "names": [{"km": 0.0, "text": "Omarama"}, {"km": round(float(km[-1]), 2), "text": "Pukaki"}],
    }, bands=[b for b in bands if len(b) > 1])


THE_ADVENTURES = {
    "santiago-first-triangle": santiago,
    "bishop-first-wave": bishop,
    "bitterwasser-the-long-way-home": lambda ground, folder: round_and_home(
        ground, folder, 2.0, 1, 2650, 300.0, "Cloud base about {:.0f} m", "Home from {:.0f} m", ("Bitterwasser", "Kiripotib", "Bitterwasser")),
    "vitacura-the-blue-foothills": lambda ground, folder: round_and_home(
        ground, folder, -3.0, 3, 1500, 300.0, "Climbs end about {:.0f} m, no clouds", "Home from {:.0f} m",
        ("Vitacura", "Santa Martina", "Puente Mapocho", "El Abanico", "Vitacura")),
    "saint-auban-three-equal-sides": lambda ground, folder: round_and_home(
        ground, folder, 2.0, 2, 2100, 500.0, "Cloud base about {:.0f} m", "Home from {:.0f} m",
        ("Saint-Auban", "La Motte du Caire", "La Javie", "Saint-Auban")),
    "minden-the-return-ticket": lambda ground, folder: round_and_home(
        ground, folder, -7.0, 1, 3450, 520.0, "Cloud base about {:.0f} m", "Leave at {:.0f} m", ("Minden", "Yerington", "Minden")),
    "omarama-the-next-band": omarama,
    "bariloche-the-lens-over-the-lake": lambda ground, folder: nahuel_huapi(ground, folder, True),
    "bariloche-when-the-lens-is-gone": lambda ground, folder: nahuel_huapi(ground, folder, False),
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folders", nargs="*", help="only these; all of them without any")
    parser.add_argument("--xplane", default=DEFAULT_XPLANE)
    args = parser.parse_args()
    heights = Ground(args.xplane)
    for which in args.folders or THE_ADVENTURES:
        THE_ADVENTURES[which](heights, os.path.join(ADVENTURES, which))
