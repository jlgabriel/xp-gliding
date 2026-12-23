"""Deterministic field of thermals with a life cycle.

Determinism: the same (seed, day, place, time) gives the same thermals on every
machine, whatever the player's path, the order tiles were loaded in, or where
the local frame's origin is. To get that, thermals are generated per *tile* of
a global lat/lon grid and per *time slot*, each (tile, slot) pair with its own
random stream keyed by (seed, day, tile, slot). Positions are stored as
lat/lon and converted to the current local frame only for lookup.

Time t is seconds since 00:00 UTC of `day`, and `day` is any integer that identifies
the date, e.g. days since 2000-01-01. The adapter passes the local date with
`sky_time`, so t runs past 24 h (or starts below 0) rather than wrap at zulu midnight
in the middle of a local day.

Births are a Poisson process in space and time: in each slot of length
`lifetime_max_s`, a tile gets Poisson(density * area * slot / mean lifetime)
thermals, each born at a uniform time in the slot and living a uniform time
between `lifetime_min_s` and `lifetime_max_s` (Allen 2006: updrafts last 5 to
30 min). A thermal alive at t was therefore born in slot floor(t / slot) or
the one before, and on average `density` thermals per unit area are alive at
any time.

The density follows the day's depth as Allen's does (Eq. 20: N = 0.6 / (zi r2), with r2 in
proportion to zi, so N goes as 1 / zi^2): a deeper day has wider thermals farther apart, and
the share of the sky they cover, and with it the sink between them, stays the same. It is
anchored to the sky as tuned and flown, 4.5 per km2 at zi = 2000 m, which is Allen's for
zi = 1400 m (`thermal_density_per_km2`). So the number of thermals, and where each is, depend
on zi: the same seed and date give another sky at another depth (Juan Luis, 2026-11-09).

Life cycle (the original plugin author's TODO): a thermal
starts narrow and weak, grows to full width and strength, and fades out. The
envelope scales the thermal's radius and its whole perturbation of the
environment smoothly from zero, so no thermal ever appears or disappears
abruptly. The shape constants are a
first guess to be tuned by flying.

Lift is the environment sink plus the sum of each nearby thermal's
perturbation from it. Allen uses only the nearest updraft, which jumps when
two thermals' regions overlap; superposition is continuous and lets nearby
thermals merge into a stronger one, which real thermals do.

Sky profiles. `SkyProfile` shapes the sky without moving anything in it: the same random
stream draws the same thermals in the same places, then the thermals that carry a cloud
can be stretched and the others thinned out and weakened. The default changes nothing.
See `SkyProfile` for what the numbers mean.

The wind carries the whole sky from outside (`wind.py`): this module is in the air's frame.
The lean is from outside too: the field is the sky at the clouds' base, and whoever asks at a
height shifts the point by `wind.Lean` first.

The sun (`sun.py`): with `FieldConfig.sun_min_deg` set, a thermal is born only while the sun is
that high at its place and birth, and the environment sink fades with the share of thermals alive
(`ThermalField.sink_share`). The strength of the moment is the caller's w* (`daycycle.py`).

The depth of the moment (`FieldConfig.depth_cycle`, part of the daily cycle, off by default): a
thermal is as deep as the day was at its birth, `Thermal.depth` of the field's zi, which
`daycycle.DayCycle.depth_share` gives. Its whole profile is Allen's for that zi: a morning thermal
is low and narrow, and keeps the depth it was born with for life, so its cloud keeps one base and
the bases rise through the day as later thermals are born deeper. The sink between thermals is
Allen's for the zi of the moment at the glider (`ThermalField.depth_share`). The number of
thermals stays the one drawn for the field's zi: a morning sky holds as many as the afternoon's,
narrower, so less of it rises and less sinks.

Good and bad areas (`FieldConfig.areas`, `areas.py`): a smooth map over tens of kilometres, from
the seed and the date, raises the number of thermals a tile draws and their strength in good areas,
and lowers both in bad ones; the sky as a whole keeps as many. Off in a `FieldConfig` by default, so
the tools and tests that give none get the sky as before.

Streets (`FieldConfig.streets`, `streets.py`): with a firm wind the thermals are born closer to lines
along it, from the plan in force at their birth, and the air sinks more between the lines. A new
plan is for births to come: `update` draws those again, a few tiles a frame, and leaves the thermals
already born as they are. None, or a plan with no strength, is the sky without them, bit for bit.

Sunny slopes (`FieldConfig.slopes`, `slopes.py`): in the hills some of the random field's thermals
give way to others born one after another from fixed places on the slopes in the sun. Which give way,
and which are born, is settled at each birth and not before (`update`), since where a birth is over
the ground depends on the wind until then. None, or flat ground, is the sky without them, bit for bit.

A hotspot flight (`ThermalField` with `hotspots`, `hotspots.py`): thermals only where a file of
hotspots says they start, and no random field. Those are placed on the ground and carried into
the air's frame by `air_at`, so the field asks `ground_at` where the glider is over the ground.

X-Plane's sky with its cloud map (`ThermalField` with `spots`, `cloudmap.py`): the random field
stays, usually with its cloud carriers left out (`SkyProfile.carrier_keep`) over the ground the map
covers, and the cloud spots' thermals come on top, under X-Plane's clouds; the sink between thermals
counts both, as over the map (beyond it, where the carriers are back, it is a little weak). Cloud
spots get the water's `accept` as the field's own thermals do.

Not modeled yet: what the ground is made of. Ground where no
thermal is born (the adapter: water) is excluded with an optional `accept(lat, lon, birth)`
predicate, which never shifts the random stream; nor does the sun.
"""

import math
import time

from . import sun, updraft
from .areas import MEAN_FLUX as AREAS_MEAN_FLUX, Areas
from .daycycle import DayCycle
from .geo import radii_of_curvature
from .rng import SplitMix64, hash_key
from .streets import WAVE_SHARE

# Life-cycle envelope, as fractions of the thermal's lifetime (tune by flying).
RISE_FRACTION = 0.2  # strength 0 -> 1
DECAY_FRACTION = 0.3  # strength 1 -> 0 at the end
WIDEN_FRACTION = 0.4  # radius gain RADIUS_START -> 1
RADIUS_START = 0.6

# Sharper thermal edges (first guesses to judge by flying, with the kick in
# engine/injection.py): a sink ring around every thermal, from r2 out to (1 + EDGE_RING_WIDTH) r2
# and deepest halfway across at EDGE_RING times its mean updraft, and the sink between thermals
# times EDGE_SINK_GAIN. Both depart from Allen's conservation of mass, whose ring is weak and only
# high up, and whose sink between thermals is -0.14 m/s in the wide sky (at z/zi 0.4,
# w* 3). The ring was 0.5 and r2 wide until Juan Luis felt it pull down too long and too far
# out on leaving a thermal (2026-11-12), and 0.3 until it competed with a narrow thermal's lift
# for a glider circling wide in it, on his hand flights the same day (0.2 is his).
EDGE_RING = 0.2
EDGE_RING_WIDTH = 0.5
EDGE_SINK_GAIN = 2.0

# Clamp the per-thermal gains so a lognormal tail cannot make giants.
WGAIN_RANGE = (0.3, 2.5)
RGAIN_RANGE = (0.5, 2.0)

# Which thermals carry a cloud, from their drawn numbers: the largest mass flux, and a life
# long enough for a cloud to form and fade. `clouds.CloudParams` defaults
# to these.
CARRIER_MIN_FLUX = 2.0
CARRIER_MIN_LIFE_S = 720.0

# Allen's mean updraft dies here (Eq. 11), which is where clouds have their base by default.
LIFT_TOP_ZZI = 1.0 / 1.1

BLUE_STREAM = 1  # last part of the key of the second random stream, for thinning
CARRIER_STREAM = 2  # and of the third, for leaving carriers out (`SkyProfile.carrier_keep`)
STREET_STREAM = 3  # and of the fourth, for how close to its street each thermal keeps

HOTSPOT_KEY = "hotspot"  # first part of a loaded hotspot's key, beside the tiles' (i, j, slot)
SPOT_KEY = "cloudspot"  # and of a cloud spot's (`cloudmap.py`)
SLOPE_KEY = "slope"  # and of a tile of ground's, whose sources' thermals it holds (`slopes.py`)
INHERIT_KEY = ("inherited",)  # an earlier cloud map's thermals still alive (`ThermalField.inherit`)
LOAD_AHEAD_S = 120.0  # the next slot's tiles are loaded from this long before it (`ThermalField.update`)
HOTSPOT_MARGIN_M = 500.0 # a hotspot's thermals start within 250 m of it (`hotspots.RADIUS_M`)

# The most of the ground the thermals are taken to cover in the sink between them (Eq. 21), which
# grows as 1 / (1 - share) and has no answer at all of it. A random sky stays far below (0.01-0.15);
# X-Plane's cloud spots under a closed layer on low reach about 0.5 (`cloudmap.spot_keep`). A file
# of hotspots packed close under a high base could pass it: there the sink stays as at this share.
MAX_SINK_FRAC = 0.5

# The least a cloud's base stands over the ground under its drift (`clouds.cloud_base_m`), first
# guess: over high ground the clouds, and the layer with them, are raised to it.
BASE_MARGIN_M = 300.0



def sky_time(zulu_s, local_s, lon_deg=None):
    """t for the local date: zulu time, not wrapped at zulu midnight.

    A day's sky is keyed by its local date, which changes at local midnight. Zulu time
    wraps elsewhere, 17:00 local at Hobbs, and every thermal would change at once.

    The two clocks give the time zone only to a whole day: UTC+13 reads as UTC-11. Taken as
    the offset nearest the sun's at lon_deg (4 minutes a degree), New Zealand's summer +13 is
    +13; with no longitude, the one within 12 hours of zulu. The offset is rounded to the second
    first: X-Plane's clocks are single precision, so at exactly UTC+12 their difference falls
    either side of 12 hours from frame to frame, and t would jump a day back and forth.
    Not-a-number clocks give not-a-number t, for the adapter's check of the frame to catch.
    """
    offset = local_s - zulu_s
    if not math.isfinite(offset):
        return math.nan
    offset = float(round(offset))
    solar = lon_deg * 240.0 if lon_deg is not None and math.isfinite(lon_deg) else 0.0
    offset -= 86400.0 * math.floor((offset - solar + 43200.0) / 86400.0)
    return local_s - offset


def height_over_floor(z, ground_m, floor_m, span_m):
    """The height Allen's profile is read at, for a point z metres over ground_m (m MSL), in a
    layer whose height starts at floor_m (m MSL) and whose clouds' base is span_m over it.

    Over ground at or above the floor, z from the floor: over a hill the lift is read higher up
    and ends where it does on the flat. In a valley under the floor, the column from the valley's
    ground up to the base is read as the floor's up to the base, drawn out over the extra depth:
    the lift rises from the ground under it, and at the base it is what it is on the flat. Until
    2026-12-08 the height there was held at 100 m from 100 m over the valley's ground up to 100 m
    over the floor, a band as deep as the valley in which the lift did not change (Neon's audit of
    the thermals, finding T6). With no floor, or no ground, it is z.
    """
    if floor_m is None or ground_m is None:
        return z
    rise = ground_m - floor_m
    if rise >= 0.0:
        return z + rise
    if span_m <= 0.0:
        return z
    return z * span_m / (span_m - rise)


def height_in_thermal(thermal, z, ground_m, span_m):
    """The height a thermal's profile is read at, for a point z metres over ground_m (m MSL).

    Allen's z is over flat ground, and the lift has to end where its cloud is, whatever the
    ground under the glider is doing. So a thermal with a `floor_m` measures z from there
    (`height_over_floor`). The adapter sets it so that the cloud's base is at the sky's
    `cloud_base_zzi` of the thermal's zi, span_m over the floor (`ThermalField.thermal_height`
    works it out): over any ground the lift at a cloud's base is what it is on the flat.
    """
    return height_over_floor(z, ground_m, thermal.floor_m, span_m)


def smoothstep(x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x * x * (3.0 - 2.0 * x)


def life_envelope(tau):
    """Strength and radius factors at life fraction tau in [0, 1]; (0, 0) outside."""
    if tau < 0.0 or tau >= 1.0:
        return 0.0, 0.0
    strength = smoothstep(tau / RISE_FRACTION) * smoothstep((1.0 - tau) / DECAY_FRACTION)
    radius = RADIUS_START + (1.0 - RADIUS_START) * smoothstep(tau / WIDEN_FRACTION)
    return strength, radius


def envelope_flux(tau):
    """strength * radius^2 at life fraction tau: a thermal's mass flux relative to full size."""
    s, rf = life_envelope(tau)
    return s * rf * rf


def _mean_life_flux(steps=2000):
    """Life-average of `envelope_flux`."""
    return sum(envelope_flux((k + 0.5) / steps) for k in range(steps)) / steps


MEAN_LIFE_FLUX = _mean_life_flux()


def is_carrier(wgain, rgain, life_s):
    """Does a thermal with these drawn numbers carry a cloud?"""
    return wgain * rgain * rgain >= CARRIER_MIN_FLUX and life_s >= CARRIER_MIN_LIFE_S


class SkyProfile:
    """How a sky differs from the one the random stream draws. Defaults: not at all.

    Deviations from Allen's model, so they stay on record:
    - `carrier_stretch` widens a thermal that carries a cloud by this factor: its outer radius
      r2, keeping Allen's core radius r1, with the peak that lifts as much air as the thermal
      stretched shape and all (`updraft.stretch_core`). Raising `rgain` instead would follow his
      Eq. 13, where the core ratio grows with r2, so a wide thermal has a lower peak and a flat
      top with a steep edge. Stretched shape and all (up to 2026-12-08), it had that flat top too:
      240-300 m across at 2 and 2.5, where a pilot circling off the core could not tell which way
      it was (Neon's audit, 2026-12-07). The idea is a wider thermal whose core still shows.
    - `carrier_gain` multiplies its strength. The stretch raises the peak, so 1.0 is enough.
    - `blue_keep` is the share of the other thermals that exist at all. They are blue, with
      no cloud to mark them, and at Allen's density they hold most of the good air, so they
      pull a pilot away from the clouds. The density of `FieldConfig` stays the number drawn.
    - `blue_gain` and `blue_stretch` make those that remain weaker and narrower.
    - `carrier_keep` is the share of the thermals that carry a cloud that exist at all. 0 in
      X-Plane's sky with its cloud map: its clouds are X-Plane's, and a thermal of ours that would
      carry one would mark nothing (`cloudmap.py` puts those under X-Plane's clouds instead).
    - `cloud_base_zzi` is the height of the clouds' base, as z/zi. It changes no lift. At the
      default the base is where Allen's lift reaches zero, so no glider can ever get there:
      climbs end about 400 m below it. A lower base is where a typical thermal runs out.

    The environment sink follows from all this by conservation of mass (`mean_flux_gain`),
    so it is an outcome and not a parameter.
    """

    __slots__ = ("carrier_stretch", "carrier_gain", "blue_keep", "blue_gain", "blue_stretch",
                 "cloud_base_zzi", "carrier_keep")

    def __init__(self, carrier_stretch=1.0, carrier_gain=1.0, blue_keep=1.0, blue_gain=1.0,
                 blue_stretch=1.0, cloud_base_zzi=LIFT_TOP_ZZI, carrier_keep=1.0):
        self.carrier_stretch = float(carrier_stretch)
        self.carrier_gain = float(carrier_gain)
        self.blue_keep = float(blue_keep)
        self.blue_gain = float(blue_gain)
        self.blue_stretch = float(blue_stretch)
        # A width of 0, below or not a number divides by zero or breaks the field's reach
        # (Gemini's audit, 2026-12-05): said at once, not in the first lift asked.
        for name in ("carrier_stretch", "blue_stretch"):
            v = getattr(self, name)
            if not (math.isfinite(v) and v > 0.0):
                raise ValueError(f"SkyProfile {name} must be finite and above 0, not {v}")
        self.cloud_base_zzi = float(cloud_base_zzi)
        self.carrier_keep = float(carrier_keep)

    def without_carriers(self):
        """The same sky with none of the thermals that would carry a cloud."""
        return SkyProfile(self.carrier_stretch, self.carrier_gain, self.blue_keep, self.blue_gain,
                          self.blue_stretch, self.cloud_base_zzi, carrier_keep=0.0)

    def with_carrier_stretch(self, stretch):
        """The same sky with the thermals that carry a cloud widened by `stretch` instead."""
        return SkyProfile(stretch, self.carrier_gain, self.blue_keep, self.blue_gain,
                          self.blue_stretch, self.cloud_base_zzi, self.carrier_keep)

    def with_blue_stretch(self, stretch):
        """The same sky with the thermals that carry no cloud widened by `stretch` instead, and
        fewer of them, by the square of the change, so that they lift as much air as before and
        the sink between thermals stays (`mean_flux_gain`)."""
        stretch = float(stretch)
        ok = math.isfinite(stretch) and stretch > 0.0  # else refused by SkyProfile, said at once
        keep = min(1.0, self.blue_keep * (self.blue_stretch / stretch) ** 2) if ok else self.blue_keep
        return SkyProfile(self.carrier_stretch, self.carrier_gain, keep, self.blue_gain,
                          stretch, self.cloud_base_zzi, self.carrier_keep)

    @property
    def max_stretch(self):
        return max(self.carrier_stretch, self.blue_stretch)


# The skies that can be chosen by name (`"sky"` in the plugin's config.json).
SKIES = {
    "default": SkyProfile(),
    # First guesses to judge by flying, measured offline and flown a little. The thermals with no
    # cloud are as wide as those under one, and fewer (`with_blue_stretch`: 15 % of the field's at
    # 0.75 wide becomes 2.1 % at 2.0 and 3.75 % at 1.5, the same air lifted, the same sink
    # between). At 0.75 a glider with 18 m of span (ASG29 at 549 kg, 40 deg, 100 km/h, a circle
    # about 110 m across) never climbed in one, whatever its strength: 2026-12-06, offline and in
    # X-Plane, lift at the glider about 0 in a 2.7 m/s one 700 m above the ground.
    "wide_carriers": SkyProfile(carrier_stretch=2.0, blue_keep=0.15, blue_gain=0.6, blue_stretch=0.75,
                                cloud_base_zzi=0.75).with_blue_stretch(2.0),
    "medium_carriers": SkyProfile(carrier_stretch=1.5, blue_keep=0.15, blue_gain=0.6, blue_stretch=0.75,
                                  cloud_base_zzi=0.75).with_blue_stretch(1.5),
}
SKY_NAMES = tuple(SKIES)  # in a fixed order, to say which one in a dataref


def sky_named(name):
    """The profile of that name; the default one for a name it does not know."""
    return SKIES.get(name, SKIES["default"])


def sky_index(name):
    """The place of that sky in SKY_NAMES; the default one's for a name it does not know."""
    return SKY_NAMES.index(name) if name in SKIES else SKY_NAMES.index("default")


# The depth the sky was tuned and flown at, and its density there: Allen's Eq. 20 at z/zi = 0.4
# for zi = 1400 m, the first choice, kept at 2000 m when that became the default.
ZI_TUNED_M = 2000.0
DENSITY_TUNED_PER_KM2 = updraft.allen_density_per_m2(1400.0) * 1e6


def thermal_density_per_km2(zi_m):
    """Thermals alive per km2 for a day zi_m deep (m): Allen's 1 / zi^2, through the tuned sky."""
    return DENSITY_TUNED_PER_KM2 * (ZI_TUNED_M / zi_m) ** 2


class FieldConfig:
    """Parameters of a thermal field. All defaults are first guesses to tune.

    zi_m is the day's depth the field is for, which sets its density; ask `lift_at` with the
    same zi. density_per_km2, if given, replaces that. With depth_cycle (and the sun on), zi_m
    is the afternoon's, and each thermal is as deep as the day was at its birth. With areas, the
    good and bad areas of `areas.py` for this seed and day (`areas` is then an `Areas`, else None).
    streets: a `streets.Streets`, shared by every field and catalogue of this sky; None: none.
    slopes: a `slopes.SunnySlopes`, shared by this sky's fields, for a day with no clouds of ours: its
    thermals can be too short for one; None: none. It needs the sun, and not the areas.
    """

    __slots__ = ("seed", "day", "tile_deg", "zi_m", "density_per_km2", "lifetime_min_s",
                 "lifetime_max_s", "wgain_sigma", "rgain_sigma", "range_m", "cell_m", "sky",
                 "sun_min_deg", "depth_cycle", "areas", "streets", "slopes")

    def __init__(self, seed=0, day=0, tile_deg=0.02, density_per_km2=None,
                 lifetime_min_s=300.0, lifetime_max_s=1800.0, wgain_sigma=0.3,
                 rgain_sigma=0.2, range_m=10000.0, cell_m=400.0, zi_m=ZI_TUNED_M, sky=None,
                 sun_min_deg=None, depth_cycle=False, areas=False, streets=None, slopes=None):
        self.seed = int(seed)
        # Days since 1 January (X-Plane's local date). With sun_min_deg it places the sun.
        self.day = int(day)
        self.tile_deg = float(tile_deg)
        self.zi_m = float(zi_m)
        if density_per_km2 is None:
            density_per_km2 = thermal_density_per_km2(self.zi_m)
        self.density_per_km2 = float(density_per_km2)
        self.lifetime_min_s = float(lifetime_min_s)
        self.lifetime_max_s = float(lifetime_max_s)
        self.wgain_sigma = float(wgain_sigma)
        self.rgain_sigma = float(rgain_sigma)
        self.range_m = float(range_m)
        self.cell_m = float(cell_m)
        self.sky = sky if sky is not None else SKIES["default"]
        # A thermal is born only with the sun at least this high (degrees); None: at any hour.
        self.sun_min_deg = None if sun_min_deg is None else float(sun_min_deg)
        # Each thermal as deep as the day at its birth (the daily cycle's depth). Only with the sun.
        self.depth_cycle = bool(depth_cycle) and self.sun_min_deg is not None
        # Good and bad areas: the thermals' number and strength vary over tens of km.
        self.areas = Areas(self.seed, self.day) if areas else None
        self.streets = streets
        if slopes is not None and areas:
            raise ValueError("no sunny slopes with good and bad areas")
        self.slopes = slopes

    def cycle(self):
        """The daily cycle of this sky (`daycycle.DayCycle`), or None with the sun off."""
        return None if self.sun_min_deg is None else DayCycle(self.day, onset_deg=self.sun_min_deg)

    @property
    def slot_s(self):
        return self.lifetime_max_s

    @property
    def mean_lifetime_s(self):
        return 0.5 * (self.lifetime_min_s + self.lifetime_max_s)


def carrier_flux_share(config):
    """Mean of `wgain * rgain^2` over the alive thermals, counting only those that carry a cloud.

    A lognormal's partial mean, times the share of alive thermals that live long enough:
    they are alive in proportion to their lifetime, which is uniform. The clamps on the
    gains are left out, as in the sink of the default sky; tests compare it with a large sample.
    """
    wvar, rvar = config.wgain_sigma ** 2, config.rgain_sigma ** 2
    mu = -0.5 * wvar - rvar  # of ln(wgain * rgain^2), whose variance is wvar + 4 rvar
    s2 = wvar + 4.0 * rvar
    partial = (math.exp(rvar)
               * 0.5 * math.erfc((math.log(CARRIER_MIN_FLUX) - mu - s2) / math.sqrt(2.0 * s2)))
    lo, hi = config.lifetime_min_s, config.lifetime_max_s
    long_enough = min(max(CARRIER_MIN_LIFE_S, lo), hi)
    return partial * (hi * hi - long_enough * long_enough) / (hi * hi - lo * lo)


def mean_flux_gain(config):
    """Mean of each drawn thermal's mass flux relative to a mean-size one (thinned ones are 0).

    It is what scales the environment sink: everything that goes up comes down around it.
    """
    sky = config.sky
    blue = sky.blue_keep * sky.blue_gain * sky.blue_stretch ** 2
    carrier = sky.carrier_gain * sky.carrier_stretch ** 2 * sky.carrier_keep
    return math.exp(config.rgain_sigma ** 2) * blue + carrier_flux_share(config) * (carrier - blue)


class Thermal:
    """One thermal. lat/lon/birth/death/gains are fixed; e/n follow the local frame.

    wgain and rgain are as drawn, which is what decides a cloud and its size. gain and
    stretch are what the sky's profile does to the lift (`SkyProfile`). floor_m, if set from
    outside, is where its height is measured from (`height_in_thermal`), m MSL. depth is its zi
    as a share of the field's: 1, or the day's at its birth with `FieldConfig.depth_cycle`.
    """

    __slots__ = ("lat", "lon", "birth", "death", "wgain", "rgain", "gain", "stretch", "e", "n",
                 "cell", "floor_m", "depth")

    def __init__(self, lat, lon, birth, death, wgain, rgain, gain=1.0, stretch=1.0, depth=1.0):
        self.lat = lat
        self.lon = lon
        self.birth = birth
        self.death = death
        self.wgain = wgain
        self.rgain = rgain
        self.gain = gain
        self.stretch = stretch
        self.e = 0.0
        self.n = 0.0
        self.cell = None
        self.floor_m = None
        self.depth = depth

    def zi(self, zi):
        """Its own zi (m) in a field made for zi."""
        return zi * self.depth

    def envelope(self, t):
        """Life-cycle (strength, radius) factors at time t; (0, 0) if not alive."""
        return life_envelope((t - self.birth) / (self.death - self.birth))


# Toward the poles a tile narrows with cos(lat), and covering the range would take ever more of
# them (over a million keys at 89.99 degrees). From this latitude on the count stays the one here,
# about five times the equator's, and the range covered east and west narrows instead.
TILE_REACH_MAX_LAT_DEG = 80.0


def tile_reach(range_m, tile_deg, lat):
    """How many tiles north and south (di) and east and west (dj) of the glider's cover range_m."""
    m, n = radii_of_curvature(lat)
    tile_h = math.radians(tile_deg) * m
    tile_w = math.radians(tile_deg) * n * math.cos(math.radians(min(abs(lat), TILE_REACH_MAX_LAT_DEG)))
    return math.ceil(range_m / tile_h), math.ceil(range_m / tile_w)


def tile_area_m2(i, j, tile_deg):
    """Area of tile (i, j) of the global grid, from the radii at its centre latitude."""
    lat_c = (i + 0.5) * tile_deg
    m, n = radii_of_curvature(lat_c)
    d = math.radians(tile_deg)
    return (m * d) * (n * math.cos(math.radians(lat_c)) * d)


def generate_tile(config, i, j, slot, accept=None, cycle=None, carriers_out=None):
    """Thermals born in tile (i, j) during time slot `slot`. Pure function.

    cycle: the sky's `DayCycle`, which gives each thermal its depth with `config.depth_cycle`;
    made here if not given. carriers_out(lat, lon, birth): where the sky's `carrier_keep` applies
    (X-Plane's cloud map, where it has one); None: everywhere.
    """
    if config.depth_cycle and cycle is None:
        cycle = config.cycle()
    rng = SplitMix64(hash_key(config.seed, config.day, i, j, slot))
    area_km2 = tile_area_m2(i, j, config.tile_deg) * 1e-6
    lam = config.density_per_km2 * area_km2 * config.slot_s / config.mean_lifetime_s
    area_strength = 1.0
    if config.areas is not None:
        area_density, area_strength = config.areas.at_tile(i, j, config.tile_deg)
        lam *= area_density
    count = rng.poisson(lam)
    lat0 = i * config.tile_deg
    lon0 = j * config.tile_deg
    t0 = slot * config.slot_s
    sky = config.sky
    # A stream of its own, so thinning moves nothing: the thermals kept are as today's.
    thin = None
    if sky.blue_keep < 1.0:
        thin = SplitMix64(hash_key(config.seed, config.day, i, j, slot, BLUE_STREAM))
    keep = None
    if sky.carrier_keep < 1.0:
        keep = SplitMix64(hash_key(config.seed, config.day, i, j, slot, CARRIER_STREAM))
    streets = config.streets
    loose = None
    if streets is not None and streets.active:
        loose = SplitMix64(hash_key(config.seed, config.day, i, j, slot, STREET_STREAM))
    thermals = []
    for _ in range(count):
        # Draw every number before filtering, so `accept` never shifts the stream.
        lat = lat0 + config.tile_deg * rng.uniform()
        lon = lon0 + config.tile_deg * rng.uniform()
        birth = t0 + config.slot_s * rng.uniform()
        life = rng.uniform_range(config.lifetime_min_s, config.lifetime_max_s)
        wgain = min(max(rng.lognormal_unit_mean(config.wgain_sigma), WGAIN_RANGE[0]), WGAIN_RANGE[1])
        rgain = min(max(rng.lognormal_unit_mean(config.rgain_sigma), RGAIN_RANGE[0]), RGAIN_RANGE[1])
        nearness = loose.uniform() if loose is not None else 0.0
        if is_carrier(wgain, rgain, life):
            if (keep is not None and keep.uniform() >= sky.carrier_keep
                    and (carriers_out is None or carriers_out(lat, lon, birth))):
                continue
            gain, stretch = sky.carrier_gain, sky.carrier_stretch
        else:
            if thin is not None and thin.uniform() >= sky.blue_keep:
                continue
            gain, stretch = sky.blue_gain, sky.blue_stretch
        gain *= area_strength
        if loose is not None:
            lat, lon = streets.place(lat, lon, birth, nearness)
        if config.sun_min_deg is not None and not sun.sunlit(lat, lon, config.day, birth,
                                                              config.sun_min_deg):
            continue
        if accept is not None and not accept(lat, lon, birth):
            continue
        depth = cycle.depth_share(lat, lon, birth) if config.depth_cycle else 1.0
        thermals.append(Thermal(lat, lon, birth, birth + life, wgain, rgain, gain, stretch, depth))
    return thermals


def hotspot_keys(hotspots, config, range_m, t, lat, lon, ground_at=None, prefix=HOTSPOT_KEY):
    """The (HOTSPOT_KEY, hotspot, slot) whose thermals can be within range_m of (lat, lon) in the
    air at time t, for a hotspot flight.

    A thermal alive now was born in this slot or the one before, over the ground that was under
    this air then: the ground under (lat, lon) at those times, every half slot, each with the
    range around it (the wind moves the air less than 10 km in half a slot up to 11 m/s).
    ground_at(lat, lon, t) carries a point of the air to the ground; None: no wind. Hotspots whose
    places drift (a cloud map, `cloudmap.CloudMap.to_map`) are found in their own frame then.
    """
    s = math.floor(t / config.slot_s)
    reach = range_m + getattr(hotspots, "margin_m", HOTSPOT_MARGIN_M)
    to_map = getattr(hotspots, "to_map", None)
    if ground_at is None and to_map is None:
        grounds = {(lat, lon)}
    else:
        grounds = set()
        for k in range(5):
            tb = t - 0.5 * k * config.slot_s
            g = (lat, lon) if ground_at is None else ground_at(lat, lon, tb)
            grounds.add(g if to_map is None else to_map(g[0], g[1], tb))
    found = set()
    for glat, glon in grounds:  # each place once: in calm air they are all the same
        found.update(hotspots.near(glat, glon, reach))
    return {(prefix, index, slot) for index in found for slot in (s - 1, s)}


class ThermalField:
    """Thermals around the player, kept in a spatial grid in the local frame.

    Call `update` every second or so (outside the per-frame path if possible);
    call `lift_at` per sample point per frame.
    """

    def __init__(self, config, frame, accept=None, hotspots=None, air_at=None, ground_at=None, spots=None):
        """hotspots: a `hotspots.HotspotSet` for a hotspot flight, its thermals only; None for the
        random field. spots: a `cloudmap.CloudMap` whose thermals come on top of the random field
        (X-Plane's sky); None: none. air_at(lat, lon, t) and ground_at(lat, lon, t) carry a point
        between the ground and the air's frame at time t (the wind's drift); None: no wind."""
        self.config = config
        self.frame = frame
        # Streets are the random field's: hotspots and X-Plane's clouds have places of their own.
        self.streets = config.streets if hotspots is None else None
        if self.streets is not None and spots is not None:
            raise ValueError("no streets in X-Plane's sky")
        # Sunny slopes too, and they need the sun.
        self.slopes = config.slopes if hotspots is None and config.sun_min_deg is not None else None
        if self.slopes is not None and spots is not None:
            raise ValueError("no sunny slopes in X-Plane's sky")
        self._slopes_t = None  # up to when births have been settled with them
        self._unsettled = {}  # tile -> its first birth not settled yet
        self._sources_todo = []  # tiles of ground whose sources `build_some` has still to follow
        self._given = {}  # tile -> how many of its thermals gave way
        self._sources_up = {}  # source key -> (day, number, its Thermal or None) at the last update
        self._changes_seen = 0 if self.streets is None else len(self.streets.changes)
        self._stale = {}  # tile -> births from then on to be drawn again, for a new plan of the streets
        self._refused = {}  # tile -> how many of its thermals `accept` refused, with streets
        self.street_share = 1.0  # of the thermals drawn around the glider, those `accept` lets be born
        self.accept = accept
        self.hotspots = hotspots
        self.spots = spots if hotspots is None else None
        # The cloud map's thermals held back (`hold_spots`): none loaded, the random field goes on.
        self.spots_held = False
        self.air_at = air_at
        self.ground_at = ground_at
        self._tiles = {}  # (i, j, slot), or (HOTSPOT_KEY, hotspot, slot) -> list of Thermal
        self._grid = {}  # (cx, cy) -> list of Thermal
        self._todo = []  # keys `queue_build` or `update` left for `build_some`
        self._fresh = False  # `build_some` loaded tiles since the last `update`
        # Effective full-size updrafts per m2 for the environment sink (Eq. 21):
        # life-cycle average of strength * radius^2 times the mean flux of a thermal.
        # With areas, more thermals are stronger too, so the mean flux is higher (`areas.MEAN_FLUX`).
        # A hotspot flight's: its own thermals, all carriers, over the file's area.
        if hotspots is not None:
            from .hotspots import carrier_mean_flux  # here: hotspots.py imports this module
            sky = config.sky
            self._flux_density = (hotspots.alive_per_km2() * 1e-6 * MEAN_LIFE_FLUX
                                  * carrier_mean_flux(config) * sky.carrier_gain * sky.carrier_stretch ** 2)
        else:
            self._flux_density = (config.density_per_km2 * 1e-6 * MEAN_LIFE_FLUX
                                  * mean_flux_gain(config)
                                  * (AREAS_MEAN_FLUX if config.areas is not None else 1.0))
        if self.spots is not None:
            from .hotspots import carrier_mean_flux  # here: hotspots.py imports this module
            sky = config.sky
            self._flux_density += (self.spots.alive_per_km2(config.zi_m) * 1e-6 * MEAN_LIFE_FLUX
                                   * carrier_mean_flux(config) * sky.carrier_gain * sky.carrier_stretch ** 2)
        self._max_stretch = config.sky.max_stretch
        # The sky's floor (m MSL), where the height of the air between thermals starts, as each
        # thermal's `floor_m` starts its own: set from outside with theirs. None: z over the ground.
        self.floor_m = None
        # The share of a full day's thermals alive, which scales the sink between them. 1 with
        # no sun; with it, set by `update`.
        self.sink_share = 1.0
        # The sharper thermal edges (switch `edge_enabled`): set from outside, read by lift_at.
        self.ring = 0.0  # a sink ring around every thermal, of this share of its mean updraft
        self.sink_gain = 1.0  # the sink between thermals, times this
        self._share = None
        if config.sun_min_deg is not None:
            self._share = sun.ThermalShare(config.lifetime_min_s, config.lifetime_max_s, envelope_flux,
                                           min_deg=config.sun_min_deg)
        # The daily cycle: the strength of the moment as a share of the day's peak (daycycle.py).
        self.cycle = config.cycle()
        # zi of the moment at the glider over the field's, for the sink between thermals. 1 with
        # no depth cycle; with it, set by `update`.
        self.depth_share = 1.0

    # --- loading -----------------------------------------------------------

    def wanted_keys(self, t, lat, lon, margin=True):
        """The tiles for (lat, lon) at time t; without margin, those within the range alone."""
        c = self.config
        if self.hotspots is not None:
            return self._wanted_hotspots(t, lat, lon)
        # A street's thermals are born beside where they were drawn, maybe in the next tile.
        extra = self.streets.margin_m if margin and self.streets is not None else 0.0
        di, dj = tile_reach(c.range_m + extra, c.tile_deg, lat)
        i0 = math.floor(lat / c.tile_deg)
        j0 = math.floor(lon / c.tile_deg)
        s = math.floor(t / c.slot_s)
        keys = {(i, j, slot)
                for i in range(i0 - di, i0 + di + 1)
                for j in range(j0 - dj, j0 + dj + 1)
                for slot in (s - 1, s)}
        if self.spots is not None and not self.spots_held:
            keys |= hotspot_keys(self.spots, c, c.range_m, t, lat, lon, self.ground_at, SPOT_KEY)
        if INHERIT_KEY in self._tiles:
            keys.add(INHERIT_KEY)
        return keys

    def hold_spots(self, held):
        """Hold the cloud map's thermals back, or let them load again. Held, none is loaded or
        queued, so none asks X-Plane where its cloud is; the next `update` drops those loaded. The
        thermals the field inherited from an earlier map stay: their places are known."""
        if held == self.spots_held:
            return
        self.spots_held = held
        if held:
            self._todo = [key for key in self._todo if key[0] != SPOT_KEY]

    def _wanted_hotspots(self, t, lat, lon):
        return hotspot_keys(self.hotspots, self.config, self.config.range_m, t, lat, lon, self.ground_at)

    def _generate(self, key):
        if key[0] == HOTSPOT_KEY:
            return self.hotspots.generate(self.config, key[1], key[2], self.air_at, self.cycle)
        if key[0] == SPOT_KEY:
            return self.spots.generate(self.config, key[1], key[2], self.air_at, self.cycle, self.accept)
        accept = self.accept
        if accept is not None and self.streets is not None:
            refused = 0

            def accept(lat, lon, birth):
                nonlocal refused
                ok = self.accept(lat, lon, birth)
                refused += not ok
                return ok

            thermals = generate_tile(self.config, *key, accept=accept, cycle=self.cycle)
            self._refused[key] = refused
            return thermals
        return generate_tile(self.config, *key, accept=accept, cycle=self.cycle,
                             carriers_out=None if self.spots is None else self._in_map)

    def _in_map(self, lat, lon, birth):
        """Is a thermal of the air at (lat, lon), born then, over ground the cloud map covers?"""
        if self.ground_at is not None:
            lat, lon = self.ground_at(lat, lon, birth)
        return self.spots.covers(lat, lon, birth)

    def update(self, t, lat, lon):
        """Load tiles and slots around (lat, lon) at time t, drop the rest.

        Returns True if the set of thermals changed. With the sun, also sets `sink_share`, and
        with the depth cycle `depth_share`.
        """
        if self._share is not None:
            self.sink_share = self._share.at(lat, lon, self.config.day, t)
        if self.config.depth_cycle:
            self.depth_share = self.cycle.depth_share(lat, lon, t)
        self._drop_dead_inherited(t)
        if self.streets is not None:
            self._follow_streets()
        wanted = self.wanted_keys(t, lat, lon)
        # The next slot's tiles, when it is near: loaded ahead a little a frame (`build_some`), not
        # all in the update that crosses into it, a hitch of 35 to 150 ms every 30 minutes. Its
        # thermals are all born after the crossing, so loaded early they change no lift.
        c = self.config
        ahead = set()
        if math.floor((t + LOAD_AHEAD_S) / c.slot_s) != math.floor(t / c.slot_s):
            ahead = self.wanted_keys(t + LOAD_AHEAD_S, lat, lon) - wanted
        changed, self._fresh = self._fresh, False  # tiles loaded ahead since the last update
        if self.slopes is not None:
            self._slopes_t = self.slopes.track.settled(t)  # `_load` settles up to here
        for key in [k for k in self._tiles if k not in wanted and k not in ahead and k[0] != SLOPE_KEY]:
            for th in self._tiles.pop(key):
                self._grid_remove(th)
            self._stale.pop(key, None)
            self._refused.pop(key, None)
            self._unsettled.pop(key, None)
            self._given.pop(key, None)
            changed = True
        missing = [k for k in wanted if k not in self._tiles or self._stale.get(k, math.inf) <= t]
        far = []
        if missing and self.streets is not None:
            # The tiles of a street's margin are beyond the range: `build_some` loads them, not all
            # at once at each new tile the glider flies into.
            near = self.wanted_keys(t, lat, lon, margin=False)
            far = [key for key in missing if key not in near and key not in self._tiles]
        for key in missing:
            if key not in far:
                self._load(key)
                changed = True
        self._todo = [key for key in ahead if key not in self._tiles]
        if self.streets is not None:
            self._todo += self._stale
            self._todo += far  # the last are loaded first
            self.street_share = self._share_born(lat, lon)
        if self.slopes is not None:
            changed = self._follow_slopes(t, lat, lon) or changed
        return changed

    def _follow_slopes(self, t, lat, lon):
        """Settle the births there have been: which of the random field's give way, and which the
        sources send up. Nothing else about a thermal alive ever changes. True if any did."""
        slopes, settled = self.slopes, self._slopes_t
        changed = False
        for key in [k for k, birth in self._unsettled.items() if birth <= settled]:
            changed = self._settle(key) or changed
        # The sources' thermals within the range, those alive: a pure function of the time.
        glat, glon = slopes.track.to_ground(lat, lon, settled)
        reach = self.config.range_m + slopes.margin_m(settled)
        here = set()
        for tile in slopes.tiles_near(glat, glon, reach):
            for source in slopes.ground.sources(*tile) or ():
                here.add(source.key)
                changed = self._follow_source(source, settled, t) or changed
        far = 1.2 * reach
        e, n = self.frame.to_enu(lat, lon)
        for key in [k for k in self._sources_up if k not in here]:
            th = self._sources_up[key][2]
            # One carried further than its source's margin stays while it is alive and near.
            if th is None or th.death <= t or math.hypot(th.e - e, th.n - n) > far:
                changed = self._take_down(key) or changed
                del self._sources_up[key]
        return changed

    def _follow_source(self, source, settled, t):
        up = self._sources_up.get(source.key)
        if up is not None and up[2] is not None and up[2].birth > t:
            # Still to be born: the clock was moved back. Its source starts over from this time.
            self._take_down(source.key)
            del self._sources_up[source.key]
            self._follow_source(source, settled, t)
            return True
        number = self.slopes.number_at(self.config, source, settled)
        if up is not None and (number == up[:2] or number is None):
            if number is None and up[2] is not None and up[2].death <= t:
                self._take_down(source.key)
                self._sources_up[source.key] = (None, None, None)
                return True
            return False
        if number is None or (up is not None and up[2] is not None and up[2].death > t):
            return False  # none alive goes before its time, even if the track of the air began anew
        changed = up is not None and self._take_down(source.key)
        th = self.slopes.thermal(self.config, source, number, self.cycle)
        self._sources_up[source.key] = (*number, th)
        if th is None:
            return changed
        th.e, th.n = self.frame.to_enu(th.lat, th.lon)
        self._grid_add(th)
        self._tiles.setdefault((SLOPE_KEY, *source.key[:2]), []).append(th)
        return True

    def _take_down(self, source_key):
        """The thermal of a source leaves the field. True if there was one."""
        th = self._sources_up[source_key][2]
        if th is None:
            return False
        tile = (SLOPE_KEY, *source_key[:2])
        thermals = self._tiles[tile]
        thermals.remove(th)
        self._grid_remove(th)
        if not thermals:
            del self._tiles[tile]
        return True

    def _settle(self, key):
        """Take out the thermals of a tile that give way to the slopes, of the births there have been.
        Over ground not read yet they wait. True if any was taken out."""
        thermals, wait, out = self._tiles[key], math.inf, []
        for th in thermals:
            if th.birth < self._unsettled[key]:
                continue
            gives = None if th.birth > self._slopes_t else self.slopes.gives_up(self.config, th)
            if gives is None:
                wait = min(wait, th.birth)
            elif gives:
                out.append(th)
        for th in out:
            thermals.remove(th)
            self._grid_remove(th)
        self._given[key] = self._given.get(key, 0) + len(out)
        if wait < math.inf:
            self._unsettled[key] = wait
        else:
            del self._unsettled[key]
        return bool(out)

    def slopes_alive(self, t):
        """How many of the slopes' thermals are alive at t."""
        return sum(1 for _, _, th in self._sources_up.values() if th is not None and th.birth <= t < th.death)

    def slopes_waiting(self, t):
        """How many thermals born by t wait for ground not read yet: a field to be shown has none."""
        return sum(1 for key, first in self._unsettled.items() if first <= t
                   for th in self._tiles[key] if first <= th.birth <= t < th.death)

    def _follow_streets(self):
        """The streets have a new plan: the births it is for are taken out, to be drawn again by
        `build_some`. None of them has happened, so the lift and the thermals alive stay."""
        changes = self.streets.changes
        if self._changes_seen == len(changes):
            return
        t_from = min(changes[self._changes_seen:])
        self._changes_seen = len(changes)
        for key, thermals in self._tiles.items():
            if key[0] == SLOPE_KEY or (key[2] + 1) * self.config.slot_s <= t_from:
                continue
            self._stale[key] = min(t_from, self._stale.get(key, math.inf))
            for th in [th for th in thermals if th.birth >= t_from]:
                thermals.remove(th)
                self._grid_remove(th)
        self._fresh = True

    def _share_born(self, lat, lon):
        """Of the thermals drawn within two tiles (about 5 km), the share `accept` let be born: a
        street's sink goes with its thermals, and over the sea there are none."""
        if self.accept is None or not self.streets.active:
            return 1.0
        i0, j0 = math.floor(lat / self.config.tile_deg), math.floor(lon / self.config.tile_deg)
        born = refused = 0
        for key, count in self._refused.items():
            if abs(key[0] - i0) <= 2 and abs(key[1] - j0) <= 2:
                refused += count
                born += len(self._tiles[key]) + self._given.get(key, 0)
        return born / (born + refused) if refused else 1.0

    def inherit(self, old, t):
        """Before this field takes the place of `old` at sky time t: the thermals of old's cloud map
        that are alive and that this one's map does not make, kept until they die. A later sweep's
        map has other spots (in wind its clouds have moved), and makes the births from its `t_from`
        on; the thermals born before go on where they are, so none vanishes under a glider."""
        if old is None or self.spots is None:
            return
        kept = [th for th in old._tiles.get(INHERIT_KEY, ()) if th.death > t]
        if old.spots is not None and old.spots is not self.spots:
            t_from = self.spots.t_from
            kept += [th for key, thermals in old._tiles.items() if key[0] == SPOT_KEY for th in thermals
                     if th.death > t and (t_from is None or th.birth < t_from)]
        if not kept:
            return
        # Thermals of a wider level are looked for as far as they reach (Gemini's audit, 2026-12-05).
        self._max_stretch = max(self._max_stretch, max(th.stretch for th in kept))
        self._tiles.pop(INHERIT_KEY, None)
        for th in kept:
            th.e, th.n = self.frame.to_enu(th.lat, th.lon)
            self._grid_add(th)
        self._tiles[INHERIT_KEY] = kept

    def spot_thermals(self):
        """The thermals cloud spots fired under X-Plane's clouds, the earlier maps' that live on
        too: what the tug flies to. Without those, the sweep after the second reading left none,
        since the new map's are born from when it is used (seen in X-Plane, 2026-12-05: the tug
        had a cloud 8.7 km away, then none for the rest of the tow)."""
        return [th for key, thermals in self._tiles.items() if key[0] == SPOT_KEY or key == INHERIT_KEY
                for th in thermals]

    def _drop_dead_inherited(self, t):
        inherited = self._tiles.get(INHERIT_KEY)
        if inherited is None:
            return
        for th in [th for th in inherited if th.death <= t]:
            inherited.remove(th)
            self._grid_remove(th)
        if not inherited:
            del self._tiles[INHERIT_KEY]

    def _load(self, key):
        thermals = self._generate(key)
        t_from = self._stale.pop(key, None)
        if t_from is not None:  # those already born stay as they are
            thermals = [th for th in thermals if th.birth >= t_from]
        for th in thermals:
            th.e, th.n = self.frame.to_enu(th.lat, th.lon)
            self._grid_add(th)
        self._tiles[key] = thermals if t_from is None else self._tiles[key] + thermals
        if self.slopes is not None and thermals:
            self._unsettled[key] = min(self._unsettled.get(key, math.inf), min(th.birth for th in thermals))
            if self._slopes_t is not None:
                self._settle(key)

    # A whole field at once costs tens of milliseconds (about 300 tiles and slots), a hitch if it
    # is one frame. A field that is to take the place of one in use can be loaded over several
    # frames instead: `queue_build` once, then `build_some` each frame until it says it is done.
    # Which thermals a tile holds does not depend on when it loads, so the field is the one
    # `update` would give at that place and time; `update` afterwards catches up with the glider.
    # The field in use loads its next slot the same way: `update` queues it `LOAD_AHEAD_S` early.

    def queue_build(self, t, lat, lon):
        """Make ready to load, over several calls of `build_some`, what `update(t, lat, lon)` would."""
        if self.slopes is not None:
            self._slopes_t = self.slopes.track.settled(t)
            glat, glon = self.slopes.track.to_ground(lat, lon, self._slopes_t)
            self._sources_todo = self.slopes.tiles_near(
                glat, glon, self.config.range_m + self.slopes.margin_m(self._slopes_t))
        self._todo = [key for key in self.wanted_keys(t, lat, lon) if key not in self._tiles]

    @property
    def building(self):
        """Are tiles queued by `queue_build`, or by `update` for later, still to load?"""
        return bool(self._todo or self._sources_todo)

    def build_some(self, budget_s, clock=time.perf_counter):
        """Load queued tiles until budget_s (s) is spent, at least one. True when none is left."""
        todo = self._todo
        t0 = clock()
        while todo:
            key = todo.pop()
            if key not in self._tiles or key in self._stale:
                self._load(key)
                self._fresh = True
            if clock() - t0 >= budget_s:
                return not self.building
        # Then each source's day up to now, which `update` would work out for all of them in a frame.
        sources = self._sources_todo
        while sources:
            for source in self.slopes.ground.sources(*sources.pop()) or ():
                self._follow_source(source, self._slopes_t, self._slopes_t)
            if clock() - t0 >= budget_s:
                break
        return not self.building

    def set_frame(self, frame):
        """Move the local origin; recompute every loaded thermal's position."""
        self.frame = frame
        self._grid.clear()
        for thermals in self._tiles.values():
            for th in thermals:
                th.e, th.n = frame.to_enu(th.lat, th.lon)
                self._grid_add(th)

    def _grid_add(self, th):
        cell = (math.floor(th.e / self.config.cell_m), math.floor(th.n / self.config.cell_m))
        th.cell = cell
        self._grid.setdefault(cell, []).append(th)

    def _grid_remove(self, th):
        bucket = self._grid.get(th.cell)
        if bucket is not None:
            bucket.remove(th)
            if not bucket:
                del self._grid[th.cell]

    # --- queries -----------------------------------------------------------

    def thermals(self):
        for thermals in self._tiles.values():
            yield from thermals

    def loaded_count(self):
        """How many thermals are loaded, without visiting each."""
        return sum(len(thermals) for thermals in self._tiles.values())

    def alive(self, t):
        return [th for th in self.thermals() if th.birth <= t < th.death]

    def thermal_height(self, thermal, z, ground_m, zi):
        """`height_in_thermal` in this field, made for zi: the base is the sky's `cloud_base_zzi`
        of the thermal's own zi over its floor."""
        return height_in_thermal(thermal, z, ground_m, self.config.sky.cloud_base_zzi * thermal.zi(zi))

    def environment_sink(self, z, wstar, zi):
        """The sink of a full day at z, which each thermal's profile is drawn against. The air
        between thermals sinks at this times `sink_share`, at the zi of the moment."""
        return updraft.environment_sink(z, zi, wstar, self._flux_density, MAX_SINK_FRAC)

    def nearest(self, e, n, t, max_m):
        """Nearest thermal alive at t within max_m of (e, n): (thermal, distance) or (None, inf).

        For instruments and test tools, not for the per-frame path.
        """
        cell_m = self.config.cell_m
        k = math.ceil(max_m / cell_m)
        cx = math.floor(e / cell_m)
        cy = math.floor(n / cell_m)
        best, best_r = None, math.inf
        for ix in range(cx - k, cx + k + 1):
            for iy in range(cy - k, cy + k + 1):
                for th in self._grid.get((ix, iy), ()):
                    if th.birth <= t < th.death:
                        r = math.hypot(e - th.e, n - th.n)
                        if r < best_r and r <= max_m:
                            best, best_r = th, r
        return best, best_r

    def alive_within(self, e, n, t, max_m):
        """(thermal, distance) of every thermal alive at t within max_m of (e, n).

        For the training markers and test tools, not for the per-frame path.
        """
        cell_m = self.config.cell_m
        k = math.ceil(max_m / cell_m)
        cx = math.floor(e / cell_m)
        cy = math.floor(n / cell_m)
        found = []
        for ix in range(cx - k, cx + k + 1):
            for iy in range(cy - k, cy + k + 1):
                for th in self._grid.get((ix, iy), ()):
                    if th.birth <= t < th.death:
                        r = math.hypot(e - th.e, n - th.n)
                        if r <= max_m:
                            found.append((th, r))
        return found

    def lift_at(self, e, n, z, t, wstar, zi, ground_m=None):
        """Vertical air velocity (m/s) at local (e, n), height z AGL, time t.

        wstar is the convective velocity of the moment (m/s) and zi the field's depth (m AGL),
        which each thermal reads at its own `depth`. ground_m is the
        ground's height MSL under the point: with it, a thermal with a floor is read at its
        own height (`height_in_thermal`), and the sink between thermals at the height over the
        sky's floor (`floor_m`) as it would be read, raised over ground too high for it as the
        clouds are, for the zi of the moment (`depth_share`).
        In a street the strongest of the thermals over a point counts instead of their sum, and the
        air rises along the line and sinks beside it (`streets.py`).
        Until 2026-12-08 that sink stayed with z: over a ridge near the base it was the sink of
        low down, 0.12 m/s where the thermals around had 0.03 (Neon's audit, finding T6).
        """
        if zi <= 0.0 or z <= 0.0 or (z >= zi and ground_m is None):
            return 0.0
        zi_now = zi * self.depth_share
        z_air = z
        if ground_m is not None and self.floor_m is not None:
            # Over ground higher than the layer allows, raised with the clouds (`BASE_MARGIN_M`).
            span = self.config.sky.cloud_base_zzi * zi_now
            z_air = height_over_floor(z, ground_m, max(self.floor_m, ground_m + BASE_MARGIN_M - span), span)
        we = updraft.environment_sink(z_air, zi_now, wstar, self._flux_density, MAX_SINK_FRAC)
        # With floors a thermal can be at any height of its own, so the widest of them all.
        reach_z = z if ground_m is None else 0.999 * zi
        reach = updraft.influence_radius(reach_z, zi, RGAIN_RANGE[1]) * self._max_stretch
        cell_m = self.config.cell_m
        k = math.ceil(reach / cell_m)
        cx = math.floor(e / cell_m)
        cy = math.floor(n / cell_m)
        grid = self._grid
        total = we * self.sink_share * self.sink_gain
        rising = strongest = 0.0
        ring = self.ring
        # Most thermals share a floor, the level's, and without the depth cycle a zi.
        base_zzi = self.config.sky.cloud_base_zzi
        last_z, last_zi, last_we = z_air, zi_now, we
        for ix in range(cx - k, cx + k + 1):
            for iy in range(cy - k, cy + k + 1):
                bucket = grid.get((ix, iy))
                if bucket is None:
                    continue
                for th in bucket:
                    if t < th.birth or t >= th.death:
                        continue
                    r = math.hypot(e - th.e, n - th.n)
                    if r >= reach:
                        continue
                    s, rf = th.envelope(t)
                    if s == 0.0:
                        continue
                    # Scale the whole perturbation, not wgain: Allen's stretch toward
                    # the environment sink (Eq. 23) leaves a residual of about |we|
                    # when wgain -> 0, which would jump at birth and death.
                    zit = zi * th.depth
                    zt = z
                    if ground_m is not None and th.floor_m is not None:
                        zt = height_in_thermal(th, z, ground_m, base_zzi * zit)
                    if zt >= zit:
                        continue  # above its own layer: nothing of it, nor of its sink
                    if zt != last_z or zit != last_zi:
                        last_z, last_zi = zt, zit
                        last_we = updraft.environment_sink(zt, zit, wstar, self._flux_density, MAX_SINK_FRAC)
                    w = updraft.updraft_velocity(r, zt, zit, wstar, th.wgain * th.gain,
                                                 th.rgain * rf, last_we, ring=ring,
                                                 ring_width=EDGE_RING_WIDTH, stretch=th.stretch)
                    rise = s * (w - last_we)
                    total += rise
                    if rise > 0.0:
                        rising += rise
                        if rise > strongest:
                            strongest = rise
        streets = self.streets
        if streets is not None and streets.active:
            lat, lon = self.frame.to_latlon(e, n)
            wave, street = streets.at(lat, lon, t)
            if street > 0.0:
                total -= street * (rising - strongest)
                if 0.0 < z_air < zi_now:
                    total += (WAVE_SHARE * wstar * math.sin(math.pi * z_air / zi_now) * wave
                              * self.sink_share * self.street_share)
        return total
