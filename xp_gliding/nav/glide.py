"""Glide readings for the Glide Computer: the glide ratio achieved, the one needed, the height over
the target, and the speed made good towards it.

- E, the glide ratio achieved (`GlideRatio`): the distance flown over the ground in the last
  WINDOW_S seconds against the height lost in them. Not shown while the glider holds or gains
  height (no loss to divide by), nor above MAX_LD, where it means nothing. It starts over when the
  glider jumps, seen as the track sees it: the clock gone back, or a move faster than a glider
  flies (`track.JUMP_SPEED_MS`); and after a gap in its samples longer than MAX_GAP_S (the
  computer closed a while, then opened again), so it never looks back further than its window.
- DH (`height_over`): the glider's height above the target's elevation; unknown when the file gives
  the point no elevation.
- ReqE (`required_ld`): the distance to the target along the route against DH; unknown with the
  target at or above the glider. No polar, no wind: the geometry alone.
- VMG (`vmg`): the ground speed's part along the bearing to the route's first point.
- DDH and TTG (`arrival`): the height left over the target on arrival and the time to it, along the
  route's legs, each flown at MacCready's speed for that leg in the wind (`leg_speed`); with too
  little height and a MacCready set, TTG adds the climb still needed at MC. These need the glider's
  polar (`nav/polar.py`).

The final glide's arithmetic, per leg of length d on a course with a headwind component h and a
crosswind component x (the wind now at the glider, taken as the same along the whole route):
the glider flies at an IAS whose TAS is V, crabbed into the crosswind, so its ground speed along the
course is g = sqrt(V^2 - x^2) - h; it sinks at w(V) (the polar at the glider's mass and the air's
density now, `Polar.cubic`). MacCready's speed for the leg is the V that makes (w + MC) / g least:
the glide which, counting the climb at MC that pays for the height spent, arrives soonest. In still
air that is `Polar.speed_to_fly`'s speed. The leg then needs d w / g of height and takes d / g.
The air is taken as neither rising nor sinking on the way, as final glide computers do.

Pure Python: no `xp`, nothing of the engine.
"""

import math
from collections import deque

from .geodesy import distance_m
from .track import JUMP_SPEED_MS

WINDOW_S = 30.0  # E looks this far back (Condor does not say how far its E looks: to verify)
MAX_LD = 300.0  # above this, E is not a glide ratio worth showing
MIN_LOSS_M = 1.0  # less height lost than this: E is not shown
MAX_GAP_S = 5.0  # samples come a second apart: a longer gap is a stretch E did not see
GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0
SPEED_STEPS = 22  # golden-section steps for a leg's speed: 25 m/s of span to under 0.01 km/h


class GlideRatio:
    """E: fed a sample a second (simulator time, place, height MSL); `ld` is None when unknown."""

    def __init__(self, window_s=WINDOW_S):
        self.window_s = window_s
        self._samples = deque()  # (t, lat, lon, msl, metres flown from the first sample kept)

    def reset(self):
        self._samples.clear()

    def add(self, t, lat, lon, msl):
        if not all(math.isfinite(v) for v in (t, lat, lon, msl)):
            return
        samples = self._samples
        if samples and (t <= samples[-1][0] or t - samples[-1][0] > MAX_GAP_S):
            samples.clear()  # time went back (a new flight) or a stretch not sampled
        flown = 0.0
        if samples:
            last = samples[-1]
            step = distance_m(last[1], last[2], lat, lon)
            if step > JUMP_SPEED_MS * (t - last[0]):
                samples.clear()  # a jump: the height and ground before it are another flight
            else:
                flown = last[4] + step
        samples.append((t, lat, lon, msl, flown))
        while len(samples) > 2 and t - samples[1][0] >= self.window_s:
            samples.popleft()

    @property
    def ld(self):
        samples = self._samples
        if len(samples) < 2:
            return None
        first, last = samples[0], samples[-1]
        if last[0] - first[0] < 0.5 * self.window_s:
            return None
        loss = first[3] - last[3]
        if loss < MIN_LOSS_M:
            return None
        ld = (last[4] - first[4]) / loss
        return ld if ld <= MAX_LD else None


def height_over(msl_m, elev_m):
    """DH: metres above the target's elevation, or None."""
    if msl_m is None or elev_m is None or not math.isfinite(msl_m) or not math.isfinite(elev_m):
        return None
    return msl_m - elev_m


def required_ld(dist_m, dh_m):
    """ReqE: the glide ratio needed to reach the target with no height left, or None."""
    if dist_m is None or dh_m is None or dh_m <= 0.0:
        return None
    ld = dist_m / dh_m
    return ld if ld <= MAX_LD else None


def vmg(gs_ms, track_deg, bearing_deg):
    """The ground speed made good towards a bearing (m/s, negative going away), or None."""
    if gs_ms is None or track_deg is None or bearing_deg is None:
        return None
    return gs_ms * math.cos(math.radians(track_deg - bearing_deg))


def leg_speed(polar, mc_ms, head_ms, cross_ms, mass_kg, tas_per_ias):
    """MacCready's speed for a leg in the wind: (IAS km/h, ground speed along the course m/s, sink
    m/s), or None where no speed of the polar makes headway against the wind.

    head_ms is the wind's component against the course (negative: a tailwind), cross_ms across it.
    The speed stays within the polar's cubic, from its least sink to its fastest measured speed, as
    `Polar.speed_to_fly` does. (w + MC) / g, a convex sink over a concave ground speed, has one least
    value there, found by golden section.
    """
    scale = math.sqrt(mass_kg / polar.mass_kg) if mass_kg and mass_kg > 0.0 else 1.0
    k = scale * max(tas_per_ias, 0.5)  # from the table's sea-level speed to TAS, and its sink likewise
    c, b, a, d = polar.cubic
    cross2 = cross_ms * cross_ms

    def cost(u):
        tas = k * u
        if tas * tas <= cross2:
            return math.inf
        ground = math.sqrt(tas * tas - cross2) - head_ms
        if ground <= 0.0:
            return math.inf
        return (k * (((d * u + a) * u + b) * u + c) + mc_ms) / ground

    low, high = polar.slowest_ms, polar.fastest_ms
    x1 = high - GOLDEN * (high - low)
    x2 = low + GOLDEN * (high - low)
    f1, f2 = cost(x1), cost(x2)
    for _ in range(SPEED_STEPS):
        if f1 <= f2 and not (f1 == f2 == math.inf):
            high, x2, f2 = x2, x1, f1
            x1 = high - GOLDEN * (high - low)
            f1 = cost(x1)
        else:  # also with both infinite: only faster speeds can make headway
            low, x1, f1 = x1, x2, f2
            x2 = low + GOLDEN * (high - low)
            f2 = cost(x2)
    u = 0.5 * (low + high)
    if cost(u) == math.inf:
        u = polar.fastest_ms  # the fastest, if any, is the one with a chance
        if cost(u) == math.inf:
            return None
    tas = k * u
    ground = math.sqrt(tas * tas - cross2) - head_ms
    sink = k * (((d * u + a) * u + b) * u + c)
    return u * 3.6 * scale, ground, sink


def arrival(polar, mc_ms, dh_m, legs, wind_from_deg, wind_ms, mass_kg, tas_per_ias):
    """(DDH m, TTG s) for the route `legs`, [(metres, course degrees true), ...] from the glider to the
    target, with DH dh_m now. Either is None when unknown: no polar, a leg no speed makes headway on;
    DDH also without DH. TTG is the time gliding the legs, plus, when DDH is below zero and MC above,
    the time to climb what is missing at MC."""
    if polar is None or not legs:
        return None, None
    wind = wind_ms if wind_ms is not None and math.isfinite(wind_ms) and wind_from_deg is not None else 0.0
    need = time_s = 0.0
    for dist, course in legs:
        if dist <= 0.0:
            continue
        rel = math.radians(wind_from_deg - course) if wind else 0.0
        leg = leg_speed(polar, mc_ms, wind * math.cos(rel), wind * math.sin(rel), mass_kg, tas_per_ias)
        if leg is None:
            return None, None
        _, ground, sink = leg
        need += dist * sink / ground
        time_s += dist / ground
    if dh_m is None:
        return None, time_s
    ddh = dh_m - need
    if ddh < 0.0 and mc_ms > 0.0:
        time_s += -ddh / mc_ms
    return ddh, time_s
