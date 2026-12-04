"""Our winch driver: how X-Plane's winch is driven through a launch, and the launch point's calls.

X-Plane 12.4.4 launches a glider by winch and pulls it with its own cable, but nobody drives the
winch: it reels at its set speed (55 kt) until its power runs out, so an ASK 21 went to 192 km/h
with 12 kN on the cable, past its winch speed limit and past any weak link (test pilot,
2026-12-03). Its speed and power can be set during the launch (`sim/world/winch/winch_speed_knots`,
`winch_max_bhp`); this decides them, as a winch driver does by watching the glider.

The driver sets the power, with the cable's speed free up to a cap: a winch held at a power gives
less pull as the glider speeds up and more as it slows, which steadies the launch. X-Plane's cable
is elastic (a surge of about 6 s with the ASK 21, as its tow rope), and a driver that set the cable's
speed from the airspeed made the pull swing from 0 to 8 kN. The power starts from what the climb
needs (the glider's weight times its winch speed, `CLIMB_POWER_SHARE` of it), is corrected gently on
the airspeed the glider will have a little later (`LEAD_S`: it gathers speed fast as it leaves the
ground, and a driver who waited for the airspeed let an ASK 21 overshoot by 34 km/h in X-Plane),
changes no faster than POWER_RATE, and eases off near the top, where the cable is steep.

Around it, what a launch point does: the winch is held until the pilot releases the brake; then
"take up slack" (the cable reeled in at walking pace until it pulls; the brake put on again stops it
and holds the winch again), then "all out" and the launch;
a weak link that breaks under too much pull; a cable break for practice, if asked for; and a back
release, as a glider's winch hook lets go by itself when the cable is too steep.

Pure Python: no `xp`, no randomness (the adapter picks when a practice break comes).
"""

import math

GRAVITY = 9.81
WATT_PER_BHP = 745.7
KT = 1.852  # km/h per knot

WINCH_SPEED_FACTOR = 1.35  # the glider's winch speed: times its stall speed as X-Plane gives it
# (`acf_Vs`, knots): 43 kt for the ASK 21, above its real 65 km/h, so 107 km/h
WINCH_SPEED_RANGE_KMH = (90.0, 125.0)
DEFAULT_WINCH_KMH = 105.0
WEAK_LINK_SHARE = 1.5  # of the glider's weight
WEAK_LINK_RANGE_N = (5000.0, 10000.0)
WEAK_LINK_HOLD_S = 0.2  # over the weak link this long, it breaks

MAX_BHP = 400.0
SLACK_KT = 3.0  # taking up the slack
SLACK_BHP = 40.0
TAUT_N = 400.0  # the cable pulls
SLACK_MAX_S = 10.0
ALL_OUT_S = 1.5  # from "all out" to full power
GROUND_RAMP_S = 4.0  # and to the cable's full speed: all at once, the jerk broke the weak link
XP_RAMP_S = 0.5  # X-Plane's own ramp, set short so that it follows ours
GROUND_POWER_SHARE = 1.3  # of the climb's power, on the ground run
CLIMB_POWER_SHARE = 0.75
SPEED_CAP_SHARE = 1.3  # the cable's speed cap, of the winch speed
SPEED_GAIN = 0.03  # of the power, per km/h of airspeed off the winch speed
SPEED_GAIN_I = 0.004  # and per km/h and second, accumulated
POWER_RATE = 0.25  # the power grows by at most this share of the climb's power a second
POWER_CUT_RATE = 2.0  # and drops by at most this: a driver throttles back quickly
TENSION_SHARE = 0.75  # of the weak link: the driver keeps the pull under this
TENSION_CUT_S = 1.0 / 60.0  # on the ground run, the power cut by limit/force every this long while over it
SPEED_MODE_SHARE = 0.8  # from this share of the winch speed the power follows the airspeed
LEAD_S = 2.5  # the driver watches the glider gather speed: the airspeed it will have this much later
ACCEL_TAU_S = 0.3  # the acceleration, smoothed over this
ACCEL_MAX_KMH_S = 40.0  # and no faster than this either way: a glitch in the airspeed is not a surge
TOP_FROM_DEG = 45.0  # the driver eases off from this cable angle (seen from the winch)
TOP_TO_DEG = 70.0  # down to TOP_SHARE of the power at this one
TOP_SHARE = 0.4
BACK_RELEASE_DEG = 75.0

# Phases.
HOLD, SLACK, LAUNCH, DONE = range(4)
PHASE_NAMES = ("hold", "slack", "launch", "done")

# Events, each said once.
TAKE_UP_SLACK, ALL_OUT, WEAK_LINK, PRACTICE_BREAK, BACK_RELEASE = (
    "take up slack", "all out", "weak link", "cable break", "back release")
BREAKS = (WEAK_LINK, PRACTICE_BREAK, BACK_RELEASE)  # the adapter lets go of the cable


def _finite(*values):
    return all(math.isfinite(v) for v in values)


def winch_speed_kmh(stall_kmh):
    if stall_kmh is None or not stall_kmh == stall_kmh or stall_kmh <= 0.0:
        return DEFAULT_WINCH_KMH
    lo, hi = WINCH_SPEED_RANGE_KMH
    return min(hi, max(lo, WINCH_SPEED_FACTOR * stall_kmh))


def weak_link_n(mass_kg):
    lo, hi = WEAK_LINK_RANGE_N
    if mass_kg is None or not mass_kg == mass_kg or mass_kg <= 0.0:
        return lo
    return min(hi, max(lo, WEAK_LINK_SHARE * mass_kg * GRAVITY))


class WinchInputs:
    """What the driver sees each step, reused.

    started: the glider's brake is off; released: the cable is off the glider; airborne: the glider
    has left the ground; ias_kmh; force_n: the cable's pull; angle_deg: the cable's elevation seen
    from the winch (90 straight up); height_m: the glider above the ground."""

    __slots__ = ("started", "released", "airborne", "ias_kmh", "force_n", "angle_deg", "height_m")

    def __init__(self):
        self.started = self.released = self.airborne = False
        self.ias_kmh = self.force_n = self.angle_deg = self.height_m = 0.0


class WinchDriver:
    """One launch. mass_kg: the glider's; winch_kmh: its winch speed; break_at_m: a practice break
    at this height (None: none)."""

    def __init__(self, mass_kg, winch_kmh=DEFAULT_WINCH_KMH, break_at_m=None):
        self.set_glider(mass_kg, winch_kmh)
        self.break_at_m = break_at_m
        self.phase = HOLD
        self.t_phase = 0.0
        self.power_w = 0.0
        self.trim = 0.0  # the accumulated correction, a share of the climb's power
        self.over_s = 0.0
        self.flying_speed = False  # the ground run is over once at SPEED_MODE_SHARE of the winch speed
        self.accel = 0.0  # the glider's acceleration along its path, km/h a second, smoothed
        self._ias = None
        self.events_said = set()
        self.speed_kt = 0.0
        self.bhp = 0.0

    def set_glider(self, mass_kg, winch_kmh=DEFAULT_WINCH_KMH):
        """The glider's numbers, again before the launch: X-Plane adds the payload a few frames after
        a flight loads (an ASK 21 read 361 kg, then 541 kg; 2026-12-03)."""
        self.mass_kg = float(mass_kg) if mass_kg and math.isfinite(mass_kg) and mass_kg > 0 else 500.0
        self.winch_kmh = float(winch_kmh)
        self.weak_link_n = weak_link_n(self.mass_kg)
        # The climb's power: the glider's weight lifted at its winch speed, a share of it.
        self.climb_w = CLIMB_POWER_SHARE * self.mass_kg * GRAVITY * self.winch_kmh / 3.6

    @property
    def phase_name(self):
        return PHASE_NAMES[self.phase]

    def step(self, dt, inp):
        """Returns the events of this step; `speed_kt` and `bhp` are what to set the winch to."""
        events = []
        if not (dt > 0.0 and _finite(inp.ias_kmh, inp.force_n, inp.angle_deg, inp.height_m)):
            return ()  # a frame X-Plane gave no numbers for: the winch kept as it was
        self.t_phase += dt
        if self.phase != DONE and inp.released:
            self._enter(DONE)
        if self.phase == SLACK and not inp.started:
            # The brake on again: the winch held again, and the slack taken up anew when it is off.
            self._enter(HOLD)
            self.events_said.discard(TAKE_UP_SLACK)
        if self.phase == HOLD:
            self.speed_kt, self.bhp = 0.0, 0.0
            if inp.started:
                self._enter(SLACK)
                self._say(TAKE_UP_SLACK, events)
                self.speed_kt, self.bhp = SLACK_KT, SLACK_BHP
        elif self.phase == SLACK:
            self.speed_kt, self.bhp = SLACK_KT, SLACK_BHP
            if inp.force_n > TAUT_N or self.t_phase > SLACK_MAX_S:
                self._enter(LAUNCH)
                self._say(ALL_OUT, events)
                self.power_w = SLACK_BHP * WATT_PER_BHP  # from the slack's power up, not from none
        elif self.phase == LAUNCH:
            self._launch(dt, inp, events)
        else:
            self.speed_kt, self.bhp = 0.0, 0.0
        return tuple(events)

    def _enter(self, phase):
        self.phase = phase
        self.t_phase = 0.0

    def _say(self, event, events):
        if event not in self.events_said:
            self.events_said.add(event)
            events.append(event)

    def _launch(self, dt, inp, events):
        if self._ias is not None:
            a = max(-ACCEL_MAX_KMH_S, min(ACCEL_MAX_KMH_S, (inp.ias_kmh - self._ias) / dt))
            self.accel += (a - self.accel) * min(1.0, dt / ACCEL_TAU_S)
        self._ias = inp.ias_kmh
        ramp = min(1.0, self.t_phase / GROUND_RAMP_S)
        self.speed_kt = SLACK_KT + (SPEED_CAP_SHARE * self.winch_kmh / KT - SLACK_KT) * ramp
        if not (inp.airborne or self.flying_speed):
            # The ground run: brisk, to flying speed in a few seconds.
            full = GROUND_POWER_SHARE * self.climb_w
            start = min(full, SLACK_BHP * WATT_PER_BHP)
            want = start + (full - start) * min(1.0, self.t_phase / ALL_OUT_S)
            limit = TENSION_SHARE * self.weak_link_n
            if inp.force_n > limit:
                # X-Plane's cable is elastic: a jerk on the ground breaks the link. The power is
                # cut by limit/force every TENSION_CUT_S, the same at any frame rate.
                cut = (limit / inp.force_n) ** min(dt / TENSION_CUT_S, 6.0)
                self.power_w = min(want, self.power_w * cut)
            else:
                # Back up no faster than the ramp itself: not all at once as the pull eases.
                up = (full - start) / ALL_OUT_S * dt
                self.power_w = min(want, self.power_w + up)
            self.trim = GROUND_POWER_SHARE - 1.0
            self.flying_speed = inp.ias_kmh >= SPEED_MODE_SHARE * self.winch_kmh
        else:
            # The power for the winch speed: more when slow, less when fast, eased near the top
            # and held under the weak link. The correction does not build up while held back, or
            # near the top, where the glider is meant to slow.
            err = self.winch_kmh - (inp.ias_kmh + LEAD_S * self.accel)
            limit = TENSION_SHARE * self.weak_link_n
            held = inp.force_n > limit or inp.angle_deg > TOP_FROM_DEG
            if not (held and err > 0.0):
                self.trim = max(-0.6, min(0.8, self.trim + SPEED_GAIN_I * err * dt))
            want = self.climb_w * max(0.1, 1.0 + self.trim + SPEED_GAIN * err)
            a = inp.angle_deg
            if a > TOP_FROM_DEG:
                f = min(1.0, (a - TOP_FROM_DEG) / (TOP_TO_DEG - TOP_FROM_DEG))
                want *= 1.0 - (1.0 - TOP_SHARE) * f
            if inp.force_n > limit:
                want = min(want, self.power_w * limit / inp.force_n)
            up, down = POWER_RATE * self.climb_w * dt, POWER_CUT_RATE * self.climb_w * dt
            self.power_w += max(-down, min(up, want - self.power_w))
        # No more than the winch gives: held above it, a heavy glider's power was slow to come down
        # when it sped up (Gemini's audit of 2.6.1).
        self.power_w = min(self.power_w, MAX_BHP * WATT_PER_BHP)
        self.bhp = self.power_w / WATT_PER_BHP
        # What breaks or lets go.
        self.over_s = self.over_s + dt if inp.force_n > self.weak_link_n else 0.0
        if self.over_s >= WEAK_LINK_HOLD_S:
            self._say(WEAK_LINK, events)
        elif self.break_at_m is not None and inp.airborne and inp.height_m >= self.break_at_m:
            self._say(PRACTICE_BREAK, events)
        elif inp.airborne and inp.angle_deg >= BACK_RELEASE_DEG:
            self._say(BACK_RELEASE, events)
        if any(e in BREAKS for e in events):
            self._enter(DONE)
            self.speed_kt, self.bhp = 0.0, 0.0
