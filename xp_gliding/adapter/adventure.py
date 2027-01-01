"""A prepared flight (an adventure): its file, and the way from a click to a glider flying in it.

The file is `flight.json` in a folder of its own: those that come with the plugin in `assets/adventures/`,
the pilot's in `Output/xp-gliding/adventures/`. It says everything
the flight depends on, in the units a pilot uses, each in its key's name: the glider, the place, the
hour, X-Plane's weather, our sky and, if it has one, the task, a CUP or PLN file beside it. `read_adventure` checks all of it before anything is
touched: a file with a mistake, or a glider that is not installed, never ends the pilot's flight.

It starts in the air, or on the runway behind X-Plane's tug, which our tug pilot flies.

Our sky's settings (SKY_KEYS) are put in use whole: what the file does not say is the plugin's
default, never what the pilot or the flight before had. They are lent (`Settings.lend`), so that
the pilot's own are what is saved, and given back when another flight begins. How things are shown
(units, instruments, markers, cloud style) stays the pilot's; with a task, the computer that shows it
is opened for the flight.

`Start` takes the flight from asked to flying, a frame at a time (the plugin calls `step` before the
flight model). X-Plane may refuse a flight, and then the one there was goes on: so the adventure's settings and
task are lent only once X-Plane says that another flight begins (its messages come from inside `initFlight`),
and a refusal before that leaves the pilot's flight, its task and its pause as they were. What X-Plane does, seen in 12.4.4 on
2026-12-23 and 24, and why it is so:

- `initFlight` returns with the flight loaded, but its wind and the glider's load come one or more
  frames later. So the flight is ready when it reads as asked, not after a wait.
- An air start's speed is over the ground, and the airspeed indicator takes about 4 s to come up
  from zero. Left alone, the glider fell into a dive of 58 degrees and 247 km/h. So it is held in
  steady flight, speed, attitude and rates written every frame, until all is there: the wind brings
  the wave (1 s) and the lenticular (3 s) meanwhile. Holding it in a pause does not do, since X-Plane
  brings the wind of a new place only while it runs.
- A trim written while the pilot has the trim on an axis is taken back as soon as that axis moves a
  hair, 6 to 19 s later. So it is written only when no axis has it.

Then the sim is paused, for the pilot to take the stick when ready (a load takes from seconds to
minutes, and at zero trim the nose drops when nobody holds it). On the runway there is nothing to
hold and no pause: the tug waits until the pilot releases the wheel brake. Some gliders do not stand
braked: the ASG29's wheel brake goes with its airbrakes, so with the lever closed the tug went off at once
(12.4.4, 2026-12-28). There the brake is kept on while the flight comes up, and then it is paused like an air
start: the tug goes when the pilot takes over. That glider also fills itself with 50 kg of water when it
appears on a runway, so the water is set too.

Pure Python: no `xp`; X-Plane is behind `io` (`xpio.FlightIO`).
"""

import json
import math
import os

from ..nav import taskfiles
from ..nav.task import Task
from .config import DEFAULTS, exact_setting

FORMAT = 1
# The plugin's own, from the first to fly to the hardest, by folder; any other after them, by name.
ORDER = ("santiago-first-triangle", "bishop-first-wave", "bariloche-the-lens-over-the-lake", "bariloche-when-the-lens-is-gone",
         "vitacura-the-blue-foothills", "saint-auban-three-equal-sides", "bitterwasser-the-long-way-home",
         "minden-the-return-ticket", "omarama-the-next-band")
FILE = "flight.json"
MAX_BYTES = 200_000
KT_TO_MS = 0.514444
FT_PER_M = 1.0 / 0.3048
STATIONS = 9  # payload stations and fuel tanks of an aircraft in X-Plane
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)

# Our settings that make the day and the launch. All others are the pilot's.
SKY_KEYS = (
    "enabled", "thermals_enabled", "edge_enabled", "wind_enabled", "lean_enabled", "wind_at_clouds", "sun_enabled",
    "areas_enabled", "streets_enabled", "slopes_enabled", "wave_ms", "wave_weather", "wave_terrain", "wave_lens",
    "clouds_enabled", "hotspots", "xpsky_level", "blue_day", "wstar_ms", "zi_m", "weather_base_enabled", "seed", "sky",
)
# All that can be lent for an adventure: the day, the tug's way and the computer that shows its task.
LENT_KEYS = SKY_KEYS + ("tow_route", "tow_release_m", "computer_enabled")
FILE_SKY_KEYS = tuple(key for key in SKY_KEYS if key not in ("enabled", "hotspots"))  # hotspots: a file of the pilot's


class AdventureError(ValueError):
    """What is wrong with an adventure's file, for the pilot to read."""


class Adventure:
    """A checked `flight.json`."""

    folder = ""  # where it was read from

    def __init__(self, data):
        top = _Part(data, "")
        version = top.number("format", 1, 1_000_000)
        if version != FORMAT:
            raise AdventureError(f"format {version:g} is not known to this version of XP-Gliding")
        self.id = top.text("id", 80)
        self.revision = int(top.number("revision", 1, 1_000_000))
        self.author = top.text("author", 80)
        self.name = top.text("name", 80)
        self.place = top.text("place", 120)

        brief = top.part("briefing")
        self.about = brief.text("about", 600)
        self.goal = brief.text("goal", 400)
        self.tips = tuple(brief.texts("tips", 6, 300))
        # What the flight asks of the pilot, in a line, and what helps to answer it: a file may do without.
        self.question = brief.text("question", 120) if "question" in brief.data else ""
        self.hint = brief.text("hint", 300) if "hint" in brief.data else ""
        self.lift = brief.text("lift", 60)
        self.level = brief.text("level", 60)
        self.minutes = int(brief.number("minutes", 1, 1440))
        self.oxygen = brief.data.get("oxygen", False)  # the pilot is told to turn it on while the flight waits
        if not isinstance(self.oxygen, bool):
            raise AdventureError("briefing.oxygen has to be true or false")

        glider = top.part("glider")
        self.glider = glider.text("name", 80)
        self.acf = _aircraft(glider)
        self.glider_from = glider.text("from", 160) if "from" in glider.data else ""  # where a pilot without it gets it
        self.payload_kg = glider.numbers("payload_kg", STATIONS, 0.0, 1000.0)
        self.water_kg = glider.number("water_kg", 0.0, 1000.0) if "water_kg" in glider.data else 0.0

        start = top.part("start")
        self.kind = start.text("kind", 20)
        if self.kind not in ("air", "aerotow"):
            raise AdventureError(f"start.kind {self.kind!r} is not known to this version of XP-Gliding")
        self.lat = start.number("latitude", -89.0, 89.0)
        self.lon = start.number("longitude", -180.0, 180.0)
        self.launch = {}  # our settings for the launch
        if self.on_tow:
            self.airport = start.text("airport_id", 8)
            self.runway = start.text("runway", 3)
            self.msl_m = start.number("elevation_msl_m", -430.0, 6000.0)
            tug = start.part("tug")
            self.tug, self.tug_acf = tug.text("name", 80), _aircraft(tug)
            route, release = start.text("tow_route", 20), start.number("release_above_field_m", 0.0, 10000.0)
            for key, value, where in (("tow_route", route, "tow_route"),
                                      ("tow_release_m", release, "release_above_field_m")):
                try:
                    self.launch[key] = exact_setting(key, value)
                except ValueError:
                    raise AdventureError(f"start.{where} cannot be {value!r}") from None
                if value == "xplane":
                    raise AdventureError(f"start.{where} cannot be {value!r}")
        else:
            self.msl_m = start.number("altitude_msl_m", -400.0, 11000.0)
            self.heading = start.number("heading_true_deg", 0.0, 360.0)
            self.ias_ms = start.number("indicated_airspeed_kmh", 50.0, 300.0) / 3.6
            self.pitch = start.number("pitch_deg", -20.0, 20.0)
            self.sink_ms = start.number("sink_ms", 0.0, 5.0)
            self.trim = start.number("trim", -1.0, 1.0)

        time = top.part("time")
        month = int(time.number("month", 1, 12))
        day = int(time.number("day", 1, MONTH_DAYS[month - 1]))
        self.day_of_year = sum(MONTH_DAYS[:month - 1]) + day - 1  # from 0, as X-Plane counts
        self.hour = time.number("local_hour", 0.0, 23.99)
        self.date = (month, day)

        weather = top.part("weather")
        self.ground_m = weather.number("ground_msl_m", -430.0, 6000.0)
        self.visibility_km = weather.number("visibility_km", 1.0, 200.0)
        self.wind = []  # (altitude ft, kt, degrees it comes from), upward
        for layer in weather.parts("wind", 1, 13):
            at = (layer.number("altitude_msl_ft", -1500.0, 60000.0), layer.number("speed_kt", 0.0, 200.0),
                  layer.number("from_true_deg", 0.0, 360.0))
            if self.wind and at[0] <= self.wind[-1][0]:
                raise AdventureError("weather.wind has to go up, layer by layer")
            self.wind.append(at)

        sky = top.part("sky").data
        self.sky = {key: DEFAULTS[key] for key in SKY_KEYS}
        for key, value in sky.items():
            if key not in FILE_SKY_KEYS:
                raise AdventureError(f"sky.{key} is not a setting an adventure can have")
            try:
                self.sky[key] = exact_setting(key, value)
            except ValueError:
                raise AdventureError(f"sky.{key} cannot be {_short(value)}") from None
        self.sky["enabled"] = True

        # The task: a CUP or PLN file in the adventure's folder (`read_adventure` loads it), its first task;
        # and the point whose height, as the pilot leaves it, is told at the end.
        self.task = None
        self.task_file = self.left_point = None
        self.left_within_m = 0.0
        if "task" in data:
            task = top.part("task")
            self.task_file = task.text("file", 80)
            if os.path.basename(self.task_file) != self.task_file or not self.task_file.lower().endswith((".cup", ".pln")):
                raise AdventureError("task.file has to be a .cup or .pln file in the adventure's own folder")
            if "height_when_left" in task.data:
                left = task.part("height_when_left")
                self.left_point = int(left.number("point", 1, 50))
                self.left_within_m = left.number("within_m", 100.0, 20000.0)

    @property
    def on_tow(self):
        return self.kind == "aerotow"

    def same(self, other):
        """The same adventure, though read again. Two folders may give the same id."""
        return other is not None and (self.id, self.folder) == (other.id, other.folder)

    def settings(self):
        """Our settings for the flight, all of them lent."""
        return dict(self.sky, **self.launch, **({"computer_enabled": True} if self.task is not None else {}))

    def wind_at(self, msl_m):
        """(m/s toward the east, toward the north) asked for at a height."""
        return wind_in(self.wind, msl_m)

    def init(self):
        """The flight as X-Plane's Flight Initialization API takes it."""
        payload = list(self.payload_kg) + [0.0] * (STATIONS - len(self.payload_kg))
        return {
            "aircraft": {"path": self.acf},
            "weight": {"payload_weight_in_kilograms": payload, "fueltank_weight_in_kilograms": [0.0] * STATIONS},
            **self._init_start(),
            "local_time": {"day_of_year": self.day_of_year, "time_in_24_hours": self.hour},
            "weather": {
                "vertical_speed_in_thermal_in_feet_per_minute": 0.0,
                "wave_height_in_meters": 0,
                "wave_direction_in_degrees": 0,
                "terrain_state": "dry",
                "variation_across_region_percentage": 0,
                "evolution_over_time_enum": "static",
                "definition": {
                    "latitude_in_degrees": self.lat, "longitude_in_degrees": self.lon,
                    "elevation_in_meters": self.ground_m, "visibility_in_kilometers": self.visibility_km,
                    "clouds": [],
                    "wind": [{"altitude_in_feet_msl": alt, "speed_in_knots": kt, "direction_in_degrees_true": deg,
                              "turbulence_ratio": 0.0} for alt, kt, deg in self.wind],
                },
            },
        }

    def _init_start(self):
        if self.on_tow:
            return {"runway_start": {"airport_id": self.airport, "runway": self.runway, "tow_type": "tug",
                                     "tow_aircraft": {"path": self.tug_acf}}}
        return {"lle_air_start": {"latitude": self.lat, "longitude": self.lon, "elevation_in_meters": self.msl_m,
                                  "heading_true": self.heading, "speed_in_meters_per_second": self.ias_ms}}


def _aircraft(part):
    """The `path` of an aircraft in X-Plane's folder, never one outside it."""
    path = part.text("path", 300)
    parts = path.split("/")
    if parts[0] != "Aircraft" or ".." in parts or not path.lower().endswith(".acf") or "\\" in path or ":" in path:
        raise AdventureError(f"{part.name}.path has to be an .acf file under Aircraft/, written with /")
    return path


def wind_in(layers, msl_m):
    """(m/s toward the east, toward the north) at a height, in layers of (altitude ft, kt, degrees it comes from), upward."""
    ft = msl_m * FT_PER_M
    layers = [(alt, *_toward(kt, deg)) for alt, kt, deg in layers]
    if ft <= layers[0][0]:
        return layers[0][1:]
    for low, high in zip(layers, layers[1:]):
        if ft <= high[0]:
            k = (ft - low[0]) / (high[0] - low[0])
            return low[1] + k * (high[1] - low[1]), low[2] + k * (high[2] - low[2])
    return layers[-1][1:]


def _toward(speed_kt, from_deg):
    a = math.radians(from_deg)
    return -speed_kt * KT_TO_MS * math.sin(a), -speed_kt * KT_TO_MS * math.cos(a)


class _Part:
    """One object of the file: its values taken by kind and range, each mistake told by its name."""

    def __init__(self, data, name):
        if not isinstance(data, dict):
            raise AdventureError(f"{name or 'the file'} has to be an object, {{...}}")
        self.data, self.name = data, name

    def _get(self, key):
        where = f"{self.name}.{key}" if self.name else key
        if key not in self.data:
            raise AdventureError(f"{where} is missing")
        return where, self.data[key]

    def part(self, key):
        where, value = self._get(key)
        return _Part(value, where)

    def parts(self, key, least, most):
        where, value = self._get(key)
        if not isinstance(value, list) or not least <= len(value) <= most:
            raise AdventureError(f"{where} has to be a list of {least} to {most}")
        return [_Part(item, f"{where}[{i}]") for i, item in enumerate(value)]

    def text(self, key, longest):
        return _text(*self._get(key), longest)

    def texts(self, key, most, longest):
        where, value = self._get(key)
        if not isinstance(value, list) or len(value) > most:
            raise AdventureError(f"{where} has to be a list of {most} at most")
        return [_text(f"{where}[{i}]", item, longest) for i, item in enumerate(value)]

    def number(self, key, low, high):
        return _number(*self._get(key), low, high)

    def numbers(self, key, most, low, high):
        where, value = self._get(key)
        if not isinstance(value, list) or not 1 <= len(value) <= most:
            raise AdventureError(f"{where} has to be a list of 1 to {most}")
        return tuple(_number(f"{where}[{i}]", item, low, high) for i, item in enumerate(value))


def _text(where, value, longest):
    if not isinstance(value, str) or not value.strip() or len(value) > longest or not value.isprintable():
        raise AdventureError(f"{where} has to be a line of text, {longest} characters at most")
    return value.strip()


def _short(value):
    """A value as the file has it, for the pilot to read: cut short, and a whole number of any length."""
    try:
        said = repr(value)
    except ValueError:  # longer than Python writes out
        return "a number that long"
    return said if len(said) <= 60 else said[:57] + "..."


def _number(where, value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise AdventureError(f"{where} has to be a number from {low:g} to {high:g}")
    return float(value)


def read_adventure(folder):
    """The adventure in a folder, checked. AdventureError with what is wrong."""
    path = os.path.join(folder, FILE)
    try:
        if os.path.getsize(path) > MAX_BYTES:
            raise AdventureError(f"{FILE} is too large")
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as exc:
        raise AdventureError(f"{FILE} could not be read: {exc.strerror}") from None
    except AdventureError:
        raise
    except (ValueError, RecursionError) as exc:
        raise AdventureError(f"{FILE} is not good JSON: {exc}") from None
    adventure = Adventure(data)
    adventure.folder = str(folder)
    if adventure.task_file is not None:
        adventure.task = _read_task(adventure, os.path.join(folder, adventure.task_file))
    return adventure


def _read_task(adventure, path):
    try:
        found = taskfiles.load(path)
    except OSError as exc:
        raise AdventureError(f"{adventure.task_file} could not be read: {exc.strerror}") from None
    if not found.tasks:
        raise AdventureError(f"{adventure.task_file} has no task: {found.refused or 'none in it'}")
    task = Task(found.tasks[0], adventure.task_file)
    if adventure.left_point is not None and adventure.left_point >= len(task.points) - 1:
        raise AdventureError("task.height_when_left.point has to be a turn point of the task")
    return task


def find_adventures(folder):
    """The adventures' folders in a folder: those of ORDER first, the others by name."""
    try:
        names = sorted(os.listdir(folder), key=lambda name: (ORDER.index(name) if name in ORDER else len(ORDER), name))
    except OSError:
        return []
    return [path for path in (os.path.join(folder, name) for name in names) if os.path.isfile(os.path.join(path, FILE))]


DEEPEST = 10  # folders under one another, from Aircraft/
PARTS = frozenset(("objects", "liveries", "plugins", "sounds", "fmod", "airfoils", "cockpit", "cockpit_3d", "weapons", "textures", "documentation", "manuals"))


def installed(xplane, acfs):
    """Steps to these aircraft's paths from X-Plane's folder, wherever the pilot has them, or None for each.
    Laminar's own first, then the one in the fewest folders, by name. An aircraft's own folders of parts are not looked
    into. A link is followed once, and never to a folder it is in, or two of them would multiply at each level."""
    level, found = [os.path.join(xplane, "Aircraft")], {acf.lower(): [] for acf in acfs}
    linked = set()
    for _ in range(DEEPEST + 1):  # Aircraft itself, and those under it
        if not level:
            break
        deeper = []
        for folder in level:
            try:
                with os.scandir(folder) as entries:
                    there = list(entries)
            except OSError:
                there = []
            for entry in there:
                try:
                    if entry.is_dir():
                        if entry.name.lower() in PARTS:
                            continue
                        if entry.is_symlink() or entry.is_junction():
                            to = os.path.normcase(os.path.realpath(entry.path))
                            here = os.path.normcase(os.path.realpath(folder))
                            if to in linked or here == to or here.startswith(os.path.join(to, "")):
                                continue
                            linked.add(to)
                        deeper.append(entry.path)
                    elif entry.name.lower() in found:
                        found[entry.name.lower()].append(os.path.relpath(entry.path, xplane).replace("\\", "/"))
                except OSError:  # one that cannot be read: the others of its folder are there
                    pass
            yield
        level = deeper
    return [min(found[acf.lower()], key=lambda path: ("/laminar research/" not in path.lower(), path.count("/"), path.lower()), default=None) for acf in acfs]


def look_for_aircraft(adventure, xplane_folder, known):
    """An aircraft that is not where the file says is looked for by its name, as an add-on works in any folder under
    Aircraft/ and each pilot has them in another. known: {file name: path or None} of those looked for already."""
    for key in ("acf", "tug_acf") if adventure.on_tow else ("acf",):
        acf = getattr(adventure, key)
        if os.path.isfile(os.path.join(xplane_folder, *acf.split("/"))):
            continue
        name = acf.rsplit("/", 1)[-1].lower()
        if name not in known:
            steps = installed(xplane_folder, [name])
            while True:
                try:
                    next(steps)
                except StopIteration as done:
                    known[name] = done.value[0]
                    break
        if known[name] is not None:
            setattr(adventure, key, known[name])


def missing(adventure, xplane_folder):
    """What the adventure needs that is not installed, for the pilot, or None."""
    needed = [(adventure.glider, adventure.acf, adventure.glider_from)] + (
        [(adventure.tug, adventure.tug_acf, "")] if adventure.on_tow else [])
    for name, acf, where in needed:
        if not os.path.isfile(os.path.join(xplane_folder, *acf.split("/"))):
            return f"{name} is not installed ({where or acf})"
    return None


# --- from asked to flying ---------------------------------------------------------

IDLE, ASKED, HOLDING, READY, FLYING, FAILED = range(6)
SHOWN_S = 0.3  # from asked to the call: time for the window to say that it is loading
HELD_FRAMES = 10  # in a row with all as asked
PATIENCE_S = 45.0  # of running sim, for all to be as asked
CUMULUS_S = 35.0  # and of that, for the cumulus in reach
NEAR_M = 1500.0  # the hold flies on, 46 m/s over the ground with 30 kt behind; on a runway, its
# end is this near the place in the file, which is the airfield's
CUMULUS_M = 1200.0  # nor are the cumulus waited for further than this: what is left is 6 s of such a flight
HEIGHT_M = 100.0
CLOCK_S = 120.0
LOAD_KG = 2.0
WIND_MS = 1.0
# On the runway X-Plane slows the wind near the ground: 3.4 kt of the 6 asked for (12.4.4, 2026-12-28). So much
# of it may be missing there; none at all is still a wind that has not come, from some 5 kt up.
GROUND_WIND_SHARE = 0.6
AIRSPEED_MS = 0.8
BRAKED = 0.5  # the wheel brake from which the tug waits (0 to 1)


class Start:
    """Starts an adventure and holds the glider until the flight is as asked.

    io: `xpio.FlightIO`. lend(adventure), give_back(): its settings and task put in use as its flight begins,
    and the pilot's back. wave_stands(): our wave, probed and standing; cloud_stands(): its lenses, whole. log(text).
    cumulus_stand(): the thermals' clouds, asked in every frame of the hold in the air."""

    def __init__(self, io, lend, give_back, wave_stands, cloud_stands, log, cumulus_stand=lambda: True):
        self.io, self.lend, self.give_back, self.log = io, lend, give_back, log
        self.wave_stands, self.cloud_stands, self.cumulus_stand = wave_stands, cloud_stands, cumulus_stand
        self.stage = IDLE
        self.adventure = None
        self.loading = False  # inside initFlight: the messages of a new flight are this one's
        self.problem = ""  # why it failed
        self.refused = None  # the adventure X-Plane did not load, told while the one flown before goes on
        self.checks = ()  # (what, as asked now?, seen, asked), the last look
        self.flights = 0  # begun since the plugin started
        self._since = self._last = self._ran = 0.0
        self._held = 0
        self._brake = None  # the glider's own wheel brake, on the runway, while ours is on
        self._before = None  # (stage, adventure) of the one being flown as another, or itself again, is asked for
        self._begun = self._lent = False  # X-Plane began the new flight; its settings and task are in use

    @property
    def busy(self):
        return self.stage in (ASKED, HOLDING, READY)

    def ask(self, adventure, now):
        """Start it, or start it again, from the next frames on. False while one is on its way."""
        if self.stage in (ASKED, HOLDING):
            return False
        self._before = (self.stage, self.adventure) if self.stage in (READY, FLYING) else None
        self.adventure, self.problem, self.refused, self.checks = adventure, "", None, ()
        self.stage, self._since = ASKED, now
        return True

    def step(self, now):
        """One frame, before the flight model. True while it has to be called again."""
        if self.stage == ASKED:
            if now - self._since >= SHOWN_S:
                self._load(now)
        elif self.stage == HOLDING:
            self._hold(now)
        elif self.stage == READY and not self.io.paused():
            self._flying()
        return self.busy

    def _load(self, now):
        a = self.adventure
        self.log(f"adventure {a.id}, revision {a.revision}: loading")
        paused = self.io.paused()
        if paused:  # asked again before taking over, or by a pilot who had paused
            self.io.pause(False)
        self.loading, self._begun, self._lent = True, False, False
        try:
            took = self.io.init_flight(a.init())
        except Exception as exc:
            self._not_loaded(f"X-Plane did not load the flight: {getattr(exc, 'message', None) or exc}", paused)
            return
        finally:
            self.loading = False
        self._begin()  # if no message of X-Plane's did
        self.flights += 1
        self.log(f"adventure {a.id}: loaded in {took:.1f} s")
        self.stage, self._held, self._ran, self._last, self._brake = HOLDING, 0, 0.0, None, None

    def _begin(self):
        """The new flight is there, and the one before is over: the adventure's settings and task in use, once."""
        self._begun, self._before = True, None
        if not self._lent:
            self.lend(self.adventure)
            self._lent = True

    def _not_loaded(self, problem, paused):
        """X-Plane refused. If it had not begun another flight, the one there was goes on as it was."""
        if self._begun:
            self.fail(problem)
            return
        self.log(f"adventure {self.adventure.id} not started: {problem}")
        self.problem = problem
        if paused:
            self.io.pause(True)
        if self._before is None:
            self.stage = FAILED
        else:
            self.refused = self.adventure
            (self.stage, self.adventure), self._before = self._before, None

    def _hold(self, now):
        a, io = self.adventure, self.io
        paused = io.paused()
        if self._last is not None and not paused:
            self._ran += min(0.5, max(0.0, now - self._last))
        self._last = now
        io.set_water(a.water_kg)
        if a.on_tow:
            brake = io.brake()
            if self._brake is None or brake < BRAKED:  # not as we left it: the glider let it go
                self._brake = brake
            io.set_brake(1.0)
        else:
            io.hold(a.heading, a.pitch, a.ias_ms, a.sink_ms)
        self.checks = self._look()
        ok = all(check[1] for check in self.checks)
        self._held = self._held + 1 if ok and not paused else 0
        if self._held >= HELD_FRAMES and a.on_tow and self._brake >= BRAKED:
            self.log(f"adventure {a.id}: on the runway, as asked after {self._ran:.1f} s; "
                     + ", ".join(f"{what} {seen}" for what, _, seen, _ in self.checks))
            self._flying()  # nothing to take over: the tug waits for the wheel brake
        elif self._held >= HELD_FRAMES:
            trimmed = a.on_tow or io.trim(a.trim)
            io.pause(True)
            self.stage = READY
            self.log(f"adventure {a.id}: ready after {self._ran:.1f} s held"
                     f"{', paused as this glider does not stand braked' if a.on_tow else '' if trimmed else ', the trim left to its axis'}; "
                     + ", ".join(f"{what} {seen}" for what, _, seen, _ in self.checks))
        elif self._ran > PATIENCE_S:
            wrong = "; ".join(f"{what} {seen}, not {asked}" for what, good, seen, asked in self.checks if not good)
            self.fail(f"the flight loaded, but not as asked: {wrong or 'it does not hold still'}")

    def _look(self):
        a, s = self.adventure, self.io.read()
        north = math.radians(s.lat - a.lat) * 6371000.0
        east = math.radians((s.lon - a.lon + 180.0) % 360.0 - 180.0) * 6371000.0 * math.cos(math.radians(a.lat))
        away = math.hypot(east, north)
        wind_e, wind_n = a.wind_at(s.msl_m)
        near_wind = WIND_MS + (GROUND_WIND_SHARE * math.hypot(wind_e, wind_n) if a.on_tow else 0.0)
        load, clock = sum(a.payload_kg) + a.water_kg, 3600.0 * a.hour
        checks = [
            ("glider", s.acf.replace("\\", "/").lower().endswith("/" + a.acf.lower()), os.path.basename(s.acf), a.glider),
            ("load", abs(s.load_kg - load) <= LOAD_KG, f"{s.load_kg:.0f} kg", f"{load:.0f} kg"),
            ("place", away <= NEAR_M, f"{away:.0f} m away", f"under {NEAR_M:.0f} m"),
            ("height", abs(s.msl_m - a.msl_m) <= HEIGHT_M, f"{s.msl_m:.0f} m", f"{a.msl_m:.0f} m"),
            ("clock", s.day == a.day_of_year and 0.0 <= s.local_s - clock + 1.0 <= CLOCK_S,
             f"day {s.day}, {s.local_s / 3600.0:.2f} h", f"day {a.day_of_year}, {a.hour:.2f} h"),
            ("wind", math.hypot(s.wind_e - wind_e, s.wind_n - wind_n) <= near_wind,
             _wind(s.wind_e, s.wind_n), _wind(wind_e, wind_n)),
        ]
        if a.on_tow:
            there = self.io.tug_there()
            checks.append(("tug", there, "there" if there else "not there", "there"))
        else:
            checks.append(("airspeed", abs(s.ias_ms - a.ias_ms) <= AIRSPEED_MS, f"{s.ias_ms * 3.6:.0f} km/h",
                           f"{a.ias_ms * 3.6:.0f} km/h"))
            if a.sky["thermals_enabled"]:
                # Seen at Bitterwasser, 2026-12-29: the first cumulus came into view some 20 s after the pilot
                # had the stick. Not asked for longer than CUMULUS_S, nor until the glider is out of its place, which
                # with 30 kt behind it is at 33 s: a flight can begin without them.
                stand = bool(self.cumulus_stand())
                checks.append(("cumulus", stand or self._ran >= CUMULUS_S or away >= CUMULUS_M, "standing" if stand else "not all standing", "standing"))
        if a.sky["wave_ms"] > 0.0:
            stands = bool(self.wave_stands())
            checks.append(("wave", stands, "standing" if stands else "not standing", "standing"))
            if a.sky["wave_lens"]:
                # Seen 2026-12-24: without this the pilot was given an empty sky, and the cloud the card
                # tells about came up a second after taking the stick.
                whole = bool(self.cloud_stands())
                checks.append(("cloud", whole, "standing" if whole else "not standing", "standing"))
        return checks

    def take_over(self):
        """The pilot has the stick: the sim runs."""
        if self.stage == READY:
            self.io.pause(False)
            self._flying()

    def _flying(self):
        if self.stage == READY and self._brake is not None:
            self.io.set_brake(self._brake)
        self.stage, self.refused = FLYING, None
        self.log(f"adventure {self.adventure.id}: flying")

    def fail(self, problem):
        self.stage, self.problem, self.refused, self._before = FAILED, problem, None, None
        self.log(f"adventure {self.adventure.id} stopped: {problem}")
        self.give_back()

    def new_flight(self):
        """X-Plane begins a flight. If it is another, this one is over and the pilot's settings
        come back. True if so."""
        if self.loading:
            self._begin()
            return False
        if self.stage == ASKED and self._before is not None:  # over before the one asked for could load
            self._before = None
            self.give_back()
        if self.stage in (IDLE, ASKED, FAILED):
            return False
        self.log(f"adventure {self.adventure.id}: over, another flight begins")
        self.stage, self.refused = IDLE, None
        self.give_back()
        return True

    def stop(self):
        """The plugin goes off: nothing half done is left."""
        if self.stage not in (IDLE, FAILED):
            self.stage = IDLE
            self.give_back()


def _wind(east, north):
    speed = math.hypot(east, north)
    return f"{speed / KT_TO_MS:.0f} kt from {math.degrees(math.atan2(-east, -north)) % 360.0:.0f}"
