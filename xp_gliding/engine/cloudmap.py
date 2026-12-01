"""X-Plane's own cloud map: where X-Plane draws its cumulus, as places that fire thermals.

X-Plane answers a "RADR" request on its network port with a lattice of points around the aircraft
(Laminar, "Exchanging Data with X-Plane"): each with its longitude, latitude, cloud base and top
(m MSL, in 500 m boxes) and the share of cloud seen from above. Measured in X-Plane 12.4.4 (E7,
2026-12-01): a lattice of one minute of latitude (1.86 km), 443 x 560 km around the aircraft; a
point's share follows the cloud drawn in its cell (correlation 0.80), masses over 2 km are all
there, clouds under 1 km almost never (the interfaces do not see them).

Each lattice cell with a share over `CELL_MIN` holds **cloud spots**: hotspots (`hotspots.py`) that
fire thermals one at a time, in cycles, the share of the time each works the level's. A cell all
cloud has the level's number of spots, one partly cloud fewer, at least one (`spots_in`), so a cloud
has several thermals at once and a mass several cells wide many. A spot is keyed by its cell and
its number in it, so the same cell in a later sweep has the same spots, with the same thermals; a
share that moved a little changes at most the count, and the spots kept keep their cycles.

The numbers: the random field at medium has about 0.5 thermals per km2 that would carry a cloud
(zi 1850 m), and X-Plane drew cloud over 16 % of the ground under a 0.4 layer (E7, 2026-12-01). One
spot per cell all cloud left about a twentieth of those (7 thermals against 340 blue ones in a
45 x 26 km picture, the first check); the levels' counts put about 1 to 3 at once in a cell all
cloud (0.3 to 0.9 a km2 of cloud), dense enough that a cloud works, not so dense that its thermals
melt into one.

A spot's thermal is born in its cell, where X-Plane has cloud: `TRIES` points drawn in the cell,
and with `cloud_at(lat, lon)` (X-Plane's cloud at a point, from the adapter) the one with the most
cloud is taken; if none has any, the thermal is not born (a cell with cloud only at its edge would
put it on clear ground: 43 % of them under cloud in the second check, against 96 %); without
`cloud_at`, or if it never answers, the first. All the draws are made first, so `cloud_at` never moves the
random stream: the same map, seed and date give the same thermals, and what X-Plane says only
chooses among them.

No wind yet: a spot's thermal is placed in the air where its ground is at its birth (`air_at`), as a
hotspot's. X-Plane's clouds drift at about twice the wind (E2, E7), so in wind its thermals would
leave their cloud: the next step.

Pure Python: no `xp`.
"""

import math

from . import sun
from .field import Thermal
from .geo import wrap_lon_deg
from .hotspots import HOTSPOT_STREAM, Hotspot, HotspotSet, _carrier_gains, chunk_of
from .rng import SplitMix64, hash_key

CELL_MIN = 0.02  # a share of cloud over this is cloud (E7: X-Plane's own boundary)
SHARE_FULL = 0.3  # from this share a cell is all cloud in a picture (E7: 0.94-1.00)
LATTICE_DEG = 1.0 / 60.0  # one minute of latitude
TRIES = 6  # points drawn in the cell for each thermal, the cloudiest taken
SPOT_STREAM = 0x53504F54  # part of every spot thermal's key, beside the hotspots'
SPOT_KEY_STEP_DEG = 1e-4  # a cell's spots stand this far apart (11 m), which keys each its own

# Per level: spots in a cell all cloud, and the share of the time each works (first guesses: "lift
# under most clouds on low and about half on high", the spec's criterion).
LEVEL_SPOTS = {"low": (4, 0.8), "medium": (3, 0.7), "high": (2, 0.5)}


def spots_in(share, full_count):
    """How many spots a cell with this share of cloud holds: `full_count` all cloud, fewer partly,
    at least one; none for a cell that is not cloud."""
    if not share > CELL_MIN:
        return 0
    return max(1, round(full_count * min(1.0, share / SHARE_FULL)))


class CloudPoint:
    """One point of X-Plane's map: lat, lon (degrees), base and top (m MSL), share of cloud (0-1)."""

    __slots__ = ("lat", "lon", "base_m", "top_m", "share")

    def __init__(self, lat, lon, base_m, top_m, share):
        self.lat = float(lat)
        self.lon = float(lon)
        self.base_m = float(base_m)
        self.top_m = float(top_m)
        self.share = float(share)


class CloudMap(HotspotSet):
    """X-Plane's cloud map as cloud spots (a `HotspotSet`).

    points: `CloudPoint`s of one sweep. level: (spots in a cell all cloud, duty), `LEVEL_SPOTS`'s.
    cloud_at(lat, lon):
    X-Plane's cloud at a point, any number, more is more cloud; None: the first point drawn.
    extent_km2: the area the sweep covered, over which the spots' thermals are counted for the sink
    between thermals; None: the points' bounding box.
    """

    def __init__(self, points, level, cloud_at=None, extent_km2=None, name="X-Plane's clouds"):
        full_count, duty = level
        spots = []
        self.shares = []
        self.centres = []  # each spot's cell centre (lat, lon): its thermals are born in that cell
        self.cells = 0
        for p in points:
            if not (math.isfinite(p.lat) and math.isfinite(p.lon) and abs(p.lat) <= 90.0 and abs(p.lon) <= 180.0):
                continue
            n = spots_in(p.share, full_count)
            if n:
                self.cells += 1
            for k in range(n):
                spots.append(Hotspot(p.lat + k * SPOT_KEY_STEP_DEG, p.lon, p.base_m, duty))
                self.shares.append(p.share)
                self.centres.append((p.lat, p.lon))
        super().__init__(spots, 0, name)
        self.cloud_at = cloud_at
        self.points = len(points)
        self._extent_km2 = extent_km2
        self.base_m = _median([p.base_m for p in points if p.share > CELL_MIN])

    def area_km2(self):
        if self._extent_km2 is not None:
            return max(self._extent_km2, 1.0)
        return super().area_km2()

    def generate(self, config, index, slot, air_at=None, cycle=None):
        """Thermals of spot `index` born in time slot `slot`: as a hotspot's, born in its cell where
        X-Plane has the most cloud of `TRIES` points."""
        h = self.hotspots[index]
        lat_c, lon_c = self.centres[index]
        if config.depth_cycle and cycle is None:
            cycle = config.cycle()
        t0 = slot * config.slot_s
        t1 = t0 + config.slot_s
        half_lat = 0.5 * LATTICE_DEG
        half_lon = half_lat / max(math.cos(math.radians(lat_c)), 1e-6)
        sky = config.sky
        thermals = []
        for chunk in range(chunk_of(h.lon, t0), chunk_of(h.lon, t1) + 1):
            for k, birth, life in self.cycle_of(config, index, chunk):
                if not t0 <= birth < t1:
                    continue
                rng = SplitMix64(hash_key(config.seed, config.day, HOTSPOT_STREAM, SPOT_STREAM,
                                          h.key[0], h.key[1], chunk, k))
                places = [(lat_c + half_lat * (2.0 * rng.uniform() - 1.0),
                           wrap_lon_deg(lon_c + half_lon * (2.0 * rng.uniform() - 1.0))) for _ in range(TRIES)]
                wgain, rgain = _carrier_gains(rng, config, life)
                found = self._cloudiest(places)
                if found is None:
                    continue  # X-Plane has no cloud in this cell now: the blue field is there
                lat, lon = found
                if config.sun_min_deg is not None and not sun.sunlit(lat, lon, config.day, birth,
                                                                      config.sun_min_deg):
                    continue
                if air_at is not None:
                    lat, lon = air_at(lat, lon, birth)
                depth = cycle.depth_share(lat, lon, birth) if config.depth_cycle else 1.0
                thermals.append(Thermal(lat, lon, birth, birth + life, wgain, rgain,
                                        sky.carrier_gain, sky.carrier_stretch, depth))
        return thermals

    def _cloudiest(self, places):
        """The place with the most of X-Plane's cloud; None if X-Plane answered and has none at any
        of them (a cell that is cloud only at its edge, or no more); the first if it never answered."""
        if self.cloud_at is None:
            return places[0]
        best, best_v, answered = places[0], -math.inf, False
        for lat, lon in places:
            try:
                v = float(self.cloud_at(lat, lon))
                answered = answered or math.isfinite(v)
            except Exception:  # what X-Plane says only chooses; a failed answer chooses nothing
                v = -math.inf
            if v > best_v:  # the first of equals: the same choice whatever the answers' noise
                best, best_v = (lat, lon), v
        if answered and not best_v > CELL_MIN:
            return None
        return best


def _median(values):
    values = sorted(values)
    if not values:
        return None
    k = len(values) // 2
    return values[k] if len(values) % 2 else 0.5 * (values[k - 1] + values[k])
