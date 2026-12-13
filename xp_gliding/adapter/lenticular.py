"""One optional lens on a trapped wave. No xp. Uses the same sky service as the cumulus.

A visual experiment with an assumed moist layer. For a sinusoidal train the
displacement crest is a quarter wavelength downwind of the strongest climb.
This is approximate over terrain. Never use the pilot's height as the cloud level.
"""

import math
from typing import NamedTuple

from ..engine.wave import felt_marks
from ..engine.wave_terrain import STRIP_SPACING_M, TerrainWave
from .clouds import DATAREFS

REACH_M = 32000.0  # inside the object's 40 km LOD
CLEARANCE_M = 500.0
# A new survey moves its strip grid with the pilot. Allow half a strip of
# change along the ridge, with tighter limits across the wave and in height.
MATCH_ALONG_M = 0.5 * STRIP_SPACING_M + 250.0
MATCH_DOWNWIND_M = 850.0
MATCH_HEIGHT_M = 150.0
MATCH_HEADING_DEG = 8.0
# Feeding. The object's particles live TTL_S on average (tools/make_lenticular.py writes it into
# lenticular.pss); at rate 1 a lens holds its steady number. Where it first appears or moves to,
# it is fed FILL_RATE times faster for TTL_S / FILL_RATE, so it stands whole within seconds
# instead of filling in as loose puffs over a whole life, then rests for REST_S, while those
# particles of one age go, and is fed at rate 1 after that (as the cumulus are, engine/clouds.py).
TTL_S = 20.0
FILL_RATE = 5.0
FILL_S = TTL_S / FILL_RATE
REST_S = 0.4 * TTL_S


class Site(NamedTuple):
    key: tuple
    lat: float
    lon: float
    msl_m: float
    heading: float


def site_for(wave, handover, lat, lon, peak_ms, previous=None):
    """Keep the same band and station while in range. Otherwise choose a nearby strong band."""
    if not wave.active or not wave.trapped or peak_ms <= 0:
        return None
    level = max(wave.ridge.crest_msl_m + CLEARANCE_M, wave.layer_top_msl_m())
    e, n = wave.frame.to_enu(lat, lon)
    shift = wave.wavelength_m / 4
    heading = math.degrees(math.atan2(wave.down_e, wave.down_n)) % 360

    def candidates(centre):
        for key, x, y, lift in felt_marks(wave, handover, *centre, level, peak_ms):
            x += shift * wave.down_e
            y += shift * wave.down_n
            distance = math.hypot(x - e, y - n)
            if distance > REACH_M:
                continue
            yield Site(key, *wave.frame.to_latlon(x, y), level, heading), lift, distance, x, y

    if previous is not None:
        pe, pn = wave.frame.to_enu(previous.lat, previous.lon)
        # Search around the cloud, so flying along a ridge doesn't drag the lens
        # along with the moving window of training marks.
        nearby = (previous.lat, previous.lon)
        in_range = math.hypot(pe - e, pn - n) <= REACH_M
        if isinstance(wave, TerrainWave):
            if in_range:
                # The new plan's marks can be absent until the old air has
                # blended out. Keep the old site while that happens.
                if wave.previous is not None:
                    return previous
                turn = abs((heading - previous.heading + 180.0) % 360.0 - 180.0)
                if turn <= MATCH_HEADING_DEG and abs(level - previous.msl_m) <= MATCH_HEIGHT_M:
                    matches = []
                    for site, _, _, x, y in candidates(nearby):
                        de, dn = x - pe, y - pn
                        down = (de * wave.down_e + dn * wave.down_n) / MATCH_DOWNWIND_M
                        along = (de * wave.axis_e + dn * wave.axis_n) / MATCH_ALONG_M
                        if abs(down) <= 1.0 and abs(along) <= 1.0:
                            matches.append((down * down + along * along, site.key))
                    if matches:
                        return previous._replace(key=min(matches)[1])
        else:
            for site, _, _, x, y in candidates(nearby):
                if site.key == previous.key:
                    if (in_range and heading == previous.heading and abs(level - previous.msl_m) < 25
                            and math.hypot(x - pe, y - pn) < 100):
                        return previous
                    return site
    best = max(candidates((lat, lon)), key=lambda item: (item[1], -item[2]), default=None)
    return best[0] if best else None


class Lenticular:
    def __init__(self, sky, path, log=print):
        self.sky, self.path, self.log = sky, path, log
        self.site = self.instance = self.obj = None
        self.loading = self.failed = False
        self.rate = 0.0  # what the instance is fed at, in multiples of the steady rate
        self.fill_until = self.rest_until = 0.0

    def _loaded(self, obj, path):
        self.loading = False
        if self.site is None:
            if obj is not None:
                self.sky.unload(obj)
        elif obj is None:
            self.failed = True
            self.log(f"could not load {path}, lenticular off")
        else:
            self.obj = obj

    def update(self, wave, handover, s, peak_ms, now):
        """At most once a second; now: seconds, monotonic. A moved emitter leaves its old
        particles to expire in place and fills fast where it goes."""
        if self.failed:
            return
        target = site_for(wave, handover, s.lat, s.lon, peak_ms, self.site)
        if target is None:
            self.clear()
            return
        # Only the pose matters to X-Plane. A fresh survey also changes the
        # band key when the cloud itself has stayed in exactly the same place.
        moved = self.site is None or target[1:] != self.site[1:]
        if moved:
            ground = self.sky.ground_m(target.lat, target.lon)
            if ground is None or target.msl_m - ground < CLEARANCE_M:
                self.clear()
                return
        self.site = target
        if self.obj is None and not self.loading:
            self.loading = True
            self.sky.load_file_async(self.path, self._loaded)
        if self.obj is not None and self.instance is None:
            self.instance = self.sky.create(self.obj, DATAREFS)
            if self.instance is None:
                self.failed = True
                self.log("could not create lenticular instance")
                return
            self.sky.auto_shift(self.instance)
            moved = True
        if self.instance is None:
            return
        if moved:
            self.fill_until = now + FILL_S
            self.rest_until = self.fill_until + REST_S
        rate = FILL_RATE if now < self.fill_until else 0.0 if now < self.rest_until else 1.0
        if moved or rate != self.rate:
            self.rate = rate
            # From the site each time: X-Plane may have shifted its local origin since the move.
            xyz = self.sky.world_to_local(self.site.lat, self.site.lon, self.site.msl_m)
            self.sky.set_position(self.instance, *xyz, (rate, 1.0), heading=self.site.heading)

    def clear(self):
        if self.instance is not None:
            self.sky.destroy(self.instance)
        self.site = self.instance = None
        self.rate = 0.0
        self.failed = False

    def shutdown(self):
        self.clear()
        if self.obj is not None:
            self.sky.unload(self.obj)
            self.obj = None
