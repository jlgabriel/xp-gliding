"""Optional lenses on a trapped wave, one over each band near the glider. No xp. Uses the same sky
service as the cumulus.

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
# One lens a band: two sites less than BAND_SHARE of a wavelength apart along the wind mark the
# same band. The band marks reach 30 km along the wind (wave_terrain.BAND_REACH_M) and three bands
# (wave.BAND_MARKS), so four is room for every band they show.
BAND_SHARE = 0.5
MAX_LENSES = 4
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


def _air(wave):
    """(level, quarter-wavelength shift, heading) of the lenses on this wave, or None."""
    if not wave.active or not wave.trapped:
        return None
    level = max(wave.ridge.crest_msl_m + CLEARANCE_M, wave.layer_top_msl_m())
    heading = math.degrees(math.atan2(wave.down_e, wave.down_n)) % 360
    return level, wave.wavelength_m / 4, heading


def _candidates(wave, handover, centre, e, n, peak_ms, air):
    """(site, lift, distance, x, y) for every felt band mark around centre (lat, lon) whose lens
    would stand within REACH_M of the glider at (e, n)."""
    level, shift, heading = air
    for key, x, y, lift in felt_marks(wave, handover, *centre, level, peak_ms):
        x += shift * wave.down_e
        y += shift * wave.down_n
        distance = math.hypot(x - e, y - n)
        if distance > REACH_M:
            continue
        yield Site(key, *wave.frame.to_latlon(x, y), level, heading), lift, distance, x, y


def _keep(wave, handover, e, n, peak_ms, air, previous):
    """The lens at previous, still standing (maybe with a new band key or, on a fixed ridge, a new
    pose for the same key); None when its band has gone or is out of range."""
    level, _, heading = air
    pe, pn = wave.frame.to_enu(previous.lat, previous.lon)
    # Search around the cloud, so flying along a ridge doesn't drag the lens
    # along with the moving window of training marks.
    nearby = (previous.lat, previous.lon)
    in_range = math.hypot(pe - e, pn - n) <= REACH_M
    if isinstance(wave, TerrainWave):
        if not in_range:
            return None
        # The new plan's marks can be absent until the old air has
        # blended out. Keep the old site while that happens.
        if wave.previous is not None:
            return previous
        turn = abs((heading - previous.heading + 180.0) % 360.0 - 180.0)
        if turn > MATCH_HEADING_DEG or abs(level - previous.msl_m) > MATCH_HEIGHT_M:
            return None
        matches = []
        for site, _, _, x, y in _candidates(wave, handover, nearby, e, n, peak_ms, air):
            de, dn = x - pe, y - pn
            down = (de * wave.down_e + dn * wave.down_n) / MATCH_DOWNWIND_M
            along = (de * wave.axis_e + dn * wave.axis_n) / MATCH_ALONG_M
            if abs(down) <= 1.0 and abs(along) <= 1.0:
                matches.append((down * down + along * along, site.key))
        return previous._replace(key=min(matches)[1]) if matches else None
    for site, _, _, x, y in _candidates(wave, handover, nearby, e, n, peak_ms, air):
        if site.key == previous.key:
            if (in_range and heading == previous.heading and abs(level - previous.msl_m) < 25
                    and math.hypot(x - pe, y - pn) < 100):
                return previous
            return site
    return None


def sites_for(wave, handover, lat, lon, peak_ms, previous=()):
    """One lens a band near the glider: [(index into previous or None, site)], at most MAX_LENSES.

    Each lens in previous is kept while its band stands in range (`_keep`), so lenses do not slide
    or swap as the glider flies. Bands without one then get one, strongest band first, at its
    strongest felt mark. Two sites less than BAND_SHARE of a wavelength apart along the wind are one
    band: the later is left out."""
    if peak_ms <= 0:
        return []
    air = _air(wave)
    if air is None:
        return []
    e, n = wave.frame.to_enu(lat, lon)
    gap = BAND_SHARE * wave.wavelength_m
    chosen = []  # (index or None, site, downwind of the frame's origin)

    def free(x, y):
        down = x * wave.down_e + y * wave.down_n
        return all(abs(down - other) >= gap for _, _, other in chosen), down

    for i, old in enumerate(previous):
        site = _keep(wave, handover, e, n, peak_ms, air, old)
        if site is None:
            continue
        ok, down = free(*wave.frame.to_enu(site.lat, site.lon))
        if ok:
            chosen.append((i, site, down))
    if len(chosen) < MAX_LENSES:
        ranked = sorted(_candidates(wave, handover, (lat, lon), e, n, peak_ms, air),
                        key=lambda item: (-item[1], item[2]))
        for site, _, _, x, y in ranked:
            if len(chosen) >= MAX_LENSES:
                break
            ok, down = free(x, y)
            if ok:
                chosen.append((None, site, down))
    return [(i, site) for i, site, _ in chosen]


def site_for(wave, handover, lat, lon, peak_ms, previous=None):
    """The first lens of `sites_for`: the strongest band's, or previous's while it stands."""
    found = sites_for(wave, handover, lat, lon, peak_ms, () if previous is None else (previous,))
    return found[0][1] if found else None


class _Lens:
    """One placed lens: its site, its instance and how it is fed."""

    def __init__(self):
        self.site = self.instance = None
        self.rate = 0.0  # what the instance is fed at, in multiples of the steady rate
        self.fill_until = self.rest_until = 0.0


class Lenticular:
    def __init__(self, sky, path, log=print):
        self.sky, self.path, self.log = sky, path, log
        self.lenses = []  # _Lens, in the order sites_for keeps them
        self.obj = None
        self.loading = self.failed = False
        self._last_now = -math.inf

    @property
    def sites(self):
        return [lens.site for lens in self.lenses]

    @property
    def count(self):
        """Lenses standing in X-Plane (dataref wave/lenses)."""
        return sum(lens.instance is not None for lens in self.lenses)

    @property
    def filled(self):
        """There are lenses, and each has had its fast feeding: they stand whole."""
        return self.count == len(self.lenses) > 0 and all(lens.fill_until <= self._last_now for lens in self.lenses)

    def _loaded(self, obj, path):
        self.loading = False
        if not self.lenses:
            if obj is not None:
                self.sky.unload(obj)
        elif obj is None:
            self.failed = True
            self.log(f"could not load {path}, lenticular off")
        else:
            self.obj = obj

    def update(self, wave, handover, s, peak_ms, now):
        """At most once a second; now: the sky's clock (s), as X-Plane's particles live in the sim's
        time and not the wall's: paused, neither goes on, and sped up, both do. A moved emitter leaves
        its old particles to expire in place and fills fast where it goes."""
        if self.failed:
            return
        if now < self._last_now:  # the clock moved back: the lenses stand, fed as usual
            for lens in self.lenses:
                lens.fill_until = lens.rest_until = now
        self._last_now = now
        targets = sites_for(wave, handover, s.lat, s.lon, peak_ms, self.sites)
        lenses = []
        moved = []
        for index, target in targets:
            lens = self.lenses[index] if index is not None else _Lens()
            # Only the pose matters to X-Plane. A fresh survey also changes the
            # band key when the cloud itself has stayed in exactly the same place.
            change = lens.site is None or target[1:] != lens.site[1:]
            if change:
                ground = self.sky.ground_m(target.lat, target.lon)
                if ground is None or target.msl_m - ground < CLEARANCE_M:
                    continue
            lens.site = target
            lenses.append(lens)
            moved.append(change)
        kept = set(map(id, lenses))
        for lens in self.lenses:
            if id(lens) not in kept and lens.instance is not None:
                self.sky.destroy(lens.instance)
        self.lenses = lenses
        if not lenses:
            return
        if self.obj is None and not self.loading:
            self.loading = True
            self.sky.load_file_async(self.path, self._loaded)
        if self.obj is None:
            return
        for lens, change in zip(lenses, moved):
            if lens.instance is None:
                lens.instance = self.sky.create(self.obj, DATAREFS)
                if lens.instance is None:
                    self.log("could not create lenticular instance")
                    self.clear()
                    self.failed = True
                    return
                self.sky.auto_shift(lens.instance)
                change = True
            if change:
                lens.fill_until = now + FILL_S
                lens.rest_until = lens.fill_until + REST_S
            rate = FILL_RATE if now < lens.fill_until else 0.0 if now < lens.rest_until else 1.0
            if change or rate != lens.rate:
                lens.rate = rate
                # From the site each time: X-Plane may have shifted its local origin since the move.
                xyz = self.sky.world_to_local(lens.site.lat, lens.site.lon, lens.site.msl_m)
                self.sky.set_position(lens.instance, *xyz, (rate, 1.0), heading=lens.site.heading)

    def clear(self):
        for lens in self.lenses:
            if lens.instance is not None:
                self.sky.destroy(lens.instance)
        self.lenses = []
        self.failed = False

    def shutdown(self):
        self.clear()
        if self.obj is not None:
            self.sky.unload(self.obj)
            self.obj = None
