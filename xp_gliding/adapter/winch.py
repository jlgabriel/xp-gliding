"""Our winch driver in X-Plane: X-Plane's winch driven through a launch (`engine/winch.py`).

X-Plane's winch launch sets a winch down the runway, joined to the glider by its line. Seen in
X-Plane 12.4.4 (test pilot, 2026-12-03): the line's ends are the glider's hook and the winch, its
force the pull, `tow_in_progress` stays 0, and on release the ends stop where they were. Nobody
drives X-Plane's winch: it reels in at its set speed until its power runs out. When such a launch is
set up, this holds the winch until the glider's brake is released, then sets its speed and power
every frame before the flight model as the driver decides, and lets go of the cable when the weak
link breaks, a practice break comes or the back release opens. After the launch X-Plane's own
values (speed, power, ramp) are put back.

After a launch the line stays where X-Plane left it, and a glider stopped next to its end looks like
a launch set up: that line is spent, and no launch of ours until it moves or a new flight comes.

A limit: a cable released while the glider still stands on its brake is not seen (X-Plane's line
stays at the hook and `tow_in_progress` stays 0 on a winch), so the calls go on as for a launch until
the glider has moved FROZEN_MOVE_M with the line's end still.

The cable's length is the pilot's choice in the menu (`set_cable_length`): X-Plane reads it when a
winch launch starts, so it is written whenever the choice changes and at each new flight.

No `xp` here: the SDK calls are in `xpio.LaunchIO`.
"""

import math
import random

from ..engine.winch import (ALL_OUT, BACK_RELEASE, BREAKS, DONE, HOLD, PRACTICE_BREAK, TAKE_UP_SLACK, WEAK_LINK,
                            XP_RAMP_S, WinchDriver, WinchInputs, winch_speed_kmh)

HOOK_REACH_M = 10.0  # the line's glider end is this close to the glider while it is on
FROZEN_MOVE_M = 0.3  # and moves with it: still while the glider moved this far, the cable is off
# (the glider's moves added up while the end stays put: a frame's move is shorter at a higher rate)
SPENT_M = 0.5  # a line's end this close to where a launch of ours left it is that launch's
WINCH_MIN_M = 200.0  # and the winch at least this far from it
TUG_REACH_M = 15.0  # a line's far end this close to AI plane 1 is a tug's: an aerotow
SETTLED_S = 0.5  # and seen so, its far end still, this long: on the first frames of a flight the
SETTLED_M = 1.0  # line's ends are not yet where they will be, and an aerotow looked like a winch
ON_GROUND_M = 2.0
AIRBORNE_M = 1.0
RESTORE_AFTER_S = 5.0  # after the launch, X-Plane's own values back
JUMP_M = 200.0
MAX_DT_S = 0.1
PRACTICE_FROM_M = 50.0  # a practice break comes between this height
PRACTICE_SHARE = 0.22  # and this share of the cable's length (about two-thirds of the top)
CABLE_LENGTHS_M = (0.0, 800.0, 1000.0, 1200.0, 1500.0)  # 0: X-Plane's, as set in X-Plane
CABLE_MIN_M = 2.0 * WINCH_MIN_M  # a shorter cable (from config.json) is not used: its launch would
# not be seen as one

CALLS = {
    TAKE_UP_SLACK: "Take up slack",
    ALL_OUT: "All out!",
    WEAK_LINK: "Weak link broken",
    PRACTICE_BREAK: "Cable break!",
    BACK_RELEASE: "Back release",
}


def _dist(p, q):
    if len(p) != len(q):
        return math.inf
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p, q)))


def _finite(r):
    """X-Plane's numbers this frame are numbers."""
    return (math.isfinite(r.agl_m) and math.isfinite(r.ias_kmh) and math.isfinite(r.brake)
            and all(math.isfinite(v) for v in r.glider) and all(math.isfinite(v) for v in r.aircraft)
            and all(math.isfinite(v) for v in r.payload) and all(math.isfinite(v) for v in r.force)
            and all(math.isfinite(v) for v in r.tug))


class WinchStatus:
    """Published as datarefs, for the test pilot."""

    __slots__ = ("phase", "bhp", "speed_kt", "force_n", "angle_deg")

    def __init__(self):
        self.phase = -1  # engine.winch's phase while ours, -1 while there is none
        self.bhp = self.speed_kt = self.force_n = self.angle_deg = 0.0


class WinchControl:
    """io: `xpio.LaunchIO` or a stand-in; say: tells the pilot; log: the log."""

    def __init__(self, io, say, log, rng=None):
        self.io = io
        self.say = say
        self.log = log
        self.rng = rng or random.Random()
        self.driver = None
        self.inputs = WinchInputs()
        self.status = WinchStatus()
        self.saved = None  # X-Plane's own (speed, power, ramp)
        self._done_s = 0.0
        self._prev_glider = None
        self._winch = None  # where the winch was when the launch was set up
        self._prev_hook = None  # the line's glider end last frame
        self._moved = 0.0  # how far the glider moved this frame
        self._still_m = 0.0  # how far it moved while the line's end stayed put
        self._spent = None  # where the line's glider end was when our last launch ended
        self._weighed = False
        self._settled_s = 0.0  # how long the line has looked like a winch launch's
        self._prev_far = None
        self._cable_m = 0.0  # the launch's cable
        self._practice = False  # a practice break asked for, as the launch was set up

    def update(self, dt, r, enabled=True, practice=False):
        """One frame, before the flight model. r: `xpio.LaunchReading`."""
        if not enabled or r.replay:
            if self.driver is not None:
                self.stop("a replay" if r.replay else "turned off")
            return
        if not all(math.isfinite(v) for v in r.glider):
            return  # kept from the last frame with numbers: a jump after this one still seen
        self._moved = 0.0 if self._prev_glider is None else _dist(r.glider, self._prev_glider)
        jumped = self._moved > JUMP_M
        self._prev_glider = list(r.glider)
        if jumped and self.driver is not None:
            self.stop("the glider was moved")
        if r.paused or not _finite(r):
            return
        dt = min(MAX_DT_S, max(0.0, dt))
        if self.driver is None:
            if self._launch_set_up(r, dt):
                self._take_over(r, practice)
            else:
                return
        elif self.driver.phase == HOLD and bool(practice) != self._practice:
            # Practice ticked or unticked while the glider waits on the brake: for this launch too.
            self._practice = bool(practice)
            self.driver.break_at_m = self._break_at() if self._practice else None
            self.log("winch driver: " + (f"a practice break at {self.driver.break_at_m:.0f} m"
                                         if self._practice else "no practice break"))
        self._step(dt, r)

    def _break_at(self):
        return self.rng.uniform(PRACTICE_FROM_M, max(PRACTICE_FROM_M + 10.0, PRACTICE_SHARE * self._cable_m))

    def _launch_set_up(self, r, dt):
        """A winch launch set up and not yet started, seen so for SETTLED_S: the glider on the ground
        at the line's end, its other end far off, still and not at the tug."""
        if self._spent is not None and _dist(r.aircraft, self._spent) >= SPENT_M:
            self._spent = None  # the line has moved: a new one
        like = (not r.towing and r.agl_m <= ON_GROUND_M and len(r.aircraft) == 3 and len(r.payload) == 3
                and _dist(r.aircraft, r.glider) < HOOK_REACH_M and _dist(r.aircraft, r.payload) > WINCH_MIN_M
                and _dist(r.payload, r.tug) > TUG_REACH_M and self._spent is None)
        still = self._prev_far is not None and _dist(r.payload, self._prev_far) < SETTLED_M
        self._prev_far = list(r.payload)
        self._settled_s = self._settled_s + dt if like and still else 0.0
        return self._settled_s >= SETTLED_S

    def _take_over(self, r, practice):
        mass, stall_kmh = self.io.glider_numbers()
        kmh = winch_speed_kmh(stall_kmh)
        cable_m = self._cable_m = _dist(r.aircraft, r.payload)
        self._practice = bool(practice)
        break_at = self._break_at() if practice else None
        self.driver = WinchDriver(mass, kmh, break_at_m=break_at)
        self.saved = self.io.winch_settings()
        self.io.set_winch(0.0, 0.0, XP_RAMP_S)
        self._winch = list(r.payload)
        self._prev_hook = None
        self._still_m = 0.0
        self._weighed = False
        self._done_s = 0.0
        self.inputs.airborne = False
        self.log(f"winch driver: ours, cable {cable_m:.0f} m, winch speed {kmh:.0f} km/h (glider stall "
                 f"{stall_kmh:.0f} km/h, {mass:.0f} kg), weak link {self.driver.weak_link_n:.0f} N"
                 + (f", a practice break at {break_at:.0f} m" if break_at is not None else ""))
        if r.brake >= 0.5:
            self.say("Winch: release the wheel brake when ready")

    def _step(self, dt, r):
        d, inp = self.driver, self.inputs
        inp.started = r.brake < 0.5
        if inp.started and not self._weighed:
            # Weighed again as the launch starts: X-Plane adds the payload a few frames after the
            # flight loads.
            self._weighed = True
            mass, stall_kmh = self.io.glider_numbers()
            d.set_glider(mass, winch_speed_kmh(stall_kmh))
            self.log(f"winch driver: the glider weighs {mass:.0f} kg, weak link {d.weak_link_n:.0f} N")
        # Off the glider: its end left behind, or still while the glider moves. X-Plane lets go of
        # the cable by itself too (an ASK 21 at 140 m and 3 kN, 2026-12-03), and its line then
        # stays where it was, with its last pull, which is no pull on the glider.
        if self._prev_hook is not None and r.aircraft == self._prev_hook:
            self._still_m += self._moved
        else:
            self._still_m = 0.0
        self._prev_hook = list(r.aircraft)
        line = len(r.aircraft) == 3
        inp.released = not line or self._still_m > FROZEN_MOVE_M or _dist(r.aircraft, r.glider) > HOOK_REACH_M
        inp.airborne = inp.airborne or r.agl_m > AIRBORNE_M
        inp.ias_kmh = r.ias_kmh
        inp.force_n = 0.0 if inp.released or len(r.force) != 3 else math.sqrt(sum(f * f for f in r.force))
        if line:
            w = self._winch
            horizontal = math.hypot(r.aircraft[0] - w[0], r.aircraft[2] - w[2])
            inp.angle_deg = math.degrees(math.atan2(r.aircraft[1] - w[1], horizontal))
        inp.height_m = r.agl_m
        for event in d.step(dt, inp):
            if event in BREAKS:
                self.io.release_winch()
            self.say(CALLS.get(event, event))
            self.log(f"winch driver: {event} at {r.agl_m:.0f} m, {r.ias_kmh:.0f} km/h, {inp.force_n:.0f} N, "
                     f"cable at {inp.angle_deg:.0f} degrees")
        st = self.status
        st.phase, st.bhp, st.speed_kt = d.phase, d.bhp, d.speed_kt
        st.force_n, st.angle_deg = inp.force_n, inp.angle_deg
        if d.phase == DONE:
            self._done_s += dt
            if self._done_s >= RESTORE_AFTER_S:
                self.stop("the launch is over")
                return
        self.io.set_winch(d.speed_kt, d.bhp)

    def stop(self, why):
        """X-Plane's own winch values back, and no launch of ours."""
        if self.saved is not None:
            self.io.set_winch(*self.saved)
            self.saved = None
        if self.driver is not None and self.driver.phase == DONE and self._prev_hook is not None                 and len(self._prev_hook) == 3:
            # The line left where the launch ended is spent, however the launch is stopped: turned off
            # and on again, or a replay, in the seconds after a break on the ground, the same line was
            # taken up again as a new launch (the audits of 2.6.1).
            self._spent = list(self._prev_hook)
        if self.driver is not None:
            self.log(f"winch driver: done ({why})")
        self.driver = None
        self._settled_s = 0.0  # a launch of ours again only once seen set up anew
        self._prev_far = None
        st = self.status
        st.phase = -1
        st.bhp = st.speed_kt = st.force_n = st.angle_deg = 0.0

    def new_flight(self):
        self.stop("a new flight")
        self._prev_glider = None
        self._spent = None
