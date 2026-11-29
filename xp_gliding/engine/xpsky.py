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
  above the ground, no rain and no cumulonimbus.

The text is plain ASCII, since X-Plane's menus may not draw other characters. Pure Python: no `xp`.
"""

from .day import at_height, cloud_base_above_ground_m, known_layers
from .shade import RAIN_OFF

FT = 0.3048
FPM = FT / 60.0  # m/s in one ft/min
MIN_COVER = 0.02  # a layer with less is no layer: X-Plane keeps unused layers at 0 cover
CUMULUS_TYPES = (1.5, 2.5)
COVER_RANGE = (0.10, 0.60)
BASE_RANGE_M = (500.0, 3500.0)  # above the ground
KINDS = ((0.5, "cirrus"), (1.5, "stratus"), (2.5, "cumulus"), (99.0, "cumulonimbus"))


def kind_name(cloud_type):
    """X-Plane's blended type as a word: 0 cirrus, 1 stratus, 2 cumulus, 3 cumulonimbus."""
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


class Weather:
    """What X-Plane's weather says at the aircraft, as the adapter reads it.

    ground_m: the ground under the aircraft (m MSL). clouds: (types, covers, bases, tops) of the
    three layers, bases and tops m MSL. air: (heights m MSL, temperatures C, dew points C) of the
    13 layers, -100 for no data. winds: (heights m MSL, speeds kt, from deg) of the 13 layers, a
    negative speed for a layer not in use. rain 0-1. thermal_rate_ms: the pilot's setting (m/s).
    """

    def __init__(self, ground_m, clouds, air, winds, rain=0.0, thermal_rate_ms=0.0):
        self.ground_m = ground_m
        self.layers = [Layer(t, c, b, top) for t, c, b, top in zip(*clouds) if c >= MIN_COVER]
        self.layers.sort(key=lambda layer: layer.base_m)
        self.air = air
        self.winds = winds
        self.rain = rain
        self.thermal_rate_ms = thermal_rate_ms


class Day:
    """The day read from the weather: what the thermals of X-Plane's sky will be built from."""

    def __init__(self, weather):
        w = weather
        self.weather = w
        self.cumulus = next((layer for layer in w.layers if layer.is_cumulus), None)
        self.blue = self.cumulus is None
        self.base_agl_m = None if self.blue else self.cumulus.base_m - w.ground_m
        self.espy_agl_m = espy_base_agl_m(w.ground_m, w.air)
        self.rain = w.rain >= RAIN_OFF
        self.storm = any(layer.kind == "cumulonimbus" for layer in w.layers)
        self.thermal_rate_ms = w.thermal_rate_ms if w.thermal_rate_ms > 0.0 else None
        self.wind_low = wind_at(w.ground_m, w.winds)
        self.wind_base = wind_at(self.cumulus.base_m if self.cumulus else None, w.winds)

    def issues(self):
        """What to change in X-Plane's weather to meet the first conditions; empty if it does."""
        out = []
        if self.rain:
            out.append("rain: set none")
        if self.storm:
            out.append("cumulonimbus: leave storms out for now")
        if self.blue:
            out.append("no cumulus layer: set one")
        else:
            cover = self.cumulus.cover
            if cover < COVER_RANGE[0]:
                out.append(f"cumulus cover {cover * 100:.0f}%: set at least {COVER_RANGE[0] * 100:.0f}%")
            elif cover > COVER_RANGE[1]:
                out.append(f"cumulus cover {cover * 100:.0f}%: set at most {COVER_RANGE[1] * 100:.0f}% "
                           f"so single clouds stand apart")
            if not BASE_RANGE_M[0] <= self.base_agl_m <= BASE_RANGE_M[1]:
                out.append(f"cumulus base {self.base_agl_m:.0f} m above the ground: set it "
                           f"{BASE_RANGE_M[0]:.0f}-{BASE_RANGE_M[1]:.0f} m above it")
        others = [layer for layer in self.weather.layers
                  if layer is not self.cumulus and layer.kind != "cumulonimbus"]
        if others:
            out.append(f"{len(others)} more cloud layer{'s' if len(others) > 1 else ''} "
                       f"({', '.join(layer.kind for layer in others)}): keep only the cumulus")
        return out

    def describe(self):
        """The day in a few words: the clouds, the wind and the thermal rate, as set."""
        g = self.weather.ground_m
        parts = []
        if self.blue:
            espy = "" if self.espy_agl_m is None else f", condensation about {self.espy_agl_m:.0f} m above the ground"
            parts.append("No cumulus layer: a blue day" + espy)
        else:
            c = self.cumulus
            parts.append(f"Cumulus {c.cover * 100:.0f}%, base {c.base_m / FT:.0f} ft MSL "
                         f"({self.base_agl_m:.0f} m above the ground), tops {c.top_m / FT:.0f} ft")
        for layer in self.weather.layers:
            if layer is not self.cumulus:
                parts.append(f"{layer.kind} {layer.cover * 100:.0f}% at {layer.base_m / FT:.0f} ft")
        wind = self.wind_base or self.wind_low
        if wind is None or wind[0] < 1.0:
            parts.append("calm")
        else:
            where = "at the base" if self.wind_base else "low"
            parts.append(f"wind {wind[0]:.0f} kt from {wind[1]:03.0f} {where}")
        if self.thermal_rate_ms is None:
            parts.append("thermal rate not set: XP-Gliding chooses")
        else:
            parts.append(f"thermal rate {self.thermal_rate_ms / FPM:.0f} ft/min")
        if self.rain:
            parts.append(f"rain {self.weather.rain * 100:.0f}%")
        return "; ".join(parts) + f" (ground {g:.0f} m)"


def espy_base_agl_m(ground_m, air):
    """Where a parcel from the ground would condense, m above it (Espy's rule), None without data."""
    heights, temps, dews = air
    th, tv = known_layers(heights, temps)
    dh, dv = known_layers(heights, dews)
    if len(tv) < 2 or len(dv) < 2:
        return None
    return cloud_base_above_ground_m(at_height(ground_m, th, tv), at_height(ground_m, dh, dv))


def wind_at(height_m, winds):
    """(speed kt, from deg) at a height, from the layers in use (speed >= 0); the lowest layer's
    below it and the highest's above. None without a height or a layer in use."""
    if height_m is None:
        return None
    layers = sorted((h, kt, d) for h, kt, d in zip(*winds) if kt >= 0.0)
    if not layers:
        return None
    if height_m <= layers[0][0]:
        return layers[0][1], layers[0][2]
    for (h0, k0, d0), (h1, k1, d1) in zip(layers, layers[1:]):
        if height_m <= h1:
            f = (height_m - h0) / (h1 - h0) if h1 > h0 else 0.0
            turn = (d1 - d0 + 180.0) % 360.0 - 180.0  # the short way round
            return k0 + f * (k1 - k0), (d0 + f * turn) % 360.0
    return layers[-1][1], layers[-1][2]
