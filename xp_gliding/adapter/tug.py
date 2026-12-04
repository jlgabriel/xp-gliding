"""Our tug pilot in X-Plane: X-Plane's tug flown along the route the pilot chose (`engine/tug.py`).

X-Plane's aerotow sets its tug, AI plane 1, on the runway ahead of the glider, joined to it by its
line. When such a tow is set up and has not started, this takes the tug over: X-Plane stops moving
it (`sim/operation/override/override_planepath[1]`) and the plugin moves it, every frame before the
flight model, so that X-Plane's rope pulls from where the tug is this frame. X-Plane's rope and
forces stay as they are; seen in X-Plane 12.4.4 on 2026-12-03: the tug moved by a script down the
runway took the glider with it.

Measured then and before ([the rope's notes](tow.py)): the line's glider end is within a few metres
of the glider, its other end within 5 m of AI plane 1; `tow_in_progress` turns 1 when the glider's
brake is released and 0 when the rope is released.

What the pilot hears (X-Plane's spoken text): the release height, the tug rocking its wings, the tug
releasing the rope, and a cloud to fly to on the clouds route.

States: no tow of ours; ours (the tug ours from waiting on the runway to parked after landing). A
new flight, a replay, ours turned off in the menu or the glider moved elsewhere gives the tug back
to X-Plane, which flies it from where it is. No `xp` here: the SDK calls are in `xpio.LaunchIO`.
"""

import math
import random

from ..engine.tug import (FINAL, LANDED, PARKED, RELEASE_HEIGHT, ROCKING, ROUTES, TUG_RELEASES, WAITING, TugInputs,
                          TugPilot, tow_speed_kmh)

# Not one of ROUTES: the tug as X-Plane flies it, and a route picked at each tow.
XPLANE_ROUTE = "xplane"
RANDOM_ROUTE = "random"
ROUTE_CHOICES = (XPLANE_ROUTE,) + tuple(ROUTES) + (RANDOM_ROUTE,)
HOOK_REACH_M = 10.0  # the line's glider end is this close to the glider while it is real
TUG_REACH_M = 15.0  # and its other end this close to AI plane 1: plane 1 is the tug
LINE_REACH_M = 120.0
ON_GROUND_M = 2.0
TAUT_N = 300.0
JUMP_M = 200.0  # the glider moved farther in a frame: put elsewhere
PROBE_PERIOD_S = 1.0  # high in the air; on the ground, low and on final every frame: probed once a
# second, a tug on or just over the sloping runway at Tobalaba hopped by 10-30 cm each second
LOW_PROBE_M = 100.0  # low: under this over the ground
TARGET_PERIOD_S = 5.0  # the cloud the tug flies to is looked at again this often
MAX_DT_S = 0.1


def to_enu(x, y, z):
    return x, -z, y


def _dist(p, q):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


class TugStatus:
    """Published as datarefs, for the test pilot."""

    __slots__ = ("phase", "route", "height_m", "speed_kmh")

    def __init__(self):
        self.phase = -1  # engine.tug's phase while ours, -1 while X-Plane's
        self.route = -1  # its place in ROUTE_CHOICES
        self.height_m = 0.0
        self.speed_kmh = 0.0


class TugControl:
    """io: `xpio.LaunchIO` or a stand-in; say: tells the pilot (on screen and spoken); log: the
    log; cloud: a function giving the local (x, z) of the cloud to fly to, or None."""

    def __init__(self, io, say, log, cloud=None, rng=None):
        self.io = io
        self.say = say
        self.log = log
        self.cloud = cloud
        self.rng = rng or random.Random()
        self.pilot = None
        self.status = TugStatus()
        self.inputs = TugInputs()
        self.owned = False  # X-Plane is told not to move the tug
        self._was_towing = False
        self._seen_towing = False
        self._prev_glider = None
        self._prev_pose = None
        self._next_probe = 0.0
        self._next_target = 0.0
        self._clock = 0.0
        self._asked = None  # the route chosen in the menu when the tug became ours

    def update(self, dt, r, route, release_m, enabled=True):
        """One frame, before the flight model. r: `xpio.LaunchReading`; route: a ROUTE_CHOICES name."""
        if not enabled or route == XPLANE_ROUTE or r.replay:
            if self.pilot is not None or self.owned:
                self.give_back("a replay" if r.replay else "turned off")
            self._watch(r)
            return
        jumped = self._prev_glider is not None and _dist(r.glider, self._prev_glider) > JUMP_M
        self._prev_glider = list(r.glider)
        if jumped and self.pilot is not None:
            self.give_back("the glider was moved")
        if r.paused:
            return
        dt = min(MAX_DT_S, max(0.0, dt))
        self._clock += dt
        if self.pilot is not None and self.pilot.phase == WAITING and not r.towing and route != self._asked:
            # Another route chosen while the tug waits on the runway: the tug back where X-Plane put
            # it, and ours again with the new route.
            self.give_back("another route")
        if self.pilot is None:
            if self._tow_set_up(r):
                self._take_over(r, route, release_m)
            self._watch(r)
            if self.pilot is None:
                return
        if self.pilot.top_t is None:
            self.pilot.release_m = float(release_m)  # the menu's, until the tug is there
        self._step(dt, r)

    def _watch(self, r):
        self._was_towing = r.towing

    def _tow_set_up(self, r):
        """An aerotow set up and not yet started: the glider on the ground at the line's end, the
        tug at its other end."""
        if r.towing or r.agl_m > ON_GROUND_M or len(r.aircraft) < 3 or len(r.payload) < 3:
            return False
        span = _dist(r.aircraft, r.payload)
        return (_dist(r.aircraft, r.glider) < HOOK_REACH_M and _dist(r.payload, r.tug) < TUG_REACH_M
                and 1.0 < span < LINE_REACH_M)

    def _take_over(self, r, route, release_m):
        self._asked = route
        if route == RANDOM_ROUTE:
            route = self.rng.choice(tuple(ROUTES))
        mass, stall_kmh = self.io.glider_numbers()
        tow_kmh = tow_speed_kmh(stall_kmh)
        ground = self.io.ground_y(*r.tug)
        start = to_enu(*r.tug)
        self.pilot = TugPilot(route, start, (r.tug_psi, r.tug_theta, r.tug_phi), ground,
                              tow_kmh=tow_kmh, release_m=release_m)
        self.status.route = ROUTE_CHOICES.index(route)
        self.io.fly_tug(True)
        self.owned = True
        self._seen_towing = False
        self._prev_pose = None
        self._next_probe = self._clock + PROBE_PERIOD_S
        self._next_target = 0.0
        self.log(f"tug pilot: ours, route {route}, tow at {tow_kmh:.0f} km/h (glider stall {stall_kmh:.0f} km/h, "
                 f"{mass:.0f} kg), release at {release_m:.0f} m")

    def _step(self, dt, r):
        p, inp = self.pilot, self.inputs
        if r.towing:
            self._seen_towing = True
        inp.started = r.towing or self._seen_towing
        force = math.sqrt(sum(f * f for f in r.force)) if len(r.force) == 3 else 0.0
        inp.taut = r.towing and force > TAUT_N
        # Released: the tow was under way and no longer is.
        inp.released = self._seen_towing and not r.towing
        inp.glider_agl_m = r.agl_m
        inp.wind_e, inp.wind_n = r.wind_x, -r.wind_z
        inp.rho = r.rho
        known = inp.ground_u if inp.ground_u is not None else p.field_u
        low = p.u - p.gear_m - known < LOW_PROBE_M
        if self._clock >= self._next_probe or low or not p.flying or p.phase == FINAL:
            self._next_probe = self._clock + PROBE_PERIOD_S
            x, y, z = p.e, p.u, -p.n
            gy = self.io.ground_y(x, y, z)
            inp.ground_u = gy if gy is not None else inp.ground_u
        if p.route == "clouds" and self.cloud is not None and self._clock >= self._next_target:
            self._next_target = self._clock + TARGET_PERIOD_S
            where = self.cloud()
            inp.target = None if where is None else (where[0], -where[1])
        before = (p.e, p.n, p.u)
        for event in p.step(dt, inp):
            self._event(event, p)
        self._watch(r)
        vx = (p.e - before[0]) / dt if dt > 0 else 0.0
        vz = -(p.n - before[1]) / dt if dt > 0 else 0.0
        vy = (p.u - before[2]) / dt if dt > 0 else 0.0
        self.io.place_tug(p.e, p.u, -p.n, p.psi, p.theta, p.phi, vx, vy, vz)
        st = self.status
        st.phase, st.height_m, st.speed_kmh = p.phase, p.height_m, p.speed * 3.6

    def _event(self, event, p):
        if event == RELEASE_HEIGHT:
            self.say(f"Tug: release height, {p.release_m:.0f} metres. Release when ready")
        elif event == ROCKING:
            self.say("Tug: rocking wings, release now")
        elif event == TUG_RELEASES:
            self.io.release_tow()
            self.say("Tug: the tug pilot released you")
        elif event == LANDED:
            self.log("tug pilot: the tug has landed")

    def give_back(self, why):
        """The tug to X-Plane: it flies it again from where it is."""
        if self.owned:
            self.io.fly_tug(False)
            self.log(f"tug pilot: the tug given back to X-Plane ({why})")
        self.owned = False
        self.pilot = None
        self.status.phase = -1
        self.status.route = -1

    def new_flight(self):
        self.give_back("a new flight")
        self._prev_glider = None
        self._seen_towing = False

    @property
    def parked(self):
        return self.pilot is not None and self.pilot.phase == PARKED
