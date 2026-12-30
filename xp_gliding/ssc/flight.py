"""A package made into an adventure: what was read, what it was taken for, and the `flight.json`.

`Import` holds one package while the pilot looks at it. `steps` does the work, a millisecond or so at a time, as
far as it can go: `questions` are what only the pilot can say, `problems` what keeps it from being flown, and
with neither there is `adventure`, checked by the plugin's own rules. The preview is drawn from that same
adventure, so that what is seen is what is flown. After an `answer` the steps are done again; what was read
(the airfield, the ground) is kept. An answer is to a question about something: with another task, sheet or
weather chosen, what was answered about the one before is asked again.

`save` writes the folder whole beside the others, and only then gives it its name: a folder half made is never
in the catalogue. No adventure there is ever written over. The author's plan goes in byte for byte, and beside it
`import.json` says what was read and decided; the flight does not need that one.

Pure Python: no `xp`, no numpy.
"""

import json
import math
import os
import re
import tempfile
import unicodedata

from ..adapter.adventure import FILE, FT_PER_M, MONTH_DAYS, Adventure, AdventureError, read_adventure, wind_in
from ..engine import daycycle, geo, sun
from ..engine import field as fields
from ..engine import tug as tugs
from ..engine.clouds import CloudParams, carries_cloud
from ..engine.streets import ASPECT, Streets
from ..engine.wind import layer_wind
from ..nav import pln
from ..nav.geodesy import bearing_deg, destination
from ..nav.task import Task
from . import places, weather
from .package import Package, PackageError, date_and_hour, digest, plain, read_sheet
from .weather import CHOICE, DEFAULT, ESTIMATED, INTERPRETED, READ

VERSION = 1  # of the way a package is converted
IMPORT_FILE = "import.json"
SKY = "wide_carriers"
BASE_ZZI = fields.sky_named(SKY).cloud_base_zzi
ZI_M = (1000.0, 5000.0)  # the setting's own limits
MIN_DEPTH = 0.3  # under it the sun is too low to work the depth out from
BASE_AFTER_S = 1800.0  # the clouds' base is the package's half an hour after the start
STANDARD = ":standard"  # for the weather: none of the package's
SEEDS = 20
CORRIDOR_KM = (-5.0, -2.5, 0.0, 2.5, 5.0)  # the ground along the task, to each side of it
TOW_S = 420.0
CLIMB_MS = 1.4  # the glider's after the release, up to the clouds, for the wind that carries the sky
TAKEOFF_S = 36.0  # from the start until our tug climbs as it does all the way up: the rope, the run and the first metres
AIR_KM = 5.0  # a start in the air: so far before the start line. The glider flies some 1 km of it while it is held
AIR_WAYS_DEG = (0.0, 30.0, -30.0, 60.0, -60.0)  # from straight behind the line, the first with room under it
AIR_CLEAR_M = 300.0  # over the highest ground on the way to the line
AIR_GLIDE_M = 250.0  # over the line's least height: the ASK 21 loses some 210 on the way to it in calm air
AIR_UNDER_M = 50.0  # under the most the line allows, or half way between the two if they are nearer
LINE_ROOM_M = 50.0  # between the ground and the most a start line allows: with less it is told where there is more
LINE_OPEN_M = 1000.0  # with no more of it open, between sides over the limit, that is told too
LINE_KM = 20.0  # to each side of a start line's middle, its ground is looked at up to here
AIR_TOW_S = 60.0  # from such a start, when the clouds are first counted
TAIL_KT = 2  # a tailwind for the takeoff from here on is told
LEVELS = {"1": "Beginner", "2": "Student", "3": "Experienced", "4": "Professional"}
# Name, .acf file, payload (the ASG 29's pilot is in its empty weight).
GLIDERS = {
    "ask21": ("Schleicher ASK 21", "ASK21.acf", [90.2, 90.2]),
    "asg29ng": ("Schleicher ASG 29 (B21 NG)", "ASG29_B21_NG.acf", [0.0]),
}
# In the air, as measured in X-Plane for the adventures of ours: Bishop's and Omarama's.
STEADY = {
    "ask21": {"indicated_airspeed_kmh": 85, "pitch_deg": 5.4, "sink_ms": 1.0, "trim": 0.7},
    "asg29ng": {"indicated_airspeed_kmh": 110, "pitch_deg": -1.9, "sink_ms": 0.9, "trim": 0.0},
}
TUG = {"name": "Piper PA-18 Super Cub", "path": "Aircraft/Laminar Research/Piper PA-18 Super Cub/PA-18-150.acf"}


class Import:
    def __init__(self, path, xplane):
        self.path, self.xplane = path, xplane
        self.answers = {}  # by question: "pln", "dph", "wpr", "names", "practice", "ground", "air", "line"; and "glider", "utc"
        self._about = {}  # what each answer was about
        self.package = None
        self.doing = "Reading the package"
        self.ground = places.Ground(xplane)
        self._kept = {}
        self._clear()

    def _clear(self):
        self.questions, self.problems, self.notes, self.details = [], [], [], []
        self.facts = []  # {name, text, how, note, set}
        self.adventure = self.data = self.task = self.digest = None
        self.title = self.author = ""
        self.clock_by, self.line_note, self.reckoned = None, "", {}

    @property
    def ready(self):
        return self.adventure is not None and not self.problems and not any(q["chosen"] is None for q in self.questions)

    def answer(self, key, value):
        self.answers[key] = value
        self._about.pop(key, None)

    def _answer(self, key, about):
        """The answer to this question if it was given about the same thing; if not, it is forgotten."""
        if key in self.answers and self._about.setdefault(key, about) != about:
            del self.answers[key], self._about[key]
        return self.answers.get(key)

    # --- the work --------------------------------------------------------------------------

    def steps(self):
        """All of it, again from what is kept. Raises PackageError if the package cannot be used at all."""
        self._clear()
        if self.package is None:
            self.package = Package(self.path)
            yield
        package = self.package
        if not package.sheets:
            raise PackageError("there is no sheet (.dph) in it, so its airfield, its day and its hour are not known")
        plan = self._one_of("pln", "The package has more than one task. Which one?", package.plans)
        paper = self._one_of("dph", "The package has more than one sheet. Which one?", package.sheets)
        if plan is None or paper is None:
            return
        found = pln.parse(plan.data)
        if not found.tasks:
            raise PackageError(f"its task cannot be flown: {found.refused}")
        sheet = read_sheet(paper.data)
        plan_task = found.tasks[0]
        self.task = task = Task(plan_task, "task.pln")
        self.title = (sheet.get("Title") or plain(task.name) or "A task")[:80]
        credit = sheet.get("Credits", "")
        self.author = (re.sub(r"^All credits to @?(.*?) for this task\.?$", r"\1", credit) or "Author unknown")[:80]
        self.notes += found.notes
        aat = [plain(remark)[:300] for remark in plan_task.remarks]
        if aat:
            self._ask("practice", "This task has rules that are not flown here: " + " ".join(aat), [("yes", "Fly it as practice")], plan.path)

        date, hour = date_and_hour(sheet)
        if date is None or hour is None:
            raise PackageError("its sheet does not give the day and the hour")
        day, sources = self._weather(sheet, plan, paper)
        if day is None:
            return
        yield

        home = plan_task.takeoff or plan_task.points[0]
        code = re.sub(r"[^A-Za-z0-9_-]", "", sheet.get("DepartureICAO", ""))[:8]
        self.doing = "Looking for the airfield"
        if "field" not in self._kept or self._kept["field"][0] != (code, home.lat, home.lon):
            self._kept["field"] = (code, home.lat, home.lon), (yield from places.find_airfield(self.xplane, code, home.lat, home.lon))
        field, near, timed = self._kept["field"][1]
        none = ""
        if field is None:
            wanted = " ".join(filter(None, (sheet.get("DepartureName"), f"({code})" if code else "")))
            none = (f"X-Plane has no airfield where this task begins, {wanted or 'by its place'}"
                    + (f". The nearest is {near.name} ({near.code}), {near.km:.0f} km away" if near else ""))

        self.doing = "Reading the ground"
        line, gate = list(corridor(home, task.points)), list(across(task.zones[0]))
        at = (task.points[0].lat, task.points[0].lon) if field is None else (field.ends[0].lat, field.ends[0].lon)
        reach = 6.0 if field is not None else AIR_KM + 6.0
        around = [(at[0] + n / 111.1, geo.wrap_lon_deg(at[1] + e / 111.1 / math.cos(math.radians(at[0]))))
                  for n in (-reach, reach) for e in (-reach, reach)]
        for n, count in self.ground.load(line + around + [place for _, *place in gate]):
            self.doing = f"Reading the ground, part {n + 1} of {count}"
            yield
        self.doing = "Making the day"
        air = None
        if field is None:
            air = yield from air_start(self.ground.at, task.zones[0])
            if air is None:
                self.problems.append(f"{none}. Nor can it begin in the air: X-Plane's Global Scenery is not installed round its start line")
                return
            self._ask("air", f"{none}. The flight can begin in the air instead, {AIR_KM:.0f} km before the start line.", [("yes", "Begin in the air")], plan.path)
        else:
            for end in field.ends:
                self.ground.land_at(end.lat, end.lon)
        # Whose code the clock is told by: the one the package gives comes last, as it may be of its author's making.
        self.clock_by = next((by for by in (field, timed) if by is not None and places.zone_of(by.code, home.lon) is not None), None)
        self._look_at_the_line(gate)
        mean, unknown = yield from mean_height(self.ground, line)
        if mean is None and air is not None:
            mean = air.ground_m
        if mean is None:  # there may be scenery of another kind, which is not read here
            self._ask("ground", f"X-Plane's Global Scenery is not installed for any of the ground along this task: there may be only water round the runway of "
                      f"{field.name} ({field.code}). The clouds' base and the wind are worked out from the airfield's height, {height(field.elev_m)}, as if all "
                      "the ground were at it, and what is under the tug's circuit is not known.", [("yes", "Fly it all the same")], field.code)
            yield from self._compose(sheet, day, sources, field, code, None, date, hour)
            return
        if unknown:
            self.notes.append(f"X-Plane's scenery is not installed for {max(0.01, unknown):.0%} of the ground along the task: its mean height, and with it "
                              "the clouds' base and the wind, are taken from the rest.")
        if air is not None:
            yield from self._compose(sheet, day, sources, None, code, mean, date, hour, air)
            return
        if not all(self.ground.has(end.lat, end.lon) for end in field.ends):  # not the sea: there is an airfield
            self._ask("ground", f"X-Plane's Global Scenery is not installed at {field.name} ({field.code}): there may be only water round its runway. "
                      "Its ground is not known here, nor what is under the tug's circuit.", [("yes", "Fly it all the same")], field.code)
        elif any(self.ground.at(*place) is None for place in around):
            self.notes.append("X-Plane's scenery is not installed for all the ground near the field: what is under the tug's circuit is not known.")
        yield from self._compose(sheet, day, sources, field, code, mean, date, hour)

    def _one_of(self, key, words, parts):
        """The part to use, asked for if there is more than one. None until it is chosen."""
        if len(parts) == 1:
            return parts[0]
        chosen = self._ask(key, words, [(part.path, part.path) for part in parts])
        return next((part for part in parts if part.path == chosen), None)

    def _ask(self, key, words, options, *about):
        """The answer, None without one. about: what the question is about, besides its words and options."""
        given = self._answer(key, (words, options, about))
        chosen = given if given in [value for value, _ in options] else None
        self.questions.append({"key": key, "text": words, "options": options, "chosen": chosen})
        return chosen

    def _look_at_the_line(self, gate):
        """Is there air between the ground and the most the start line allows, somewhere from end to end? If not, no
        start would count: the pilot is asked, who may have another ground than the one read here. If only at a side,
        or little, it is told. gate: as `across` gives it."""
        for point, zone in zip(self.task.points, self.task.zones):
            if None not in (zone.min_m, zone.max_m) and zone.min_m > zone.max_m:
                self._ask("line", f"{point.name} is to be crossed at {height(zone.min_m)} or higher and at {height(zone.max_m)} or lower, which cannot be: "
                          "it would never count.", [("yes", "Fly it all the same")], point.name)
                return
        line = self.task.zones[0]
        if line.max_m is None:
            return
        grounds = [(off, self.ground.at(lat, lon)) for off, lat, lon in gate]
        room = [(line.max_m - ground, off) for off, ground in grounds if ground is not None]
        middle = next((free for free, off in room if off == 0.0), None)
        if middle is not None and middle >= LINE_ROOM_M:
            if any(free <= 0.0 for free, _ in room):  # Rio Tejo's: a gorge, and its sides over the limit
                shut = [off for off, ground in grounds if ground is None or line.max_m - ground < LINE_ROOM_M]
                step = grounds[1][0] - grounds[0][0]
                left, right = max((off for off in shut if off < 0.0), default=-line.r1 - step), min((off for off in shut if off > 0.0), default=line.r1 + step)
                wide = max(step, right - left - 2.0 * step)
                if wide <= LINE_OPEN_M:
                    self.line_note = (f"The start line has room under the {height(line.max_m)} it allows for some {wide:.0f} m only, about its middle: "
                                      "the ground at its sides is higher.")
                    self.notes.append(self.line_note)
            return

        def where(off):
            if off == 0.0:
                return "in the middle"
            side = SIDES[round(((line.axis + math.copysign(90.0, off)) % 360.0) / 45.0) % 8]
            return f"{abs(off) / 1000.0:.1f} km to the {side} of its middle"
        limit, open_at = height(line.max_m), [off for free, off in room if free >= LINE_ROOM_M]
        most = max(room, key=lambda r: (r[0], -abs(r[1])), default=(0.0, 0.0))
        if open_at:
            there = ("not known" if middle is None else f"over the {limit} it allows" if middle <= 0.0 else f"only {middle:.0f} m under the {limit} it allows")
            self.line_note = f"The ground in the middle of the start line is {there}. The nearest place with room to cross it is {where(min(open_at, key=abs))}."
        elif most[0] > 0.0:
            self.line_note = f"The start line leaves little room over the ground: {most[0]:.0f} m at most under the {limit} it allows, {where(most[1])}."
        elif len(room) < len(grounds) or line.r1 > 1000.0 * LINE_KM:
            self.line_note = (f"The start line is to be crossed at {limit} or lower, and the ground that is known along it is higher. The rest of it is not "
                              "known: the start may never count.")
        else:
            lowest = height(line.max_m - most[0])
            self._ask("line", f"The start line is to be crossed at {limit} or lower, but in X-Plane's scenery the ground all along it is at {lowest} or higher: "
                      "no start would count.", [("yes", "Fly it all the same")], limit, lowest)
            self.line_note = "In X-Plane's scenery the ground all along the start line is over the height it allows: the start may never count."
            return
        self.notes.append(self.line_note)

    def _weather(self, sheet, plan, paper):
        """(the Day or None if there is something to ask first, the names of the files used)."""
        package, wanted = self.package, sheet.get("WeatherFilename", "")
        empty = [part for part in package.weathers if weather.says_nothing(part)]
        usable = [part for part in package.weathers if part not in empty]
        named = package.named_weather(sheet)
        parts = [part for part in named if part in usable]
        sources = {"task": plan.path, "sheet": paper.path, "weather": None}
        if len(parts) == 1 or not wanted and len(usable) == 1:
            part = (parts or usable)[0]
        else:
            words = (f"There is no weather to be read in {', '.join(part.name for part in empty)}." if empty and (named or not usable) and not parts else
                     "There is no weather in the package." if not usable else
                     "The weather the sheet names is not in the package. Which one?" if wanted and not named else
                     "The package has more than one weather. Which one?")
            parts = parts or usable
            chosen = self._ask("wpr", words, [(part.path, part.path) for part in parts] + [(STANDARD, "Use a standard day")], paper.path, wanted)
            part = next((part for part in parts if part.path == chosen), None)
            if chosen is None:
                return None, sources
        self.digest = digest(plan, paper, part)
        if part is None:
            return weather.standard_day(), sources
        sources["weather"] = part.path
        preset = weather.Preset(part.data, part.name)
        follow = "file"
        differ = weather.names_differ(preset, sheet)
        if differ is not None:
            (wind, core), words = differ
            follow = self._ask("names", "The package's sheet and its weather file do not say the same. Which one?",
                               [("sheet", f"The sheet: {words}{_meant(wind, core)}"),
                                ("file", f"The weather file: {preset.name}{_meant(*weather.said(preset.name))}")], paper.path, part.path)
            if follow is None:
                return None, sources
        return weather.interpret(preset, sheet, follow), sources

    # --- the flight ------------------------------------------------------------------------

    def _compose(self, sheet, day, sources, field, code, mean, date, hour, air=None):
        """mean: the height of the ground along the task, or None if nothing of it is known. air: the `AirStart` of
        a task with no field."""
        task, points = self.task, self.task.points
        self.notes += day.notes
        ground = ["Ground along the task", "X-Plane's scenery", f"{height(field.elev_m if mean is None else mean)} on average", ESTIMATED]
        if mean is None:
            mean = field.elev_m
            ground[1:3] = "X-Plane's scenery is not installed", f"{height(mean)}, the airfield's own height"
        wind = weather.for_x_plane(day, mean)
        if air is not None:
            lat, lon, elev = air.lat, air.lon, air.ground_m
            here = sheet.get("DepartureName") or task.points[0].name
        else:
            at_field = wind_in(wind, field.elev_m)
            end, asked_for, why = places.choose_runway(field, sheet.get("DepartureExtra", ""), at_field)
            tail = round(-places.headwind_kt(end, at_field))
            if tail >= TAIL_KT:
                why = "; ".join(filter(None, (why, f"{tail} kt of tailwind")))
            lat, lon, elev, here = end.lat, end.lon, field.elev_m, f"{field.name} ({field.code})"

        month, monthday = date[0], min(date[1], MONTH_DAYS[date[0] - 1])
        day_of_year = sum(MONTH_DAYS[:month - 1]) + monthday - 1
        by = code if self.clock_by is None else self.clock_by.code
        guess = places.utc_offset(by, lat, lon, month, monthday)
        zone = self._answer("utc", (by, month, monthday))
        zone = guess if zone is None else zone
        t0 = (hour - zone) * 3600.0
        cycle = daycycle.DayCycle(day_of_year)
        depth = cycle.depth_share(lat, lon, t0 + BASE_AFTER_S)
        wanted = day.base_m + (mean if day.base_over_mean else 0.0)
        zi = min(ZI_M[1], max(ZI_M[0], round((wanted - elev) / BASE_ZZI / max(depth, MIN_DEPTH), -1)))
        base = elev + BASE_ZZI * depth * zi
        yield
        strength = cycle.strength_share(lat, lon, t0 + BASE_AFTER_S)
        if day.wstar > 0.0 and strength < 0.6:
            self.notes.append(f"The sun is low at that hour: the thermals have {strength:.0%} of the day's strength.")
        if abs(base - wanted) > 150.0:
            self.notes.append(f"The package asks for {'clouds' if not day.blue else 'thermals'} up to {height(wanted)}; here, at that hour, it is {height(base)}.")

        if air is not None:
            release, first_count = air.msl_m - elev, AIR_TOW_S
        else:
            (route, release), first_count = (yield from tow(self.ground.at, lat, lon, end.heading, elev)), TOW_S
        first = int(self.digest[:6], 16) % 10000 + 1
        seed = first
        under = self.ground.at(lat, lon)
        self.reckoned = {"utc": zone, "ground_m": elev if under is None else round(under, 1)}
        if day.wstar > 0.0 and not day.blue:
            key = (self.digest, seed, zi, zone, lat, lon, wind, release)
            if self._kept.get("seed", (None,))[0] != key:
                self.doing = f"Looking for a sky with clouds near the {'field' if air is None else 'start'}"
                way = [(first_count + extra, lat, lon) for extra in (0.0, 180.0, 420.0)]
                # The plugin's heights are over the ground under the glider, not the airfield's own: they were 15 m
                # apart at Tobalaba, and that made streets where none had been reckoned (X-Plane, 2026-12-30).
                air_over = over(wind, elev if under is None else under)
                self._kept["seed"] = key, (yield from choose_seed(way, day_of_year, t0, zi, air_over, base - elev, range(first, first + SEEDS), release, air is None))
            seed, self.reckoned["clouds_near"] = self._kept["seed"][1]

        if "aircraft" not in self._kept:
            self.doing = "Looking for the gliders installed"
            self._kept["aircraft"] = yield from installed(self.xplane, [acf for _, acf, _ in GLIDERS.values()])
        gliders = {kind: path for kind, path in zip(GLIDERS, self._kept["aircraft"]) if path}
        kind = self.answers.get("glider")
        if kind not in gliders:
            kind = "asg29ng" if wants_flaps(sheet) and "asg29ng" in gliders or "ask21" not in gliders else "ask21"
        glider, acf, payload = GLIDERS[kind]
        if kind not in gliders:
            self.problems.append(f"no glider it knows is installed: {', '.join(name for name, _, _ in GLIDERS.values())}")
        elif air is None and not os.path.isfile(os.path.join(self.xplane, *TUG["path"].split("/"))):
            self.problems.append(f"the tug, {TUG['name']}, is not installed ({TUG['path']})")

        if air is not None:
            launch = self._from_the_air(air, wind, STEADY[kind])
        ridge, thermal = (sheet.get(k, "").lower() == "true" for k in ("SoaringRidge", "SoaringThermals"))
        low = task.zones[-1].min_m
        turns = [short(p.name) for p in points[1:-1]]
        back = air is None and places.km_apart(lat, lon, points[-1].lat, points[-1].lon) < 5.0
        where = ", ".join(filter(None, (here, sheet.get("Countries"))))
        standard = sources["weather"] is None
        about = (f"A task by {self.author}, imported from a Sim Soaring Club package. "
                 + ("The weather is a standard day of XP-Gliding's, not the package's. " if standard else
                    "The day is made after the package's weather for MSFS. "))
        words = re.sub(r"\*\*|(?:^|(?<=\s))#+\s", "", sheet.get("LongDescription") or "")  # some are in Markdown
        if words:
            about += f"The author's notes: {words}"
        limits = limits_of(task)
        tips = [f"Cross the start line {limits[0][1]}: otherwise the start does not count."] if limits and limits[0][0] == 0 else []
        if self.line_note:
            tips.append(self.line_note)
        if air is None:
            start = {"kind": "aerotow", "airport_id": field.code, "runway": end.name, "latitude": round(lat, 5), "longitude": round(lon, 5),
                     "elevation_msl_m": round(elev), "tug": TUG, "tow_route": route, "release_above_field_m": release}
        else:
            start = {"kind": "air", "latitude": round(lat, 5), "longitude": round(lon, 5), "altitude_msl_m": round(air.msl_m),
                     "heading_true_deg": round(air.heading) % 360, **STEADY[kind]}
            if air.too_high or air.too_low:
                tips[0] = tips[0][:-1] + f", and you begin at {height(air.msl_m)}{'' if air.too_high else ': climb on the way to it'}."
        self.data = {
            "format": 1, "id": slug(self.title), "revision": 1, "author": self.author, "name": self.title, "place": where[:120],
            "briefing": {
                "about": about if len(about) <= 600 else about[:597].rstrip() + "...",
                "goal": (f"Cross the start line{', round ' + (and_so(turns) if len(turns) <= 5 else f'the {len(turns)} turn points') if turns else ''}, and reach the finish"
                         f"{' at ' + field.name if back else ''}{' at ' + height(low) + ' or higher' if low else ''}.")[:400],
                "tips": tips + [plain(remark)[:300] for remark in task.remarks][:4],
                "lift": "Thermals and ridge" if ridge and thermal else "Ridge" if ridge else "Thermals",
                "level": LEVELS.get(sheet.get("DifficultyRating", "")[:1], "Club task"),
                "minutes": minutes(sheet)},
            "glider": {"name": glider, "path": gliders.get(kind, f"Aircraft/{acf}"), "payload_kg": payload},
            "start": start,
            "time": {"month": month, "day": monthday, "local_hour": min(23.99, round(hour, 4))},
            "weather": {"ground_msl_m": round(elev), "visibility_km": 60,
                        "wind": [{"altitude_msl_ft": round(ft), "speed_kt": kt, "from_true_deg": deg} for ft, kt, deg in wind]},
            "sky": {"seed": seed, "wstar_ms": day.wstar or DEFAULT_WSTAR, "zi_m": zi, "sky": SKY, "streets_enabled": True,
                    "thermals_enabled": day.wstar > 0.0, "blue_day": day.blue},
            "task": {"file": "task.pln"}}
        try:
            self.adventure = Adventure(self.data)
        except AdventureError as exc:
            raise PackageError(f"it does not make a flight: {exc}") from None
        self.adventure.task = task

        if air is None:
            same_code = field.code == code.upper()
            launch = [("Field", f"{field.name} ({field.code})", READ if same_code else INTERPRETED,
                       "" if same_code else f"the package calls it {code or 'by no code'}; found by its place, {field.km:.1f} km off"),
                      ("Launch", f"Aerotow from runway {end.name}, {end.length_m:.0f} m long, to {height(release)} above the field",
                       READ if asked_for else INTERPRETED, why)]
        clock_by = ("" if self.clock_by is not None and self.clock_by is field else
                    f"as at {self.clock_by.name} ({self.clock_by.code}), {self.clock_by.km:.0f} km away" if self.clock_by is not None else
                    f"by the package's code, {code}" if places.zone_of(code, lon) is not None else
                    "" if places.in_america(lat, lon) else "by the longitude alone, with no summer time")
        self._tell(day, sources, wind, mean, ground, base, zone, guess, clock_by, hour, launch, kind, gliders, limits)

    def _from_the_air(self, air, wind, steady):
        """What the card says of the start, and the note if the line is to be crossed lower, or higher than a glide gets to it."""
        line = self.task.zones[0]
        lost = glide_m(air, wind, steady)
        air.too_low = line.min_m is not None and not air.too_high and air.msl_m - lost < line.min_m
        if air.too_high:
            self.notes.append(f"The flight begins at {height(air.msl_m)}, to clear the ground on the way to the start line, which is to be crossed at "
                              f"{height(self.task.zones[0].max_m)} or lower: come down before it.")
        elif air.too_low:
            self.notes.append(f"The flight begins at {height(air.msl_m)}, and the glide to the start line takes some {round(lost, -1):.0f} m in the wind there is. "
                              f"It is to be crossed at {height(line.min_m)} or higher: climb on the way to it.")
        return [("Launch", f"In the air, {AIR_KM:.0f} km before the start line, at {height(air.msl_m)}, {air.msl_m - air.ground_m:.0f} m above the ground",
                 INTERPRETED, "X-Plane has no airfield there")]

    def _tell(self, day, sources, wind, mean, ground, base, zone, guess, clock_by, hour, launch, kind, gliders, limits):
        a = self.adventure
        clock = f"{int(hour):02d}:{round(hour % 1 * 60):02d}"
        at = hour * 60 + BASE_AFTER_S / 60
        by = f"{int(at // 60) % 24:02d}:{int(at % 60):02d}"

        def fact(name, text, how="", note="", options=None, key=None, chosen=None):
            self.facts.append({"name": name, "text": text, "how": how, "note": note,
                               "set": None if options is None else {"key": key, "options": options, "chosen": chosen}})

        fact("Glider", a.glider, CHOICE if "glider" in self.answers else "", "" if len(gliders) > 1 else "the only one it knows that is installed",
             [[k, GLIDERS[k][0]] for k in gliders] if len(gliders) > 1 else None, "glider", kind)
        for row in launch:
            fact(*row)
        fact("Task", f"{self.task.total_m / 1000.0:.1f} km: " + ", ".join(p.name for p in self.task.points), READ)
        if limits:
            names = ["Start" if k == 0 else "Finish" if k == len(self.task.points) - 1 else self.task.points[k].name for k, _ in limits]
            fact("Limits", "; ".join(f"{name} {words}" for name, (_, words) in zip(names, limits)), READ)
        fact("Day", f"{a.date[1]} {MONTHS[a.date[0] - 1]}, {clock} local", READ)
        fact("Clock", f"UTC{clock_words(zone)}", CHOICE if zone != guess else ESTIMATED, "" if zone != guess else clock_by,
             [[zone - 0.5, "−"], [zone + 0.5, "+"]], "utc")
        knots = [f"{kt:.0f} kt from {round(deg) % 360 or 360:03d}" + (f" at {height(ft / FT_PER_M)}" if len(day.layers) > 1 else "") for ft, kt, deg in wind[:-1]]
        said = "Calm" if all(kt < 0.5 for _, kt, _ in wind) else "; ".join(knots) + ("" if len(day.layers) > 1 else ", at every height")
        fact("Wind", said, day.wind_how)
        thermals = ("None" if day.wstar <= 0.0 else f"Cores of {weather.cores(day.core)}" if day.core and day.wstar * weather.KT_PER_WSTAR >= day.core[0] - 0.01
                    and day.wstar * weather.KT_PER_WSTAR <= day.core[1] + 0.01 else f"Cores of about {day.wstar * weather.KT_PER_WSTAR:.0f} kt")
        fact("Thermals", thermals, day.wstar_how)
        if day.blue:
            fact("Clouds", "No cumulus" + (f"; the thermals reach about {height(base)} at {by}" if day.wstar > 0.0 else ""), day.blue_how)
        elif day.wstar > 0.0:
            fact("Cloud base", f"About {height(base)} near the {'field' if a.on_tow else 'start'} at {by}", DEFAULT if day.base_how == DEFAULT else ESTIMATED)
        else:
            fact("Clouds", "None: XP-Gliding's come with its thermals", INTERPRETED)

        file = sources["weather"] or "a standard day"
        self.details = [
            ["Weather file", file, file, READ if sources["weather"] else CHOICE],
            ["Wind", day.wind_read, said, day.wind_how],
            ["Thermals", day.core_read, f"w* {day.wstar:.1f} m/s, some {day.wstar * weather.KT_PER_WSTAR:.0f} kt in the core; the variometer shows less" if day.wstar else "none", day.wstar_how],
            ["Cloud base", day.base_read, "none, with no thermals" if day.wstar <= 0.0 else f"{height(day.base_m + (mean if day.base_over_mean else 0.0))} above sea level asked for, {height(base)} reached at {by}; "
             f"zi {a.sky['zi_m']:.0f} m", day.base_how],
            ground,
            ["Visibility", "not read", f"{a.visibility_km:.0f} km", DEFAULT],
        ]
        self.sources = sources

    # --- the folder ------------------------------------------------------------------------

    def twin(self, adventures):
        """The folder of this same package imported before, or None."""
        if self.data is None:
            return None
        for folder in _named(adventures, self.data["id"]):
            try:
                with open(os.path.join(folder, IMPORT_FILE), encoding="utf-8") as f:
                    if json.load(f).get("digest") == self.digest and os.path.isfile(os.path.join(folder, FILE)):
                        return folder
            except (OSError, ValueError, AttributeError):
                pass
        return None

    def save(self, adventures):
        """The adventure's folder, new. PackageError, and nothing left behind, if it could not be made."""
        if not self.ready:
            raise PackageError("it is not ready")
        plan = next(part for part in self.package.plans if part.path == self.sources["task"])
        name = self.data["id"]
        taken, n = set(_named(adventures, name)), 1
        while os.path.join(adventures, name) in taken or os.path.exists(os.path.join(adventures, name)):
            n += 1
            name = f"{self.data['id']}-{n}"
        data = dict(self.data, id=name)
        asked = {"glider", "utc", *(q["key"] for q in self.questions)}  # not what was answered on the way about another task or weather
        answers = {key: value for key, value in self.answers.items() if key in asked}
        beside = {"version": VERSION, "package": os.path.basename(self.path), "digest": self.digest, "author": self.author, "files": self.sources,
                  "answers": answers, "reckoned": self.reckoned, "weather": [dict(zip(("what", "read", "used", "how"), row)) for row in self.details], "notes": self.notes}
        try:
            os.makedirs(adventures, exist_ok=True)
            # In a folder within a folder, which the catalogue does not look into.
            with tempfile.TemporaryDirectory(prefix=".making-", dir=adventures) as making:
                made = os.path.join(making, name)
                os.mkdir(made)
                with open(os.path.join(made, "task.pln"), "wb") as f:
                    f.write(plan.data)
                for file, what in ((IMPORT_FILE, beside), (FILE, data)):
                    with open(os.path.join(made, file), "w", encoding="utf-8", newline="\n") as f:
                        json.dump(what, f, indent=2, ensure_ascii=False)
                        f.write("\n")
                again = read_adventure(made)
                if again.task.to_json(0) != self.task.to_json(0):
                    raise PackageError("the task written is not the one read")
                os.rename(made, os.path.join(adventures, name))
        except OSError as exc:
            raise PackageError(f"it could not be saved: {exc.strerror or exc}") from None
        except AdventureError as exc:
            raise PackageError(f"it does not make a flight: {exc}") from None
        return os.path.join(adventures, name)


SIDES = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
DEFAULT_WSTAR = weather.DEFAULT_WSTAR


def _named(adventures, name):
    """The folders with an adventure's id, or that and a number."""
    try:
        names = os.listdir(adventures)
    except OSError:
        return []
    return [os.path.join(adventures, n) for n in sorted(names) if n == name or re.fullmatch(re.escape(name) + r"-\d+", n)]


def _meant(wind, core):
    words = [f"{wind[0]:.0f} kt from {wind[1] or 360:03.0f}"] if wind else []
    words += [f"thermals of {weather.cores(core)}"] if core else []
    return f" ({', '.join(words)})" if words else ""


# --- the ground of the flight -------------------------------------------------------------------


def corridor(home, points):
    """Places along the way from the field round the task, a kilometre apart, and to each side of it. Of a task with
    no leg long enough, those across its beginning."""
    lat, lon, none = home.lat, home.lon, True
    for p in points:
        cos = math.cos(math.radians(lat))
        north, east = (p.lat - lat) * places.KM_PER_DEG, geo.wrap_lon_deg(p.lon - lon) * places.KM_PER_DEG * cos
        km = math.hypot(north, east)
        if km < 0.5:
            continue
        none = False
        for k in range(round(km) + 1):
            along = k / round(km) if round(km) else 0.0
            for off in CORRIDOR_KM:
                yield (lat + (north * along - east / km * off) / places.KM_PER_DEG,
                       geo.wrap_lon_deg(lon + (east * along + north / km * off) / (places.KM_PER_DEG * cos)))
        lat, lon = p.lat, p.lon
    if none:
        for off in CORRIDOR_KM:
            yield lat, geo.wrap_lon_deg(lon + off / (places.KM_PER_DEG * math.cos(math.radians(lat))))


def across(line):
    """(m from its middle, to the left of the way through it, latitude, longitude) along a start line from end to end:
    every 100 m, or 100 places to each side of a long one."""
    reach = min(line.r1, 1000.0 * LINE_KM)
    n = min(100, math.ceil(reach / 100.0))
    for k in range(-n, n + 1):
        yield (reach * k / n, *destination(line.lat, line.lon, line.axis + 90.0, reach * k / n))


def mean_height(ground, line):
    """Steps to (the mean height of those of these places that are known, the sea at 0, or None with none; the share
    of them that is not known)."""
    total = known = 0
    for n, (lat, lon) in enumerate(line):
        h = ground.at(lat, lon)
        if h is not None:
            total, known = total + h, known + 1
        if n % 200 == 199:
            yield
    return total / known if known else None, 1.0 - known / len(line) if line else 0.0


def over(wind, elev):
    """A flight's layers of wind as the engine takes them: (heights above elev, m/s toward the east, toward the north)."""
    heights = [ft / FT_PER_M for ft, _, _ in wind]
    east, north = zip(*(wind_in(wind, msl) for msl in heights))
    return [msl - elev for msl in heights], east, north


def tow(at, lat, lon, heading, elev):
    """Steps to (route, release above the field): the circuit over the lower ground, one that is all known before one
    that is not; higher among mountains, or if there may be some. at(lat, lon): the ground's height there, or None."""
    def there(along, right, course):
        north = along * math.cos(course) - right * math.sin(course)
        east = along * math.sin(course) + right * math.cos(course)
        return at(lat + north / 111132.0, geo.wrap_lon_deg(lon + east / (111132.0 * math.cos(math.radians(lat)))))
    top = {}
    for route in ("left_circuit", "right_circuit"):
        ways = [(0.0, 0.0), *tugs.ROUTES[route][0]]
        under = [there(p[0] + k / 39.0 * (q[0] - p[0]), p[1] + k / 39.0 * (q[1] - p[1]), heading)
                 for p, q in zip(ways, ways[1:]) for k in range(40)]
        top[route] = None in under, max((h for h in under if h is not None), default=elev)
        yield
    high, blind = 0.0, False
    side = [-5000.0 + 10000.0 / 39.0 * k for k in range(40)]
    for north in side:
        under = [there(north, east, 0.0) for east in side]
        blind |= None in under
        high = max(high, max((h for h in under if h is not None), default=elev) - elev)
        yield
    return min(top, key=top.get), 900.0 if blind or high > 600.0 else 600.0


class AirStart:
    """A start in the air. lat, lon; ground_m, msl_m: the height there of the ground and of the glider; heading: degrees true, to the
    start line; clear_m: over the highest ground on the way; too_high: over what the line allows, for the ground's sake;
    too_low: a glide from there gets to the line under its least height."""

    def __init__(self, lat, lon, ground_m, msl_m, heading, clear_m):
        self.lat, self.lon, self.ground_m, self.msl_m, self.heading, self.clear_m = lat, lon, ground_m, msl_m, heading, clear_m
        self.too_high = self.too_low = False


def air_start(at, line):
    """Steps to the AirStart for a start line (a `Zone`), or None where its ground is not known. As high over the ground
    as the tug would have gone, but not over the line's own limit, and pointing at it. From straight behind it, or
    from a side if the ground is too high that way. at(lat, lon): the ground's height there, or None."""
    best = None
    for off in AIR_WAYS_DEG:
        lat, lon = destination(line.lat, line.lon, line.axis + off, 1000.0 * AIR_KM)
        heading, under = bearing_deg(lat, lon, line.lat, line.lon), []
        for k in range(-4, 4 * round(AIR_KM) + 5):  # every 250 m, from 1 km behind the glider to 1 km past the line
            on_way = destination(lat, lon, heading, 250.0 * k)
            under += [at(*on_way), at(*destination(*on_way, heading + 90.0, 500.0)), at(*destination(*on_way, heading - 90.0, 500.0))]
        yield
        if None in under:
            continue
        ground = at(lat, lon)
        msl = ground + (yield from tow(at, lat, lon, 0.0, ground))[1]
        if line.min_m is not None:
            msl = max(msl, line.min_m + AIR_GLIDE_M)
        if line.max_m is not None:
            band = math.inf if line.min_m is None else max(0.0, line.max_m - line.min_m)
            msl = min(msl, line.max_m - min(AIR_UNDER_M, band / 2.0))
        clear = msl - max(under)
        if best is None or clear > best.clear_m:
            best = AirStart(lat, lon, ground, msl, heading, clear)
        if clear >= AIR_CLEAR_M:
            break
    if best is not None and best.clear_m < AIR_CLEAR_M:
        best.msl_m += AIR_CLEAR_M - best.clear_m
        best.clear_m = AIR_CLEAR_M
        best.too_high = line.max_m is not None and best.msl_m > line.max_m
    return best


def glide_m(air, wind, steady):
    """What the glider loses on the way to the start line as it is let go, in no lift and in the wind at its height: one
    from ahead makes the way longer. air: an `AirStart`."""
    east, north = wind_in(wind, air.msl_m)
    course = math.radians(air.heading)
    over_ground = steady["indicated_airspeed_kmh"] / 3.6 + east * math.sin(course) + north * math.cos(course)
    return 1000.0 * AIR_KM / max(1.0, over_ground) * steady["sink_ms"]


def climbed(s, release, towed=True):
    """The glider's height over the field s after the start: behind our tug up to the release, and from there by itself.
    Not towed: from that height on, a start in the air."""
    if not towed:
        return release + CLIMB_MS * s
    towed = tugs.CLIMB_MS * max(0.0, s - TAKEOFF_S)
    return towed if towed < release else release + CLIMB_MS * (s - TAKEOFF_S - release / tugs.CLIMB_MS)


def carried(air, base_agl, times, release=600.0, towed=True):
    """How far the sky has gone (m to the east, to the north) by each of these times (s after the start, upward). It goes
    with the wind at the glider, which climbs up to the clouds and stays there. air: as `over` gives it."""
    out, s, east, north = [], 0.0, 0.0, 0.0
    for time in times:
        while s < time:
            dt = min(30.0, time - s)
            e, n = layer_wind(min(base_agl, climbed(s + dt / 2.0, release, towed)), *air)
            east, north, s = east + e * dt, north + n * dt, s + dt
        out.append((east, north))
    return out


def choose_seed(way, day, t0, zi, air, base_agl, seeds, release=600.0, towed=True):
    """Steps to (the best of these seeds, the clouds within 3 km of each place of the way with it). way: [(s after
    the start, lat, lon)], the glider's place over the ground, the first three round the release. air: the wind, as `over`
    gives it. A thermal is born over its place in the air, which has drifted since the flight began (`carried`).
    base_agl: the clouds' over the field, for that drift; release: the tow's, or not towed the height the flight begins
    at. The streets are the plugin's, under the base there is as the flight begins, and those born too early in the day
    for a cloud are none. Water is not looked at, nor how long the pilot waits."""
    in_air = []  # the way over the air's own ground
    for (s, lat, lon), (east, north) in zip(way, carried(air, base_agl, [s for s, _, _ in way], release, towed)):
        in_air.append((s, lat - north / 111132.0, geo.wrap_lon_deg(lon - east / (111132.0 * math.cos(math.radians(lat))))))
    frame, best = geo.LocalFrame(way[0][1], way[0][2]), None
    params = CloudParams()
    first_base = BASE_ZZI * zi * daycycle.DayCycle(day).depth_share(way[0][1], way[0][2], t0)
    for seed in seeds:
        streets = Streets(seed, day)
        streets.consider(t0, *air, first_base, ASPECT * zi, way[0][1])
        field = fields.ThermalField(fields.FieldConfig(
            streets=streets, seed=seed, day=day, zi_m=zi, sky=fields.sky_named(SKY), sun_min_deg=sun.SUN_MIN_DEG, depth_cycle=True,
            range_m=4000.0), frame)
        near = []
        for s, air_lat, air_lon in in_air:
            t = t0 + s
            field.queue_build(t, air_lat, air_lon)
            while field.building:
                field.build_some(0.001)
                yield
            field.update(t, air_lat, air_lon)
            e, n = frame.to_enu(air_lat, air_lon)
            near.append(sum(1 for th, _ in field.alive_within(e, n, t, 3000.0)
                            if carries_cloud(th, params) and 0.15 <= (t - th.birth) / (th.death - th.birth) <= 0.75
                            and not field.cycle.blue(th.lat, th.lon, th.birth)))
            yield
        gap = longest = 0
        for clouds in near[3:]:
            gap = 0 if clouds else gap + 1
            longest = max(longest, gap)
        score = (min(3, min(near[:3])), -longest, sum(1 for c in near if c), sum(near[:3]))
        if best is None or score > best[0]:
            best = score, seed, near
    return best[1], best[2]


# --- words ----------------------------------------------------------------------------------------


def installed(xplane, acfs):
    """Steps to these aircraft's paths from X-Plane's folder, wherever the pilot has them, or None for each.
    Laminar's own first."""
    level, found = [os.path.join(xplane, "Aircraft")], {acf.lower(): [] for acf in acfs}
    for _ in range(4):
        deeper = []
        for folder in level:
            try:
                with os.scandir(folder) as entries:
                    for entry in entries:
                        if entry.is_dir():
                            deeper.append(entry.path)
                        elif entry.name.lower() in found:
                            found[entry.name.lower()].append(os.path.relpath(entry.path, xplane).replace("\\", "/"))
            except OSError:
                pass
            yield
        level = deeper
    return [min(found[acf.lower()], key=lambda path: ("/Laminar Research/" not in path, path), default=None) for acf in acfs]


def wants_flaps(sheet):
    """The sheet's gliders are of the ASG 29's kind: with flaps, or of 15 or 18 m."""
    return bool(re.search(r"(?<!un)flapped|(?<!\d)1[58](?!\d)", sheet.get("RecommendedGliders", ""), re.I))


def minutes(sheet):
    for key in ("DurationMax", "DurationMin"):
        if re.fullmatch(r"\d{1,4}", sheet.get(key, "")) and 1 <= int(sheet[key]) <= 1440:
            return int(sheet[key])
    return 90


def limits_of(task):
    """[(point's number, "at 1829 m (6000 ft) or lower")] of those with a limit."""
    out = []
    for k, zone in enumerate(task.zones):
        words = [f"at {height(zone.max_m)} or lower"] if zone.max_m is not None else []
        words += [f"at {height(zone.min_m)} or higher"] if zone.min_m is not None else []
        if words:
            out.append((k, " and ".join(words)))
    return out


def height(m):
    return f"{m:.0f} m ({round(m * FT_PER_M, -1):.0f} ft)"


def short(name):
    """A point's name without its number: "TP 1 Stoss-Pass Kirche"."""
    return re.sub(r"^(?:TP|WP)\s*\d+\W*", "", name).strip() or name


def and_so(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def clock_words(hours):
    sign = "−" if hours < 0 else "+"
    whole, part = divmod(round(abs(hours) * 60), 60)
    return f"{sign}{whole}" + (f":{part:02d}" if part else "")


def slug(title):
    text = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "ssc-task"
