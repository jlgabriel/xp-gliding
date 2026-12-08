"""X-Plane's own cloud map: where X-Plane draws its cumulus, as places that fire thermals.

X-Plane's RADR network output (`adapter/radar.py`) gives a lattice of points around the aircraft,
each with its longitude, latitude, cloud base and top (m MSL) and the share of cloud seen from
above (Laminar, "Exchanging Data with X-Plane"). Measured here in X-Plane 12.4.4 (E7, 2026-12-01):
a lattice of one minute of latitude, 1856 m both ways, 443 x 560 km around the aircraft, base and
top in 500 m boxes; a point's share follows the cloud drawn in its cell (correlation 0.80), masses
over 2 km are all there, clouds under 1 km almost never. The map is the points the plugin keeps
around the aircraft (a box, `box`), clear ones included: it covers that box, and outside it the
field keeps its own cloud thermals (`covers`).

Each lattice cell with a share over `CELL_MIN` holds **cloud spots**: hotspots (`hotspots.py`) that
fire thermals one at a time, in cycles, the share of the time each works the level's. A cell all
cloud has the level's number of spots, one partly cloud fewer, at least one (`spots_in`), so a cloud
has several thermals at once and a mass several cells wide many. A spot is its cell and its number
in it (`cell_key`: the place to a tenth of a minute, the longitude wrapped), so the same cell in a
later sweep has the same spots, with the same thermals, whatever the last bits of its floats; a
share that moved a little changes at most the count, and the spots kept keep their cycles. Their
cycles and thermals have streams of their own (`SPOT_STREAM`), apart from any hotspot file's.

The numbers: the random field at medium has about 0.5 thermals per km2 that would carry a cloud
(zi 1850 m), and X-Plane drew cloud over 16 % of the ground under a 0.4 layer (E7, 2026-12-01). One
spot per cell all cloud left about a twentieth of those (7 thermals against 340 blue ones in a
45 x 26 km picture, the first check); the levels' counts put 1 to 2 at once in a cell all cloud
(0.3 to 0.5 a km2 of cloud), dense enough that a cloud works, not so dense that its thermals melt
into one. They are as wide as the level's stretch (`xpsky.LEVEL_KNOBS`): under a layer closed
everywhere they cover a third of the ground on low, a fifth on medium, a tenth on high. That is in
a sky 2000 m deep; in a deeper one each thermal is wider, and fewer of the
spots' births happen, as many fewer as keeps the ground under them the same (`spot_keep`). The sink
between thermals counts them over the map's own area, its points' cells (`area_km2`); a thermal not
born for want of cloud (below) still counts there, so where many are not the sink is a little more
than theirs.

A spot's thermal is born in its cell, where X-Plane has cloud: `TRIES` points drawn in the cell,
and with `cloud_at(lat, lon)` (X-Plane's cloud at a point, from the adapter: `precip_rate_alt`, which
Laminar documents as precipitation at altitude and which E7 found inside the drawn clouds) the one
with the most cloud is taken; if none has any, the thermal is not born (a cell with cloud only at
its edge would put it on clear ground: 43 % of them under cloud in the second check, against 96 %).
An answer that is None, not a number or not finite is no answer; if no point has one, or without
`cloud_at`, the first point. All the draws are made first, so `cloud_at` never moves the random
stream. Each birth is asked about once for a map: what it found is kept (`resolve`), so the same
map gives the same thermal however often the field is built again, and a later map takes over what
was found for the spots it keeps (`adopt`). The plugin asks ahead, a few a frame (`queue`,
`resolve`), so that loading thermals seldom has to; the sun is read at the cell, before asking.

**In wind** X-Plane's clouds drift, and faster than the wind: about 1.75 times the wind 900 m over
the ground, in its direction, whatever their base (E8, 2026-12-01: 1.63-1.89 times in winds the same
at every height, and in shear the wind at that height; `cloud_drift`). So the map lives in a frame
that drifts with the clouds (`drift`, an `AirDrift` the adapter carries at their drift from the
sweep on): its spots stay with their clouds, a thermal is born where its cloud is at its birth, and
X-Plane is asked about the cloud where it is now. Once born, a thermal goes with the air, as every
thermal does, so the glider circling it stays in it; its cloud runs on ahead of it, so an older
thermal is upwind of its cloud (Juan Luis's choice, 2026-12-01: flyable first). How far is set by
its life: they part at the clouds' drift less the air's, 0.75 times the wind at 900 m, 2.3 km in 10
min at 10 kt, and with lives up to 30 min many thermals ended kilometres upwind in clear sky while
their cloud had none (Neon's audit, 2026-12-07, T7). So a map in wind shortens its thermals' lives
(`spot_lives`), fixed when it is made from how its clouds drift then, so that one ends at most
`SPOT_APART_M` from its cloud, never under `SPOT_LIFE_MIN_S`; the share of the time a spot works
stays, so its thermals come as often as they are shorter. At 10 kt they live 5-11 min (were 12-30). A later sweep's map
takes over for the births from when it is put in use (`t_from`); the thermals already born go on
(`field.ThermalField.inherit`).

Pure Python: no `xp`.
"""

import collections
import math
import time

from . import sun
from .field import CARRIER_MIN_LIFE_S, Thermal
from .geo import wrap_lon_deg
from .hotspots import HOTSPOT_STREAM, Hotspot, HotspotSet, _carrier_gains, chunk_of
from .rng import SplitMix64, hash_key
from .wind import AirDrift, layer_wind

CELL_MIN = 0.02  # a share of cloud over this is cloud (E7: X-Plane's own boundary)
SHARE_FULL = 0.3  # from this share a cell is all cloud in a picture (E7: 0.94-1.00)
LATTICE_DEG = 1.0 / 60.0  # one minute of latitude
LATTICE_M = 1856.0  # the same both ways (E7)
CELL_KM2 = (LATTICE_M / 1000.0) ** 2
TRIES = 6  # points drawn in the cell for each thermal, the cloudiest taken
SPOT_STREAM = 0x53504F54  # part of every spot's key, beside the hotspots'
CYCLE_STREAM = 1  # and of its cycle's, apart from its thermals'
KEY_PER_DEG = 600.0  # a cell's key: its place to a tenth of a minute (185 m or less)
MARGIN_M = 1400.0  # a spot's thermals are born within its cell: half its diagonal, 1312 m
RESOLVED_MAX = 200000  # births whose place is kept, at most (a long flight keeps some thousands)
PROBE_KEEP_M = 100.0  # two maps asked within this of each other's height ask at the same height

# Per level: spots in a cell all cloud, and the share of the time each works (first guesses: "lift
# under most clouds on low and about half on high", the spec's criterion), in a sky of this depth
# (the levels' w* are set there too, `xpsky.ZI_REF_M`). Two each since the thermals were widened to
# 2.5 on low and 2.0 on medium (2026-12-05; they were 4 and 3 at 2.0 and 1.5): the ground they cover
# went from 0.48 to 0.37 under a closed layer on low and from 0.18 to 0.21 on medium, where three
# would have taken low over the field's cap (`field.MAX_SINK_FRAC`).
LEVEL_SPOTS = {"low": (2, 0.8), "medium": (2, 0.7), "high": (2, 0.5)}
SPOT_ZI_REF_M = 2000.0
# X-Plane's clouds drift at this times the wind this high over the ground (E8).
CLOUD_DRIFT_FACTOR = 1.75
CLOUD_DRIFT_HEIGHT_M = 900.0
# In wind a spot's thermal ends at most this far upwind of its cloud (`spot_lives`), and lives at
# least this long: Allen's shortest, the field's default `lifetime_min_s`. 2.5 km gives the 6-10 min
# Neon proposed at 12-15 kt (9.0 and 7.2 min), and about half the time a spot's thermal lives it is
# within 1 km of its cloud, against 14-21 % at 10-15 kt with the field's lives.
SPOT_APART_M = 2500.0
SPOT_LIFE_MIN_S = 300.0
KEEP_STREAM = 2  # part of the key of the stream that leaves a birth out in a deeper sky (`spot_keep`)


def cloud_drift(heights_m, east_ms, north_ms):
    """How X-Plane's clouds drift (m/s toward east and north), from its layers of wind: heights over
    the ground, ascending, and their winds (`adapter.core.wind_layers`). (0, 0) with no layer."""
    if not heights_m:
        return 0.0, 0.0
    east, north = layer_wind(CLOUD_DRIFT_HEIGHT_M, heights_m, east_ms, north_ms)
    return CLOUD_DRIFT_FACTOR * east, CLOUD_DRIFT_FACTOR * north


def spot_lives(lives, cloud_e_ms, cloud_n_ms):
    """(shortest, longest) life (s) of a cloud spot's thermals while X-Plane's clouds drift at
    (cloud_e_ms, cloud_n_ms), from the field's `lives`. A thermal goes with the air and its cloud at
    `CLOUD_DRIFT_FACTOR` times it, so they part at the cloud's speed times (1 - 1/factor); the
    longest life is the time to part by `SPOT_APART_M`, the shortest shrinks with it in proportion,
    neither under `SPOT_LIFE_MIN_S` nor longer than the field's. With our wind off the thermals stay
    still and part from their clouds faster than this; that setting is for tests."""
    lo, hi = lives
    apart_ms = math.hypot(cloud_e_ms, cloud_n_ms) * (1.0 - 1.0 / CLOUD_DRIFT_FACTOR)
    if not apart_ms * hi > SPOT_APART_M:  # calm, slow, or not a number: as the field's
        return lo, hi
    longest = max(SPOT_APART_M / apart_ms, SPOT_LIFE_MIN_S)
    return min(max(lo * longest / hi, SPOT_LIFE_MIN_S), longest), longest


def spot_keep(zi_m):
    """The share of the spots' births that happen in a sky zi_m deep: all up to `SPOT_ZI_REF_M`,
    then (SPOT_ZI_REF_M / zi_m)^2. A thermal's radius grows with zi (Allen's Eq. 12), so in a deeper
    sky the same births would cover (zi / SPOT_ZI_REF_M)^2 as much of the ground: at a 3500 m base on
    low they covered more than all of it, and the sink between them has no answer there (Eq. 21).
    Fewer and wider keeps what a cloud has of lift and the sink between them as at the reference,
    as the random field's density follows zi (`field.thermal_density_per_km2`)."""
    if not zi_m > SPOT_ZI_REF_M:
        return 1.0
    return (SPOT_ZI_REF_M / zi_m) ** 2


def spots_in(share, full_count):
    """How many spots a cell with this share of cloud holds: `full_count` all cloud, fewer partly,
    at least one; none for a cell that is not cloud."""
    if not share > CELL_MIN:
        return 0
    return max(1, round(full_count * min(1.0, share / SHARE_FULL)))


def cell_key(lat, lon):
    """A lattice point's canonical key: its place to a tenth of a minute, the longitude wrapped so
    that 180 E and 180 W are one. The lattice's points are 1856 m apart, so no two share a key."""
    half = round(180.0 * KEY_PER_DEG)
    j = round(wrap_lon_deg(lon) * KEY_PER_DEG)
    return round(lat * KEY_PER_DEG), (j + half) % (2 * half) - half


class CloudPoint:
    """One point of X-Plane's map: lat, lon (degrees), base and top (m MSL), share of cloud (0-1)."""

    __slots__ = ("lat", "lon", "base_m", "top_m", "share")

    def __init__(self, lat, lon, base_m, top_m, share):
        self.lat = float(lat)
        self.lon = float(lon)
        self.base_m = float(base_m)
        self.top_m = float(top_m)
        self.share = float(share)

    def valid(self):
        return (math.isfinite(self.lat) and math.isfinite(self.lon) and abs(self.lat) <= 90.0
                and abs(self.lon) <= 180.0 and math.isfinite(self.share) and math.isfinite(self.base_m))


class CloudMap(HotspotSet):
    """X-Plane's cloud map as cloud spots (a `HotspotSet`).

    points: `CloudPoint`s of one sweep, the clear ones too. level: (spots in a cell all cloud, duty),
    `LEVEL_SPOTS`'s. cloud_at(lat, lon): X-Plane's cloud at a point, a number, more is more cloud;
    None: the first point drawn. probe_m: the height `cloud_at` asks at (m MSL), for comparing maps.
    box: (lat, lon, half_lat_deg, half_lon_deg) the points were kept in; None: everywhere.
    drift: the `AirDrift` of the clouds since the sweep (its spots' places are where the clouds were
    then); None: a new one, still. Every place the map holds is in that frame; the ground's are
    carried into it (`to_map`). How fast it drifts when the map is made sets its thermals' lives
    for good (`cloud_ms`, `spot_lives`): a later wind is a later sweep's.
    """

    margin_m = MARGIN_M

    def __init__(self, points, level, cloud_at=None, probe_m=None, box=None, name="X-Plane's clouds",
                 spots=None, drift=None):
        """spots: the points' `_Spots` already gathered (`MapBuild`), in place of points."""
        if spots is None:
            spots = _Spots(level)
            spots.add(points)
        super().__init__(spots.spots, 0, name, index=spots.index)
        self.shares = spots.shares
        self.cells = spots.cells
        self.duty_of = spots.duty_of  # spot key -> the share of the time it works
        self.points = len(spots.seen)
        self.cloud_at = cloud_at
        self.probe_m = probe_m
        self.box = box
        self.drift = AirDrift() if drift is None else drift
        self.cloud_ms = (self.drift.wind_e_ms, self.drift.wind_n_ms)  # its clouds' drift as made
        self.t_from = None  # births before this sky time are an earlier map's; None: all are this one's
        self.base_m = _median(spots.bases)
        self._resolved = {}  # (seed, day, spot key, chunk, n) -> (lat, lon) of the birth, or None
        self._queue = collections.deque()
        self._queued = set()
        self.calls = 0  # cloud_at asked, in all
        self.calls_loading = 0  # of them while thermals loaded (not asked ahead)

    # --- what it covers ------------------------------------------------------

    def area_km2(self):
        """The map's own area: its points' cells, clear ones included."""
        return max(self.points * CELL_KM2, 1.0)

    def covers(self, lat, lon, t=None):
        """Is the ground at (lat, lon) in the map's box, at sky time t as the clouds have drifted
        (None: as swept)? Outside it the map says nothing."""
        if t is not None:
            lat, lon = self.to_map(lat, lon, t)
        if self.box is None:
            return True
        lat0, lon0, half_lat, half_lon = self.box
        return abs(lat - lat0) <= half_lat and abs(wrap_lon_deg(lon - lon0)) <= half_lon

    def keys(self):
        return self.duty_of.keys()

    def to_map(self, lat, lon, t):
        """A point of the ground at sky time t, in the map's frame: where it was against the clouds
        when they were swept."""
        return self.drift.to_air_at(lat, lon, t)

    def still(self):
        """Have the clouds not drifted since the sweep, and are they not drifting?"""
        d = self.drift
        return d.dlat_deg == 0.0 and d.dlon_deg == 0.0 and d.wind_e_ms == 0.0 and d.wind_n_ms == 0.0

    def alive_per_km2(self, zi_m=None):
        """The spots' thermals alive on average per km2 over the map's area, in a sky zi_m deep
        (`spot_keep`); None: every birth."""
        alive = super().alive_per_km2()
        return alive if zi_m is None else alive * spot_keep(zi_m)

    # --- cycles and births ---------------------------------------------------------

    def lives_of(self, config):
        """Shorter in wind, so a thermal dies before it is far from its cloud (`spot_lives`)."""
        return spot_lives(super().lives_of(config), *self.cloud_ms)

    def _cycle_rng(self, config, h, chunk):
        return SplitMix64(hash_key(config.seed, config.day, HOTSPOT_STREAM, SPOT_STREAM, CYCLE_STREAM,
                                   *h.key, chunk))

    def _births(self, config, index, slot):
        """(chunk, n, birth, life) of spot `index`'s thermals born in time slot `slot`, those the
        sky's depth keeps (`spot_keep`), from `t_from` on."""
        h = self.hotspots[index]
        t0 = slot * config.slot_s
        t1 = t0 + config.slot_s
        keep = spot_keep(config.zi_m)
        if self.t_from is not None:
            t0 = max(t0, self.t_from)
        return [(chunk, k, birth, life)
                for chunk in range(chunk_of(h.lon, t0), chunk_of(h.lon, t1) + 1)
                for k, birth, life in self.cycle_of(config, index, chunk)
                if t0 <= birth < t1 and (keep >= 1.0 or self._kept(config, h, chunk, k, keep))]

    @staticmethod
    def _kept(config, h, chunk, k, keep):
        """Is this birth one of the share `keep` that happens? A stream of its own, drawn once: a
        deeper sky keeps some of what a shallower one keeps, never others."""
        rng = SplitMix64(hash_key(config.seed, config.day, HOTSPOT_STREAM, SPOT_STREAM, KEEP_STREAM,
                                  *h.key, chunk, k))
        return rng.uniform() < keep

    def _sunlit(self, config, h, birth):
        """The sun read at the spot's cell: the same answer before and after asking X-Plane."""
        return config.sun_min_deg is None or sun.sunlit(h.lat, h.lon, config.day, birth, config.sun_min_deg)

    def _draw(self, config, h, chunk, k):
        """The birth's stream, and the `TRIES` points of its cell drawn from it first."""
        rng = SplitMix64(hash_key(config.seed, config.day, HOTSPOT_STREAM, SPOT_STREAM, *h.key, chunk, k))
        half_lat = 0.5 * LATTICE_DEG
        half_lon = min(half_lat / max(math.cos(math.radians(h.lat)), 1e-6), 180.0)
        places = []
        for _ in range(TRIES):
            lat = h.lat + half_lat * (2.0 * rng.uniform() - 1.0)
            lon = h.lon + half_lon * (2.0 * rng.uniform() - 1.0)
            places.append((min(max(lat, -90.0), 90.0), wrap_lon_deg(lon)))
        return rng, places

    def generate(self, config, index, slot, air_at=None, cycle=None, accept=None):
        """Thermals of spot `index` born in time slot `slot`: as a hotspot's, born in its cell where
        X-Plane has the most cloud of `TRIES` points, the cell where its clouds have drifted by then.
        accept(lat, lon, birth), in the air's frame as the field gives it its own thermals: False
        leaves one out (water)."""
        h = self.hotspots[index]
        if config.depth_cycle and cycle is None:
            cycle = config.cycle()
        sky = config.sky
        thermals = []
        for chunk, k, birth, life in self._births(config, index, slot):
            if not self._sunlit(config, h, birth):
                continue
            rng, places = self._draw(config, h, chunk, k)
            # As a cloud's: drawn with the life the field would have given it, not the wind's.
            wgain, rgain = _carrier_gains(rng, config, max(life, CARRIER_MIN_LIFE_S))
            found = self._place(config, h, chunk, k, places, loading=True)
            if found is None:
                continue  # X-Plane has no cloud in this cell now: the blue field is there
            lat, lon = self.drift.to_ground_at(*found, birth)  # where its cloud is then
            if air_at is not None:
                lat, lon = air_at(lat, lon, birth)
            if accept is not None and not accept(lat, lon, birth):
                continue
            depth = cycle.depth_share(lat, lon, birth) if config.depth_cycle else 1.0
            thermals.append(Thermal(lat, lon, birth, birth + life, wgain, rgain,
                                    sky.carrier_gain, sky.carrier_stretch, depth))
        return thermals

    # --- where in its cell: asked once, kept -------------------------------------------

    def _place(self, config, h, chunk, k, places, loading=False):
        key = (config.seed, config.day, h.key, chunk, k)
        try:
            return self._resolved[key]
        except KeyError:
            pass
        if len(self._resolved) >= RESOLVED_MAX:
            self._resolved.clear()
        calls = self.calls
        found = self._cloudiest(places)
        if loading:
            self.calls_loading += self.calls - calls
        self._resolved[key] = found
        return found

    def queue(self, config, keys, lat=None, lon=None):
        """Ask ahead where the thermals of these (prefix, spot, slot) keys are born: the nearest
        spots to (lat, lon) first. `resolve` asks."""
        if self.cloud_at is None:
            return
        if lat is not None:
            lat, lon = self.drift.to_air(lat, lon)  # the aircraft against the clouds now
        found = []
        for _, index, slot in keys:
            h = self.hotspots[index]
            for chunk, k, birth, _ in self._births(config, index, slot):
                key = (config.seed, config.day, h.key, chunk, k)
                if key in self._resolved or key in self._queued or not self._sunlit(config, h, birth):
                    continue
                self._queued.add(key)
                d = 0.0 if lat is None else (h.lat - lat) ** 2 + (wrap_lon_deg(h.lon - lon) * math.cos(math.radians(lat))) ** 2
                found.append((d, key, config, index, chunk, k))
        found.sort(key=lambda item: item[0])
        self._queue.extend(item[1:] for item in found)

    @property
    def queued(self):
        return len(self._queue)

    def resolve(self, max_calls):
        """Ask X-Plane about the births queued, up to about `max_calls` calls (whole births).
        Returns the calls made."""
        calls = self.calls
        while self._queue and self.calls - calls < max_calls:
            key, config, index, chunk, k = self._queue.popleft()
            self._queued.discard(key)
            if key in self._resolved:
                continue
            h = self.hotspots[index]
            _, places = self._draw(config, h, chunk, k)
            self._place(config, h, chunk, k, places)
        return self.calls - calls

    def same_height(self, other):
        """Did the two maps ask X-Plane at the same height, within `PROBE_KEEP_M`? (Two maps without
        a height did.) A cloud base read a little differently is the same height: the float to the
        metre was too strict (Gemini's audit, 2026-12-02)."""
        a, b = self.probe_m, other.probe_m
        if a is None or b is None:
            return a is None and b is None
        return abs(a - b) < PROBE_KEEP_M

    def adopt(self, old):
        """Take over what an earlier map found for the spots this one keeps, so a thermal alive when
        the new map comes stays where it is. Only from a map that asked at the same height, in calm."""
        if old is None or not self.same_height(old) or not (old.still() and self.still()):
            return  # in wind the same cell is another cloud in each map
        keys = self.keys()
        for key, found in old._resolved.items():
            if key[2] in keys:
                self._resolved.setdefault(key, found)

    def _cloudiest(self, places):
        """The place with the most of X-Plane's cloud; None if X-Plane answered and has none at any
        of them (a cell that is cloud only at its edge, or no more); the first if it never answered."""
        if self.cloud_at is None:
            return places[0]
        best, best_v = None, -math.inf
        drift = self.drift
        for lat, lon in places:
            self.calls += 1
            try:
                v = self.cloud_at(*drift.to_ground(lat, lon))  # its cell where the clouds are now
                v = None if v is None else float(v)
            except Exception:  # what X-Plane says only chooses; a failed answer is no answer
                v = None
            if v is None or not math.isfinite(v):
                continue
            if v > best_v:  # the first of equals: the same choice whatever the answers' noise
                best, best_v = (lat, lon), v
        if best is None:
            return places[0]
        return best if best_v > CELL_MIN else None


class _Spots:
    """A sweep's points gathered into cloud spots, as many at a time as given (`add`)."""

    __slots__ = ("full_count", "duty", "spots", "shares", "bases", "duty_of", "index", "seen", "cells")

    def __init__(self, level):
        self.full_count, self.duty = level
        self.spots = []
        self.shares = []
        self.bases = []  # the cloud points' bases, every one: their median is the map's
        self.duty_of = {}
        self.index = {}  # `HotspotSet`'s, made as the spots come
        self.seen = set()
        self.cells = 0

    def add(self, points):
        full_count, duty, spots, seen, index = self.full_count, self.duty, self.spots, self.seen, self.index
        for p in points:
            if not p.valid():
                continue
            if p.share > CELL_MIN:
                self.bases.append(p.base_m)
            key = cell_key(p.lat, p.lon)
            if key in seen:
                continue
            seen.add(key)
            n = spots_in(p.share, full_count)
            if n:
                self.cells += 1
            for k in range(n):
                # At the cell's key, within 93 m of the point: nothing hangs on the floats' last bits.
                h = Hotspot(key[0] / KEY_PER_DEG, key[1] / KEY_PER_DEG, p.base_m, duty)
                h.key = (key[0], key[1], k)  # the cell and its number in it
                index.setdefault(HotspotSet._cell(h.lat, h.lon), []).append(len(spots))
                spots.append(h)
                self.shares.append(p.share)
                self.duty_of[h.key] = h.p


# A sweep is some 12 000 points, and making its map at once took 15-30 ms, a hitch. `MapBuild`
# makes it over several frames instead, this many points at a time until its time is spent.
BUILD_POINTS = 500


class MapBuild:
    """A `CloudMap` made a part at a time: `step` each frame until it gives the map. Its arguments
    are `CloudMap`'s; the map is the one `CloudMap` would make of the same points at once."""

    def __init__(self, points, level, cloud_at=None, probe_m=None, box=None, name="X-Plane's clouds",
                 drift=None):
        self.points = points
        self.args = (level, cloud_at, probe_m, box, name, drift)
        self._spots = _Spots(level)
        self._next = 0

    def step(self, budget_s, clock=time.perf_counter):
        """Gather points until budget_s (s) is spent, at least `BUILD_POINTS`. The map once all are
        gathered, else None."""
        points, t0 = self.points, clock()
        while self._next < len(points):
            end = self._next + BUILD_POINTS
            self._spots.add(points[self._next:end])
            self._next = min(end, len(points))
            if self._next < len(points) and clock() - t0 >= budget_s:
                return None
        level, cloud_at, probe_m, box, name, drift = self.args
        return CloudMap(None, level, cloud_at, probe_m, box, name, spots=self._spots, drift=drift)


def _median(values):
    values = sorted(values)
    if not values:
        return None
    k = len(values) // 2
    return values[k] if len(values) % 2 else 0.5 * (values[k - 1] + values[k])
