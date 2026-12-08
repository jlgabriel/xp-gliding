"""The soaring instruments: what a pilot's vario knows, from the aircraft's energy.

Pure Python, no `xp`, and on purpose no link to the engine: these instruments
read what a real glider's instruments could sense (height, airspeed, bank,
heading). The engine's lift and nearest thermal are the oracle, used only by
tests and tools to check them.

Works with force injection: our lift is real energy for the aircraft, so the
total energy rate reads it like moving air, and X-Plane's own total-energy gauge
agrees with it (within 0.03 m/s over 20 s, wings level; measured 2026-11-03).

- `Polar`: the still-air sink of an aircraft, measured by the test pilot.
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

G = 9.80665
SAMPLE_PERIOD_S = 0.1
MAX_ENERGY_RATE_MS = 60.0  # beyond this it is a teleport or an air start, not air
MAX_GAP_S = 1.0
THERMAL_TOP_RATIO = 1.0 / 1.1  # Allen's mean updraft dies here, as a fraction of zi


def height_to_top(zi_m, agl_m, top_ratio=THERMAL_TOP_RATIO):
    """Metres from the aircraft up to the day's thermal top; negative above it.

    The day's forecast, as a pilot would know it from the cloud base: it says nothing
    about any particular thermal, and uses the same zi the engine does (m above ground).
    top_ratio is the sky's cloud base as z/zi.
    """
    return zi_m * top_ratio - agl_m


class Polar:
    """Still-air sink against IAS, bank and mass, from a level-flight table at sea level.

    Turning, the load factor n adds induced sink: k (v_ref / IAS) (n^2 - 1),
    the parabolic polar's term. Mass scales the polar by sqrt(m / m_ref), in
    both speed and sink; density by TAS / IAS.
    """

    __slots__ = ("table", "mass_kg", "turn_k_ms", "turn_v_kmh")

    def __init__(self, table, mass_kg, turn_k_ms, turn_v_kmh):
        self.table = table
        self.mass_kg = mass_kg
        self.turn_k_ms = turn_k_ms
        self.turn_v_kmh = turn_v_kmh

    def _level(self, ias_kmh):
        pts = self.table
        if ias_kmh <= pts[0][0]:
            return pts[0][1]
        for (v0, s0), (v1, s1) in zip(pts, pts[1:]):
            if ias_kmh <= v1:
                return s0 + (s1 - s0) * (ias_kmh - v0) / (v1 - v0)
        return pts[-1][1]

    def sink(self, ias_kmh, tas_ms, bank_deg, mass_kg):
        """Still-air sink (m/s, positive down), or 0 with no meaningful airspeed."""
        if ias_kmh < 20.0 or mass_kg <= 0.0:
            return 0.0
        scale = math.sqrt(mass_kg / self.mass_kg)
        v = ias_kmh / scale
        cos_bank = max(math.cos(math.radians(bank_deg)), 0.26)  # 75 degrees at most
        sink_sl = self._level(v) + self.turn_k_ms * (self.turn_v_kmh / v) * (cos_bank ** -2 - 1.0)
        return sink_sl * scale * tas_ms / (ias_kmh / 3.6)


# The Laminar ASK 21 at 541 kg: level flight measured by the test pilot over KHOB in calm
# air (2026-11-02, X-Plane 12.4.3), the turn term fitted to the logged circles of 2026-11-03.
ASK21_LAMINAR = Polar(((77.0, 0.86), (80.0, 0.86), (90.0, 0.86), (100.0, 0.90),
                       (120.0, 1.11), (140.0, 1.50)), 541.0, 0.85, 90.0)


# The ASG29 (B21, rhb, Windsocks; our XP12 conversion, plain and NG) at 399 kg dry: level flight
# measured by the test pilot over KHOB in calm air (2026-11-21, X-Plane 12.4.3, after its drag was
# tuned; the same within 0.003 m/s on 2026-11-24 in X-Plane 12.4.4), flaps as B21's checklist sets
# them for each speed (5T, 4/A, 3, 2, 1), so with other flaps netto reads the difference. With 200 kg
# of water it flies within 0.04 m/s of this table scaled by the mass. The turn term fits within
# 0.04 m/s three calm circles at flap 5T by the test pilot (X-Plane 12.4.4): 40 degrees at 549 kg
# 98 km/h and at 399 kg 84 km/h (2026-12-07), 45 degrees at 549 kg 103 km/h (2026-12-06).
ASG29_B21 = Polar(((75.3, 0.541), (85.2, 0.514), (95.3, 0.528), (110.4, 0.621),
                   (130.8, 0.834), (149.1, 1.148), (165.0, 1.587)), 399.2, 0.66, 90.0)

ASG29_FILES = ("asg29_b21.acf", "asg29_b21_ng.acf")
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
    the polar is of the flight model our conversion tuned, not the X-Plane 11 original's.
    """
    path = aircraft_path.replace("\\", "/").lower()
    if "laminar research/schleicher ask 21/" in path:
        return ASK21_LAMINAR
    if path.rsplit("/", 1)[-1] in ASG29_FILES and acf_version(aircraft_path) >= XP12_ACF:
        return ASG29_B21
    return None


class Vario:
    """Total-energy rate and netto (m/s) with one filter, and a true average.

    The average is the energy difference over the window, so it has no filter
    lag or drift. `update` returns False when the sample was ignored. `jumps` counts the samples
    whose energy changed faster than air moves a glider (MAX_ENERGY_RATE_MS): a teleport, also one
    straight up or down, which the vario sees first.
    """

    AVERAGE_STEP_S = 1.0

    __slots__ = ("polar", "tau_s", "te_ms", "netto_ms", "average_ms", "has_netto", "valid",
                 "energy_m", "jumps", "_t", "_energy", "_ring_t", "_ring_e", "_ring_next", "_ring_len",
                 "_ring_at")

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
        self._t = None
        self._energy = 0.0
        self._ring_next = 0
        self._ring_len = 0
        self._ring_at = 0.0

    def update(self, t, elevation_m, tas_ms, ias_kmh, bank_deg, mass_kg):
        energy = elevation_m + tas_ms * tas_ms / (2.0 * G)
        if self._t is None:
            self._t, self._energy = t, energy
            self._push(t, energy)
            return False
        dt = t - self._t
        if dt <= 0.0:
            return False
        rate = (energy - self._energy) / dt
        if dt > MAX_GAP_S or abs(rate) > MAX_ENERGY_RATE_MS:
            if abs(rate) > MAX_ENERGY_RATE_MS:
                self.jumps += 1
            self.reset()
            return self.update(t, elevation_m, tas_ms, ias_kmh, bank_deg, mass_kg)
        self._t, self._energy = t, energy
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
