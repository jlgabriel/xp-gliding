"""What the Soaring Adventures page shows of each adventure: its words, its pictures and its map.

An adventure's folder may have, beside its `flight.json`, pictures with these names: `cover.jpg` for
the first page, `banner.jpg` for the top of its card, and `map.jpg` with `map.json`, which says where on
the Earth the map's edges are and what to draw in the profile under it
(`tools/make_adventure_pictures.py` makes those that come with the plugin). All of them may be missing,
and a `map.json` with a mistake is left out: the flight does not depend on any of it. Only these names are
read, so a file never sends the page anywhere else.

What goes on the map is worked out here, as shares of its width and height: the task's points and
zones, or the place of an air start. The page (`web/adventures.js`) only draws.

Pure Python: no `xp`.
"""

import json
import math
import os
import pathlib

from ..nav.geodesy import destination
from .adventure import FT_PER_M, KT_TO_MS, AdventureError, _Part

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")
MARGIN = 0.18  # of the task's size, kept free round it on a map with no picture
MAP_FILE = "map.json"
MAX_MAP_BYTES = 200_000
M_PER_DEG = 111132.0


def height(m):
    return f"{m:.0f} m ({round(m * FT_PER_M, -1):.0f} ft)"


def day(a):
    return f"{a.date[1]} {MONTHS[a.date[0] - 1]}, {clock(a)}, wind {wind(a)}"


def clock(a):
    minutes = int(a.hour * 60 + 0.5) % 1440
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def wind(a):
    east, north = a.wind_at(a.msl_m)
    knots = math.hypot(east, north) / KT_TO_MS
    if knots < 0.5:
        return "calm"
    return f"{knots:.0f} kt from {round(math.degrees(math.atan2(-east, -north))) % 360 or 360:03d}"  # north is 360


def launch(a):
    if a.on_tow:
        return f"Aerotow from runway {a.runway} to {height(a.launch['tow_release_m'])} above the field"
    return f"In the air, at {height(a.msl_m)}"


def poster(a, lacking, folder, own=False):
    """What the first page shows of an adventure; a None when its file cannot be used, told in lacking.
    own: one of the pilot's folder."""
    if a is None:
        return {"name": os.path.basename(folder), "place": "", "about": "", "short": [], "lacking": lacking, "cover": None, "own": own}
    middle = f"{a.task.total_m / 1000.0:.1f} km task" if a.task is not None else "Aerotow" if a.on_tow else "Air start"
    short = [middle, a.glider, f"By {a.author}"] if own else [a.lift, middle, f"About {a.minutes} min"]
    return {"name": a.name, "place": a.place, "about": a.about, "short": short,
            "lacking": lacking, "cover": _picture(folder, "cover.jpg"), "own": own}


def card(a):
    """All that an adventure's own card shows of it."""
    return {
        "name": a.name, "about": a.about, "goal": a.goal, "tips": list(a.tips), "question": a.question, "hint": a.hint,
        "kind": f"{a.lift}, {a.level[:1].lower()}{a.level[1:]}, about {a.minutes} min", "place": a.place,
        "facts": [["Glider", a.glider], ["Launch", launch(a)], ["Day", day(a)]],
        "banner": _picture(a.folder, "banner.jpg") or _picture(a.folder, "cover.jpg"), "map": the_map(a, a.folder)}


def _picture(folder, name):
    path = os.path.join(folder, name)
    return pathlib.Path(path).resolve().as_uri() if os.path.isfile(path) else None


def the_map(a, folder):
    """The map with its picture; with no good one, the task alone; None with nothing to draw."""
    picture = _picture(folder, "map.jpg")
    path = os.path.join(folder, MAP_FILE)
    try:
        if picture is not None and os.path.getsize(path) <= MAX_MAP_BYTES:
            with open(path, encoding="utf-8") as f:
                return _lay_out(a, _Part(json.load(f), ""), picture)
    except (OSError, ValueError, RecursionError):  # AdventureError is a ValueError
        pass
    try:
        return None if a.task is None else _lay_out(a, _Part(_round_the_task(a), ""), None)
    except AdventureError:  # a task across the date line, or of one place
        return None


def _round_the_task(a):
    """The edges of a map that holds the task and a start in the air, as a `map.json` gives them."""
    places = [(p.lat, p.lon) for p in a.task.points] + ([] if a.on_tow else [(a.lat, a.lon)])
    lats, lons = zip(*places)
    if max(lons) - min(lons) > 180.0:
        raise AdventureError("a map across 180 degrees is not drawn")
    cos = math.cos(math.radians((min(lats) + max(lats)) / 2.0))
    free = MARGIN * max(max(lats) - min(lats), (max(lons) - min(lons)) * cos) + 0.01
    return {"west": max(-180.0, min(lons) - free / cos), "east": min(180.0, max(lons) + free / cos),
            "south": max(-85.0, min(lats) - free), "north": min(85.0, max(lats) + free)}


def _lay_out(a, said, picture):
    west, east = said.number("west", -180.0, 180.0), said.number("east", -180.0, 180.0)
    south, north = said.number("south", -85.0, 85.0), said.number("north", -85.0, 85.0)
    if east - west < 0.001 or north - south < 0.001:
        raise AdventureError("the map's edges are the wrong way round")
    high_m = (north - south) * M_PER_DEG
    wide_m = (east - west) * M_PER_DEG * math.cos(math.radians((south + north) / 2.0))

    def at(lat, lon):
        return [round((lon - west) / (east - west), 5), round((north - lat) / (north - south), 5)]

    out = {"picture": picture, "ratio": round(wide_m / high_m, 5), "km": round(wide_m / 1000.0, 3), "points": [],
           "legs": [], "start": None, "bands": [], "names": [], "wind": None}
    toward_e, toward_n = a.wind_at(a.msl_m)
    knots = math.hypot(toward_e, toward_n) / KT_TO_MS
    if knots >= 0.5:
        out["wind"] = {"text": f"{knots:.0f} kt", "toward": round(math.degrees(math.atan2(toward_e, toward_n)) % 360.0)}
    if a.task is not None:
        for point, zone in zip(a.task.points, a.task.zones):
            shape = zone.shape()
            if shape["kind"] == "circle":
                drawn = {"r": round(shape["r_m"] / wide_m, 5)}
            elif shape["kind"] == "line":
                drawn = {"line": [at(*end) for end in shape["ends"]]}
            else:
                drawn = {"rings": [[at(*p) for p in ring] for ring in shape["rings"]]}
            out["points"].append({"at": at(point.lat, point.lon), "name": point.name, **drawn})
        out["legs"] = [f"{m / 1000.0:.1f} km" for m in a.task.legs_m]
    if not a.on_tow and (a.task is None or all(0.0 < v < 1.0 for v in at(a.lat, a.lon))):  # a picture may be of the task alone
        ahead = destination(a.lat, a.lon, a.heading, 0.07 * wide_m)
        out["start"] = {"at": at(a.lat, a.lon), "ahead": at(*ahead)}
    for band in _list(said, "bands", 10):
        line = [at(*_pair(p, "bands", (-90.0, 90.0), (-180.0, 180.0))) for p in _checked_list(band, "bands", 100)]
        if len(line) > 1:
            out["bands"].append(line)
    for name in _list(said, "names", 20):
        part = _Part(name, "names")
        out["names"].append({"at": at(part.number("lat", -90.0, 90.0), part.number("lon", -180.0, 180.0)),
                             "text": part.text("text", 40)})
    if "profile" in said.data:
        out["profile"] = _profile(said.part("profile"))
    return out


KM, MSL = (-1.0, 5000.0), (-9000.0, 30000.0)


def _profile(said):
    """The profile's parts, each known kind checked and nothing else let through."""
    out = {"low_m": said.number("low_m", *MSL), "high_m": said.number("high_m", *MSL),
           "ground": [_pair(p, "ground", KM, MSL) for p in _list(said, "ground", 2000)], "lines": [], "labels": [],
           "names": []}
    if len(out["ground"]) < 2 or out["high_m"] - out["low_m"] < 1.0 or out["ground"][-1][0] <= out["ground"][0][0]:
        raise AdventureError("the profile has no ground to draw")
    for item in _list(said, "lines", 10):
        line = _Part(item, "lines")
        points = [_pair(p, "lines", KM, MSL) for p in _list(line, "points", 500)]
        if len(points) > 1:  # the page draws from one to the next
            out["lines"].append({"kind": "way" if line.text("kind", 10) == "way" else "base", "points": points})
    for item in _list(said, "labels", 12):
        label = _Part(item, "labels")
        out["labels"].append({"km": label.number("km", *KM), "m": label.number("m", *MSL), "text": label.text("text", 60),
                              "side": label.text("side", 10), "up": label.data.get("up"),
                              "strong": bool(label.data.get("strong"))})
    for item in _list(said, "names", 20):
        name = _Part(item, "names")
        out["names"].append({"km": name.number("km", *KM), "text": name.text("text", 40)})
    if "wave" in said.data:
        wave = said.part("wave")
        points = [_pair(p, "wave", KM, MSL) for p in _list(wave, "points", 2000)]
        if len(points) > 1:
            out["wave"] = {"m": wave.number("m", *MSL), "points": points}
    if "lens" in said.data:
        lens = said.part("lens")
        out["lens"] = {"km": lens.number("km", *KM), "half_km": lens.number("half_km", 0.0, 100.0), "m": lens.number("m", *MSL)}
    if "dot" in said.data:
        dot = said.part("dot")
        out["dot"] = {"km": dot.number("km", *KM), "m": dot.number("m", *MSL)}
    if "asked_km" in said.data:  # where the pilot's own height is put, after the flight
        out["asked_km"] = said.number("asked_km", *KM)
    return out


def _list(part, key, most):
    return _checked_list(part.data.get(key, []), key, most)


def _checked_list(value, where, most):
    if not isinstance(value, list) or len(value) > most:
        raise AdventureError(f"{where} has to be a list of {most} at most")
    return value


def _pair(value, where, first, second):
    pair = _checked_list(value, where, 2)
    if len(pair) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in pair) or not (
            first[0] <= pair[0] <= first[1] and second[0] <= pair[1] <= second[1]):
        raise AdventureError(f"{where} has to have pairs of numbers")
    return pair
