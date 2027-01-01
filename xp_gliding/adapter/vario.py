"""The soaring instruments: what a pilot's vario knows, from the aircraft's energy.

Pure Python, no `xp`, and on purpose no link to the engine: these instruments
read what a real glider's instruments could sense (height, airspeed, bank,
heading). The engine's lift and nearest thermal are the oracle, used only by
tests and tools to check them.

Works with force injection: our lift is real energy for the aircraft, so the
total energy rate reads it like moving air, and X-Plane's own total-energy gauge
agrees with it (within 0.03 m/s over 20 s, wings level; measured 2026-11-03).

- `polar_for`: the still-air polar of an aircraft (`nav/polar.py`), measured by the test pilot.
- `Vario`: total-energy rate, netto, and the true average over a time window.
- `CentringAid`: which way the core lies, from netto against heading over the
  last turn, the way a pilot reads it from the vario.
- `ThermalAverage`: the climb since the glider began circling in this thermal,
  as a glider's computer gives it, kept after leaving it until the next.

All of them expect samples about every `SAMPLE_PERIOD_S`, not every frame: a
vario needs no more, and the sim clock's float precision makes single-frame
differences noisy.
"""

import math

from ..nav.polar import ASG29_B21, ASG29_B21_NG, ASK21_LAMINAR, Polar  # noqa: F401 (the polars live in nav/)

G = 9.80665
SAMPLE_PERIOD_S = 0.1
# Beyond these, from one sample to the next, the glider was moved, or given another speed or weather, not
# flown. The rate of energy says nothing of that in turbulence, where the airspeed alone takes it over 100 m/s
# while the glider's own velocity hardly changes. Most seen in the ASK 21, up to X-Plane's turbulence 3 of 10:
# 15 m/s of climb, 5.5 m/s2, 0.2 m/s2 of the wind and 12 m/s between the two airspeeds (2026-12-25).
MAX_CLIMB_MS = 60.0
MAX_PULL_MS2 = 20.0  # of the speed over the ground, and of each part of the wind
MAX_GUST_MS = 40.0  # between the true airspeed and |V - W|
MAX_ENERGY_RATE_MS = 60.0  # the only test of a sudden speed when the velocities are not given
MAX_GAP_S = 1.0
THERMAL_TOP_RATIO = 1.0 / 1.1  # Allen's mean updraft dies here, as a fraction of zi


def height_to_top(zi_m, agl_m, top_ratio=THERMAL_TOP_RATIO):
    """Metres from the aircraft up to the day's thermal top; negative above it.

    The day's forecast, as a pilot would know it from the cloud base: it says nothing
    about any particular thermal, and uses the same zi the engine does (m above ground).
    top_ratio is the sky's cloud base as z/zi.
    """
    return zi_m * top_ratio - agl_m


ASG29_FILES = {"asg29_b21.acf": ASG29_B21, "asg29_b21_ng.acf": ASG29_B21_NG}
XP12_ACF = 1200  # the original ASG29 B21 for X-Plane 11 has the same file name and drags more


def acf_version(aircraft_path):
    """The .acf's format version (1100 for X-Plane 11, 1200 for 12), 0 if unreadable."""
    try:
        with open(aircraft_path, "rb") as f:
            head = f.read(32).split()
        return int(head[1]) if len(head) > 2 and head[2] == b"Version" else 0
    except (OSError, ValueError):
        return 0


def polar_for(aircraft_path):
    """The measured polar of this aircraft, or None: without one there is no netto.

    The ASG29 is known by its file name, wherever it is installed, and only in X-Plane 12's format:
    the polars are of the flight models our conversion tuned, not the X-Plane 11 original's.
    """
    path = aircraft_path.replace("\\", "/").lower()
    if "laminar research/schleicher ask 21/" in path:
        return ASK21_LAMINAR
    asg29 = ASG29_FILES.get(path.rsplit("/", 1)[-1])
    if asg29 is not None and acf_version(aircraft_path) >= XP12_ACF:
        return asg29
    return None


class Vario:
    """Total-energy rate and netto (m/s) with one filter, and a true average.

    The average is the energy difference over the window, so it has no filter
    lag or drift. `update` returns False when the sample was ignored. `jumps` counts the samples
    whose height or speed over the ground changed faster than a glider flies: a teleport, also one
    straight up or down, which the vario sees first. A sudden change of X-Plane's wind starts the
    vario over too, and is no jump: the glider is where it was.

    Gusts are left out of the energy: its speed is |V - W|, V the glider's velocity over the ground and
    W X-Plane's wind, whose datarefs have no gusts in them. The true airspeed has them, and a gust of
    1 m/s in it reads as 3 m of height won or lost. In still air and in a steady wind the two are the
    same. Our lift is a force, so it is in V, and is kept. The polar goes on with the true airspeed.
    Without `ground` and `wind` (a flight log that has neither) the energy is the true airspeed's.

    A sample with a reading that is not a number is ignored, or it would stay in the filters for good.
    """

    AVERAGE_STEP_S = 1.0

    __slots__ = ("polar", "tau_s", "te_ms", "netto_ms", "average_ms", "has_netto", "valid",
                 "energy_m", "blown_m", "jumps", "_t", "_energy", "_height", "_speed", "_wind", "_gust", "_ring_t",
                 "_ring_e", "_ring_next", "_ring_len", "_ring_at")

    def __init__(self, polar=None, tau_s=1.0, average_s=30.0):
        self.polar = polar
        self.tau_s = tau_s
        size = int(average_s / self.AVERAGE_STEP_S) + 1
        self._ring_t = [0.0] * size
        self._ring_e = [0.0] * size
        self.has_netto = polar is not None
        self.jumps = 0
        self.reset()

    def reset(self):
        """Forget everything (paused, teleported, new flight)."""
        self.te_ms = self.netto_ms = self.average_ms = 0.0
        self.valid = False
        self.energy_m = 0.0  # total energy as a height, m: the last accepted sample's
        self.blown_m = 0.0  # what the wind's step that has just made it start over added to it
        self._t = None
        self._energy = self._height = self._gust = 0.0
        self._speed = self._wind = None  # over the ground, and X-Plane's: of the last sample, if given
        self._ring_next = 0
        self._ring_len = 0
        self._ring_at = 0.0

    def update(self, t, elevation_m, tas_ms, ias_kmh, bank_deg, mass_kg, ground=None, wind=None):
        """A sample. `ground` and `wind`: the glider's velocity and X-Plane's wind, each (x, y, z) in
        m/s in the simulator's axes, both or neither."""
        if not math.isfinite(t + elevation_m + tas_ms + ias_kmh + bank_deg + mass_kg):
            return self._unreadable(t)
        speed, gust, air2 = None, 0.0, tas_ms * tas_ms
        if ground is not None:
            speed = math.hypot(*ground)
            air2 = sum((v - w) ** 2 for v, w in zip(ground, wind))
            gust = abs(tas_ms - math.sqrt(air2))
            if not math.isfinite(air2):
                return self._unreadable(t)
        energy = elevation_m + air2 / (2.0 * G)
        dt = 0.0
        if self._t is not None:
            dt = t - self._t
            if dt <= 0.0:
                return False
            rate = (energy - self._energy) / dt
            moved = abs(elevation_m - self._height) > MAX_CLIMB_MS * dt
            if speed is None or self._speed is None:
                moved = moved or abs(rate) > MAX_ENERGY_RATE_MS
                blown = False
            else:
                moved = moved or abs(speed - self._speed) > MAX_PULL_MS2 * dt
                blown = (max(gust, self._gust) > MAX_GUST_MS
                         or any(abs(a - b) > MAX_PULL_MS2 * dt for a, b in zip(wind, self._wind)))
            if moved:
                self.jumps += 1
            if moved or blown or dt > MAX_GAP_S:
                step_m = energy - self._energy if blown else 0.0
                self.reset()
                self.blown_m = step_m
        first = self._t is None
        self._t, self._energy, self._height = t, energy, elevation_m
        self._speed, self._wind, self._gust = speed, wind, gust
        if first:
            self._push(t, energy)
            return False
        self.energy_m = energy
        netto = rate
        if self.polar is not None:
            netto += self.polar.sink(ias_kmh, tas_ms, bank_deg, mass_kg)
        gain = 1.0 - math.exp(-dt / self.tau_s)
        if self.valid:
            self.te_ms += gain * (rate - self.te_ms)
            self.netto_ms += gain * (netto - self.netto_ms)
        else:
            self.te_ms, self.netto_ms = rate, netto
            self.valid = True
        if t >= self._ring_at:
            self._push(t, energy)
        self._average(t, energy)
        return True

    def _unreadable(self, t):
        """A reading is not a number: the sample is ignored, and the last ones stand for MAX_GAP_S."""
        if self._t is not None and math.isfinite(t) and t - self._t > MAX_GAP_S:
            self.reset()
        return False

    def energy_at(self, t):
        """`energy_m` if the last sample accepted is from about simulator time `t`, else None: a
        vario not sampled (the plugin off, or not a glider) keeps its last value."""
        if self.valid and self._t is not None and abs(t - self._t) <= 0.5:
            return self.energy_m
        return None

    def _push(self, t, energy):
        self._ring_t[self._ring_next] = t
        self._ring_e[self._ring_next] = energy
        self._ring_next = (self._ring_next + 1) % len(self._ring_t)
        self._ring_len = min(self._ring_len + 1, len(self._ring_t))
        self._ring_at = t + self.AVERAGE_STEP_S

    def _average(self, t, energy):
        oldest = (self._ring_next - self._ring_len) % len(self._ring_t)
        span = t - self._ring_t[oldest]
        if span >= 2.0 * self.AVERAGE_STEP_S:
            self.average_ms = (energy - self._ring_e[oldest]) / span


class CentringAid:
    """Where the core lies, from lift against heading over the last turn.

    A sector per 10 degrees of heading keeps the latest netto flown on it. The
    first harmonic of those values says on which heading the lift peaks: there
    the glider is on the side of the circle nearest the core, which fixes the
    core's direction from the circle's centre (see `solve`). The vario's filter
    lag is taken out of the heading (turn rate times tau).

    Output: `valid` once the sectors of one whole turn are fresh, `core_az_deg`
    the true azimuth to shift the circle towards, `amp_ms` half the lift's swing
    around the circle (small means centred), `mean_ms` the circle's mean.
    """

    SECTORS = 36
    MIN_BANK_DEG = 15.0
    MIN_RATE_DPS = 5.0
    MIN_FILLED = 30  # of SECTORS, to call it a turn
    MAX_TURN_S = 60.0  # a sector older than this is not from the last turn

    __slots__ = ("lag_s", "valid", "core_az_deg", "amp_ms", "mean_ms", "turning",
                 "_value", "_stamp", "_cos", "_sin", "_psi", "_t", "_rate")

    def __init__(self, lag_s=1.0):
        self.lag_s = lag_s
        self._value = [0.0] * self.SECTORS
        self._stamp = [-1e9] * self.SECTORS
        step = 2.0 * math.pi / self.SECTORS
        self._cos = [math.cos((i + 0.5) * step) for i in range(self.SECTORS)]
        self._sin = [math.sin((i + 0.5) * step) for i in range(self.SECTORS)]
        self.reset()

    def reset(self):
        self.valid = False
        self.core_az_deg = self.amp_ms = self.mean_ms = 0.0
        self.turning = 0  # +1 right, -1 left, 0 not circling
        self._psi = None
        self._t = 0.0
        self._rate = 0.0
        for i in range(self.SECTORS):
            self._stamp[i] = -1e9

    def update(self, t, psi_deg, bank_deg, lift_ms):
        """Add a sample. Cheap: one sector write. Call `solve` less often."""
        if self._psi is None or t <= self._t or t - self._t > MAX_GAP_S:
            self._psi, self._t = psi_deg, t
            return
        dpsi = (psi_deg - self._psi + 180.0) % 360.0 - 180.0
        dt = t - self._t
        self._psi, self._t = psi_deg, t
        self._rate += min(dt / 2.0, 1.0) * (dpsi / dt - self._rate)
        turning = 0
        if abs(bank_deg) >= self.MIN_BANK_DEG and abs(self._rate) >= self.MIN_RATE_DPS:
            turning = 1 if self._rate > 0.0 else -1
        if turning != self.turning:
            self.turning = turning
            for i in range(self.SECTORS):  # another circle, or none: start over
                self._stamp[i] = -1e9
            self.valid = False
        if turning:
            flown = psi_deg - self._rate * self.lag_s
            index = int((flown % 360.0) / 360.0 * self.SECTORS) % self.SECTORS
            self._value[index] = lift_ms
            self._stamp[index] = t

    def solve(self):
        """Refresh the output from the sectors."""
        if not self.turning:
            self.valid = False
            return
        oldest = self._t - self.MAX_TURN_S
        n = 0
        total = a = b = 0.0
        for i in range(self.SECTORS):
            if self._stamp[i] >= oldest:
                v = self._value[i]
                n += 1
                total += v
                a += v * self._cos[i]
                b += v * self._sin[i]
        if n < self.MIN_FILLED:
            self.valid = False
            return
        self.mean_ms = total / n
        a -= self.mean_ms * sum(self._cos[i] for i in range(self.SECTORS)
                                if self._stamp[i] >= oldest)
        b -= self.mean_ms * sum(self._sin[i] for i in range(self.SECTORS)
                                if self._stamp[i] >= oldest)
        self.amp_ms = 2.0 * math.hypot(a, b) / n
        best_heading = math.degrees(math.atan2(b, a))
        # Turning right, the circle's centre is 90 degrees right of the heading,
        # so the glider sits at heading - 90 from the centre; left, at heading + 90.
        self.core_az_deg = (best_heading - 90.0 * self.turning) % 360.0
        self.valid = True


class ThermalAverage:
    """The climb since the glider began circling in this thermal (m/s), from total energy.

    A thermal begins when the glider starts circling after flying straight for more than
    `LEAVE_S`, so a few straight seconds to move the circle keep the same thermal and count
    in its average. It ends after `LEAVE_S` straight, and its average is kept, as it was at
    the last circle, until the next thermal has `MIN_S` of circling to show. `circling` is
    `CentringAid.turning`, either way round.

    Output: `valid` once there is a value to show, `average_ms`, `gain_m` and `seconds`
    since the thermal began, and `active` while in it. The Glide Computer's T4Ave: `recent_ms`,
    the climb of the last `RECENT` thermals left (their gain over their time, the one being
    circled not counted), None before the first; `recent_n` of them.
    """

    LEAVE_S = 20.0  # straight for longer than this: the glider left the thermal
    MIN_S = 10.0  # the first seconds of a circle say little: the pull into the turn
    RECENT = 4

    __slots__ = ("valid", "active", "average_ms", "gain_m", "seconds", "recent_ms", "recent_n",
                 "_start_t", "_start_e", "_last_t", "_recent")

    def __init__(self):
        self.reset()

    def reset(self):
        self.valid = self.active = False
        self.average_ms = self.gain_m = self.seconds = 0.0
        self._start_t = self._start_e = 0.0
        self._last_t = -1e9
        self._recent = []  # (gain_m, seconds) of the last thermals left, the latest last
        self.recent_ms = None
        self.recent_n = 0

    def carry(self, step_m):
        """The energy took a step that is no climb (the wind's): the thermal goes on from there."""
        self._start_e += step_m

    def _left(self):
        """The thermal is over: its climb joins the recent ones, if it had one to show."""
        self.active = False
        if self.valid and self.seconds > 0.0:
            self._recent = (self._recent + [(self.gain_m, self.seconds)])[-self.RECENT:]
            self.recent_n = len(self._recent)
            self.recent_ms = sum(g for g, _ in self._recent) / sum(s for _, s in self._recent)

    def update(self, t, energy_m, circling):
        if circling:
            if not self.active or t - self._last_t > self.LEAVE_S:
                if self.active:
                    self._left()
                self.active, self.valid = True, False
                self._start_t, self._start_e = t, energy_m
            self._last_t = t
            span = t - self._start_t
            if span >= self.MIN_S:
                self.seconds, self.gain_m = span, energy_m - self._start_e
                self.average_ms = self.gain_m / span
                self.valid = True
        elif self.active and t - self._last_t > self.LEAVE_S:
            self._left()


STF_TAU_S = 2.0  # the netto the speed to fly follows is smoothed this much more than the vario's
STF_NEAR_KMH = 5.0  # within this of the speed to fly, no arrow
STF_FAR_KMH = 15.0  # beyond it, two


class SpeedToFly:
    """MacCready's speed to fly while cruising, and which way to change speed to reach it.

    The speed comes from the polar, the MacCready setting and the netto (`Polar.speed_to_fly`): slower
    in rising air, faster in sinking air, which is dolphin flying. The netto is smoothed over
    STF_TAU_S on top of the vario's own filter, as a speed-command vario damps its needle: the pilot
    follows it with the stick, and one that twitched with every gust would make him porpoise.
    `command` is +1 or +2 to fly faster (push), -1 or -2 slower (pull), 0 within STF_NEAR_KMH.
    Not given while circling, where the speed is the turn's, nor without a polar.
    """

    __slots__ = ("valid", "kmh", "command", "_netto", "_t")

    def __init__(self):
        self.reset()

    def reset(self):
        self.valid = False
        self.kmh = 0.0
        self.command = 0
        self._netto = 0.0
        self._t = None

    def update(self, t, polar, mc_ms, netto_ms, ias_kmh, tas_ms, mass_kg, circling):
        if polar is None or circling or ias_kmh < 20.0:
            self.reset()
            return
        if self._t is None or t <= self._t or t - self._t > MAX_GAP_S:
            self._netto = netto_ms
        else:
            self._netto += min((t - self._t) / STF_TAU_S, 1.0) * (netto_ms - self._netto)
        self._t = t
        self.kmh = polar.speed_to_fly(mc_ms, self._netto, mass_kg, tas_ms / (ias_kmh / 3.6))
        self.valid = True
        off = self.kmh - ias_kmh
        size = 0 if abs(off) < STF_NEAR_KMH else 1 if abs(off) < STF_FAR_KMH else 2
        self.command = size if off > 0.0 else -size
