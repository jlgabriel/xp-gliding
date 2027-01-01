"""Plugin settings: defaults, and an optional JSON file that overrides them.

The file is `Output/xp-gliding/config.json` under X-Plane's folder; it is
created with the defaults the first time the plugin starts. What the pilot chooses
in the menu is written back, so the next session starts from it. Changes made through
the `xp_gliding/...` datarefs, as the test pilot does, are lent (`Settings.lend`): in use now, and
never written over what the pilot had chosen, whatever else is saved meanwhile.

Day parameters. The convective velocity scale w* and the mixed-layer depth zi (m above
ground) are fixed numbers. Allen's thermals stop about 10% below zi. With `weather_base_enabled`
(off by default, flown by hand 2026-11-09) zi comes from the cloud base in X-Plane's weather
instead, and the setting is kept for when it is turned off (`core.Injector.zi_m`).

The file is edited by hand too, so what it holds is checked (`Settings.update`): a value that is
not of its setting's kind, or not a finite number, is left out, and a number outside its LIMITS
is taken to the nearest end. Either way the log says so. A NaN in w* would reach the forces.

Pure Python: no `xp`.
"""

import json
import math
import os

from ..engine.field import SKIES
from ..engine.markers import RING_HEIGHTS_M

DEFAULTS = {
    "enabled": True,  # plugin effect on at start
    "thermals_enabled": True,  # our thermals (issue #30: off keeps the plugin loaded)
    # Sharper thermal edges: a kick on entry and exit, a sink ring, more sink. Off by default since
    # 1.1, so a new pilot learns the thermals first and turns the rougher air on when ready.
    "edge_enabled": False,
    "wind_enabled": True,  # XP12's wind carries the thermals, clouds and markers
    "lean_enabled": False,  # thermals lean with the wind's layers (a first guess, not flown)
    "wind_at_clouds": False,  # the sky moves with the wind at the clouds, not at the glider
    "sun_enabled": True,  # the daily cycle: none born with the sun low, w* follows the day (engine/daycycle.py)
    "areas_enabled": False,  # off by default (2026-11-15: the easy sky first); good and bad areas: the thermals' number and strength vary over tens of km
    # Thermal streets (engine/streets.py): with a firm wind the thermals line up along it, with sink
    # between the lines. On since flown by hand (2026-12-22): in light wind there are none.
    "streets_enabled": True,
    # Sunny slopes (engine/slopes.py): on a blue day in the hills, part of the thermals come
    # from fixed places on the slopes in the sun. It needs the daily cycle, and not the areas.
    "slopes_enabled": False,
    "roll_enabled": True,  # gust roll moment from the spanwise lift gradient
    # The wing feel: the roll moment from the thermal's spanwise gradient times this. 1 is the
    # physics, about 3 degrees of bank across a thermal's edge, which a pilot feels in a real glider
    # and does not see in a simulator (forum, 2026-12-09); 2 by default since 2.8.2:
    # flown, 3 was clear but turned the glider away from the thermal a little strongly.
    "roll_gain": 2.0,
    "helix_enabled": True,  # cancel the climbing-turn overbanking of the energy force
    # Mountain wave (engine/wave.py): its peak updraft, m/s, in the lee of the one ridge it has yet
    # (the Sierra Nevada at Bishop) when X-Plane's wind blows across it; 0, the default, is no wave.
    "wave_ms": 0.0,
    # Oxygen for the pilot: X-Plane's hypoxia blacks the screen out within a minute at wave heights
    # in a glider with no oxygen bottle, as the ASK 21 (flown 2026-12-10, 16000 ft). On, the plugin
    # holds the pilot's felt altitude at OXYGEN_FELT_MAX_FT at most, as a mask would. Off by default
    # and at the start of every flight: the pilot turns it on when needed (Juan Luis, 2026-12-11).
    "oxygen_enabled": False,
    # The wave's air from X-Plane's weather (engine/wave_air.py, stage 2): its temperatures
    # and winds by layer decide whether a wave is trapped in bands, goes up over the ridge, or is none,
    # and its strength follows the wind across the crest. Off, the ridge's two layers set by hand.
    "wave_weather": False,
    # The wave over the real terrain (engine/wave_terrain.py, stage 3): the ground probed on
    # strips along the wind around the glider makes the wave, anywhere X-Plane has scenery, instead of
    # the one ridge at Bishop. Its air is the weather's with wave_weather, else set by hand.
    "wave_terrain": False,
    "wave_lens": False,  # one visual lens on a trapped wave, assuming moisture
    "markers_enabled": False,  # training mode: draw a ring and a column over nearby thermals
    # How tall the markers' rings are: a name in engine.markers.RING_HEIGHTS_M. Large (6 m) is what
    # there was; medium (4 m) and small (2 m) hide less of the landscape from close by.
    "marker_ring": "large",
    "clouds_enabled": True,  # cumulus over the thermals that carry one
    # Our tow rope drawn over X-Plane's aerotow in place of its straight line (adapter/tow.py).
    "tow_rope_enabled": True,
    # Our tug pilot (adapter/tug.py): X-Plane's tug flown along a route, a name in TOW_ROUTES:
    # "xplane" leaves it to X-Plane. Towards the clouds by default: the tug takes the glider to lift.
    "tow_route": "out_left",
    "tow_release_m": 600.0,  # the height above the field at which the tug says to release
    # X-Plane's wake turbulence on the glider while on tow (adapter/wake.py), a share of X-Plane's:
    # 1 leaves it alone.
    "tow_wake_share": 0.25,
    # Our winch driver (adapter/winch.py): X-Plane's winch driven through a launch.
    "winch_driver_enabled": True,
    "winch_break_practice": False,  # a cable break, once, somewhere in each launch
    "winch_cable_m": 0.0,  # the winch cable's length; 0 leaves X-Plane's own
    # How the cumulus look: a style's folder name (`styles.py`). One that is not there, removed
    # since, say, is drawn as the standard style and kept, for when it is back. Standard, the first
    # in the menu, by default; Billow light from 1.1.1 to 2.4. A saved choice is kept.
    "cloud_style": "standard",
    # A hotspot flight: a file's name in Output/xp-gliding/hotspots/, whose hotspots are the only
    # thermals (engine/hotspots.py); "" for a normal flight. A file not there gives a normal flight.
    "hotspots": "",
    # X-Plane's sky (engine/xpsky.py), the third kind of flight: X-Plane draws the clouds
    # and the thermals are laid out in its weather. 0: not chosen; 1, 2, 3: low, medium and high
    # difficulty. It comes before a hotspot flight when config.json has both.
    "xpsky_level": 0,
    "blue_day": False,  # a blue day: the thermals that would carry a cloud climb as usual, with none
    "hud_enabled": True,  # soaring HUD: vario, netto, average, height to the top, centring aid
    # The instruments' units, the HUD's and the Flight Computer's: a name in UNIT_NAMES. Metric: m/s,
    # m, km/h and km; aviation: knots, feet and nautical miles. The wind is in knots with both.
    "hud_units": "metric",
    # The speeds' unit, in both instruments: "units" follows hud_units (km/h with metric, knots with
    # aviation); "kmh" or "kt" whatever hud_units is, to read as the glider's airspeed indicator does
    # (the ASK 21's is in km/h, the ASG29's in knots; Juan Luis, 2026-12-14).
    "speed_units": "units",
    # The MacCready setting (m/s): the climb the pilot expects in the next thermal, from which the
    # HUD gives the speed to fly between thermals (nav/polar.py). Set in the menu or by the
    # xp_gliding/maccready/up and down commands; 1 m/s (2 kt) to begin with.
    "maccready_ms": 1.0,
    # The Flight Computer (adapter/computer.py), the other instrument: a browser window with the strip
    # and its views. Off by default; the menu's Instrument submenu keeps at most one of the two on.
    "computer_enabled": False,
    "computer_window": [],  # [left, top, right, bottom] in X-Plane's global coordinates; [] for the default place
    "computer_view": "map",  # the view shown, a name in COMPUTER_VIEWS
    # Which computer the window is: "flight", the Flight Computer (strip, MAP, FLIGHT and TASK), or
    # "glide", the Glide Computer (three screens with the functions of Condor 3's flight computer).
    "computer_layout": "flight",
    "computer_screen": "glide",  # the Glide Computer's screen shown, a name in COMPUTER_SCREENS
    # The Glide Computer goes to THERMAL by itself while circling, and back after leaving the thermal.
    "computer_auto_thermal": True,
    # The task loaded: "file.cup#n", task n (from 0) of a CUP file in Output/xp-gliding/tasks/; "" for none.
    "computer_task": "",
    # And what it is (nav.task.task_key): n is trusted only while that task still matches it.
    "computer_task_key": "",
    # The map's tiles: a URL with {z}, {x} and {y} (and {s} for the servers a, b, c), and the text
    # that must be shown with them. OpenTopoMap's by default: OpenStreetMap's data, CC-BY-SA style.
    "map_tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    "map_attribution": "Map data: © OpenStreetMap contributors, SRTM | Map style: © OpenTopoMap (CC-BY-SA)",
    "gliders_only": True,  # only act on gliders: filed as one, with no engines, or in also_gliders
    # Aircraft files (.acf names, any case) the pilot treats as gliders from the menu: motor
    # gliders, which their authors file as something else (filed as gliders, X-Plane tows them).
    "also_gliders": [],
    "wstar_ms": 3.0,  # convective velocity scale w* (m/s)
    "zi_m": 2000.0,  # convective layer depth zi (m AGL)
    "weather_base_enabled": False,  # zi from the cloud base in X-Plane's weather
    "seed": 1,  # field seed; with the date and place it fixes the sky
    "sky": "wide_carriers",  # a name in engine.field.SKIES; another name is left out
    "range_m": 10000.0,  # thermals are loaded this far around the aircraft
    "recentre_m": 20000.0,  # move the local origin when this far from it
    # X-Plane's UDP receive port (its Network settings), where X-Plane's sky asks for X-Plane's cloud
    # map (RADR, `radar.py`). Read at start; only config.json sets it.
    "xplane_udp_port": 49000,
}

# The lowest and highest value config.json may give a number. w*: the menu goes to 5 m/s, and at 8
# the strongest core of the narrow sky reached 30 m/s offline. zi: below 1000 m the thermals are too
# narrow to climb in and too many to load; the top reaches past the weather's deepest (4667 m).
LIMITS = {
    "wstar_ms": (0.0, 6.0),
    "zi_m": (1000.0, 5000.0),
    "range_m": (2000.0, 30000.0),
    "recentre_m": (5000.0, 50000.0),
    "seed": (-2**31, 2**31 - 1),  # an int dataref
    "tow_release_m": (100.0, 3000.0),
    "tow_wake_share": (0.0, 1.0),
    "roll_gain": (0.0, 10.0),
    "maccready_ms": (0.0, 7.5),  # as far as B21's knob in the ASG29 goes, which XP-Soar gives us
    "wave_ms": (0.0, 6.0),
    "winch_cable_m": (0.0, 3000.0),
    "xpsky_level": (0, 3),
    "xplane_udp_port": (1, 65535),
}

# The settings that take one of a few names. Another name is left out.
UNIT_NAMES = ("metric", "aviation")
SPEED_UNIT_NAMES = ("units", "kmh", "kt")
COMPUTER_VIEWS = ("map", "flight", "task")  # THERMAL joins with its stage
COMPUTER_LAYOUTS = ("flight", "glide")
COMPUTER_SCREENS = ("glide", "info", "thermal")
# Kept here as names, as the tug's adapter's ROUTE_CHOICES: the settings import nothing of X-Plane's.
TOW_ROUTES = ("xplane", "straight", "left_circuit", "right_circuit", "out_left", "out_right", "random")
NAMES = {"sky": tuple(SKIES), "marker_ring": tuple(RING_HEIGHTS_M), "hud_units": UNIT_NAMES,
         "speed_units": SPEED_UNIT_NAMES, "computer_view": COMPUTER_VIEWS,
         "computer_layout": COMPUTER_LAYOUTS, "computer_screen": COMPUTER_SCREENS, "tow_route": TOW_ROUTES}
WINDOW_LIMIT = 100000  # no coordinate of a saved window is further out than this (pop-out windows go to 100000)

# Named days: each sets the sky, the strength and depth of the day, and whether it is blue, which
# the submenus after it set one by one. First guesses, to judge by flying. With the weather's cloud
# base on, the depth set here waits until it is off.
DAYS = (
    ("Easy: wide, strong thermals", {"sky": "wide_carriers", "wstar_ms": 3.5, "zi_m": 2000.0, "blue_day": False}),
    ("Typical", {"sky": "wide_carriers", "wstar_ms": 3.0, "zi_m": 2000.0, "blue_day": False}),
    ("Demanding: narrower, stronger, higher", {"sky": "medium_carriers", "wstar_ms": 4.0, "zi_m": 2500.0,
                                               "blue_day": False}),
    ("Weak and low", {"sky": "wide_carriers", "wstar_ms": 2.0, "zi_m": 1500.0, "blue_day": False}),
    ("Blue: no clouds to read", {"sky": "wide_carriers", "wstar_ms": 3.0, "zi_m": 2000.0, "blue_day": True}),
)


def speed_unit(settings):
    """The speeds' unit in the instruments, "kmh" or "kt": the speed unit chosen, else the units'."""
    if settings.speed_units in ("kmh", "kt"):
        return settings.speed_units
    return "kt" if settings.hud_units == "aviation" else "kmh"


def day_index(settings):
    """The place in DAYS of the day the settings make, or None if they make none of them."""
    return next((k for k, (_, values) in enumerate(DAYS)
                 if all(getattr(settings, key) == value for key, value in values.items())), None)


# The menu's submenus: (title, setting, ((label, value), ...)). "day" is not a setting: its values
# are places in DAYS. The values of the sky are names in engine.field.SKIES, and all of them are
# first guesses to judge by flying.
MENU_CHOICES = (
    ("Marker ring size", "marker_ring", (
        ("Large: 6 m high", "large"), ("Medium: 4 m", "medium"), ("Small: 2 m", "small"),
    )),
    ("Wing feel", "roll_gain", (
        ("As physics gives it (x1)", 1.0), ("Noticeable (x2)", 2.0), ("Marked (x3)", 3.0),
        ("Strong (x5)", 5.0),
    )),
    ("Day", "day", tuple((label, k) for k, (label, _) in enumerate(DAYS))),
    ("Mountain wave", "wave_ms", (
        ("None", 0.0), ("Weak: 1 m/s", 1.0), ("2 m/s", 2.0), ("3 m/s", 3.0), ("4 m/s", 4.0),
        ("Strong: 6 m/s", 6.0),
    )),
    ("Sky", "sky", (
        ("Wide thermals under the clouds (x2)", "wide_carriers"),
        ("Medium thermals under the clouds (x1.5)", "medium_carriers"),
        ("Narrow thermals, as the paper", "default"),
    )),
    ("Strength of the day (w*)", "wstar_ms", (
        ("2 m/s", 2.0), ("2.5 m/s", 2.5), ("3 m/s", 3.0), ("3.5 m/s", 3.5), ("4 m/s", 4.0), ("5 m/s", 5.0),
    )),
    ("Depth of the thermal layer (zi)", "zi_m", (
        ("1000 m", 1000.0), ("1500 m", 1500.0), ("2000 m", 2000.0), ("2500 m", 2500.0), ("3000 m", 3000.0),
    )),
    ("Seed of the sky", "seed", tuple((str(k), k) for k in range(1, 6))),
    ("Tow route", "tow_route", (
        ("X-Plane's tug pilot", "xplane"),
        ("Straight out", "straight"),
        ("Left circuit over the field", "left_circuit"),
        ("Right circuit over the field", "right_circuit"),
        ("Out, then left", "out_left"),
        ("Out, then right", "out_right"),
        ("Any of these, at random", "random"),
    )),
    ("Tow release height", "tow_release_m", (
        ("300 m (1000 ft)", 300.0), ("400 m (1300 ft)", 400.0), ("600 m (2000 ft)", 600.0),
        ("900 m (3000 ft)", 900.0),
    )),
    ("Tug's wake on the glider", "tow_wake_share", (
        ("X-Plane's, in full", 1.0), ("A quarter", 0.25), ("None", 0.0),
    )),
    ("Winch cable length", "winch_cable_m", (
        ("X-Plane's own", 0.0), ("800 m", 800.0), ("1000 m", 1000.0), ("1200 m", 1200.0), ("1500 m", 1500.0),
    )),
    ("Units", "hud_units", (
        ("Metric: m/s, m and km/h", "metric"),
        ("Aviation: knots, feet and nm", "aviation"),
    )),
    ("Speed unit", "speed_units", (
        ("As the units: km/h or knots", "units"),
        ("km/h", "kmh"),
        ("Knots", "kt"),
    )),
    ("MacCready", "maccready_ms", tuple((f"{mc:g} m/s ({mc / 0.514444:.0f} kt)", mc)
                                        for mc in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0))),
)

# The Instrument submenu: which instrument is shown, at most one (`instrument_of`). Not a setting:
# it sets hud_enabled, computer_enabled and computer_layout together. Both computers are one
# window (adapter/computer.py), in two layouts.
INSTRUMENTS = (
    ("Soaring HUD", "hud"),
    ("Flight Computer", "computer"),
    ("Glide Computer", "glide"),
    ("None", "none"),
)
COMPUTERS = {"computer": "flight", "glide": "glide"}  # instrument -> computer_layout


def instrument_of(settings):
    """The Instrument submenu's tick: "hud", "computer", "glide" or "none"; None when the HUD and a
    computer are both on, which only writing their datarefs can do (both are then shown, and the submenu
    ticks neither) and only until X-Plane closes (`load_settings`)."""
    if settings.hud_enabled and settings.computer_enabled:
        return None
    if settings.hud_enabled:
        return "hud"
    if not settings.computer_enabled:
        return "none"
    return "glide" if settings.computer_layout == "glide" else "computer"


def choose_instrument(settings, name):
    """Show one instrument, or none: the others are turned off. The pilot's choice, also where an
    adventure had lent the computer."""
    settings.update({"hud_enabled": name == "hud", "computer_enabled": name in COMPUTERS})
    if name in COMPUTERS:
        settings.update({"computer_layout": COMPUTERS[name]})


def instrument_on(settings, name):
    """Is this instrument the one shown (as its toggle command sees it)?"""
    if name == "hud":
        return settings.hud_enabled
    return settings.computer_enabled and settings.computer_layout == COMPUTERS.get(name)


class Settings:
    """Current settings; attributes named as in DEFAULTS.

    `pilot_screen` is not saved: while the Glide Computer shows THERMAL by itself, the screen the
    pilot had chosen, which is what gets saved in place of THERMAL (None when there is none).

    `lent` is not saved either: the settings in use that are a script's and not the pilot's, each as
    (the pilot's value, the lent one). Every save writes the whole file, so without it one choice in
    the menu made a script's settings the pilot's (seen 2026-12-23)."""

    __slots__ = tuple(DEFAULTS) + ("pilot_screen", "lent")

    def __init__(self, values=None):
        for key, default in DEFAULTS.items():
            setattr(self, key, list(default) if isinstance(default, list) else default)
        self.pilot_screen = None
        self.lent = {}
        if values:
            self.update(values)

    def update(self, values):
        """Apply the pilot's choices from a dict: known keys, coerced to the default's kind and kept
        within LIMITS. A setting chosen is the pilot's from then on, lent or not.

        Unknown keys are ignored. Returns what was left out or changed, one note per setting,
        for the log.
        """
        notes = []
        for key, value in values.items():
            if key not in DEFAULTS:
                continue
            checked = _checked(key, value)
            if checked is None:
                notes.append(f"{key} {value!r} left out")
                continue
            kept, moved = checked
            if moved:
                notes.append(f"{key} {value!r} taken to {kept!r}")
            setattr(self, key, kept)
            self.lent.pop(key, None)
        return notes

    def lend(self, values):
        """Put settings in use without making them the pilot's: checked as in `update`, and what the
        pilot had is what gets saved. Lending the pilot's own value back ends the loan. Returns
        the same notes as `update`."""
        his = {key: self.pilots(key) for key in values if key in DEFAULTS}
        notes = self.update(values)
        for key, value in his.items():
            if getattr(self, key) != value:
                self.lent[key] = value, getattr(self, key)
        return notes

    def pilots(self, key):
        """The pilot's own value of a setting. One changed since it was lent, from the menu or an
        instrument's window, is the pilot's as it is now."""
        value = getattr(self, key)
        his, lent = self.lent.get(key, (value, value))
        return his if value == lent else value

    def give_back(self, keys):
        """{key: the pilot's own value} of the settings among keys that are lent now."""
        return {key: self.pilots(key) for key in keys if self.pilots(key) != getattr(self, key)}

    def as_dict(self):
        values = {key: self.pilots(key) for key in DEFAULTS}
        if self.pilot_screen is not None:
            values["computer_screen"] = self.pilot_screen
        return values

    def treated_as_glider(self, acf):
        """True if the pilot chose to treat the aircraft file `acf` (its name) as a glider."""
        return acf.lower() in (name.lower() for name in self.also_gliders)

    def treat_as_glider(self, acf, wanted):
        """Add or remove the aircraft file `acf` (its name) in the list of aircraft treated as gliders."""
        others = [name for name in self.also_gliders if name.lower() != acf.lower()]
        self.also_gliders = others + [acf] if wanted else others


def exact_setting(key, value):
    """The value of a setting as another file than the pilot's gives it, of its own kind (3 for 3.0); ValueError
    unless it can have it as it is, with nothing left out, moved or read from a text."""
    checked = _checked(key, value)
    if checked is None or checked[1] or checked[0] != value:
        raise ValueError(f"{key} cannot be {value!r}")
    if isinstance(value, bool) and not isinstance(DEFAULTS[key], bool):
        raise ValueError(f"{key} cannot be {value!r}")
    return checked[0]


def _checked(key, value):
    """(value, moved) for a setting, moved if it had to be taken within LIMITS; None if the value
    cannot be one. Switches take true and false, or 1 and 0."""
    default = DEFAULTS[key]
    if key == "computer_window":  # four whole numbers, left < right and bottom < top, or none
        if value == []:
            return [], False
        if (isinstance(value, list) and len(value) == 4
                and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                        and abs(v) <= WINDOW_LIMIT for v in value)):
            left, top, right, bottom = (int(round(v)) for v in value)
            if left < right and bottom < top:
                return [left, top, right, bottom], False
        return None
    if key == "map_tiles":  # a web address with the tile's place in it
        if (isinstance(value, str) and len(value) <= 300 and value.startswith(("https://", "http://"))
                and all(part in value for part in ("{z}", "{x}", "{y}")) and not any(c in value for c in "\"<> ")):
            return value, False
        return None
    if isinstance(default, list):
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return list(value), False
        return None
    if isinstance(default, bool):
        if isinstance(value, (bool, int)) and value in (0, 1):
            return bool(value), False
        return None
    if key in NAMES:
        return (value, False) if isinstance(value, str) and value in NAMES[key] else None
    if isinstance(default, str):  # a folder's or a file's name; "" only where that is the default
        if isinstance(value, str) and len(value) <= 200 and (value.strip() or value == default):
            return value, False
        return None
    try:
        number = type(default)(value)
        if not math.isfinite(number):  # a whole number too large for a float overflows here
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    low, high = LIMITS.get(key, (number, number))
    kept = min(max(number, low), high)
    return kept, kept != number


def save_settings(settings, path):
    """Write the settings to the JSON file at path, whole or not at all. None, or what failed."""
    temp = path + ".tmp"
    try:
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(settings.as_dict(), f, indent=2)
            f.write("\n")
        os.replace(temp, path)
    except OSError as exc:
        return f"could not write {path}: {exc}"
    return None


def _keep_bad(path):
    """A copy of a file with a mistake in it, before the next setting saved writes over the pilot's own. Never over
    another one kept before, which may be the only one with the pilot's settings. What was done, for the log."""
    try:
        with open(path, "rb") as f:
            bad = f.read()
        if not bad:
            return ""
        kept, n = path + ".bad", 1
        while os.path.exists(kept):
            with open(kept, "rb") as f:
                if f.read() == bad:
                    return f"; it is kept as {kept}"
            n += 1
            kept = f"{path}.bad{n}"
        with open(kept, "xb") as f:
            f.write(bad)
    except OSError as exc:
        return f"; it could not be copied: {exc}"
    return f"; it is kept as {kept}"


def load_settings(path):
    """Settings from the JSON file at path; write the defaults there if it is missing.

    Returns (settings, message) where message says what happened, for the log.
    """
    try:
        with open(path, "r", encoding="utf-8-sig") as f:  # some editors put a mark first
            values = json.load(f)
    except FileNotFoundError:
        settings = Settings()
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(settings.as_dict(), f, indent=2)
                f.write("\n")
        except OSError as exc:
            return settings, f"defaults (could not write {path}: {exc})"
        return settings, f"defaults, written to {path}"
    except OSError as exc:
        return Settings(), f"defaults ({path} unreadable: {exc})"
    except (ValueError, RecursionError) as exc:
        return Settings(), f"defaults ({path} unreadable: {exc}){_keep_bad(path)}"
    if not isinstance(values, dict):
        return Settings(), f"defaults ({path} is not a JSON object){_keep_bad(path)}"
    settings = Settings()
    notes = settings.update(values)
    if settings.hud_enabled and settings.computer_enabled:
        # Left by a script that turned the HUD on by its dataref (2026-12-14) and saved with the next
        # setting: the HUD then stayed over the pilot's view, in every session, with no tick in the menu.
        settings.hud_enabled = False
        notes = notes + ["the HUD and a computer both on: the computer stays"]
    return settings, f"read from {path}" + "".join(f"; {note}" for note in notes)
