"""Where to put the glider in the air near a cloud ("Put me near a cloud" in the menu).

A first flight should not need a tow before there is anything to see. The pilot chooses the
item and the glider is set in level flight `DISTANCE_M` from a cloud's thermal, on the side it
was already on, heading for it, at `HEIGHT_SHARE` of the way from the ground to the cloud's
base. Near, not in it: the pilot still reads the cloud and flies to it.

Which cloud: the nearest whose thermal has reached full strength and has at least `MIN_LEFT_S`
before it starts to decay (and its cloud to thin), so that it is still worth climbing when the
glider gets there.

Everything here is in the air's frame (`engine/wind.py`): thermals keep their place in it, and
the adapter turns the answer into a place over the ground.

Pure Python: no `xp`.
"""

import math

from .clouds import thinning_from
from .field import DECAY_FRACTION, RISE_FRACTION

DISTANCE_M = 1500.0  # from the thermal's centre: about a minute's glide
HEIGHT_SHARE = 0.6  # of the way from the ground to the cloud's base
MIN_AGL_M = 300.0
MIN_LEFT_S = 300.0  # at full strength at least this much longer
SPEED_MS = 27.0  # about 97 km/h, the ASK 21's speed between thermals
# The tug leaves the cloud it flies to for another only this much nearer: never one near its circle
# (350 m round, 1.2 km at most), but a cloud near the field met on the way to a far one.
KEEP_MARGIN_M = 1500.0


def spot_min_left_s(shortest_life_s):
    """The full strength a thermal of X-Plane's cloud map must have left for the tug to fly to it:
    `MIN_LEFT_S`, or half the full-strength window of the map's shortest thermal if less. In wind
    those thermals live 5-11 min (`cloudmap.spot_lives`), and a 5 min one is at full strength for
    2.5 min: asked for 5 min left, the tug found no cloud at 15 kt."""
    return min(MIN_LEFT_S, 0.5 * (1.0 - DECAY_FRACTION - RISE_FRACTION) * shortest_life_s)


def pick_cloud(thermals, e, n, t, params, min_left_s=MIN_LEFT_S):
    """The nearest thermal with a cloud worth flying to: (thermal, distance m), or (None, inf).

    thermals: those that carry a cloud (`CloudCatalog.thermals`), with e and n set.
    """
    best, best_r = None, math.inf
    for th in thermals:
        life = th.death - th.birth
        if t < th.birth + RISE_FRACTION * life or thinning_from(th, params) - t < min_left_s:
            continue
        r = math.hypot(th.e - e, th.n - n)
        if r < best_r:
            best, best_r = th, r
    return best, best_r


def thermal_key(th):
    """What tells one thermal from another across looks: its place and birth, fixed for its life
    (the object itself is made anew when its tile is loaded again)."""
    return th.lat, th.lon, th.birth


def keep_cloud(thermals, kept, e, n, t, params, min_left_s=MIN_LEFT_S):
    """The thermal the tug flies to on its clouds route: (thermal, distance m), or (None, inf).

    The one it already flies to (`kept`, its `thermal_key`, or None) while that is still there, its
    cloud not yet thinning, and no cloud worth flying to is `KEEP_MARGIN_M` nearer; else the nearest
    worth flying to (`pick_cloud`). The nearest alone, looked at again every few seconds, swapped
    thermals in mid-circle: circling one at 350 m, another 400 m from it came nearer, and the tug
    went A, B, A, B (ChatGPT's review, 2026-12-05). Kept with no margin, the tug flew on to a cloud
    9.7 km away, the nearest when it took it, past one 2 km from the field that X-Plane's second
    cloud map brought (seen in X-Plane the same evening).
    """
    thermals = list(thermals)
    best, best_r = pick_cloud(thermals, e, n, t, params, min_left_s)
    if kept is not None:
        for th in thermals:
            if thermal_key(th) == kept and t < thinning_from(th, params):
                r = math.hypot(th.e - e, th.n - n)
                return (th, r) if best_r > r - KEEP_MARGIN_M else (best, best_r)
    return best, best_r


def place_near(th_e, th_n, e, n, heading_deg, distance_m=DISTANCE_M):
    """Where to put the glider (e, n) and its heading (degrees true) to fly at the thermal.

    On the line from the thermal to where the glider is now; right over the centre, behind
    the glider as it heads.
    """
    de, dn = e - th_e, n - th_n
    r = math.hypot(de, dn)
    if r < 1.0:
        a = math.radians(heading_deg)
        de, dn, r = -math.sin(a), -math.cos(a), 1.0
    pe, pn = th_e + de / r * distance_m, th_n + dn / r * distance_m
    heading = math.degrees(math.atan2(th_e - pe, th_n - pn)) % 360.0
    return pe, pn, heading


def clouds_from(cycle, lat, lon, t, step_s=300.0, horizon_s=12 * 3600.0):
    """When the morning's blue ends here: the first sky time from t on at which a thermal born
    would carry a cloud (`daycycle.DailyCycle.blue`), or None if not within the horizon. t itself
    if it is not blue now. To tell the pilot why there is no cloud yet."""
    k = 0
    while k * step_s <= horizon_s:
        when = t + k * step_s
        if not cycle.blue(lat, lon, when):
            return when
        k += 1
    return None


def start_height_m(ground_m, base_m, share=HEIGHT_SHARE, min_agl_m=MIN_AGL_M):
    """Height to start at (m MSL): share of the way from the ground up to the base."""
    return max(ground_m + share * (base_m - ground_m), ground_m + min_agl_m)
