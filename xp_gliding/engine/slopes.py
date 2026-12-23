"""Sunny slopes: in the hills, part of the thermals come from fixed places on the slopes in the sun.

The random field knows nothing of the ground. With `SunnySlopes`, each tile of ground has up to four
*sources*, the steepest of its points that face north, east, south and west. While the sun is on its
slope a source sends up one thermal after another, as a hotspot does (`hotspots.py`), and the random
field gives up as much lift over that tile, so the sky as a whole has as much as before.

Why the places are fixed and the lives short in wind: a thermal drifts whole with the air. Over
Santiago's hills, where the slopes in the morning's sun are about 1 km wide, thermals born on them
and living 12 to 30 minutes left 16 % of the calm day's signal in 5 m/s of wind; drifting 2 km at
most, 79 % (offline, 2026-12-22). So a source's thermals live no longer than it takes to drift
`DRIFT_MAX_M`, or little more than `LIFE_MIN_S`.

Why the wind does not move the births: a source's day is a row of turns, each a life and a pause as
in calm air, drawn without asking for the wind. Wind splits a turn into equal parts, each with its
own shorter life. When each birth followed the life before it, a wind of 2.00 instead of 2.06 m/s
moved the births of 11:00 by up to 10 minutes: each flight had its own sky.

Three parts:

- `Ground`: heights on a fixed lattice over the globe, given from outside, and the sources they
  make. A tile's sources are None until all the heights they need are in: whoever asks waits, so the
  order they come in cannot change the sky. A tile asked for is noted, and `read` probes it, some
  points a frame. The sources depend on the ground alone, not on the sun.
- `Track`: where the air has been. A birth's place, over the ground and in the air's frame, is
  worked out from the wind's offset at that moment, noted as it was, and not from today's wind taken
  back. So a thermal's place is the same whenever its tile is loaded, and again if it is loaded
  twice. Births are settled up to the last note only. Before the first note the first wind held.
- `SunnySlopes`: the cycles of the sources, how much each gives, and what the field gives up. One
  object holds all of it, for every field of one sky.

How much a source gives depends on its *gain* at the birth: the direct sun on its slope less that on
flat ground, in shares of a surface square to the sun. With the sun high no slope beats flat ground,
and the sky is the random field's. No strength depends on it: the daily cycle gives that.

A tile has at most `SHARE_MAX` of its lift from its sources. Where the wind draws thermals into
streets (`streets.py`) the sources give way by the streets' strength.

Pure Python: no `xp`.
"""

import bisect
import math

from . import sun
from .field import CARRIER_MIN_LIFE_S, Thermal, mean_flux_gain, tile_area_m2, tile_reach
from .geo import radii_of_curvature, wrap_lon_deg
from .hotspots import DAY_S, DUTY_MAX, RADIUS_M, _carrier_gains, carrier_mean_flux, chunk_of, chunk_start
from .rng import SplitMix64, hash_key

SLOPES_STREAM = 0x534C4F50  # part of every key here: these values are not any tile's
CYCLE_STREAM, BIRTH_STREAM, GIVE_STREAM = 1, 2, 3

# The ground's tiles are as the field's, and its lattice has SIDE by SIDE points in each.
TILE_DEG = 0.02
SIDE = 4
STEP_DEG = TILE_DEG / SIDE  # about 500 m
TILES_AROUND = round(360.0 / TILE_DEG)
MAX_LAT_DEG = 80.0  # beyond it a tile is a sliver: no sources

# First guesses, to judge by flying.
MIN_SLOPE_DEG = 10.0  # a gentler slope is no source
GAIN_NONE, GAIN_FULL = 0.05, 0.25  # a source works from the first gain on, and all it can at the second
SHARE_MAX = 0.75  # of a tile's lift, at most, comes from its sources
DRIFT_MAX_M = 2000.0  # a source's thermal dies before it drifts further than this,
LIFE_MIN_S = 300.0  # but lives this long at least: Allen's shortest
LIFE_MAX_S = 1800.0

RETRY_S = 1.0  # ground that does not answer is asked again this often (wall clock),
GIVE_UP_S = 10.0  # for this long: then it counts as flat

NOTE_S = 2.0  # the air's offset is noted this often
KEEP_S = 6.0 * 3600.0  # and kept this long: a source's cycle asks for the wind of each of its births
GAP_S = 180.0  # a longer step between notes is another flight: more than the adapter's JUMP_S, past which it makes the sky again
DAWN_STEP_S = 900.0


def _smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def parts(life_s, speed_ms):
    """Into how many a life in calm air is split in this wind, so that none drifts too far. None
    comes out shorter than LIFE_MIN_S, so in strong wind they last up to half as long again."""
    drifts = life_s * speed_ms / DRIFT_MAX_M
    if not drifts > 1.0:  # calm, slow, or not a number
        return 1
    return max(math.ceil(min(drifts, life_s // LIFE_MIN_S)), 1)


def working(gain):
    """The share of the time a source with this gain has a thermal, if nothing else limits it."""
    return DUTY_MAX * _smooth((gain - GAIN_NONE) / (GAIN_FULL - GAIN_NONE))


class Source:
    """A place on a slope: lat, lon, its slope's normal (east, north, up), and its key."""

    __slots__ = ("lat", "lon", "normal", "key")

    def __init__(self, lat, lon, normal, key):
        self.lat = lat
        self.lon = lon
        self.normal = normal
        self.key = key

    def gain(self, s):
        """Direct sun on its slope less that on flat ground, for the sun's direction s."""
        n = self.normal
        return max(0.0, n[0] * s[0] + n[1] * s[1] + n[2] * s[2]) - max(0.0, s[2])


def tile_of(lat, lon):
    """The tile of ground a place is in; the longitude wrapped, so each has one name."""
    return math.floor(lat / TILE_DEG), math.floor(wrap_lon_deg(lon) / TILE_DEG)


def _wrap_tile(j):
    return (j + TILES_AROUND // 2) % TILES_AROUND - TILES_AROUND // 2


class Ground:
    """Heights on the lattice, and the sources they make."""

    __slots__ = ("_points", "_sources", "wanted", "_late", "given_up")

    def __init__(self):
        self._points = {}  # (a, b) -> (height m MSL or None, wet)
        self._sources = {}  # (i, j) -> tuple of Source
        self.wanted = {}  # tiles whose sources were asked for and are not known yet, in order
        self._late = {}  # those of them with ground that did not answer -> (since when, asked again at)
        self.given_up = 0  # points counted as flat because they never answered

    @staticmethod
    def place(a, b):
        """Where lattice point (a, b) is: lat, lon."""
        return (a + 0.5) * STEP_DEG, (b + 0.5) * STEP_DEG

    @staticmethod
    def points_of(i, j):
        """The lattice points a tile's sources need: its own and the ring around them."""
        around = TILES_AROUND * SIDE
        return [(a, (b + around // 2) % around - around // 2)
                for a in range(i * SIDE - 1, (i + 1) * SIDE + 1)
                for b in range(j * SIDE - 1, (j + 1) * SIDE + 1)]

    def put(self, a, b, height_m, wet=False):
        """The ground at a lattice point. height_m None: there is none to be had, for good. The
        first answer stands, so a sky already flown does not change."""
        self._points.setdefault((a, b), (height_m, bool(wet)))

    def missing(self, i, j):
        """The points still to be put for this tile."""
        if (i, j) in self._sources:
            return []
        return [p for p in self.points_of(i, j) if p not in self._points]

    def sources(self, i, j):
        """The tile's sources, or None while some of its ground is missing: it is then `wanted`."""
        known = self._sources.get((i, j))
        if known is None:
            if abs((i + 0.5) * TILE_DEG) > MAX_LAT_DEG:
                known = ()
            elif self.missing(i, j):
                self.wanted[(i, j)] = None
                return None
            else:
                known = self._find(i, j)
            self._sources[(i, j)] = known
            self.wanted.pop((i, j), None)
            self._late.pop((i, j), None)  # a neighbour's reading may have answered for it
        return known

    def due(self, now):
        """Is there a wanted tile to read at this time (s, a wall clock)?"""
        return len(self.wanted) > len(self._late) or any(again <= now for _, again in self._late.values())

    def read(self, probe, limit, now):
        """Read wanted tiles until about `limit` points were asked. probe(lat, lon): (height m MSL or
        None, wet). Returns how many were."""
        asked = 0
        for tile in list(self.wanted):
            if asked >= limit:
                break
            since, again = self._late.get(tile, (now, now))
            if again > now:
                continue
            silent = []
            for point in self.missing(*tile):
                height, wet = probe(*self.place(*point))
                asked += 1
                if height is None:
                    silent.append(point)
                else:
                    self.put(*point, height, wet)
            if silent and now - since < GIVE_UP_S:
                self._late[tile] = (since, now + RETRY_S)
                continue
            for point in silent:
                self.put(*point, None)
            self.given_up += len(silent)
            self._late.pop(tile, None)
            del self.wanted[tile]
        return asked

    def _find(self, i, j):
        m, n = radii_of_curvature((i + 0.5) * TILE_DEG)
        d = math.radians(STEP_DEG)
        dn, de = 2.0 * d * m, 2.0 * d * n * math.cos(math.radians((i + 0.5) * TILE_DEG))
        pts = self.points_of(i, j)
        side = SIDE + 2
        best = {}
        for r in range(1, side - 1):
            for c in range(1, side - 1):
                k = r * side + c
                around = [self._points[pts[q]][0] for q in (k, k - 1, k + 1, k - side, k + side)]
                if self._points[pts[k]][1] or not all(h is not None and math.isfinite(h) for h in around):
                    continue
                ge, gn = (around[2] - around[1]) / de, (around[4] - around[3]) / dn
                steep = math.hypot(ge, gn)
                if steep < math.tan(math.radians(MIN_SLOPE_DEG)):
                    continue
                # Which way it faces: 0 north, 1 east, 2 south, 3 west.
                facing = (2 if gn > 0.0 else 0) if abs(gn) >= abs(ge) else (3 if ge > 0.0 else 1)
                if facing not in best or steep > best[facing][0]:
                    best[facing] = (steep, ge, gn, pts[k])
        found = []
        for facing in sorted(best):
            steep, ge, gn, point = best[facing]
            up = 1.0 / math.sqrt(1.0 + steep * steep)
            found.append(Source(*self.place(*point), (-ge * up, -gn * up, up), (i, j, facing)))
        return tuple(found)


class Track:
    """The wind's offset (`wind.AirDrift`) as it was, note by note."""

    __slots__ = ("_t", "_notes")

    def __init__(self):
        self._t = []
        self._notes = []  # (dlat, dlon, dlat/s, dlon/s, speed m/s)

    def restart(self):
        """Another flight: the air's past is forgotten."""
        self._t.clear()
        self._notes.clear()

    def note(self, t, drift, lat):
        """The offset at sky time t, with the glider at latitude lat. Every frame is welcome.

        The clock moved a little by hand, up to GAP_S either way, is the same flight and the sky goes
        on, so its past is kept: back, all but the notes still to come. Forgetting it there left the
        sky as it was with no past to place its next thermals by (Neon's audit, 2026-12-23)."""
        if self._t:
            step = t - self._t[-1]
            if 0.0 <= step < NOTE_S:
                return
            if abs(step) > GAP_S:  # another flight
                self.restart()
            elif step < 0.0:
                ahead = bisect.bisect_left(self._t, t)
                del self._t[ahead:], self._notes[ahead:]
        m, n = radii_of_curvature(lat)
        self._t.append(t)
        self._notes.append((drift.dlat_deg, drift.dlon_deg, math.degrees(drift.wind_n_ms / m),
                            math.degrees(drift.wind_e_ms / (n * max(math.cos(math.radians(lat)), 1e-6))),
                            math.hypot(drift.wind_e_ms, drift.wind_n_ms)))
        if self._t[0] < t - KEEP_S - 3600.0:
            old = bisect.bisect_left(self._t, t - KEEP_S)
            del self._t[:old], self._notes[:old]

    def settled(self, t):
        """Up to when births can be worked out at time t: the last note. With none, no wind blows."""
        return min(t, self._t[-1]) if self._t else t

    def offset(self, t):
        """(dlat, dlon) at time t: between two notes in proportion, beyond them at the wind there."""
        times, notes = self._t, self._notes
        if not times:
            return 0.0, 0.0
        k = bisect.bisect_right(times, t)
        if k == 0 or k == len(times):
            k = min(k, len(times) - 1)
            a, dt = notes[k], t - times[k]
            return a[0] + a[2] * dt, a[1] + a[3] * dt
        a, b = notes[k - 1], notes[k]
        u = (t - times[k - 1]) / (times[k] - times[k - 1])
        return a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])

    def speed(self, t):
        """The wind's speed (m/s) at time t."""
        if not self._t:
            return 0.0
        return self._notes[max(bisect.bisect_right(self._t, t) - 1, 0)][4]

    def to_ground(self, lat, lon, t):
        dlat, dlon = self.offset(t)
        return lat + dlat, wrap_lon_deg(lon + dlon)

    def to_air(self, lat, lon, t):
        dlat, dlon = self.offset(t)
        return lat - dlat, wrap_lon_deg(lon - dlon)


class _Cycle:
    """One source's thermals over one day, from the day's first sun on: turns of a life and a pause
    that no wind moves, each split by the wind there is (`parts`). Worked out only as far as asked."""

    __slots__ = ("births", "ends", "names", "_rng", "_next", "_end", "_turn", "_name")

    def __init__(self, rng, dawn, end):
        self.births = []
        self.ends = []
        self.names = []  # (turn, part of it): not the count, which the wind of earlier turns changes
        self._name = (-1, 0)
        self._rng = rng
        self._end = end
        self._turn = None  # the turn the next birth belongs to: (life, whole length, its end)
        # Somewhere in its first life at dawn, or every source would start at once.
        self._next = None if dawn is None else dawn - LIFE_MAX_S * rng.uniform() + self._pause()

    def _pause(self):
        mean = 0.5 * (CARRIER_MIN_LIFE_S + LIFE_MAX_S) * (1.0 - DUTY_MAX) / DUTY_MAX
        return -mean * math.log(1.0 - self._rng.uniform())

    def number_at(self, t, track):
        """Which of its thermals is alive at t: its number in the day, or None in a pause."""
        while self._next is not None and self._next <= t:
            birth = self._next
            if self._turn is None:
                life = self._rng.uniform_range(CARRIER_MIN_LIFE_S, LIFE_MAX_S)
                length = life + self._pause()
                self._turn = life, length, birth + length
                self._name = self._name[0] + 1, 0
            life, length, over = self._turn
            step = length / parts(life, track.speed(birth))
            following = birth + step
            if following > over - 0.5 * step:  # its last part, whatever the wind did meanwhile
                following, self._turn = over, None
            death = birth + (following - birth) * life / length
            if death > self._end:  # none crosses solar midnight, where the next day begins
                self._next = None
                break
            self.births.append(birth)
            self.ends.append(death)
            self.names.append(self._name)
            self._name = self._name[0], self._name[1] + 1
            self._next = following
        k = bisect.bisect_right(self.births, t) - 1
        return k if k >= 0 and t < self.ends[k] else None


class SunnySlopes:
    """The sources of one sky (seed and day) and their thermals. `FieldConfig.slopes`."""

    __slots__ = ("seed", "day", "ground", "track", "is_wet", "_cycles", "_dawns", "_per_source")

    def __init__(self, seed, day, ground=None, track=None, is_wet=None):
        self.seed = int(seed)
        self.day = int(day)
        self.ground = Ground() if ground is None else ground
        self.track = Track() if track is None else track
        self.is_wet = is_wet  # is_wet(lat, lon), or None: no thermal is born over water
        self._cycles = {}  # (source key, day of its cycle) -> _Cycle
        self._dawns = {}  # (whole degree of latitude, of longitude, day) -> its first sun, or None
        self._per_source = (None, 0.0)  # the config it was last worked out for, and the answer

    def margin_m(self, t):
        """How far from its source a thermal alive at t can be (m), in a steady wind."""
        return max(DRIFT_MAX_M, 1.5 * LIFE_MIN_S * self.track.speed(t)) + RADIUS_M

    @staticmethod
    def tiles_near(lat, lon, range_m):
        """The tiles of ground within range_m of a place, as a box."""
        di, dj = tile_reach(range_m, TILE_DEG, lat)
        i0, j0 = tile_of(lat, lon)
        return [(i, _wrap_tile(j)) for i in range(i0 - di, i0 + di + 1) for j in range(j0 - dj, j0 + dj + 1)]

    def want_near(self, lat, lon, range_m, t):
        """Ask for the ground of the sources a field of this range needs, around a place of it."""
        for tile in self.tiles_near(lat, lon, range_m + self.margin_m(t)):
            self.ground.sources(*tile)

    # --- how much each gives ---------------------------------------------------

    def shares(self, config, i, j, t):
        """(the share of the tile's lift the field gives up, the share of the time each source
        works) for births at t. None while the tile's ground is missing."""
        sources = self.ground.sources(i, j)
        if sources is None:
            return None
        if not sources or config.sun_min_deg is None:
            return 0.0, ()
        room = 1.0
        if config.streets is not None:
            plan = config.streets.plan_at(t)
            room = 1.0 if plan is None else 1.0 - plan.strength
        s = sun.direction((i + 0.5) * TILE_DEG, (j + 0.5) * TILE_DEG, self.day, t)
        if room <= 0.0 or s[2] < math.sin(math.radians(config.sun_min_deg)):
            return 0.0, (0.0,) * len(sources)
        duties = [room * working(source.gain(s)) for source in sources]
        total = sum(duties)
        if total <= 0.0:
            return 0.0, duties
        # How many sources always at work would give all the lift the field has over this tile.
        whole = tile_area_m2(i, j, TILE_DEG) * 1e-6 * config.density_per_km2 / self.per_source(config)
        if total > SHARE_MAX * whole:
            duties = [d * SHARE_MAX * whole / total for d in duties]
            total = SHARE_MAX * whole
        return total / whole, duties

    def per_source(self, config):
        """How many of the thermals drawn for the field lift as much air as one of a source's."""
        if self._per_source[0] is not config:
            sky = config.sky
            flux = carrier_mean_flux(config) * sky.carrier_gain * sky.carrier_stretch ** 2
            self._per_source = (config, flux / mean_flux_gain(config))
        return self._per_source[1]

    def gives_up(self, config, thermal):
        """Does the random field do without this thermal of its own? It is one of the share that the
        sources bring, over the ground where it is born. None while that ground is missing."""
        lat, lon = self.track.to_ground(thermal.lat, thermal.lon, thermal.birth)
        i, j = tile_of(lat, lon)
        shares = self.shares(config, i, j, thermal.birth)
        if shares is None:
            return None
        if shares[0] <= 0.0:
            return False
        key = hash_key(self.seed, self.day, SLOPES_STREAM, GIVE_STREAM, round(thermal.birth * 1000.0),
                       round(thermal.lat * 1e7), round(thermal.lon * 1e7))
        return SplitMix64(key).uniform() < shares[0]

    # --- the thermals ------------------------------------------------------------

    def number_at(self, config, source, t):
        """(day, number) of the source's thermal at t, whether or not it is one that rises; None in a
        pause. t must be settled (`Track.settled`)."""
        chunk = chunk_of(round(source.lon), t)
        cycle = self._cycles.get((source.key, chunk))
        if cycle is None:
            for key in [k for k in self._cycles if k[0] == source.key]:  # of another day
                del self._cycles[key]
            cycle = self._cycles[(source.key, chunk)] = self._new_cycle(config, source, chunk)
        k = cycle.number_at(t, self.track)
        return None if k is None else (chunk, k)

    def _new_cycle(self, config, source, chunk):
        # Midnight and dawn are those of the nearest whole degree: worked out once, not by each source.
        lat, lon = round(source.lat), round(source.lon)
        start = chunk_start(lon, chunk)
        if (lat, lon, chunk) not in self._dawns:
            steps = (start + step * DAWN_STEP_S for step in range(round(DAY_S / DAWN_STEP_S)))
            self._dawns[(lat, lon, chunk)] = next(
                (t for t in steps if sun.sunlit(lat, lon, self.day, t, config.sun_min_deg)), None)
        dawn = self._dawns[(lat, lon, chunk)]
        rng = SplitMix64(hash_key(self.seed, self.day, SLOPES_STREAM, CYCLE_STREAM, *source.key, chunk))
        return _Cycle(rng, dawn, start + DAY_S)

    def thermal(self, config, source, number, cycle=None):
        """The source's thermal of that (day, number), or None if it is one that does not rise.
        cycle: the sky's `DayCycle`, for its depth."""
        chunk, k = number
        times = self._cycles[(source.key, chunk)]
        birth, death = times.births[k], times.ends[k]
        i, j, facing = source.key
        _, duties = self.shares(config, i, j, birth)
        at = [s.key for s in self.ground.sources(i, j)].index(source.key)
        rng = SplitMix64(hash_key(self.seed, self.day, SLOPES_STREAM, BIRTH_STREAM, i, j, facing, chunk, *times.names[k]))
        if not duties or rng.uniform() * DUTY_MAX >= duties[at]:
            return None
        m, n = radii_of_curvature(source.lat)
        r, a = RADIUS_M * math.sqrt(rng.uniform()), 2.0 * math.pi * rng.uniform()
        lat = source.lat + math.degrees(r * math.cos(a) / m)
        lon = wrap_lon_deg(source.lon + math.degrees(r * math.sin(a) / (n * math.cos(math.radians(source.lat)))))
        if self.is_wet is not None and self.is_wet(lat, lon):
            return None
        lat, lon = self.track.to_air(lat, lon, birth)
        # As wide and strong as the field's good ones, drawn with the life the field would give it.
        wgain, rgain = _carrier_gains(rng, config, CARRIER_MIN_LIFE_S)
        depth = cycle.depth_share(lat, lon, birth) if config.depth_cycle else 1.0
        return Thermal(lat, lon, birth, death, wgain, rgain, config.sky.carrier_gain,
                       config.sky.carrier_stretch, depth)
