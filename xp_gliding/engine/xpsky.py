"""X-Plane's sky: the day as the pilot set it in X-Plane's weather, read and said back.

A second way to fly XP-Gliding: X-Plane draws the clouds and owns the weather, and XP-Gliding puts
thermals in it. The question is not which thermals that weather would really have, but which
thermals can be put in it so that it can be flown and is reasonable: the weather's numbers set
bounds and the day's character. This module is the first step: it reads what the pilot set (a
preset, custom layers or real weather, whatever X-Plane has), says it back in words, and checks it
against the simple conditions the mode starts with, saying what to change. It changes nothing.

- **The cumulus layer** is the lowest of X-Plane's three layers whose type is mostly cumulus
  (1.5 to 2.5 on X-Plane's blended scale, 2 cumulus, 3 cumulonimbus) with some cover. Its base is
  the top of the lift under clouds. With none, the day is blue, and the condensation level by
  Espy's rule over the ground stands in as an estimate.
- **The thermal rate** is X-Plane's own setting, which the pilot sets in the weather window (and
  which real weather sets too). The plugin holds X-Plane's rate at 0 under its own thermals
  (`adapter.core.NativeThermalGuard`), so the adapter passes the value it saved. 0 means the
  pilot left it alone: the plugin then chooses the strength (Juan Luis, 2026-11-29).
- **The first conditions** (Juan Luis, 2026-11-29, to start simple, not limits of the mode): one
  cloud layer, of cumulus, covering 10-60 % so single clouds can be told apart, its base 500-3500 m
  above the ground, no rain (none above 5 %, where the thermals stop) and no cumulonimbus.
- **Nothing is taken on trust**: a layer with numbers missing, not numbers, or outside what the SDK
  documents is left out and said, never read as a blue day or a calm.

The text is plain ASCII, since X-Plane's menus may not draw other characters. Pure Python: no `xp`.
"""

import math

from . import updraft
from .day import at_height, cloud_base_above_ground_m, known_layers
from .field import sky_named
from .shade import RAIN_OFF

FT = 0.3048
FPM = FT / 60.0  # m/s in one ft/min
MIN_COVER = 0.02  # a layer with less is no layer: X-Plane keeps unused layers at 0 cover
CUMULUS_TYPES = (1.5, 2.5)
COVER_RANGE = (0.10, 0.60)
BASE_RANGE_M = (500.0, 3500.0)  # above the ground
KINDS = ((0.5, "cirrus"), (1.5, "stratus"), (2.5, "cumulus"), (99.0, "cumulonimbus"))
# X-Plane's datarefs are 32-bit floats: 0.02 set reads 0.0199999996 and 0.6 reads 0.6000000238.
# Every threshold is compared with this much room, so that a value set exactly on one is inside.
EPS = 1e-4
# Below sea level is possible (the Dead Sea's shore is at -430 m); lower than this is no data.
LOWEST_M = -1000.0


def finite(*values):
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)


def kind_name(cloud_type):
    """X-Plane's blended type as a word: 0 cirrus, 1 stratus, 2 cumulus, 3 cumulonimbus; outside
    0-3, or not a number, "unknown"."""
    if not finite(cloud_type) or not -EPS <= cloud_type <= 3.0 + EPS:
        return "unknown"
    return next(name for limit, name in KINDS if cloud_type < limit)


class Layer:
    __slots__ = ("cloud_type", "cover", "base_m", "top_m")

    def __init__(self, cloud_type, cover, base_m, top_m):
        self.cloud_type, self.cover, self.base_m, self.top_m = cloud_type, cover, base_m, top_m

    @property
    def kind(self):
        return kind_name(self.cloud_type)

    @property
    def is_cumulus(self):
        return CUMULUS_TYPES[0] <= self.cloud_type < CUMULUS_TYPES[1]


def _nth(values, i):
    return values[i] if i < len(values) else math.nan


def cloud_layers(clouds, problems):
    """X-Plane's three cloud layers, (types, covers, bases, tops) as the adapter reads them, as
    (layers in use, thin layers), each by base; what is wrong with them added to `problems`. A layer
    whose numbers are missing, not numbers or outside what the SDK documents is left out."""
    layers, thin = [], []
    lengths = [len(values) for values in clouds]
    if len(lengths) != 4 or min(lengths) == 0:
        problems.append("cloud layers")
        return layers, thin
    if len(set(lengths)) > 1:
        problems.append("cloud layers (values missing)")
    whole = min(lengths)  # layers beyond are padding of a shorter list, said just above
    for i in range(max(lengths)):
        t, c, b, top = (_nth(values, i) for values in clouds)
        if not finite(c) or not -EPS <= c <= 1.0 + EPS:
            # A layer all NaN is a problem too, never a blue day (Gemini's audit, 2026-12-02).
            if i < whole or finite(c) or finite(t, b, top):
                problems.append(f"cloud layer {i + 1} cover")
            continue
        if c <= EPS:
            continue  # not in use
        bad = [name for name, ok in (
            ("type", kind_name(t) != "unknown"),
            ("base", finite(b) and b > LOWEST_M),
            ("top", finite(top) and (not finite(b) or top > b))) if not ok]
        if bad:
            problems.append(f"cloud layer {i + 1} {' and '.join(bad)}")
            continue
        (layers if c >= MIN_COVER - EPS else thin).append(Layer(t, c, b, top))
    layers.sort(key=lambda layer: layer.base_m)
    thin.sort(key=lambda layer: layer.base_m)
    return layers, thin


def cumulus_layer(clouds):
    """The cumulus layer of X-Plane's three cloud layers, as a `Day` takes it; None without one."""
    return next((layer for layer in cloud_layers(clouds, [])[0] if layer.is_cumulus), None)


class Weather:
    """What X-Plane's weather says at the aircraft, as the adapter reads it.

    ground_m: the ground under the aircraft (m MSL; not a number, or lower than `LOWEST_M`, is a
    problem, and the heights over it are then not known: `ground_m` None). clouds: (types, covers, bases, tops) of the
    three layers, bases and tops m MSL. air: (heights m MSL, temperatures C, dew points C) of the
    13 layers, -100 for no data. winds: (heights m MSL, speeds kt, from deg) of the 13 layers, a
    negative speed for a layer not in use. rain 0-1. thermal_rate_ms: the pilot's setting (m/s).

    A layer whose numbers are missing, not numbers or outside what the SDK documents is left out
    and named in `problems`. A layer with some cover but less than `MIN_COVER` is kept apart in
    `thin`, so that a trace of cumulus is said as too little cover rather than as none.
    """

    def __init__(self, ground_m, clouds, air, winds, rain=0.0, thermal_rate_ms=0.0):
        self.problems = []
        if not (finite(ground_m) and ground_m > LOWEST_M):
            self.problems.append("ground")  # a scene still loading, or the command while paused
            ground_m = None
        self.ground_m = ground_m
        self.layers, self.thin = cloud_layers(clouds, self.problems)
        self.air = air
        self.winds = winds
        self.wind_layers, self.winds_read = self._winds(winds)
        if not finite(rain) or not -EPS <= rain <= 1.0 + EPS:
            self.problems.append("rain")
            rain = 0.0
        self.rain = rain
        if not finite(thermal_rate_ms):
            self.problems.append("thermal rate")
            thermal_rate_ms = 0.0
        self.thermal_rate_ms = thermal_rate_ms

    def _winds(self, winds):
        """The valid layers in use, by height, [(m MSL, kt, from deg)]; and whether the winds were
        read at all (three lists of one same length, not empty)."""
        lengths = [len(values) for values in winds]
        if not (len(lengths) == 3 and min(lengths) > 0 and len(set(lengths)) == 1):
            self.problems.append("wind layers")
            return [], False
        layers, bad = [], 0
        for h, kt, d in zip(*winds):
            if finite(kt) and kt < 0.0:
                continue  # not in use
            if not (finite(h, kt, d) and h > LOWEST_M and -EPS <= d <= 360.0 + EPS):
                bad += 1
                continue
            layers.append((h, kt, d % 360.0))
        if bad:
            self.problems.append(f"{bad} wind layer{'s' if bad > 1 else ''}")
        layers.sort()
        return layers, True


class Day:
    """The day read from the weather: what the thermals of X-Plane's sky will be built from."""

    def __init__(self, weather):
        w = weather
        self.weather = w
        self.cumulus = next((layer for layer in w.layers if layer.is_cumulus), None)
        self.blue = self.cumulus is None
        # None on a blue day, and without the ground (a problem of the weather's, said).
        self.base_agl_m = None if self.blue or w.ground_m is None else self.cumulus.base_m - w.ground_m
        self.espy_agl_m = espy_base_agl_m(w.ground_m, w.air)
        self.rain = w.rain > RAIN_OFF + EPS  # as the thermals take it (engine/shade.py)
        self.storm = any(layer.kind == "cumulonimbus" for layer in w.layers)
        self.thermal_rate_ms = w.thermal_rate_ms if w.thermal_rate_ms > 0.0 else None
        self.wind_low = wind_at(w.ground_m, w.wind_layers)
        self.wind_base = wind_at(self.cumulus.base_m if self.cumulus else None, w.wind_layers)

    def issues(self):
        """What to change in X-Plane's weather to meet the first conditions; empty if it does."""
        w = self.weather
        out = []
        if w.problems:
            out.append("could not read " + ", ".join(w.problems) + ": check the weather window")
        if self.rain:
            out.append(f"rain {w.rain * 100:.0f}%: set none (thermals stop above {RAIN_OFF * 100:.0f}%)")
        if self.storm:
            out.append("cumulonimbus: leave storms out for now")
        if self.blue:
            trace = next((layer for layer in w.thin if layer.is_cumulus), None)
            if trace is not None:
                out.append(f"cumulus cover {trace.cover * 100:.0f}%: set at least {COVER_RANGE[0] * 100:.0f}%")
            else:
                out.append("no cumulus layer: set one")
        else:
            cover = self.cumulus.cover
            if cover < COVER_RANGE[0] - EPS:
                out.append(f"cumulus cover {cover * 100:.0f}%: set at least {COVER_RANGE[0] * 100:.0f}%")
            elif cover > COVER_RANGE[1] + EPS:
                out.append(f"cumulus cover {cover * 100:.0f}%: set at most {COVER_RANGE[1] * 100:.0f}% "
                           f"so single clouds stand apart")
            if self.base_agl_m is not None and not BASE_RANGE_M[0] <= self.base_agl_m <= BASE_RANGE_M[1]:
                out.append(f"cumulus base {self.base_agl_m:.0f} m above the ground: set it "
                           f"{BASE_RANGE_M[0]:.0f}-{BASE_RANGE_M[1]:.0f} m above it")
        others = [layer for layer in w.layers if layer is not self.cumulus and layer.kind != "cumulonimbus"]
        if others:
            out.append(f"{len(others)} more cloud layer{'s' if len(others) > 1 else ''} "
                       f"({', '.join(layer.kind for layer in others)}): keep only the cumulus")
        return out

    def normal_issues(self):
        """What to change in X-Plane's weather for a normal flight, where XP-Gliding draws its own
        clouds; empty if it fits. Other cloud layers fit: they only take some sun away."""
        w = self.weather
        out = []
        if w.problems:
            out.append("could not read " + ", ".join(w.problems) + ": check the weather window")
        if self.rain:
            out.append(f"rain {w.rain * 100:.0f}%: set none (thermals stop above {RAIN_OFF * 100:.0f}%)")
        if not self.blue:
            out.append("leave out X-Plane's cumulus (they mark no thermal)")
        return out

    def describe(self):
        """The day in a few words: the clouds, the wind and the thermal rate, as set."""
        w = self.weather
        parts = []
        if self.blue:
            espy = "" if self.espy_agl_m is None else f", condensation about {self.espy_agl_m:.0f} m above the ground"
            parts.append("No cumulus layer: a blue day" + espy)
        else:
            c = self.cumulus
            over = "" if self.base_agl_m is None else f" ({self.base_agl_m:.0f} m above the ground)"
            parts.append(f"Cumulus {c.cover * 100:.0f}%, base {c.base_m / FT:.0f} ft MSL{over}, "
                         f"tops {c.top_m / FT:.0f} ft")
        for layer in w.layers:
            if layer is not self.cumulus:
                parts.append(f"{layer.kind} {layer.cover * 100:.0f}% at {layer.base_m / FT:.0f} ft")
        for layer in w.thin:
            parts.append(f"a trace of {layer.kind} ({layer.cover * 100:.0f}%) at {layer.base_m / FT:.0f} ft")
        wind = self.wind_base or self.wind_low
        if not w.winds_read:
            parts.append("wind not read")
        elif wind is None or wind[0] < 1.0:
            parts.append("calm")
        else:
            where = "at the base" if self.wind_base else "low"
            parts.append(f"wind {wind[0]:.0f} kt from {wind[1]:03.0f} {where}")
        if self.thermal_rate_ms is None:
            parts.append("thermal rate not set: XP-Gliding chooses")
        else:
            parts.append(f"thermal rate {self.thermal_rate_ms / FPM:.0f} ft/min")
        if self.rain:
            parts.append(f"rain {w.rain * 100:.0f}%")
        elif w.rain > EPS:
            parts.append(f"light rain {w.rain * 100:.0f}%")
        if w.problems:
            parts.append("not read: " + ", ".join(w.problems))
        ground = "not read" if w.ground_m is None else f"{w.ground_m:.0f} m"
        return "; ".join(parts) + f" (ground {ground})"

    def brief(self):
        """The day for the menu, in under 80 characters (an X-Plane menu item does not wrap):
        the cumulus or the blue, the wind, the rate. The whole of it is `describe`'s, in the log."""
        w = self.weather
        if self.blue:
            parts = ["Blue day" if self.espy_agl_m is None
                     else f"Blue day, condensation {self.espy_agl_m:.0f} m AGL"]
        elif self.base_agl_m is None:
            parts = [f"Cumulus {self.cumulus.cover * 100:.0f}%, base not known: ground not read"]
        else:
            parts = [f"Cumulus {self.cumulus.cover * 100:.0f}%, base {self.base_agl_m:.0f} m AGL"]
        others = sum(1 for layer in w.layers if layer is not self.cumulus)
        if others:
            parts.append(f"{others} more layer{'s' if others > 1 else ''}")
        wind = self.wind_base or self.wind_low
        if not w.winds_read:
            parts.append("wind not read")
        elif wind is None or wind[0] < 1.0:
            parts.append("calm")
        else:
            parts.append(f"wind {wind[0]:.0f} kt from {wind[1]:03.0f}")
        parts.append("rate not set" if self.thermal_rate_ms is None
                     else f"rate {self.thermal_rate_ms / FPM:.0f} ft/min")
        if w.rain > EPS:
            parts.append(f"rain {w.rain * 100:.0f}%")
        return "; ".join(parts)


def espy_base_agl_m(ground_m, air):
    """Where a parcel from the ground would condense, m above it (Espy's rule), None without data.
    Only temperatures and dew points carry X-Plane's -100 for no data; heights must be numbers."""
    heights, temps, dews = air
    usable = [(h, t, d) for h, t, d in zip(heights, temps, dews) if finite(h, t, d)]
    heights = [h for h, _, _ in usable]
    th, tv = known_layers(heights, [t for _, t, _ in usable])
    dh, dv = known_layers(heights, [d for _, _, d in usable])
    if len(tv) < 2 or len(dv) < 2 or not finite(ground_m):
        return None
    return cloud_base_above_ground_m(at_height(ground_m, th, tv), at_height(ground_m, dh, dv))


def wind_at(height_m, layers):
    """(speed kt, from deg) at a height, from the valid layers in use as `Weather.wind_layers`
    gives them, [(m MSL, kt, from deg)] ascending: the lowest layer's below it and the highest's
    above. None without a height or a layer. Between two layers the wind is interpolated as a
    vector, east and north, as the drift will use it: two opposite winds of 15 kt give a calm
    halfway, not a crosswind, and 350 deg to 10 deg passes through north. A height not a number
    is no height: it once read as the highest layer's wind."""
    if not finite(height_m) or not layers:
        return None
    if height_m <= layers[0][0]:
        return layers[0][1], layers[0][2]
    for (h0, k0, d0), (h1, k1, d1) in zip(layers, layers[1:]):
        if height_m <= h1:
            f = (height_m - h0) / (h1 - h0) if h1 > h0 else 0.0
            a0, a1 = math.radians(d0), math.radians(d1)
            east = (1.0 - f) * k0 * math.sin(a0) + f * k1 * math.sin(a1)
            north = (1.0 - f) * k0 * math.cos(a0) + f * k1 * math.cos(a1)
            speed = math.hypot(east, north)
            direction = math.degrees(math.atan2(east, north)) % 360.0 if speed > 1e-9 else d0
            return speed, direction
    return layers[-1][1], layers[-1][2]


# --- Stage 2: the sky laid out in the weather ---------------------------------------------------

# The three levels of difficulty (spec: Difficulty). The weather sets the envelope; a level lays the
# sky out in it with knobs the engine has: the thermals' width (a sky profile and the stretch of the
# thermals under X-Plane's clouds), the strength when the pilot set no thermal rate, the good and bad
# areas, the sharper edges. First guesses, to fly.
LEVELS = ("low", "medium", "high")
LEVEL_KNOBS = {
    # sky profile, stretch, w* at zi 2000 m with no rate set, areas, sharper edges
    "low": ("wide_carriers", 2.5, 3.5, False, False),
    "medium": ("medium_carriers", 2.0, 3.0, True, False),
    # Not the narrow sky "as the paper": it keeps every thermal without a cloud, so it is dense
    # (6607 alive within 10 km at zi 1100 m, seen 2026-11-29), where high is to be sparse.
    "high": ("medium_carriers", 1.5, 2.5, True, True),
}
# The stretch: how much wider than Allen's a thermal under one of X-Plane's clouds is, its core
# kept (`field.SkyProfile`, `updraft.stretch_core`). Wider in X-Plane's sky than in the other mode's
# skies (Juan Luis, 2026-12-03): under a low base on medium at 1.5 a circle 50 m off the core no
# longer climbed, and he never got up. At a base 1300 m above the ground an ASK 21 centred in a
# small thermal low down climbed about the same at any of these widths, but still climbed 30 m off
# centre at 1.5, 70 m at 2.0 and 105 m at 2.5 (measured with the thermals stretched shape and
# all, before 2026-12-08). Fewer of them under a cloud keep the ground they cover, and the
# sink between, about as before (`cloudmap.LEVEL_SPOTS`).
WSTAR_RANGE = (1.5, 5.0)  # weaker is not flown by a trainer; stronger is not what a pilot meant
ZI_REF_M = 2000.0
CORE_AT = 0.5  # the pilot's rate is the core of a mature thermal halfway up to the base


class SkyPlan:
    """How X-Plane's sky lays its thermals out for a day read from the weather and a level.

    - **Top:** the cumulus layer's base, or on a blue day Espy's condensation level, is where the
      clouds' base is in the engine (the sky's `cloud_base_zzi`), so zi = base / that. The adapter
      keeps the base within the heights the engine flies (`day.BASE_MIN_M`-`BASE_MAX_M`) and says
      when it had to.
    - **Strength:** a thermal rate set (above 0) is taken as the climb of the air in the core of a
      mature thermal halfway up to the base, the rate X-Plane's own thermals would have: w* is the
      rate over what Allen's profile gives there per unit w* (0.93 at zi 2000 m). With none, the level's w* at zi 2000 m, as w* grows with zi^(1/3)
      for the same sun. Both within `WSTAR_RANGE`. The daily cycle and the shade of X-Plane's
      clouds and rain act on it after, as in the other mode.
    - **Layout:** the level's sky profile and stretch, areas and edges.
    Pure: the adapter reads the weather and gives the day.
    """

    def __init__(self, day, level):
        if level not in LEVEL_KNOBS:
            level = "medium"
        self.day = day
        self.level = level
        self.sky, self.stretch, self.wstar_ref, self.areas, self.edges = LEVEL_KNOBS[level]
        self.rate_ms = day.thermal_rate_ms

    @property
    def base_msl_m(self):
        """The cumulus base, m MSL; None on a blue day (the base is then Espy's, over the ground)."""
        return None if self.day.blue else self.day.cumulus.base_m

    def core_per_wstar(self, zi_m):
        """The lift in the core of a thermal of median strength, halfway up to the base, per unit
        w* (no sink of the air around it): what the pilot's rate is compared with."""
        z = CORE_AT * sky_named(self.sky).cloud_base_zzi * zi_m
        return updraft.updraft_velocity(0.0, z, zi_m, 1.0)

    def wstar_for(self, zi_m):
        """w* (m/s), the day's peak, for a sky of depth zi_m (m)."""
        core = self.core_per_wstar(zi_m)
        if self.rate_ms is not None and core > 0.0:
            wstar = self.rate_ms / core
        else:
            wstar = self.wstar_ref * (max(zi_m, 1.0) / ZI_REF_M) ** (1.0 / 3.0)
        return min(max(wstar, WSTAR_RANGE[0]), WSTAR_RANGE[1])

    def describe(self, base_agl_m, zi_m, core_ms=None):
        """One line for the menu: the level, the top and the strength. core_ms: the core a pilot
        meets, measured on the field (`overview.typical_core`); None: the plan's, at the day's peak."""
        wstar_ms = self.wstar_for(zi_m)
        if core_ms is None:
            core_ms = wstar_ms * self.core_per_wstar(zi_m)
        top = "no top yet" if base_agl_m is None else f"thermals up to the base, {base_agl_m:.0f} m above the ground"
        why = "the pilot's rate" if self.rate_ms is not None else f"chosen for {self.level}"
        return (f"X-Plane's sky, {self.level}: {top}; cores near {core_ms:.1f} m/s "
                f"(w* {wstar_ms:.1f}, {why})")

    def brief(self, base_agl_m, zi_m, xplane_base_agl_m=None, core_ms=None):
        """The plan for the menu, short: the top and the cores. With the base held inside what the
        engine flies (xplane_base_agl_m given), X-Plane's own base in brackets. core_ms as in
        `describe`."""
        if core_ms is None:
            core_ms = self.wstar_for(zi_m) * self.core_per_wstar(zi_m)
        if base_agl_m is None:
            top = "no top yet"
        elif xplane_base_agl_m is not None:
            top = f"thermals up to {base_agl_m:.0f} m (base {xplane_base_agl_m:.0f} m)"
        else:
            top = "thermals up to the base"
        return f"{self.level.capitalize()}: {top}, cores near {core_ms:.1f} m/s"
