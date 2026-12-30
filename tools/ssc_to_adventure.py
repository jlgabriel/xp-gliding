"""Turns a Sim Soaring Club task package into a Soaring Adventure, with its pictures.

    .venv/Scripts/python.exe tools/ssc_to_adventure.py "package.zip" --utc-offset 2

The plugin does this by itself, from the Import page of its window. This is the same reading of the package
(`xp_gliding/ssc/`, which says what is not taken over as it is, and why) with what the plugin does not make: a map and
a profile drawn from X-Plane's terrain, the package's cover, the height to glide in from, and a sky chosen for the
whole way (`the_way`) and not only for the release. The adventure goes to the pilot's own folder,
`Output/xp-gliding/adventures/<name>/`. The tasks are their authors': this is for a pilot's own folder, not for
giving out.
"""

import argparse
import io
import json
import math
import os
import re
import sys
import tempfile
import zipfile

import numpy as np
from PIL import Image

import make_adventure_pictures as pictures  # beside this file; it puts the repository on the path
from xp_gliding.adapter.adventure import FILE, MONTH_DAYS, read_adventure, wind_in
from xp_gliding.engine import daycycle
from xp_gliding.engine import field as fields
from xp_gliding.nav import glide, pln
from xp_gliding.nav.geodesy import distance_m
from xp_gliding.nav.polar import ASG29_B21_NG, ASK21_LAMINAR
from xp_gliding.nav.task import Task
from xp_gliding.ssc import package as packages
from xp_gliding.ssc import places, run, weather
from xp_gliding.ssc.flight import (BASE_ZZI, GLIDERS, LEVELS, MIN_DEPTH, SKY, TAIL_KT, TOW_S, TUG, ZI_M, and_so, choose_seed, corridor, height,
                                   installed, minutes, over, short, slug, tow, wants_flaps)

FT = 0.3048
MAX_COVER = 30_000_000  # bytes
KT = 0.514444
TASK_KMH = 85.0  # for where the glider is when, in choosing the seed
NEARLY_M = 400.0  # so much under the height to glide in from, the clouds are still worth the question
POINTS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
# Polar and flying weight.
POLARS = {"asg29ng": (ASG29_B21_NG, 399.0), "ask21": (ASK21_LAMINAR, 541.0)}


# --- the package ------------------------------------------------------------------------------


class Package(packages.Package):
    """The first task, sheet and weather of a package: the plugin asks which, this does not."""

    def __init__(self, path):
        super().__init__(path)
        if not self.sheets:
            raise packages.PackageError("no sheet (.dph) in it")
        self.plan = self.plans[0].data
        self.sheet = packages.read_sheet(self.sheets[0].data)
        good = [part for part in self.weathers if not weather.says_nothing(part)]
        parts = [part for part in self.named_weather(self.sheet) if part in good] or good
        self.day = weather.interpret(weather.Preset(parts[0].data, parts[0].name), self.sheet) if parts else weather.standard_day()
        self.path = path

    def cover(self):
        """The cover's picture, or None. Opened by Pillow and written anew, never copied."""
        wanted = packages.base_name(self.sheet.get("CoverImageSelected", "")).lower()
        try:
            with zipfile.ZipFile(self.path) as z:
                for info in z.infolist():
                    if wanted and packages.base_name(info.filename).lower() == wanted and info.file_size <= MAX_COVER:
                        return Image.open(io.BytesIO(z.read(info))).convert("RGB")
        except (OSError, Image.DecompressionBombError):
            pass
        return None


# --- the day ----------------------------------------------------------------------------------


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


def compass(deg):
    return POINTS[int(((deg % 360.0) + 22.5) // 45.0) % 8]


def course(p, q):
    return math.degrees(math.atan2((q.lon - p.lon) * math.cos(math.radians(p.lat)), q.lat - p.lat)) % 360.0


# --- all of it --------------------------------------------------------------------------------


def convert(args):
    package = Package(args.package)
    sheet, meant = package.sheet, package.day
    found = pln.parse(package.plan)
    if not found.tasks:
        raise SystemExit(f"no task in the plan: {found.refused}")
    task = Task(found.tasks[0], "task.pln")
    points, title = task.points, sheet.get("Title") or task.name

    date, hour = packages.date_and_hour(sheet)
    if date is None or hour is None:
        raise SystemExit("the sheet does not give the day and the hour")
    month, day = date
    day_of_year = sum(MONTH_DAYS[:month - 1]) + min(day, MONTH_DAYS[month - 1]) - 1
    home = found.tasks[0].takeoff or points[0]
    if max(p.lon for p in (home, *points)) - min(p.lon for p in (home, *points)) > 180.0:
        raise SystemExit("the task crosses 180 degrees of longitude, which the map here cannot: import it in the plugin's window")
    code = sheet.get("DepartureICAO", "")
    airfield, near, timed = run(places.find_airfield(args.xplane, code, home.lat, home.lon))
    if airfield is None:
        raise SystemExit(f"X-Plane has no airfield where the task begins ({code})" + (f"; the nearest is {near.code}, {near.km:.0f} km away" if near else "")
                         + ". The plugin's Import page can begin it in the air")

    ground = pictures.Ground(args.xplane)
    line = np.array(list(corridor(home, points)))
    mean = float(ground.at(line[:, 0], line[:, 1]).mean())
    wind = weather.for_x_plane(meant, mean)
    at_field = wind_in(wind, airfield.elev_m)
    end, _, why = places.choose_runway(airfield, sheet.get("DepartureExtra", ""), at_field)
    icao, name, lat, lon, heading, elev = airfield.code, end.name, end.lat, end.lon, end.heading, airfield.elev_m
    edges = pictures.round_the_task([(p.lat, p.lon) for p in points] + [(lat, lon)])
    wstar = meant.wstar or weather.DEFAULT_WSTAR
    tail = -places.headwind_kt(end, at_field)
    for note in (why, f"{tail:.0f} kt of tailwind on runway {end.name}" if tail >= TAIL_KT else "", *meant.notes):
        if note:
            print("note:", note)
    base = meant.base_m + (mean if meant.base_over_mean else 0.0)
    clock_by = next((by.code for by in (airfield, timed) if by is not None and places.zone_of(by.code, lon) is not None), code)
    zone = args.utc_offset if args.utc_offset is not None else places.utc_offset(clock_by, lat, lon, month, day)
    t0 = (hour - zone) * 3600.0
    depth = daycycle.DayCycle(day_of_year).depth_share(lat, lon, t0 + 1800.0)
    zi = min(ZI_M[1], max(ZI_M[0], round((base - elev) / BASE_ZZI / max(depth, MIN_DEPTH), -1)))
    base = elev + BASE_ZZI * depth * zi
    lift = meant.wstar > 0.0  # thermals at all; cumulus: with clouds over them
    cumulus = lift and not meant.blue
    tops = "clouds" if cumulus else "the thermals' tops"
    print(f"day: {f'w* {wstar}, zi {zi:.0f} m, {tops} at {base:.0f} m MSL' if lift else 'no thermals'} at the start (mean ground {mean:.0f}, field {elev:.0f}), "
          f"wind {wind}, UTC{zone:+g}")

    kind = args.glider or ("asg29ng" if wants_flaps(sheet) else "ask21")
    (glider, acf, payload), (polar, mass) = GLIDERS[kind], POLARS[kind]
    path, = run(installed(args.xplane, [acf]))
    if path is None:
        raise SystemExit(f"{acf} is not installed")
    route, release = run(tow(lambda a, b: float(ground.at(a, b).ravel()[0]), lat, lon, heading, elev))
    seed = args.seed or 1
    if cumulus and not args.seed:
        seed, clouds = run(choose_seed(the_way(task, lat, lon), day_of_year, t0, zi, over(wind, elev), base - elev, range(1, args.seeds + 1), release))
        print(f"seed {seed} of {args.seeds}: clouds within 3 km at the release {clouds[:3]}, then every 5 km {clouds[3:]}")

    # The wind of the flight in a word: half way up to the clouds.
    toward_e, toward_n = wind_in(wind, (elev + base) / 2.0)
    knots, wind_from = math.hypot(toward_e, toward_n) / KT, math.degrees(math.atan2(-toward_e, -toward_n)) % 360.0

    # The last leg: what height at the last point brings the glider to the finish, MacCready 1.
    last, finish = points[-2], points[-1]
    low = task.zones[-1].min_m
    arrive = max((low or 0.0) + 100.0, elev + 300.0)
    near = task.zones[-2].r1 or 500.0  # the zone counts from its edge
    leg = max(1000.0, task.legs_m[-1] - near)
    need = glide.arrival(polar, 1.0, None, [(leg, course(last, finish))], wind_from, knots * KT, mass, 1.1).spent_m[-1]
    leave = arrive + need
    print(f"home from the edge of {last.name}: {leave:.0f} m, to arrive at {arrive:.0f}")
    # The clouds there, or the tops of blue thermals, when the glider comes: the day's level by then. Only one right over a summit is raised
    # to clear it, and none may be there (Astra's remark on Schaenis, 2026-12-28: 3250 m asked, clouds at 3100).
    then = TOW_S + 600.0 + (distance_m(lat, lon, points[0].lat, points[0].lon) + sum(task.legs_m[:-1])) / TASK_KMH * 3.6
    level = elev + BASE_ZZI * daycycle.DayCycle(day_of_year).depth_share(lat, lon, t0 + then) * zi
    k = np.linspace(near / task.legs_m[-1], 1.0, 200)
    clear = (leave + (arrive - leave) * np.linspace(0.0, 1.0, 200)
             - ground.at(last.lat + k * (finish.lat - last.lat), last.lon + k * (finish.lon - last.lon))).min()
    leave += max(0.0, 150.0 - clear)  # over the ground on the way too
    direct = lift and leave <= level - 50.0
    nearly = not direct and (leave <= level + NEARLY_M or not lift)  # with no thermals there is no level to hold it against
    print((f"{tops} over {last.name} near {level:.0f} m; " if lift else "") + f"the straight way home clears the ground by {clear:.0f} m")

    turns = [short(p.name) for p in points[1:-1]]
    field_name = sheet.get("DepartureName") or icao
    back = distance_m(lat, lon, finish.lat, finish.lon) < 5000.0
    start_max, start_min = task.zones[0].max_m, task.zones[0].min_m
    ridge, thermal = (sheet.get(k, "").lower() == "true" for k in ("SoaringRidge", "SoaringThermals"))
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
    reach = f"near {round(base, -2):.0f} m"
    sky = (f"cumulus with their base {reach}" if cumulus else f"thermals up to {reach} with no cumulus over them" if lift else "no thermals")
    way_round = f"round {and_so(turns)}, " if turns else ""
    finish_line = f"reach the finish{' at ' + field_name if back else ''}" + (f" at {height(low)} or higher" if low else "")

    data = {
        "format": 1, "id": slug(title), "revision": 1, "author": author[:80], "name": title[:80],
        "place": f"{field_name}, {sheet.get('Countries') or sheet.get('MainAreaPOI') or icao} ({icao})"[:120],
        "briefing": {
            "about": f"{task.total_m / 1000.0:.0f} km {'from ' + field_name + ' and back' if back else 'from ' + field_name}, a task by {author} "
                     f"for the Sim Soaring Club. {knots:.0f} kt of wind from the {compass(wind_from)}, and {sky}.",
            "goal": f"Cross the start line, {way_round}and {finish_line}.",
            "question": f"How high will you be when you leave {turns[-1]}?" if turns and (direct or nearly) else "Where will you take your last climb?",
            "hint": (f"Gliding straight in takes {height(round(leave, -1))}." if not lift else
                     f"From {height(round(leave, -1))} the finish needs no other thermal." if direct else
                     f"{'The clouds there stand' if cumulus else 'The thermals there end'} near {height(round(level, -1))}, and gliding straight in takes {height(round(leave, -1))}: "
                     "look for the rest on the way." if nearly and turns else
                     f"{'The clouds are' if cumulus else 'The thermals end'} too low to glide in from {turns[-1] if turns else 'far'}: plan one more climb on the way."),
            "tips": tips,
            "lift": "Thermals and ridge" if ridge and thermal else "Ridge" if ridge else "Thermals",
            "level": LEVELS.get(sheet.get("DifficultyRating", "")[:1], "Club task"),
            "minutes": minutes(sheet)},
        "glider": {"name": glider, "path": path, "payload_kg": payload},
        "start": {"kind": "aerotow", "airport_id": icao, "runway": name, "latitude": round(lat, 5), "longitude": round(lon, 5),
                  "elevation_msl_m": round(elev), "tug": TUG, "tow_route": route, "release_above_field_m": release},
        "time": {"month": month, "day": day, "local_hour": round(hour, 2)},
        "weather": {"ground_msl_m": round(elev), "visibility_km": 60,
                    "wind": [{"altitude_msl_ft": round(ft), "speed_kt": kt, "from_true_deg": deg} for ft, kt, deg in wind]},
        "sky": {"seed": seed, "wstar_ms": wstar, "zi_m": zi, "sky": SKY, "streets_enabled": True,
                "thermals_enabled": meant.wstar > 0.0, "blue_day": meant.blue},
        "task": {"file": "task.pln"}}
    if turns:
        data["task"]["height_when_left"] = {"point": len(points) - 2, "within_m": round(near + 500.0)}

    folder = os.path.join(args.out or os.path.join(args.xplane, "Output", "xp-gliding", "adventures"), data["id"])
    if os.path.exists(os.path.join(folder, FILE)) and not args.again:
        raise SystemExit(f"{folder} has an adventure already: --again writes over it")
    # Made whole beside it first: if anything fails, the adventure that was there is still the one to fly. In a
    # folder within a folder, which the plugin does not look into.
    os.makedirs(os.path.dirname(folder), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".making-", dir=os.path.dirname(folder)) as making:
        made = os.path.join(making, data["id"])
        os.mkdir(made)
        with open(os.path.join(made, "task.pln"), "wb") as f:
            f.write(package.plan)
        with open(os.path.join(made, FILE), "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        read_adventure(made)  # by the plugin's own rules
        draw(package, ground, task, made, edges, base if lift else None, cumulus, (leave, arrive) if direct or nearly else None, direct)
        put(made, folder)
    print("done:", folder)


def put(made, folder):
    """The files made into the adventure's folder, over those of the same name; others there, as a photo of the
    pilot's, stay. flight.json goes last: a new folder is no adventure before it is whole."""
    os.makedirs(folder, exist_ok=True)
    for name in sorted(os.listdir(made), key=lambda name: name == FILE):
        os.replace(os.path.join(made, name), os.path.join(folder, name))


def crop(image, ratio, width, path):
    w, h = image.size
    cw, ch = min(w, h * ratio), min(h, w / ratio)
    box = [round(v) for v in ((w - cw) / 2, (h - ch) / 2, (w + cw) / 2, (h + ch) / 2)]
    image.crop(box).resize((width, round(width / ratio)), Image.LANCZOS).save(path, quality=88)


def draw(package, ground, task, folder, edges, base, cumulus, home, direct):
    """base: the clouds', or with no cumulus the height the thermals reach; None with no thermals."""
    cover = package.cover()
    if cover is not None:
        crop(cover, 16 / 9, 1600, os.path.join(folder, "cover.jpg"))
        crop(cover, 2.5, 1400, os.path.join(folder, "banner.jpg"))
    pictures.draw_map(ground, *edges, os.path.join(folder, "map.jpg"))
    points = task.points
    km, h, marks = pictures.along(ground, task)
    top, labels, lines = h.max(), [], []
    if base is not None:
        # Over high ground our clouds, and the lift with them, are raised: 300 m over the highest under their drift.
        level = np.array([max(base, h[np.abs(km - x) < 2.0].max() + fields.BASE_MARGIN_M) for x in km])
        top = max(top, level.max())
        labels.append({"km": 0, "m": round(level[0]), "text": f"{'Cloud base' if cumulus else 'Thermals up to'} about {round(base, -2):.0f} m", "side": "right", "up": True})
        lines.append({"kind": "base", "points": pictures.pairs(km, level)[::4]})
    elif home:
        top = max(top, home[0])
    top += 350.0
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
    names = [short(p.name) for p in points]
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
    parser.add_argument("--utc-offset", type=float, help="hours of the place's clock from UTC that day; worked out from its airfield without it")
    parser.add_argument("--glider", choices=GLIDERS)
    parser.add_argument("--seed", type=int, help="this sky, and none tried")
    parser.add_argument("--seeds", type=int, default=100, help="how many to try")
    parser.add_argument("--again", action="store_true", help="write over the adventure already there")
    sys.stdout.reconfigure(errors="replace")
    try:
        convert(parser.parse_args())
    except packages.PackageError as exc:
        raise SystemExit(f"this package cannot be used: {exc}") from None


if __name__ == "__main__":
    main()
