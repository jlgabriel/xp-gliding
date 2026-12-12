"""The thermals on the view from above: which to show and where they fall on the screen.

With the training markers on, the view from above (`adapter/xpio.SkyView`) shows the thermals
under the camera too (Juan Luis, 2026-12-02, flying X-Plane's sky: "nos va a ayudar bastante poder
mirarlas en la vista aerea"), so one look says whether they sit under the clouds. From 20 km up the
markers' rings and columns are far too small to see, so the thermals are drawn over the picture
instead, as the glider's mark is.

Which: the same choice as the markers' (`markers.select_markers`): every thermal alive within the
field's range whose core can be climbed, the best `MAX_MARKS`, read halfway up the layer (`SHARE`)
whatever the glider's height, since the view is for seeing where the thermals are: near the top only
a few can still be climbed (11 of them within 10 km at 150 m under the top, checked in X-Plane
2026-12-02). Halfway up each thermal's own layer, from its floor, whatever the ground under the
glider: read over the glider's ground, a thermal whose floor was lower was read above its cloud base
once the glider flew over higher ground, and none was drawn over ground 784 m higher than where the
sky was read, still 600 m under X-Plane's base (Gemini's audit, 2026-12-03). Beyond the field's
range there are no thermals loaded, so the range is drawn as a circle.

Where: the camera looks straight down, the nose up, so a level plane under it is drawn to scale, turned
by the heading: a point `de` m east and `dn` m north of the glider, on a plane `depth_m` under the
camera, is `px_per_m` times that from the screen's middle (`screen_offset`). The thermals are put
on one plane, where their clouds are (the field's top over the glider's ground), since that is
what the camera sees above them; a thermal over higher ground sits a little off, by its height over
the plane against the camera's.

Each thermal is where it is over the ground now: the field is in the air's frame, so through the
drift, as the markers do.

The mountain wave's band marks are drawn on it too, with the markers on, whether or not our thermals
are (Juan Luis, 2026-12-12, flying the wave over Bishop from above: "puedes hacer que se vean aca
las columnas"): the same marks as the markers' (`band_marks` of the wave in use), at the glider's
height, fixed to the ground as the wave is (`wave_bands`).

Pure Python: no `xp`.
"""

import math

from .geo import LocalFrame
from .markers import MarkerParams, select_markers, strength_class

MAX_MARKS = 400  # at most this many: 10 km of a strong day has some thousand climbable
PERIOD_S = 2.0  # chosen again this often (5 ms at 10 km, offline)
SHARE = 0.5  # the height they are read at, a share of the top's over the ground


class Mark:
    """One thermal on the view: metres east and north of the glider at the choice, its core's
    radius (m), its strength class (`markers.strength_class`) and whether a cloud spot of
    X-Plane's cloud map fired it."""

    __slots__ = ("de_m", "dn_m", "r1_m", "strength", "spot")

    def __init__(self, de_m, dn_m, r1_m, strength, spot):
        self.de_m = de_m
        self.dn_m = dn_m
        self.r1_m = r1_m
        self.strength = strength
        self.spot = spot


def choose(field, frame, drift, lat, lon, top_m, t, wstar, zi, is_spot=None):
    """The marks around the glider at (lat, lon), at sky time t, each thermal read at `SHARE` of
    top_m (the field's top, m) over its own floor (`field.height_in_thermal`), or the flat ground's.

    frame: the field's `LocalFrame`; drift: the air's (`wind.AirDrift`); is_spot(thermal): whether a
    cloud spot fired it (None: none did). Best first, as the markers rank them."""
    if field is None:
        return []
    r = field.config.range_m
    e, n = frame.to_enu(*drift.to_air(lat, lon))
    params = MarkerParams(range_m=r, keep_range_m=r, max_count=MAX_MARKS)
    chosen = select_markers(field, e, n, SHARE * top_m, t, wstar, zi, params=params)
    here = LocalFrame(lat, lon)
    marks = []
    for m in chosen:
        th = m.thermal
        de, dn = here.to_enu(*drift.to_ground(th.lat, th.lon))
        marks.append(Mark(de, dn, m.r1_m, strength_class(m.core_ms), bool(is_spot is not None and is_spot(th))))
    return marks


class Band:
    """One of the wave's band marks on the view: metres east and north of the glider at the choice,
    and its strength class (`markers.strength_class` of the lift there)."""

    __slots__ = ("de_m", "dn_m", "strength")

    def __init__(self, de_m, dn_m, strength):
        self.de_m = de_m
        self.dn_m = dn_m
        self.strength = strength


def wave_bands(wave, lat, lon, msl_m, peak_ms):
    """The wave's band marks around the glider at (lat, lon) and msl_m, as the training markers
    place them (`band_marks`, stage 1's `Wave` or the terrain's `TerrainWave`); none with no wave."""
    if wave is None or not wave.active or peak_ms <= 0.0 or wave.frame is None:
        return []
    e, n = wave.frame.to_enu(lat, lon)
    marks = wave.band_marks(e * wave.axis_e + n * wave.axis_n, msl_m, peak_ms, e * wave.down_e + n * wave.down_n)
    here = LocalFrame(lat, lon)
    bands = []
    for _, me, mn, w in marks:
        de, dn = here.to_enu(*wave.frame.to_latlon(me, mn))
        bands.append(Band(de, dn, strength_class(w)))
    return bands


def diamond(cx, cy, r):
    """A diamond's corners, clockwise with y up: a band mark, unlike a thermal's round one."""
    return [(cx, cy + r), (cx + r, cy), (cx, cy - r), (cx - r, cy)]


def typical_core(field, frame, drift, lat, lon, top_m, t, wstar, zi, is_spot=None):
    """The core a pilot meets (m/s): the median, over the thermals alive within the field's range
    that a cloud spot of X-Plane's cloud map fired (all of them with no map), of the lift at each
    one's centre, read as `choose` reads them, halfway up each thermal's own layer, with the sink
    of the air around and each one's age and gains in it. None with none. A cloud spot's thermal
    has no good or bad area in it (`CloudMap` does not read them); with no map, the random
    field's thermals do.

    The menu said the plan's core before (`xpsky.SkyPlan.core_per_wstar`: a thermal of median
    strength, mature, with no sink around it), and in Juan Luis's flights of 2026-12-07 the cores
    he met under the clouds were about 0.5-0.8 m/s weaker than it said."""
    if field is None:
        return None
    r = field.config.range_m
    e, n = frame.to_enu(*drift.to_air(lat, lon))
    params = MarkerParams(range_m=r, keep_range_m=r, min_core_ms=0.0, max_count=1 << 30)
    cores = sorted(m.core_ms for m in select_markers(field, e, n, SHARE * top_m, t, wstar, zi, params=params)
                   if is_spot is None or is_spot(m.thermal))
    if not cores:
        return None
    k = len(cores) // 2
    return cores[k] if len(cores) % 2 else 0.5 * (cores[k - 1] + cores[k])


def px_per_m(width_px, hfov_deg, depth_m):
    """Screen pixels per metre on a level plane depth_m under a camera looking straight down, its
    horizontal field of view hfov_deg across width_px. None where it cannot be said."""
    if not (width_px > 0.0 and 0.0 < hfov_deg < 179.0 and depth_m > 0.0):
        return None
    return 0.5 * width_px / math.tan(math.radians(0.5 * hfov_deg)) / depth_m


def screen_offset(de_m, dn_m, heading_deg, scale):
    """Pixels right and up of the screen's middle for a point de_m east and dn_m north of the
    point under the camera, the camera's top toward heading_deg (true, clockwise from north)."""
    s, c = math.sin(math.radians(heading_deg)), math.cos(math.radians(heading_deg))
    return scale * (de_m * c - dn_m * s), scale * (de_m * s + dn_m * c)


def circle(cx, cy, r, sides=16):
    """A circle's points, clockwise with y up (what Panel Graphics fills)."""
    return [(cx + r * math.cos(-2.0 * math.pi * i / sides), cy + r * math.sin(-2.0 * math.pi * i / sides))
            for i in range(sides)]
