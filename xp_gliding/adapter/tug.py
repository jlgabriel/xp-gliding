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

What the pilot hears (X-Plane's spoken text): the release height, the tug rocking its wings and the
tug releasing the rope.

States: no tow of ours; ours (the tug ours from waiting on the runway to parked after landing). A
new flight, a replay, ours turned off in the menu or the glider moved elsewhere gives the tug back
to X-Plane, which flies it from where it is. X-Plane ignores a release of the rope while the tug waits:
the tow starts with the brake as before (seen in X-Plane 12.4.4, 2026-12-04). While another plugin
controls the AI aircraft (`XPLMAcquirePlanes`, as traffic plugins do), the tug is left to X-Plane;
one that takes them while the tug is ours (looked at once a second) has it given back. No `xp` here:
the SDK calls are in `xpio.LaunchIO`.
"""

import math
import random

from ..engine.tug import (CLEARING, FINAL, LANDED, PARKED, RELEASE_HEIGHT, ROCKING, ROLL, ROLLOUT, ROUTES, SLACK,
                          TOWING, TUG_RELEASES, WAITING, TugInputs, TugPilot, tow_speed_kmh)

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
ROLLING = (SLACK, ROLL, ROLLOUT, CLEARING)  # on the ground and moving: probed every frame too
TARGET_PERIOD_S = 5.0  # the cloud the tug flies to is looked at again this often
MAX_DT_S = 0.1


def to_enu(x, y, z):
    return x, -z, y


def _dist(p, q):
    if len(p) != len(q):
        return math.inf
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


def _finite(r):
    """X-Plane's numbers this frame are numbers."""
    return (math.isfinite(r.agl_m) and math.isfinite(r.wind_x) and math.isfinite(r.wind_z) and math.isfinite(r.rho)
            and all(math.isfinite(v) for v in r.glider) and all(math.isfinite(v) for v in r.force)
            and all(math.isfinite(v) for v in r.tug) and math.isfinite(r.tug_psi) and math.isfinite(r.tug_theta)
            and math.isfinite(r.tug_phi) and all(math.isfinite(v) for v in r.aircraft)
            and all(math.isfinite(v) for v in r.payload))


class TugStatus:
    """Published as datarefs, for the test pilot."""

    __slots__ = ("phase", "route", "height_m", "speed_kmh", "target_changes")

    def __init__(self):
        self.phase = -1  # engine.tug's phase while ours, -1 while X-Plane's
        self.route = -1  # its place in ROUTE_CHOICES
        self.height_m = 0.0
        self.speed_kmh = 0.0
        # Up by one whenever the thermal the tug flies to changes (`TugControl.target_key`), never
        # down: a check that reads the key now and then tells by it that the tug took another
        # between its reads, even one it left again (ChatGPT's review of 09e4d53, 2026-12-06).
        self.target_changes = 0


class TugControl:
    """io: `xpio.LaunchIO` or a stand-in; say: tells the pilot (on screen and spoken); log: the
    log; cloud: a function of the thermal flown to (its key, or None) giving the cloud to fly to,
    (local x, z, its thermal's key), or None (`Plugin.tug_cloud`)."""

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
        self._seen_towing = False
        self._prev_glider = None
        self._ai_taken_said = False
        self._next_probe = 0.0
        self._next_ai = 0.0
        self._next_target = 0.0
        self._cloud_said = False
        self.target_key = None  # the thermal the tug flies to on its clouds route, kept while it lasts
        self._clock = 0.0
        self._asked = None  # the route chosen in the menu when the tug became ours

    def update(self, dt, r, route, release_m, enabled=True):
        """One frame, before the flight model. r: `xpio.LaunchReading`; route: a ROUTE_CHOICES name."""
        if not enabled or route == XPLANE_ROUTE or r.replay:
            if self.pilot is not None or self.owned:
                self.give_back("a replay" if r.replay else "turned off")
            return
        if not all(math.isfinite(v) for v in r.glider):
            return  # kept from the last frame with numbers: a jump after this one still seen
        jumped = self._prev_glider is not None and _dist(r.glider, self._prev_glider) > JUMP_M
        self._prev_glider = list(r.glider)
        if jumped and self.pilot is not None:
            self.give_back("the glider was moved")
        if r.paused or not _finite(r):
            return
        dt = min(MAX_DT_S, max(0.0, dt))
        self._clock += dt
        if self.pilot is not None and self.pilot.phase == WAITING and not r.towing and route != self._asked:
            # Another route chosen while the tug waits on the runway: the tug back where X-Plane put
            # it, and ours again with the new route.
            self.give_back("another route")
        if self.pilot is None:
            if not self._tow_set_up(r):
                return
            ground = self.io.ground_y(*r.tug)
            if ground is None or not math.isfinite(ground):
                return  # the runway under the tug not known yet: its height on its wheels with it
            if self.io.ai_planes_taken():
                # Another plugin flies the AI aircraft: theirs, X-Plane's tug left as it is.
                if not self._ai_taken_said:
                    self._ai_taken_said = True
                    self.log("tug pilot: another plugin controls the AI aircraft; X-Plane flies the tug")
                return
            self._take_over(r, route, release_m, ground)
        elif self._clock >= self._next_ai:
            self._next_ai = self._clock + PROBE_PERIOD_S
            if self.io.ai_planes_taken():
                # Taken by another plugin while the tug is ours: it wrote the tug where we did.
                self._ai_taken_said = True
                self.give_back("another plugin took the AI aircraft")
                return
        if self.pilot.top_t is None:
            self.pilot.release_m = float(release_m)  # the menu's, until the tug is there
        self._step(dt, r)

    def _tow_set_up(self, r):
        """An aerotow set up and not yet started: the glider on the ground at the line's end, the
        tug at its other end."""
        if r.towing or r.agl_m > ON_GROUND_M or len(r.aircraft) < 3 or len(r.payload) < 3:
            return False
        span = _dist(r.aircraft, r.payload)
        return (_dist(r.aircraft, r.glider) < HOOK_REACH_M and _dist(r.payload, r.tug) < TUG_REACH_M
                and 1.0 < span < LINE_REACH_M)

    def _take_over(self, r, route, release_m, ground):
        self._asked = route
        if route == RANDOM_ROUTE:
            route = self.rng.choice(tuple(ROUTES))
        mass, stall_kmh = self.io.glider_numbers()
        tow_kmh = tow_speed_kmh(stall_kmh)
        start = to_enu(*r.tug)
        self.pilot = TugPilot(route, start, (r.tug_psi, r.tug_theta, r.tug_phi), ground,
                              tow_kmh=tow_kmh, release_m=release_m)
        self.status.route = ROUTE_CHOICES.index(route)
        self.inputs = TugInputs()  # nothing carried over from an earlier tow
        self.io.fly_tug(True)
        self.owned = True
        self._seen_towing = False
        self._next_probe = self._next_ai = self._clock + PROBE_PERIOD_S
        self._next_target = 0.0
        self._cloud_said = False
        self._aim(None)
        self.log(f"tug pilot: ours, route {route}, tow at {tow_kmh:.0f} km/h (glider stall {stall_kmh:.0f} km/h, "
                 f"{mass:.0f} kg), release at {release_m:.0f} m")

    def _aim(self, key):
        """The thermal flown to is the one of this key (None for none), counted if another."""
        if key != self.target_key:
            self.target_key = key
            self.status.target_changes += 1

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
        if self._clock >= self._next_probe or (p.flying and low) or p.phase in ROLLING or p.phase == FINAL:
            self._next_probe = self._clock + PROBE_PERIOD_S
            x, y, z = p.e, p.u, -p.n
            gy = self.io.ground_y(x, y, z)
            inp.ground_u = gy if gy is not None else inp.ground_u
        if p.route == "clouds" and p.phase == TOWING and self.cloud is not None and self._clock >= self._next_target:
            self._next_target = self._clock + TARGET_PERIOD_S
            where = self.cloud(self.target_key)
            before, inp.target = self.target_key, None if where is None else (where[0], -where[1])
            self._aim(None if where is None else where[2])
            if not self._cloud_said or self.target_key != before:  # said at first and on every change
                said, self._cloud_said = self._cloud_said, True
                self.log("tug pilot: " + ("no cloud to fly to, out along the runway" if inp.target is None else
                                          f"to {'another' if said and before is not None else 'a'} cloud "
                                          f"{math.hypot(inp.target[0] - p.e, inp.target[1] - p.n) / 1000:.1f} km away"))
        for event in p.step(dt, inp):
            self._event(event, p)
        ve, vn, vu = p.velocity(inp)
        self.io.place_tug(p.e, p.u, -p.n, p.psi, p.theta, p.phi, ve, vu, -vn)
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
        st = self.status
        st.phase = st.route = -1
        st.height_m = st.speed_kmh = 0.0

    def new_flight(self):
        self.give_back("a new flight")
        self._prev_glider = None
        self._seen_towing = False
        self._ai_taken_said = False

    @property
    def parked(self):
        return self.pilot is not None and self.pilot.phase == PARKED
