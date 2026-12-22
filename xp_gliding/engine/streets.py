"""Thermal streets: with a firm wind, the thermals line up along it, with sink between the lines.

No thermal is added. The ones `field.generate_tile` draws are born closer to a set of lines along
the wind, the more so the more the wind calls for it, and the air between the lines sinks a little
more. With too little wind every thermal stays where it was drawn, to the last bit.

When (`wanted`). A strength from 0 (no streets) to 1, from the wind between `LOW_M` over the
ground and the clouds' base: 0 up to `WIND_NONE_MS` of the layer's mean wind and 1 from
`WIND_FULL_MS`, along a smoothstep, and less when the wind's direction turns with height. A real
street also asks for a curved profile of the wind (Kuettner 1971), which X-Plane's few layers do not
give: left out on purpose. The thresholds are first guesses between the sources' values.

Where. The lines run along the mean wind, on average `ASPECT` times the day's depth apart: rolls
average 2.83 at midday (Banghoff et al. 2020) and lie within about 10 degrees of the wind. So that
they do not look ruled, each line wanders to its sides on its own (`WANDER`), which also makes the
distances between them uneven, each day has them shifted by a share of the spacing of its own
(`phase`), and each fades out and starts again along its way (`_strength`). All
of it is noise from (seed, day), read at a place on the globe, so the same day gives the same
streets on every machine, wherever the glider is.

The thermals (`Streets.place`). A thermal's distance to its nearest line is multiplied by a share
of its own, from `LOOSE_MIN` to `LOOSE_MAX` in a full street and mostly small: some keep close to
the line and a few stray from it. Along the line nothing moves, so they are as unevenly spaced
as before. Where thermals overlap in a street the strongest one counts, not their sum
(`ThermalField.lift_at`): squeezed together, sums reached twice the peak of a sky without streets.

The sink between (`Streets.at`). Across the wind the air of a street rises along its line and sinks
to both sides: with u from 0 on one line to 1 on the next, and s their strengths blended by
cos^2(pi u / 2), it is s cos(2 pi u). Each street brings its own sink with it: its share,
cos(2 pi u) cos^2(pi u / 2), is zero in the mean on each side of the line. So where a line fades
out its sink goes too, between two faded ones there is none, and the streets move air without
adding any. How much (`WAVE_SHARE` of w*) has no measured value behind it: a first guess, for
flying to judge.

When the wind changes. Direction, spacing and strength are a `Plan` with the time it starts from. A
thermal takes the plan of its birth and keeps its place for life, so nothing alive moves; the old
lines fade and the new ones fill in as thermals are born. The sink belongs to no thermal, so it goes
from one plan to the next over `EASE_S`. A plan starts `LEAD_S` ahead, so that the field has drawn
again the births it changes (`ThermalField.update`) before any of them.

The globe. Lines have to be the same wherever the local frame's origin is, so they are laid out on
a Mercator chart, which keeps directions. Its scale changes with latitude, so the plan has the
latitude it is right at, `Plan.lat_ref`: where the flight began, to the nearest `LAT_STEP_DEG`, so
that flights from anywhere near have the same lines. It stays for the whole flight, whatever
latitudes it crosses: only a change of wind more than `LAT_STEP_DEG` from it takes a new one, for
the births to come. Some 280 km north or south of it the spacing is 3 % off at 33 degrees and 8 %
at 60. The one place where the lines do not meet is 180
degrees of longitude, and they fade out over `SEAM_DEG` before it. None beyond `MAX_LAT_DEG`.
Until 2026-12-21 the chart was in fixed bands of 5 degrees, with a gap in every street at each edge.

In the air's frame, as the thermals are. Pure Python: no `xp`.
"""

import math

from .rng import hash_key
from .wind import layer_wind

KT_MS = 1852.0 / 3600.0

# When: the layer's mean wind, and how far off it the wind of any height may be.
WIND_NONE_MS = 8.0 * KT_MS
WIND_FULL_MS = 18.0 * KT_MS
LOW_M = 300.0  # the wind below this height over the ground does not count
TURN_FULL_DEG = 20.0
TURN_NONE_DEG = 45.0
LIGHT_MS = 3.0 * KT_MS  # a layer with less wind than this has no direction worth counting
SAMPLES = 12  # heights the wind is read at
STRENGTH_STEP = 0.05  # strength and direction are rounded, so two pilots in one wind agree
AXIS_STEP_DEG = 5.0

# Where.
ASPECT = 2.8  # the lines' mean distance over the day's depth
WANDER = 0.15  # each line's own way to its sides, as a share of the spacing, at most
WANDER_CELL_M = 15000.0
GAP_CELL_M = 12000.0
GAP_FROM, GAP_TO = -0.75, -0.35  # noise at which a line is gone, and whole again

# The thermals.
LOOSE_MIN = 0.05
LOOSE_MAX = 0.50

# The sink between.
WAVE_SHARE = 0.12  # of w*, at half the layer's depth

# When the wind changes.
NEW_STRENGTH = 0.15  # a new plan when the strength has moved this much,
FAR_STRENGTH, FAR_AXIS_DEG = 0.5, 30.0  # another sky (`Streets.far_off`)
NEW_AXIS_DEG = 10.0  # or the direction this much,
MIN_PLAN_S = 300.0  # and no sooner than this after the last one
LEAD_S = 120.0
EASE_S = 900.0

# The globe.
RADIUS_M = 6371000.0
LAT_STEP_DEG = 5.0
SEAM_DEG = 0.05
MAX_LAT_DEG = 80.0

STREETS_STREAM = 0x53545254  # part of every key of the noise: these values are not any thermal's
_WANDER, _GAP, _PHASE = 0, 1, 2
CACHE_LIMIT = 4096


def _smooth(x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    return x * x * (3.0 - 2.0 * x)


def _axis_apart(a, b):
    """Degrees between two axes, 0 to 90."""
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def wind_strength(speed_ms):
    """The strength a mean wind gives, if its direction holds."""
    return _smooth((speed_ms - WIND_NONE_MS) / (WIND_FULL_MS - WIND_NONE_MS))


def wanted(heights_m, east_ms, north_ms, base_m):
    """(strength, axis) of the streets for a wind by height over the ground (m, ascending; m/s
    toward east and north) and clouds' base_m over it. axis: degrees from north, 0 to 180."""
    low = min(LOW_M, 0.5 * base_m)
    winds = [layer_wind(low + (base_m - low) * (k + 0.5) / SAMPLES, heights_m, east_ms, north_ms)
             for k in range(SAMPLES)]
    me = sum(w[0] for w in winds) / SAMPLES
    mn = sum(w[1] for w in winds) / SAMPLES
    speed = math.hypot(me, mn)
    if not math.isfinite(speed) or speed <= WIND_NONE_MS:
        return 0.0, 0.0
    turn = 0.0
    for e, n in winds:
        if math.hypot(e, n) >= LIGHT_MS:
            turn = max(turn, abs(math.degrees(math.atan2(me * n - mn * e, me * e + mn * n))))
    steady = 1.0 - _smooth((turn - TURN_FULL_DEG) / (TURN_NONE_DEG - TURN_FULL_DEG))
    return wind_strength(speed) * steady, math.degrees(math.atan2(me, mn)) % 180.0


class Plan:
    """The streets from sky time t_from on: strength 0 to 1, the axis (degrees from north), the
    lines' mean spacing (m) and the latitude it is right at."""

    __slots__ = ("strength", "axis_deg", "spacing_m", "t_from", "lat_ref", "_s", "_c", "_scale")

    def __init__(self, strength, axis_deg, spacing_m, t_from=-math.inf, lat_ref=0.0):
        self.strength = min(max(float(strength), 0.0), 1.0)
        self.axis_deg = float(axis_deg) % 180.0
        self.spacing_m = float(spacing_m)
        self.t_from = float(t_from)
        if not (math.isfinite(self.spacing_m) and self.spacing_m > 0.0):
            raise ValueError(f"streets need a spacing above 0, not {self.spacing_m}")
        self.lat_ref = min(max(float(lat_ref), -MAX_LAT_DEG), MAX_LAT_DEG)
        self._scale = RADIUS_M * math.cos(math.radians(self.lat_ref))
        a = math.radians(self.axis_deg)
        self._s, self._c = math.sin(a), math.cos(a)

    def __repr__(self):
        return (f"Plan(strength={self.strength:.2f}, axis_deg={self.axis_deg:.0f}, "
                f"spacing_m={self.spacing_m:.0f}, t_from={self.t_from:.0f}, lat_ref={self.lat_ref:.0f})")


class Streets:
    """The streets of one sky: its plans, and where they put thermals and sink. One object is shared
    by the field and the clouds' catalogue (`FieldConfig.streets`), so both see the same."""

    __slots__ = ("seed", "day", "plans", "changes", "phase", "_noise")

    def __init__(self, seed, day, plan=None):
        self.seed = int(seed)
        self.day = int(day)
        self.plans = [] if plan is None else [plan]  # by t_from, ascending
        self.changes = []  # t_from of each plan added, for who has drawn births already
        self._noise = {}
        self.phase = 0.5 + 0.5 * self._value(_PHASE, 0, 0)  # of a spacing: another place each day

    # --- plans ---------------------------------------------------------------

    def add(self, plan):
        """A plan for the births from its t_from on. Later plans than that are dropped."""
        self.plans = [p for p in self.plans if p.t_from < plan.t_from] + [plan]
        self.changes.append(plan.t_from)

    def far_off(self, strength, axis_deg):
        """Is that another sky than the last plan's: streets for none, or well across them?"""
        last = self.plans[-1]
        return (abs(strength - last.strength) >= FAR_STRENGTH
                or (min(strength, last.strength) >= FAR_STRENGTH
                    and _axis_apart(axis_deg, last.axis_deg) >= FAR_AXIS_DEG))

    def differs(self, strength, axis_deg):
        """Is that far enough from the last plan for a new one?"""
        last = self.plans[-1]
        # Going to no streets at all is always a change, or a calm day would keep a trace of them.
        # The same from none, once it rounds to some.
        return (abs(strength - last.strength) >= NEW_STRENGTH
                or (strength < 0.5 * STRENGTH_STEP) != (last.strength == 0.0)
                or (strength >= 0.5 * STRENGTH_STEP and _axis_apart(axis_deg, last.axis_deg) >= NEW_AXIS_DEG))

    def consider(self, t, heights_m, east_ms, north_ms, base_m, spacing_m, lat):
        """The wind as read at sky time t and latitude lat: adds a plan if it calls for one, and
        returns it. The first is for every birth."""
        strength, axis = wanted(heights_m, east_ms, north_ms, base_m)
        if self.plans and abs(lat - self.plans[-1].lat_ref) <= LAT_STEP_DEG:
            lat = self.plans[-1].lat_ref  # a new one would move every line
        else:
            lat = round(lat / LAT_STEP_DEG) * LAT_STEP_DEG
        if not self.plans:
            plan = self._rounded(strength, axis, spacing_m, -math.inf, lat)
            self.add(plan)
            return plan
        if self.plans[-1].t_from > t + LEAD_S:  # the clock went back past a change: the wind is this one
            plan = self._rounded(strength, axis, spacing_m, t + LEAD_S, lat)
            self.add(plan)
            return plan
        if not self.differs(strength, axis) or t + LEAD_S - self.plans[-1].t_from < MIN_PLAN_S:
            return None
        plan = self._rounded(strength, axis, spacing_m, t + LEAD_S, lat)
        self.add(plan)
        return plan

    @staticmethod
    def _rounded(strength, axis, spacing_m, t_from, lat_ref):
        return Plan(round(strength / STRENGTH_STEP) * STRENGTH_STEP,
                    round(axis / AXIS_STEP_DEG) * AXIS_STEP_DEG, spacing_m, t_from, lat_ref)

    def same_as(self, other):
        """Are the plans, and so the lines of one seed and day, the same?"""
        return len(self.plans) == len(other.plans) and all(
            (a.strength, a.axis_deg, a.spacing_m, a.t_from, a.lat_ref)
            == (b.strength, b.axis_deg, b.spacing_m, b.t_from, b.lat_ref)
            for a, b in zip(self.plans, other.plans))

    def forget_before(self, t):
        """Drop the plans no birth from t on takes."""
        while len(self.plans) > 1 and self.plans[1].t_from <= t:
            del self.plans[0]

    def plan_at(self, t):
        """The plan a thermal born at t takes, or None."""
        for plan in reversed(self.plans):
            if plan.t_from <= t:
                return plan
        return None

    @property
    def active(self):
        """Does any plan have streets?"""
        for plan in self.plans:
            if plan.strength > 0.0:
                return True
        return False

    @property
    def margin_m(self):
        """How far from where it was drawn a thermal can be born, at most (m)."""
        return max((p.strength * (0.5 + WANDER) * p.spacing_m for p in self.plans), default=0.0)

    # --- the lines -------------------------------------------------------------

    def _value(self, kind, line, k):
        key = (kind, line, k)
        v = self._noise.get(key)
        if v is None:
            if len(self._noise) >= CACHE_LIMIT:
                self._noise.clear()
            h = hash_key(self.seed, self.day, STREETS_STREAM, kind, line, k)
            v = self._noise[key] = (h >> 11) * (2.0 / (1 << 53)) - 1.0  # uniform in [-1, 1)
        return v

    def _along(self, kind, line, x):
        k = math.floor(x)
        a = self._value(kind, line, k)
        return a + _smooth(x - k) * (self._value(kind, line, k + 1) - a)

    def _line(self, plan, line, along):
        """Where a line is across the wind (m), at a place along it."""
        return plan.spacing_m * (line + self.phase + WANDER * self._along(_WANDER, line, along / WANDER_CELL_M))

    def _strength(self, line, along):
        """How whole a line is at a place along it, 0 to 1."""
        return _smooth((self._along(_GAP, line, along / GAP_CELL_M) - GAP_FROM) / (GAP_TO - GAP_FROM))

    def _between(self, plan, across, along):
        """The line to the left of a point, and where it and the next one are across the wind."""
        line = math.floor(across / plan.spacing_m - self.phase)
        left = self._line(plan, line, along)
        if across < left:
            return line - 1, self._line(plan, line - 1, along), left
        right = self._line(plan, line + 1, along)
        if across >= right:
            return line + 1, right, self._line(plan, line + 2, along)
        return line, left, right

    @staticmethod
    def _chart(plan, lat, lon):
        """(along, across, scale, fade): the point on the chart, m to the plan's axis and to its
        right, and how far from the seam at 180 degrees it is (0 on it, 1 anywhere else)."""
        scale = plan._scale
        x = scale * math.radians(lon)
        y = scale * math.asinh(math.tan(math.radians(lat)))
        return x * plan._s + y * plan._c, x * plan._c - y * plan._s, scale, _smooth((180.0 - abs(lon)) / SEAM_DEG)

    # --- what the field asks -----------------------------------------------------

    def place(self, lat, lon, birth, u):
        """Where a thermal drawn at (lat, lon) is born. u: its own random number, 0 to 1, for how
        close to the line it keeps. With no streets there, exactly where it was drawn."""
        plan = self.plan_at(birth)
        if plan is None or plan.strength == 0.0 or abs(lat) >= MAX_LAT_DEG:
            return lat, lon
        along, across, scale, fade = self._chart(plan, lat, lon)
        line, left, right = self._between(plan, across, along)
        if across - left > right - across:
            line, left = line + 1, right
        s = plan.strength * fade * self._strength(line, along)
        if s == 0.0:
            return lat, lon
        loose = LOOSE_MIN + (LOOSE_MAX - LOOSE_MIN) * u * u
        move = -(across - left) * s * (1.0 - loose)
        y = scale * math.asinh(math.tan(math.radians(lat))) - move * plan._s
        lon += math.degrees(move * plan._c / scale)
        return math.degrees(math.atan(math.sinh(y / scale))), lon

    def at(self, lat, lon, t):
        """(wave, share) at a point and time: the air's rise (+) or sink (-) across the streets, as
        a share of its most, -1 to 1; and how much of a street it is, 0 to 1, for how thermals that
        overlap add up."""
        wave = share = 0.0
        if abs(lat) >= MAX_LAT_DEG:
            return wave, share
        left_over = 1.0  # what the later plans leave to the earlier
        for plan in reversed(self.plans):
            if t < plan.t_from:
                continue
            part = left_over * _smooth((t - plan.t_from) / EASE_S)
            if part > 0.0 and plan.strength > 0.0:
                along, across, _, fade = self._chart(plan, lat, lon)
                if fade > 0.0:
                    line, left, right = self._between(plan, across, along)
                    u = (across - left) / (right - left)
                    near = math.cos(0.5 * math.pi * u) ** 2
                    s = part * plan.strength * fade * (near * self._strength(line, along)
                                                       + (1.0 - near) * self._strength(line + 1, along))
                    share += s
                    wave += s * math.cos(2.0 * math.pi * u)
            left_over -= part
            if left_over <= 0.0:
                break
        return wave, share
