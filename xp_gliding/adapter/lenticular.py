"""One optional lens on a trapped wave. No xp. Uses the same sky service as the cumulus.

A visual experiment with an assumed moist layer. For a sinusoidal train the
displacement crest is a quarter wavelength downwind of the strongest climb.
This is approximate over terrain. Never use the pilot's height as the cloud level.
"""

import math
from typing import NamedTuple

from ..engine.wave import felt_marks
from .clouds import DATAREFS

REACH_M = 32000.0  # inside the object's 40 km LOD
CLEARANCE_M = 500.0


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
            yield Site(key, *wave.frame.to_latlon(x, y), level, heading), lift, distance

    if previous is not None:
        # Search around the cloud, so flying along a ridge doesn't drag the lens
        # along with the moving window of training marks.
        for site, _, _ in candidates((previous.lat, previous.lon)):
            if site.key == previous.key:
                # Small shifts during weather updates must not empty a 20 s emitter.
                pe, pn = wave.frame.to_enu(previous.lat, previous.lon)
                se, sn = wave.frame.to_enu(site.lat, site.lon)
                if (site.heading == previous.heading and abs(site.msl_m - previous.msl_m) < 25
                        and math.hypot(se - pe, sn - pn) < 100):
                    return previous
                return site
    best = max(candidates((lat, lon)), key=lambda item: (item[1], -item[2]), default=None)
    return best[0] if best else None


class Lenticular:
    def __init__(self, sky, path, log=print):
        self.sky, self.path, self.log = sky, path, log
        self.site = self.instance = self.obj = None
        self.loading = self.failed = False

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

    def update(self, wave, handover, s, peak_ms):
        """At most once a second. Replacing an instance also removes its old, windless particles."""
        if self.failed:
            return
        target = site_for(wave, handover, s.lat, s.lon, peak_ms, self.site)
        if target is None:
            self.clear()
            return
        if target != self.site:
            self.clear()
            ground = self.sky.ground_m(target.lat, target.lon)
            if ground is None or target.msl_m - ground < CLEARANCE_M:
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
            xyz = self.sky.world_to_local(target.lat, target.lon, target.msl_m)
            self.sky.set_position(self.instance, *xyz, (1.0, 1.0), heading=target.heading)

    def clear(self):
        if self.instance is not None:
            self.sky.destroy(self.instance)
        self.site = self.instance = None
        self.failed = False

    def shutdown(self):
        self.clear()
        if self.obj is not None:
            self.sky.unload(self.obj)
            self.obj = None
