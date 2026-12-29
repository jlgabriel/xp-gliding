"""Turns a Sim Soaring Club task package into a Soaring Adventure.

    .venv/Scripts/python.exe tools/ssc_to_adventure.py "package.zip" --utc-offset 2

The package (a .zip or .dphx) holds a soaring task (.pln), its sheet (.dph: airfield, runway, date, hour,
author) and its weather for MSFS (.wpr). The adventure goes to the pilot's own folder,
`Output/xp-gliding/adventures/<name>/`: `flight.json`, the task as it came, a map drawn from X-Plane's
terrain and the package's cover. The tasks are their authors': this is for a pilot's own folder, not for
giving out.

What is not taken over as it is, and why:

- **The wind.** The SSC presets are tuned for MSFS and are not a real atmosphere: for "N15" the file has
  25 kt at 0 m, 4 kt at 500 m, 1 kt at 1900 m, and 60 degrees C at sea level. What the preset's name says is
  used, at every height. A preset tuned that way with no such name has 0.6 of its lowest layer's wind, the
  share all the named ones have; any other weather keeps its layers.
- **The thermals.** "T8-12" is taken as cores of 8 to 12 kt. Measured offline on 2026-12-28, the median core
  of our thermals at 0.4 of their depth is 2.5 kt for each m/s of w*, with a quarter of them 15 % under and
  a quarter 20 % over it: w* 4.0 gives 8 to 11.5 kt.
- **The cloud base.** The preset gives it above the mean ground (1800 m in most). Here that is the mean ground
  of the map, and zi is what puts our base there half an hour after the start.
- **The seed.** Of those tried, the one that leaves the shortest way with no cumulus near the glider, with
  clouds near the release (`choose_seed`).
"""

import argparse
import io
import json
import math
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from PIL import Image

import make_adventure_pictures as pictures  # beside this file; it puts the repository on the path
from xp_gliding.adapter.adventure import MONTH_DAYS, read_adventure
from xp_gliding.engine import daycycle, geo, sun
from xp_gliding.engine import field as fields
from xp_gliding.engine import tug as tugs
from xp_gliding.engine.clouds import CloudParams, carries_cloud
from xp_gliding.engine.streets import ASPECT, Streets
from xp_gliding.nav import glide, pln
from xp_gliding.nav.geodesy import distance_m
from xp_gliding.nav.polar import ASG29_B21_NG, ASK21_LAMINAR
from xp_gliding.nav.task import Task

FT = 0.3048
KT = 0.514444
MAX_PART = 30_000_000  # bytes of one file of a package
TUNED_WIND_SHARE = 0.6
KT_PER_WSTAR = 2.5
SKY = "wide_carriers"
BASE_ZZI = fields.sky_named(SKY).cloud_base_zzi
TASK_KMH = 85.0  # for where the glider is when, in choosing the seed
NEARLY_M = 400.0  # so much under the height to glide in from, the clouds are still worth the question
TOW_S = 420.0
POINTS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
FROM = {"N": 0, "NE": 45, "E": 90, "SE": 135, "S": 180, "SW": 225, "W": 270, "NW": 315}
LEVELS = {"1": "Beginner", "2": "Student", "3": "Experienced", "4": "Professional"}
# Name, .acf file, payload (the ASG29's pilot is in its empty weight), polar, flying weight.
GLIDERS = {
    "asg29ng": ("Schleicher ASG 29 (B21 NG)", "ASG29_B21_NG.acf", [0.0], ASG29_B21_NG, 399.0),
    "ask21": ("Schleicher ASK 21", "ASK21.acf", [90.2, 90.2], ASK21_LAMINAR, 541.0),
}
TUG = {"name": "Piper PA-18 Super Cub", "path": "Aircraft/Laminar Research/Piper PA-18 Super Cub/PA-18-150.acf"}


# --- the package ------------------------------------------------------------------------------


def xml(data):
    text = data.decode("utf-8-sig", "replace")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise SystemExit("an XML file of the package has definitions of its own: not read")
    return ET.fromstring(text)


class Package:
    """The files of a package, held in memory: nothing is unpacked, so no name in it goes anywhere."""

    def __init__(self, path):
        with zipfile.ZipFile(path) as z:
            self.files = {}
            for info in z.infolist():
                if info.file_size <= MAX_PART and not info.is_dir():
                    self.files[os.path.basename(info.filename).lower()] = z.read(info)
        self.plan = self._only(".pln")
        self.sheet = {e.tag: (e.text or "").strip() for e in reversed(xml(self._only(".dph")))}
        named = self.files.get(self.sheet.get("WeatherFilename", "").lower())
        self.weather = xml(named or self._only(".wpr"))

    def _only(self, ending):
        found = [data for name, data in self.files.items() if name.endswith(ending)]
        if not found:
            raise SystemExit(f"the package has no {ending} file")
        return found[0]

    def cover(self):
        """The cover's picture, or None. Opened by Pillow and written anew, never copied."""
        data = self.files.get(self.sheet.get("CoverImageSelected", "").lower())
        try:
            return Image.open(io.BytesIO(data)).convert("RGB") if data else None
        except (OSError, Image.DecompressionBombError):
            return None


def value(element, tag):
    found = element.find(tag)
    return None if found is None else float(found.get("Value"))


def read_weather(root, name):
    """The day as meant: wind [(m MSL, kt, from)], thermals in kt or None, the base in m or None, and
    whether the base is above the mean ground."""
    root = next(root.iter("WeatherPreset.Preset"))
    layers = [(value(w, "WindLayerAltitude"), value(w, "WindLayerSpeed"), value(w, "WindLayerAngle") % 360.0)
              for w in root.iter("WindLayer")]
    said = re.search(r"\b(N|NE|E|SE|S|SW|W|NW)(\d{1,2})\b", name or "")
    tuned = len(layers) > 2 and layers[1][1] == 4.0
    if said:
        layers = [(0.0, float(said[2]), float(FROM[said[1]]))]
    elif tuned:
        layers = [(0.0, round(TUNED_WIND_SHARE * layers[0][1]), layers[0][2])]
    core = re.search(r"\bT(\d+)(?:-(\d+))?\b", name or "")
    core = None if core is None else (float(core[1]) + float(core[2] or core[1])) / 2.0
    clouds = [c for c in root.iter("CloudLayer") if value(c, "CloudLayerCoverage") > 0.0
              and 300.0 <= value(c, "CloudLayerAltitudeBot") <= 5000.0]
    base = min((value(c, "CloudLayerAltitudeBot") for c in clouds), default=None)
    return layers, core, base, (root.findtext("IsAltitudeAMGL") or "").strip().lower() == "true"


# --- X-Plane's side ---------------------------------------------------------------------------


def runway(xplane, icao, wanted):
    """(name, place of its start, heading, field's height m) of X-Plane's runway nearest the one asked for."""
    path = os.path.join(xplane, "Global Scenery", "Global Airports", "Earth nav data", "apt.dat")
    inside, ends, elev = False, [], None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith(("1 ", "16 ", "17 ")):
                if inside:
                    break
                part = line.split()
                if len(part) > 4 and part[4] == icao:
                    inside, elev = True, float(part[1]) * FT
            elif inside and line.startswith("100 "):
                p = line.split()
                a, b = (p[8], float(p[9]), float(p[10])), (p[17], float(p[18]), float(p[19]))
                ends += [(a, b), (b, a)]
    if not ends:
        raise SystemExit(f"{icao} has no runway in X-Plane's Global Airports")

    def off(end):
        number = [int(re.sub(r"\D", "", n)) for n in (end[0][0], wanted)]
        return abs((number[0] - number[1] + 18) % 36 - 18), end[0][0] != wanted
    a, b = min(ends, key=off)
    heading = math.atan2((b[2] - a[2]) * math.cos(math.radians(a[1])), b[1] - a[1])
    return a[0], a[1], a[2], heading, elev


def installed(xplane, acf):
    folder = os.path.join(xplane, "Aircraft")
    for vendor in sorted(os.listdir(folder)):
        for path in (os.path.join(folder, vendor), *_folders(os.path.join(folder, vendor))):
            if os.path.isfile(os.path.join(path, acf)):
                return os.path.relpath(os.path.join(path, acf), xplane).replace("\\", "/")
    raise SystemExit(f"{acf} is not installed")


def _folders(path):
    return [e.path for e in sorted(os.scandir(path), key=lambda e: e.name) if e.is_dir()] if os.path.isdir(path) else []


def tow(ground, lat, lon, heading, elev):
    """(route, release above the field): the circuit over the lower ground; higher among mountains."""
    def highest(route):
        ways = [(0.0, 0.0), *tugs.ROUTES[route][0]]
        k = np.linspace(0.0, 1.0, 40)[:, None]
        line = np.concatenate([np.array(p) + k * (np.array(q) - p) for p, q in zip(ways, ways[1:])])
        return ground.at(*offset(lat, lon, heading, line[:, 0], line[:, 1])).max()
    top = {route: highest(route) for route in ("left_circuit", "right_circuit")}
    side = np.linspace(-5000.0, 5000.0, 60)
    n, e = np.meshgrid(side, side)
    high = float(ground.at(*offset(lat, lon, 0.0, n, e)).max()) - elev
    print("tow: highest ground", ", ".join(f"{r} {h - elev:.0f} m" for r, h in top.items()),
          f"over the field, {high:.0f} m within 5 km")
    return min(top, key=top.get), 900.0 if high > 600.0 else 600.0


def offset(lat, lon, heading, along, right):
    north = along * math.cos(heading) - right * math.sin(heading)
    east = along * math.sin(heading) + right * math.cos(heading)
    return lat + north / pictures.M_PER_DEG, lon + east / (pictures.M_PER_DEG * math.cos(math.radians(lat)))


# --- the day ----------------------------------------------------------------------------------


def choose_seed(way, day, t0, zi, wind, base_agl, count):
    """way: [(s after the start, lat, lon)], the glider's place over the ground through the flight, the
    first few round the release. A thermal is born over its place in the air, which has drifted since
    the flight began. The streets are the plugin's. Water is not looked at, nor how long the pilot waits."""
    toward_e, toward_n = -wind[1] * KT * math.sin(math.radians(wind[2])), -wind[1] * KT * math.cos(math.radians(wind[2]))
    frame, best = geo.LocalFrame(way[0][1], way[0][2]), None
    params = CloudParams()
    for seed in range(1, count + 1):
        streets = Streets(seed, day)
        streets.consider(t0, [0.0, 10000.0], [toward_e] * 2, [toward_n] * 2, base_agl, ASPECT * zi, way[0][1])
        field = fields.ThermalField(fields.FieldConfig(
            streets=streets, seed=seed, day=day, zi_m=zi, sky=fields.sky_named(SKY), sun_min_deg=sun.SUN_MIN_DEG, depth_cycle=True,
            range_m=4000.0), frame)
        near = []
        for s, lat, lon in way:
            t = t0 + s
            air_lat = lat - toward_n * s / pictures.M_PER_DEG
            air_lon = lon - toward_e * s / (pictures.M_PER_DEG * math.cos(math.radians(lat)))
            field.update(t, air_lat, air_lon)
            while field.building:
                field.build_some(1.0)
            field.update(t, air_lat, air_lon)
            e, n = frame.to_enu(air_lat, air_lon)
            near.append(sum(1 for th, _ in field.alive_within(e, n, t, 3000.0)
                            if carries_cloud(th, params) and 0.15 <= (t - th.birth) / (th.death - th.birth) <= 0.75))
        gap = longest = 0
        for clouds in near[3:]:
            gap = 0 if clouds else gap + 1
            longest = max(longest, gap)
        score = (min(3, min(near[:3])), -longest, sum(1 for c in near if c), sum(near[:3]))
        if best is None or score > best[0]:
            best = score, seed, near
    print(f"seed {best[1]} of {count}: clouds within 3 km at the release {best[2][:3]}, then every 5 km {best[2][3:]}")
    return best[1]


def the_way(task, lat, lon):
    """Where the glider is, every 5 km: 7, 10 and 14 minutes by the field, then round the task."""
    out = [(TOW_S + extra, lat, lon) for extra in (0.0, 180.0, 420.0)]
    s, at = TOW_S + 600.0, (lat, lon)
    for p in task.points:
        d = distance_m(*at, p.lat, p.lon)
        steps = max(1, round(d / 5000.0))
        for k in range(1, steps + 1):
            s += d / steps / TASK_KMH * 3.6
            out.append((s, at[0] + (p.lat - at[0]) * k / steps, at[1] + (p.lon - at[1]) * k / steps))
        at = p.lat, p.lon
    return out


# --- words ------------------------------------------------------------------------------------


def height(m):
    return f"{m:.0f} m ({round(m / FT, -1):.0f} ft)"


def plain(name):
    """A point's name without its number: "TP 1 Stoss-Pass Kirche"."""
    return re.sub(r"^(?:TP|WP)\s*\d+\W*", "", name).strip() or name


def and_so(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def compass(deg):
    return POINTS[int(((deg % 360.0) + 22.5) // 45.0) % 8]


def slug(title):
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "ssc-task"


def course(p, q):
    return math.degrees(math.atan2((q.lon - p.lon) * math.cos(math.radians(p.lat)), q.lat - p.lat)) % 360.0


# --- all of it --------------------------------------------------------------------------------


def convert(args):
    package = Package(args.package)
    sheet = package.sheet
    found = pln.parse(package.plan)
    if not found.tasks:
        raise SystemExit(f"no task in the plan: {found.notes}")
    task = Task(found.tasks[0], "task.pln")
    points, title = task.points, sheet.get("Title") or task.name

    moment = sheet["SimTime"]
    month, day, hour = int(moment[5:7]), int(moment[8:10]), int(moment[11:13]) + int(moment[14:16]) / 60.0
    day_of_year = sum(MONTH_DAYS[:month - 1]) + min(day, MONTH_DAYS[month - 1]) - 1
    icao = sheet["DepartureICAO"]
    name, lat, lon, heading, elev = runway(args.xplane, icao, (re.findall(r"\d{1,2}[LRC]?", sheet["DepartureExtra"]) or ["36"])[0])

    summary = " ".join((sheet.get("WeatherSummary", ""), sheet.get("SSCPresetName", ""), sheet.get("WeatherFilename", "")))
    wind, core, base_m, over_mean = read_weather(package.weather, summary)
    wstar = min(5.0, max(2.0, round((core or 7.5) / KT_PER_WSTAR, 1)))
    if core is None or base_m is None:
        print("the weather says", "no strength;" if core is None else "", "no base;" if base_m is None else "", "ours are used")

    ground = pictures.Ground(args.xplane)
    edges = round_the_task([(p.lat, p.lon) for p in points] + [(lat, lon)])
    west, east, south, north = edges
    grid = np.meshgrid(np.linspace(south, north, 200), np.linspace(west, east, 200))
    mean = float(ground.at(*grid).mean())
    base = (base_m if base_m is not None else 1500.0) + (mean if over_mean or base_m is None else 0.0)
    zone = args.utc_offset if args.utc_offset is not None else round(lon / 15.0)
    t0 = (hour - zone) * 3600.0
    depth = daycycle.DayCycle(day_of_year).depth_share(lat, lon, t0 + 1800.0)
    zi = min(5000.0, max(1000.0, round((base - elev) / BASE_ZZI / max(depth, 0.3), -1)))
    base = elev + BASE_ZZI * depth * zi
    print(f"day: w* {wstar}, zi {zi:.0f} m, base {base:.0f} m MSL at the start (mean ground {mean:.0f}, field {elev:.0f}), "
          f"wind {wind}, UTC{zone:+g}")

    kind = args.glider or ("asg29ng" if re.search(r"flap|1[58]", sheet.get("RecommendedGliders", "")) else "ask21")
    glider, acf, payload, polar, mass = GLIDERS[kind]
    route, release = tow(ground, lat, lon, heading, elev)
    seed = args.seed or choose_seed(the_way(task, lat, lon), day_of_year, t0, zi, wind[-1], base - elev, args.seeds)

    # The last leg: what height at the last point brings the glider to the finish, MacCready 1.
    last, finish = points[-2], points[-1]
    low = task.zones[-1].min_m
    arrive = max((low or 0.0) + 100.0, elev + 300.0)
    near = task.zones[-2].r1 or 500.0  # the zone counts from its edge
    leg = max(1000.0, task.legs_m[-1] - near)
    need = glide.arrival(polar, 1.0, None, [(leg, course(last, finish))], wind[-1][2], wind[-1][1] * KT, mass, 1.1).spent_m[-1]
    leave = arrive + need
    print(f"home from the edge of {last.name}: {leave:.0f} m, to arrive at {arrive:.0f}")
    # The clouds there when the glider comes: the day's level by then. Only one right over a summit is raised
    # to clear it, and none may be there (Astra's remark on Schaenis, 2026-12-28: 3250 m asked, clouds at 3100).
    then = TOW_S + 600.0 + (distance_m(lat, lon, points[0].lat, points[0].lon) + sum(task.legs_m[:-1])) / TASK_KMH * 3.6
    level = elev + BASE_ZZI * daycycle.DayCycle(day_of_year).depth_share(lat, lon, t0 + then) * zi
    k = np.linspace(near / task.legs_m[-1], 1.0, 200)
    clear = (leave + (arrive - leave) * np.linspace(0.0, 1.0, 200)
             - ground.at(last.lat + k * (finish.lat - last.lat), last.lon + k * (finish.lon - last.lon))).min()
    leave += max(0.0, 150.0 - clear)  # over the ground on the way too
    direct = leave <= level - 50.0
    nearly = not direct and leave <= level + NEARLY_M
    print(f"clouds over {last.name} near {level:.0f} m; the straight way home clears the ground by {clear:.0f} m")

    knots, wind_from = wind[-1][1:]
    turns = [plain(p.name) for p in points[1:-1]]
    field_name = sheet.get("DepartureName") or icao
    home = distance_m(lat, lon, finish.lat, finish.lon) < 5000.0
    start_max, start_min = task.zones[0].max_m, task.zones[0].min_m
    ridge, thermal = (sheet.get(k) == "true" for k in ("SoaringRidge", "SoaringThermals"))
    first = distance_m(lat, lon, points[0].lat, points[0].lon)
    author = re.sub(r"^All credits to @?(.*?) for this task\.?$", r"\1", sheet.get("Credits", "")) or "the Sim Soaring Club"
    tips = []
    if first > 3000.0:
        way = course(type("At", (), {"lat": lat, "lon": lon}), points[0])
        tips.append(f"After the release, climb near the field first. The start line is {first / 1000.0:.0f} km to the {compass(way)}.")
    if start_max is not None or start_min is not None:
        limit = f"at {height(start_max)} or lower" if start_max is not None else f"at {height(start_min)} or higher"
        tips.append(f"Cross the start line {limit}: otherwise the start does not count.")
    if ridge and knots >= 8.0:
        tips.append(f"With {knots:.0f} kt from the {compass(wind_from)}, slopes that face it lift, and the air sinks behind the ridges.")
    tips.append("The computer opens with the task: it names the next point and shows the heights it asks for.")
    way_round = f"round {and_so(turns)}, " if turns else ""
    finish_line = f"reach the finish{' at ' + field_name if home else ''}" + (f" at {height(low)} or higher" if low else "")

    data = {
        "format": 1, "id": slug(title), "revision": 1, "author": author[:80], "name": title[:80],
        "place": f"{field_name}, {sheet.get('Countries') or sheet.get('MainAreaPOI') or icao} ({icao})"[:120],
        "briefing": {
            "about": f"{task.total_m / 1000.0:.0f} km {'from ' + field_name + ' and back' if home else 'from ' + field_name}, a task by {author} "
                     f"for the Sim Soaring Club. {knots:.0f} kt of wind from the {compass(wind_from)}, and cumulus with their base near "
                     f"{round(base, -2):.0f} m.",
            "goal": f"Cross the start line, {way_round}and {finish_line}.",
            "question": f"How high will you be when you leave {turns[-1]}?" if turns and (direct or nearly) else "Where will you take your last climb?",
            "hint": (f"From {height(round(leave, -1))} the finish needs no other thermal." if direct else
                     f"The clouds there stand near {height(round(level, -1))}, and gliding straight in takes {height(round(leave, -1))}: "
                     "look for the rest on the way." if nearly and turns else
                     f"The clouds are too low to glide in from {turns[-1] if turns else 'far'}: plan one more climb on the way."),
            "tips": tips,
            "lift": "Thermals and ridge" if ridge and thermal else "Ridge" if ridge else "Thermals",
            "level": LEVELS.get(sheet.get("DifficultyRating", "")[:1], "Club task"),
            "minutes": int(sheet.get("DurationMax") or sheet.get("DurationMin") or 90)},
        "glider": {"name": glider, "path": installed(args.xplane, acf), "payload_kg": payload},
        "start": {"kind": "aerotow", "airport_id": icao, "runway": name, "latitude": round(lat, 5), "longitude": round(lon, 5),
                  "elevation_msl_m": round(elev), "tug": TUG, "tow_route": route, "release_above_field_m": release},
        "time": {"month": month, "day": day, "local_hour": round(hour, 2)},
        "weather": {"ground_msl_m": round(elev), "visibility_km": 60,
                    "wind": [{"altitude_msl_ft": round(m / FT) if len(wind) > 1 else 0, "speed_kt": kt, "from_true_deg": deg}
                             for m, kt, deg in wind] + [{"altitude_msl_ft": 40000, "speed_kt": knots, "from_true_deg": wind_from}]},
        "sky": {"seed": seed, "wstar_ms": wstar, "zi_m": zi, "sky": SKY, "streets_enabled": True},
        "task": {"file": "task.pln"}}
    if turns:
        data["task"]["height_when_left"] = {"point": len(points) - 2, "within_m": round(near + 500.0)}

    folder = os.path.join(args.out or os.path.join(args.xplane, "Output", "xp-gliding", "adventures"), data["id"])
    if os.path.exists(os.path.join(folder, "flight.json")) and not args.again:
        raise SystemExit(f"{folder} has an adventure already: --again writes over it")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "task.pln"), "wb") as f:
        f.write(package.plan)
    with open(os.path.join(folder, "flight.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    read_adventure(folder)  # by the plugin's own rules
    draw(package, ground, task, folder, edges, base, (leave, arrive) if direct or nearly else None, direct)
    print("done:", folder)


def round_the_task(places, ratio=1.2):
    """(west, east, south, north) of a map holding them all, wider than high."""
    lats, lons = zip(*places)
    mid_lat, mid_lon = (min(lats) + max(lats)) / 2.0, (min(lons) + max(lons)) / 2.0
    cos = math.cos(math.radians(mid_lat))
    high, wide = 1.3 * (max(lats) - min(lats)) + 0.03, 1.3 * (max(lons) - min(lons)) * cos + 0.03
    high, wide = max(high, wide / 1.5), max(wide, ratio * high)
    return (round(mid_lon - wide / cos / 2.0, 4), round(mid_lon + wide / cos / 2.0, 4),
            round(mid_lat - high / 2.0, 4), round(mid_lat + high / 2.0, 4))


def crop(image, ratio, width, path):
    w, h = image.size
    cw, ch = min(w, h * ratio), min(h, w / ratio)
    box = [round(v) for v in ((w - cw) / 2, (h - ch) / 2, (w + cw) / 2, (h + ch) / 2)]
    image.crop(box).resize((width, round(width / ratio)), Image.LANCZOS).save(path, quality=88)


def draw(package, ground, task, folder, edges, base, home, direct):
    cover = package.cover()
    if cover is not None:
        crop(cover, 16 / 9, 1600, os.path.join(folder, "cover.jpg"))
        crop(cover, 2.5, 1400, os.path.join(folder, "banner.jpg"))
    pictures.draw_map(ground, *edges, os.path.join(folder, "map.jpg"))
    points, marks = task.points, np.cumsum([0.0] + task.legs_m) / 1000.0
    km, h = [], []
    for p, q, at, d in zip(points, points[1:], marks, task.legs_m):
        s = np.arange(0.0, d, max(100.0, task.total_m / 600.0)) / d
        km += (at + s * d / 1000.0).tolist()
        h += ground.at(p.lat + s * (q.lat - p.lat), p.lon + s * (q.lon - p.lon)).tolist()
    km, h = np.array(km), np.array(h)
    # Over high ground our clouds are raised: 300 m over the highest under their drift.
    level = np.array([max(base, h[np.abs(km - x) < 2.0].max() + fields.BASE_MARGIN_M) for x in km])
    top = max(level.max(), h.max()) + 350.0
    labels = [{"km": 0, "m": round(level[0]), "text": f"Cloud base about {round(base, -2):.0f} m", "side": "right", "up": True}]
    lines = [{"kind": "base", "points": pictures.pairs(km, level)[::4]}]
    if home:
        lines.append({"kind": "way", "points": pictures.pairs((marks[-2], marks[-1]), home)})
        labels.append({"km": round(float(marks[-2]), 2), "m": round(home[0]), "text": f"{'Leave at' if direct else 'Straight in from'} {round(home[0], -1):.0f} m",
                       "side": "left", "strong": True})
    for zone, at in zip(task.zones, marks):
        for limit, word in ((zone.max_m, "at most"), (zone.min_m, "at least")):
            if limit is not None:
                labels.append({"km": round(float(at), 2), "m": round(limit), "text": f"{word.capitalize()} {limit:.0f} m",
                               "side": "right" if at == 0.0 else "left", "up": word == "at least" and not (home and at == marks[-1]),
                               "strong": True})
    names = [plain(p.name) for p in points]
    names[0], names[-1] = "Start", "Finish"
    pictures.write(folder, edges, {
        "low_m": round(max(0.0, h.min() - 200.0)), "high_m": round(top), "ground": pictures.pairs(km, h), "lines": lines,
        "labels": labels[:12], "names": [{"km": round(float(m), 2), "text": n[:40]} for m, n in zip(marks, names)][:20],
        "asked_km": round(float(marks[-2]), 2)})


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("package")
    parser.add_argument("--xplane", default=pictures.DEFAULT_XPLANE)
    parser.add_argument("--out", help="the adventures' folder; the pilot's own without it")
    parser.add_argument("--utc-offset", type=float, help="hours of the place's clock from UTC that day; by its longitude without it")
    parser.add_argument("--glider", choices=GLIDERS)
    parser.add_argument("--seed", type=int, help="this sky, and none tried")
    parser.add_argument("--seeds", type=int, default=100, help="how many to try")
    parser.add_argument("--again", action="store_true", help="write over the adventure already there")
    sys.stdout.reconfigure(errors="replace")
    convert(parser.parse_args())


if __name__ == "__main__":
    main()
