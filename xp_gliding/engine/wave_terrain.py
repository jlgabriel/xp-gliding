"""Mountain wave over the real terrain (stage 3): the ground's profile along the wind, not one ridge.

Stages 1 and 2 (`engine/wave.py`, `engine/wave_air.py`) put the wave in the lee of one ridge set by
hand. Here the ground itself makes it: the plugin probes X-Plane's terrain on strips along the wind
(`Plan`, `Survey`), and each strip's lee response comes from its own profile h(x), so a range of
several cordons makes its own train, their waves adding or cancelling.

Linear theory again, now for any profile. In the air's layers a trapped mode of wavenumber k is a
pole of the response; its residue is a train downwind of every slope, so the train at x is the sum
over the ground upwind of it:

    F(x) = sum over x' < x of dh(x') e^(i k (x - x')) e^(-(x - x') / L)

with dh the ground's rise over each step and L the train's decay (DECAY_WAVELENGTHS wavelengths, as
in stage 1). The lift is Re(i F) times the mode's vertical shape: over one bell-shaped ridge it is
-k h_hat(k) cos(k x), stage 1's -cos(k x) with its first updraft half a wavelength past the crest;
behind a single step down it is the drop times sin(k x), its first updraft a quarter wavelength past
the step's foot. The size of F is the ground's drop "seen at the wave's wavelength": a ridge as wide
as the bands drives them best, a broad slope barely. Its strength, as before, is the pilot's: F is
divided by DROP_FULL_M, held at 1 (linear theory's amplitude is not to be trusted over mountains).

When nothing traps a wave, it goes up (`wave_air.Rising`), now over the profile: the hydrostatic
wave w = U Re((h' + i H[h']) e^(i phase(z))), with H the Hilbert transform and phase the integral of
Scorer's parameter, which over a bell is Queney's wave of stage 2. Divided by SLOPE_FULL, held at 1.

Each strip is a line of probes along the wind, STRIP_DX_M apart; the strips are STRIP_SPACING_M
apart across it, and the lift between two is interpolated. The trains are summed down all the strips at
once, each spreading a little into its neighbours' at every step (`set_trains`): behind a real
range they fan out, and without it a band's peaks zigzagged across the strips with each one's ground
(hand flight at Bishop, 2026-12-11). The plan is made around the glider and
made again when it has flown REPLAN_M from its centre or the wind has turned REPLAN_DEG: the old one
serves until the new one's ground is probed.

The air is one for the whole plan: its reference level (the valleys', REF_SHARE of the ground within
REF_REACH_M of the centre lower) and its crest (the highest smoothed ground upwind of the plan's
centre), where the wind across sets the day's strength as in stage 2. A new plan's wave takes over
from the old one's over HANDOVER_S (`advance`), so the glider meets no step in the lift.

Flown first at Bishop by the test pilot (2026-12-11): the Sierra's real east face at 37.33 N stands
about 6 km east of the crest line set by hand in stage 1, and the main band over the real ground,
just past the escarpment's foot, about as far east of stage 1's.

Pure Python, no numpy: built when a strip's probes are in or the air changes, per sample a few
interpolations and one cosine and sine.
"""

import copy
import math

from . import wave_air as wa
from .geo import LocalFrame
from .wave import (BAND_MARK_MIN_MS, DECAY_WAVELENGTHS, KT_TO_MS, MAX_ANGLE_DEG, MIN_ACROSS_MS, profile,
                   trapped_mode, weather_share, xp_ridge_fade)

STRIP_DX_M = 500.0  # probes along a strip
STRIP_SPACING_M = 2500.0  # strips across the wind
STRIPS_SIDE = 5  # strips each side of the centre's: 11, 25 km wide
UPWIND_M = 80e3  # each strip from this far upwind of the plan's centre (a train decays over ~4 wavelengths)
DOWNWIND_M = 20e3  # to this far downwind
REPLAN_M = 8000.0  # a new plan once the glider is this far from the centre
REPLAN_DEG = 10.0  # or the wind has turned this much
SURVEY_MIN_KT = 0.5 * MIN_ACROSS_MS / KT_TO_MS  # no survey with a mean wind under this (7.5 kt)
PLAN_WIND_TOP_M = 5000.0  # the first plan's direction: the wind averaged from the ground to this above it
TRAPPED_SMOOTH_M = 500.0  # the profile smoothed (Gaussian sigma) for the trapped train: noise only
RISING_SMOOTH_M = 1500.0  # and for the rising wave: features under about U / N make no hydrostatic wave
HILBERT_REACH_M = 30e3  # the Hilbert transform summed this far each side
DROP_FULL_M = 900.0  # a drop "seen at the wavelength" this large makes the pilot's full wave: Bishop's lee, spread (first guess)
SLOPE_FULL = 0.35  # the rising wave's: a slope this steep, about Bishop's east face seen so (first guess)
REF_SHARE = 0.10  # the reference level: the height under which this share of the ground near the glider lies,
REF_REACH_M = 20e3  # within this along the wind of the plan's centre (not the windward valleys 80 km off)
HANDOVER_S = 10.0  # a new plan's wave eased in over this, the old one's out: no step in the lift
HAND_ABOVE_CREST_M = 450.0  # the air by hand: its lower layer to this above the crest, as Bishop's
HAND_L_LOWER, HAND_L_UPPER = 7.5e-4, 3.8e-4  # and stage 1's Scorer parameters
MIN_HAND_DEPTH_M = 3000.0  # at least stage 1's at Bishop: the air by hand is a classic wave day, over low ground too
SPREAD_M = 7000.0  # a trapped train's sideways spread (one sigma) by SPREAD_AT_M downwind (first guess)
SPREAD_AT_M = 30e3
SPREAD_SHARE = (SPREAD_M / STRIP_SPACING_M) ** 2 * STRIP_DX_M / (2.0 * SPREAD_AT_M)  # to each side, a probe
BAND_SIDE_STRIPS = 3  # band marks on this many strips each side of the glider's
BAND_REACH_M = 30e3  # within this along the wind of the glider
LEE_SHARE = 0.5  # a trapped wave marked only past the range's face: ground below half its height over the valleys
VALLEY_M = 5000.0  # low ground this wide behind a range parts it from a higher one further on: a valley, not a canyon in it


def smooth(values, dx, sigma):
    """A Gaussian of sigma (m) along a line of values dx apart, the ends held."""
    reach = int(math.ceil(3.0 * sigma / dx))
    if reach <= 0:
        return list(values)
    weights = [math.exp(-0.5 * (i * dx / sigma) ** 2) for i in range(-reach, reach + 1)]
    n = len(values)
    out = []
    for i in range(n):
        total = wsum = 0.0
        for j, wt in enumerate(weights):
            k = min(n - 1, max(0, i + j - reach))
            total += wt * values[k]
            wsum += wt
        out.append(total / wsum)
    return out


def fill_gaps(heights):
    """None (no ground loaded there) filled in: past the probed ends, the nearest probed height (a flat
    continuation makes no wave); between two probed heights, a straight line. A step in the middle of
    a long gap made a drop where none was measured, and a band at full strength behind it (Astra's
    audit, 2026-12-12). All None: None."""
    known = [i for i, h in enumerate(heights) if h is not None]
    if not known:
        return None
    out = list(heights)
    first, last = known[0], known[-1]
    for i in range(first):
        out[i] = heights[first]
    for i in range(last + 1, len(out)):
        out[i] = heights[last]
    for a, b in zip(known, known[1:]):
        for i in range(a + 1, b):
            out[i] = heights[a] + (heights[b] - heights[a]) * (i - a) / (b - a)
    return out


def hilbert(values, reach):
    """The discrete Hilbert transform, H f(x) = (1/pi) p.v. integral f(t) / (x - t) dt on a line of
    samples: the kernel 2 / (pi n) for odd n, truncated at reach steps each side."""
    n = len(values)
    c = 2.0 / math.pi
    out = []
    for i in range(n):
        total = 0.0
        for d in range(1, reach + 1, 2):
            lo, hi = i - d, i + d
            if lo >= 0:
                total += values[lo] / d
            if hi < n:
                total -= values[hi] / d
        out.append(c * total)
    return out


class Strip:
    """The ground along the wind on one line, and the wave it makes there.

    offset_m: across the wind from the plan's centre; x0: its first probe's place along the wind
    (negative: upwind of the centre); heights MSL STRIP_DX_M apart (None where no ground is loaded).
    """

    __slots__ = ("offset_m", "x0", "dx", "n", "heights", "h_trap", "rise_re", "rise_im", "k", "decay_m",
                 "trap_re", "trap_im", "valid", "crest_i", "lee_i")

    def __init__(self, offset_m, x0, heights, dx=STRIP_DX_M):
        self.offset_m = offset_m
        self.x0 = x0
        self.dx = dx
        filled = fill_gaps(heights)
        self.valid = filled is not None
        if filled is None:
            filled = [0.0] * len(heights)
        self.n = len(filled)
        self.heights = filled
        self.h_trap = smooth(filled, dx, TRAPPED_SMOOTH_M)
        self.crest_i = None  # the highest ground of the range whose lee is marked, and where that
        self.lee_i = None  # range's face is behind it (`set_lee`)
        # The rising wave's analytic slope h' + i H[h'], divided by SLOPE_FULL and held at 1.
        h = smooth(filled, dx, RISING_SMOOTH_M)
        n = self.n
        slope = [(h[min(n - 1, i + 1)] - h[max(0, i - 1)]) / (dx * (min(n - 1, i + 1) - max(0, i - 1)))
                 for i in range(n)]
        hs = hilbert(slope, int(HILBERT_REACH_M / dx))
        self.rise_re, self.rise_im = [], []
        for a, b in zip(slope, hs):
            size = max(SLOPE_FULL, math.hypot(a, b))
            self.rise_re.append(a / size)
            self.rise_im.append(b / size)
        self.k = None
        self.decay_m = None
        self.trap_re = self.trap_im = None

    def set_lee(self, ref_msl_m):
        """The first probe downwind of the strip's highest ground where the ground has come down below
        LEE_SHARE of the way from ref_msl_m (the valleys') to it: past the range's face.

        With that highest ground downwind of the plan's centre, the range may be another one further
        on: over the Owens Valley, the White Mountains and not the Sierra, whose bands over the valley
        went unmarked, and without lenses (Neon's audit, 2026-12-23). Then the range upwind counts,
        if it is at least LEE_SHARE as high and a valley (VALLEY_M wide) parts the two. The highest
        ground upwind alone would not do: over the Sierra's plateau, short of its crest, it is the
        plateau's own, and the bands over the range would be marked again."""
        h = self.h_trap
        top = max(range(self.n), key=h.__getitem__)
        centre = min(self.n - 1, max(0, int(round(-self.x0 / self.dx))))
        if top > centre:
            near = max(range(centre + 1), key=h.__getitem__)
            if h[near] - ref_msl_m >= LEE_SHARE * (h[top] - ref_msl_m):
                face = self._face(near, top, ref_msl_m, int(VALLEY_M / self.dx))
                if face is not None:
                    self.crest_i, self.lee_i = near, face
                    return
        face = self._face(top, self.n, ref_msl_m, 1)
        self.crest_i, self.lee_i = top, self.n if face is None else face

    def _face(self, crest, end, ref_msl_m, wide):
        """The first probe between crest and end from which `wide` in a row are under LEE_SHARE of the
        crest's height over ref_msl_m, or None."""
        limit = ref_msl_m + LEE_SHARE * (self.h_trap[crest] - ref_msl_m)
        low = 0
        for i in range(crest + 1, end):
            low = low + 1 if self.h_trap[i] <= limit else 0
            if low >= wide:
                return i - wide + 1
        return None

    def set_mode(self, k, decay_m):
        """This strip's trapped train alone (`set_trains` of one strip)."""
        set_trains([self], k, decay_m)

    def ground_at(self, x):
        """The ground MSL at x along the wind, as probed; None off the strip or with no ground loaded."""
        if not self.valid:
            return None
        i, t = self._index(x)
        if i is None:
            return None
        return self.heights[i] + t * (self.heights[i + 1] - self.heights[i])

    def _index(self, x):
        u = (x - self.x0) / self.dx
        if u < 0.0 or u > self.n - 1:
            return None, 0.0
        i = min(int(u), self.n - 2)
        return i, u - i

    def trapped_at(self, x):
        """Re(i F) at x along the wind, F divided by DROP_FULL_M and held at 1 (0 off the strip)."""
        if self.trap_re is None:
            return 0.0
        i, t = self._index(x)
        if i is None:
            return 0.0
        gr = self.trap_re[i] + t * (self.trap_re[i + 1] - self.trap_re[i])
        gi = self.trap_im[i] + t * (self.trap_im[i + 1] - self.trap_im[i])
        kx = self.k * x
        return -(gr * math.sin(kx) + gi * math.cos(kx))

    def rising_at(self, x, cos_p, sin_p):
        """Re((h' + i H h') e^(i p)) at x, divided by SLOPE_FULL and held at 1 (0 off the strip)."""
        i, t = self._index(x)
        if i is None:
            return 0.0
        a = self.rise_re[i] + t * (self.rise_re[i + 1] - self.rise_re[i])
        b = self.rise_im[i] + t * (self.rise_im[i + 1] - self.rise_im[i])
        return a * cos_p - b * sin_p

    def x_at(self, i):
        return self.x0 + i * self.dx


def set_trains(strips, k, decay_m, spread=None):
    """The trapped trains for wavenumber k on strips of one plan (the same x0, dx and n, STRIP_SPACING_M
    apart): at each probe F e^(-i k x), divided by DROP_FULL_M and held at 1, so between probes it
    varies slowly and is interpolated (`Strip.trapped_at`).

    Each step downwind a train also spreads into its neighbours' (`spread`, SPREAD_SHARE: a share to
    each side, the rest kept; at the plan's edges, kept), so it widens sideways as it goes, about
    SPREAD_M (one sigma) after SPREAD_AT_M. Without it every strip is a two-dimensional slice of its
    own, and a band's peaks zigzag across the strips with each strip's ground: in a real wave the
    train from a three-dimensional mountain fans out behind it, and the bands farther downwind come
    from a wider stretch of the range. Strips already set for this k and decay are left alone."""
    if all(s.k == k and s.decay_m == decay_m for s in strips):
        return
    a = SPREAD_SHARE if spread is None else spread
    first = strips[0]
    dx, n, x0 = first.dx, first.n, first.x0
    step = complex(-dx / decay_m, k * dx) if decay_m > 0.0 else complex(0.0, k * dx)
    e_full, e_half = _cexp(step), _cexp(0.5 * step)
    count = len(strips)
    f = [0j] * count
    out = [([0.0], [0.0]) for _ in strips]
    keep = 1.0 - 2.0 * a
    for i in range(1, n):
        if a > 0.0 and count > 1:
            f = [keep * f[j] + a * (f[j - 1] if j > 0 else f[j]) + a * (f[j + 1] if j < count - 1 else f[j])
                 for j in range(count)]
        turn = _cexp(complex(0.0, -k * (x0 + i * dx)))
        for j, s in enumerate(strips):
            f[j] = f[j] * e_full + (s.h_trap[i] - s.h_trap[i - 1]) * e_half
            g = f[j] * turn
            size = max(DROP_FULL_M, abs(g))
            out[j][0].append(g.real / size)
            out[j][1].append(g.imag / size)
    for s, (re, im) in zip(strips, out):
        s.k, s.decay_m = k, decay_m
        s.trap_re, s.trap_im = re, im


def _cexp(z):
    r = math.exp(z.real)
    return complex(r * math.cos(z.imag), r * math.sin(z.imag))


class Plan:
    """Where the ground is probed: STRIPS_SIDE * 2 + 1 strips along the wind (down), STRIP_SPACING_M
    apart across it, around a centre. Its frame is east-north from the centre; x runs downwind and s
    across, to the right of the wind."""

    __slots__ = ("plan_id", "lat", "lon", "frame", "down_e", "down_n", "axis_e", "axis_n", "x0", "count",
                 "offsets", "bearing_deg", "aim_msl_m")

    def __init__(self, plan_id, lat, lon, down_e, down_n, aim_msl_m=None):
        self.plan_id = plan_id
        self.aim_msl_m = aim_msl_m  # the height its wind is to be read at from now on (`TerrainWave.wants_plan`)
        self.lat, self.lon = lat, lon
        self.frame = LocalFrame(lat, lon)
        size = math.hypot(down_e, down_n)
        self.down_e, self.down_n = down_e / size, down_n / size
        self.axis_e, self.axis_n = self.down_n, -self.down_e  # the wind's right
        self.bearing_deg = math.degrees(math.atan2(self.down_e, self.down_n)) % 360.0
        self.x0 = -UPWIND_M
        self.count = int(round((UPWIND_M + DOWNWIND_M) / STRIP_DX_M)) + 1
        self.offsets = [(j - STRIPS_SIDE) * STRIP_SPACING_M for j in range(2 * STRIPS_SIDE + 1)]

    def latlon(self, j, i):
        """The i-th probe of the j-th strip."""
        x, s = self.x0 + i * STRIP_DX_M, self.offsets[j]
        return self.frame.to_latlon(x * self.down_e + s * self.axis_e, x * self.down_n + s * self.axis_n)

    def probes(self):
        return len(self.offsets) * self.count


class Survey:
    """The plan's ground probed a few points at a time (`step`), each strip built when its last probe
    is in. ground(lat, lon): height MSL or None where no ground is loaded."""

    __slots__ = ("plan", "strips", "_j", "_i", "_heights")

    def __init__(self, plan):
        self.plan = plan
        self.strips = []
        self._j = self._i = 0
        self._heights = []

    @property
    def done(self):
        return self._j >= len(self.plan.offsets)

    @property
    def left(self):
        """Probes still to make, those of the strip under way counted."""
        return self.plan.probes() - self._j * self.plan.count - self._i

    def step(self, ground, probes):
        """Up to `probes` probes; True when the plan is all probed and built."""
        plan = self.plan
        while probes > 0 and not self.done:
            self._heights.append(ground(*plan.latlon(self._j, self._i)))
            self._i += 1
            probes -= 1
            if self._i >= plan.count:
                self.strips.append(Strip(plan.offsets[self._j], plan.x0, self._heights))
                self._heights = []
                self._i = 0
                self._j += 1
                return self.done  # at most one strip built a frame
        return self.done


class _Calm:
    """No wave: what the first plan's wave is eased in from."""

    down_e = down_n = axis_e = axis_n = 0.0

    @staticmethod
    def w_at(x, s, msl_m, agl_m, peak_ms):
        return 0.0


CALM = _Calm()


def wind_direction(heights_msl_m, east_ms, north_ms, ground_msl_m, top_m=PLAN_WIND_TOP_M, step_m=250.0):
    """(east, north) of the wind averaged as a vector from the ground to top_m above it (where it goes)."""
    se = sn = 0.0
    count = int(top_m / step_m) + 1
    for i in range(count):
        z = ground_msl_m + i * step_m
        se += wa.interpolate(z, heights_msl_m, east_ms)
        sn += wa.interpolate(z, heights_msl_m, north_ms)
    return se / count, sn / count


class TerrainWave:
    """The wave over the ground the plugin probed, with `Wave`'s face for the injector, the markers and
    the datarefs (frame, down and axis vectors, `w_at`, `w_en`, `band_marks`, `describe`).

    Each few seconds: `wants_plan` (a new plan to probe, or None), and `set_air` with X-Plane's winds
    (and temperatures, for the air from the weather); when a plan's survey is done, `set_terrain`.
    """

    name = "Wave over the terrain"

    __slots__ = ("plan", "strips", "frame", "down_e", "down_n", "axis_e", "axis_n", "ref_msl_m", "crest_msl_m",
                 "kind", "trapped", "active", "share", "k", "m", "mu", "depth_m", "wavelength_m", "shape",
                 "rising", "from_weather", "across_ms", "angle_deg", "wind_read", "_air_in", "_air_key",
                 "next_plan_id", "aim_msl_m", "length_m", "previous", "handover", "_shift_e", "_shift_n", "stable", "no_plan")

    def __init__(self):
        self.plan = None
        self.strips = []
        self.frame = None
        self.down_e = self.down_n = self.axis_e = self.axis_n = 0.0
        self.ref_msl_m = self.crest_msl_m = 0.0
        self.next_plan_id = 1
        self.aim_msl_m = None  # the height whose wind the plan follows; None: no crest known yet
        self.length_m = math.inf
        self._air_in = None
        self.previous = None  # the last plan's wave, eased out over HANDOVER_S
        self.handover = 1.0
        self._shift_e = self._shift_n = 0.0
        # With no plan yet, why (`describe`): None while one is probed, "calm" with too little wind to
        # start one, "no ground" when the last probed none.
        self.no_plan = None
        self.clear()

    def clear(self):
        """No wave until the next `set_air`; the probed ground is kept (it does not change). Not the air: a
        plan whose ground came after the winds were lost brought the wave back with them (`set_terrain`)."""
        self._air_in = None
        self.previous = None
        self.active = False
        self.wind_read = False
        self.across_ms = self.angle_deg = 0.0
        self._none()
        self._air_key = None

    def forget_terrain(self):
        """A new flight: the ground may be elsewhere."""
        self.plan = None
        self.aim_msl_m = None
        self.no_plan = None
        self.strips = []
        self.frame = None
        self.clear()

    def _none(self):
        self.kind, self.trapped, self.share = "none", False, 0.0
        self.k = self.m = self.mu = self.depth_m = self.wavelength_m = 0.0
        self.shape = self.rising = None
        self.from_weather = False
        self.stable = 1.0

    @property
    def strip_count(self):
        return len(self.strips)

    @property
    def ridge(self):
        return self  # the injector's and log's `wave.ridge.name`

    def wants_plan(self, lat, lon, ground_msl_m, heights_msl_m, east_ms, north_ms):
        """A new `Plan` when there is none, the glider has flown REPLAN_M from its centre or the wind
        has turned REPLAN_DEG; else None. None too with too little wind to make a wave.

        The wind is the mean over PLAN_WIND_TOP_M for the first plan, which knows no crest yet, and
        then the one at the crest it found, the wind that makes the wave. Following the mean for good,
        a valley's own wind under another at the crest left the lines over MAX_ANGLE_DEG off it, and
        so no wave, for as long as that weather held (Neon's audit, 2026-12-23). A plan made because
        that wind turned keeps the height it was read at, though its own crest may be another: two
        plans whose crests have different winds would otherwise ask for each other without end."""
        if not heights_msl_m:
            return None
        if self.aim_msl_m is None:
            we, wn = wind_direction(heights_msl_m, east_ms, north_ms, ground_msl_m)
        else:
            we, wn = (wa.interpolate(self.aim_msl_m, heights_msl_m, v) for v in (east_ms, north_ms))
        if not math.hypot(we, wn) >= SURVEY_MIN_KT * KT_TO_MS:  # nor with a wind that is not a number
            self.no_plan = "calm"
            return None
        p, aim = self.plan, None
        if p is not None:
            far = p.frame.distance_to_origin(lat, lon) > REPLAN_M
            turn = abs((math.degrees(math.atan2(we, wn)) - p.bearing_deg + 180.0) % 360.0 - 180.0)
            if not far:
                if turn < REPLAN_DEG:
                    return None
                aim = self.aim_msl_m
        plan = Plan(self.next_plan_id, lat, lon, we, wn, aim)
        self.next_plan_id += 1
        self.no_plan = None
        return plan

    def set_terrain(self, plan, strips):
        """A plan's ground probed (`Survey`): its strips become the wave's, with the air worked out again
        from the last winds."""
        valid = [s for s in strips if s.valid]
        if not valid:
            self.no_plan = "no ground"
            return
        if self.plan is not None and self.contributes:
            # The old plan's wave as it is, a handover of its own (rare: plans are 8 km apart) frozen in it.
            old = self.snapshot()
            self.previous, self.handover = old, 0.0
            self._shift_e, self._shift_n = old.frame.to_enu(plan.lat, plan.lon)
        else:  # the first plan: eased in from no wave, not all at once (a step of up to the peak)
            self.previous, self.handover = CALM, 0.0
            self._shift_e = self._shift_n = 0.0
        self.plan, self.strips, self.frame = plan, strips, plan.frame
        self.down_e, self.down_n, self.axis_e, self.axis_n = plan.down_e, plan.down_n, plan.axis_e, plan.axis_n
        near = range(max(0, int((-REF_REACH_M - plan.x0) / STRIP_DX_M)),
                     min(plan.count, int((REF_REACH_M - plan.x0) / STRIP_DX_M) + 1))
        ground = sorted(s.heights[i] for s in valid for i in near)
        self.ref_msl_m = ground[int(REF_SHARE * (len(ground) - 1))]
        for strip in valid:
            strip.set_lee(self.ref_msl_m)
        upwind = int(round(-plan.x0 / STRIP_DX_M))
        self.crest_msl_m = max(max(s.h_trap[:upwind + 1]) for s in valid)
        self.aim_msl_m = self.crest_msl_m if plan.aim_msl_m is None else plan.aim_msl_m
        self._air_key = None
        if self._air_in is not None:
            self.set_air(*self._air_in)

    def set_air(self, temps, heights_msl_m, east_ms, north_ms, from_weather):
        """X-Plane's winds (heights MSL ascending, where they go) and, from_weather, its temperatures
        (`wave_air.temperature_table`, None: the standard atmosphere's); else stage 1's two layers by
        hand, the lower one to HAND_ABOVE_CREST_M above this crest. The air's layers are worked out
        again only when they or the ground change (rounded); whether a wave stands, and how strong,
        from the wind as read, so a threshold is the same crossed either way."""
        self._air_in = (temps, heights_msl_m, east_ms, north_ms, from_weather)
        self.wind_read = bool(heights_msl_m)
        if self.plan is None or not heights_msl_m:
            self.active = False
            return
        ce = wa.interpolate(self.crest_msl_m, heights_msl_m, east_ms)
        cn = wa.interpolate(self.crest_msl_m, heights_msl_m, north_ms)
        across = ce * self.down_e + cn * self.down_n
        speed = math.hypot(ce, cn)
        self.across_ms = max(0.0, across)
        self.angle_deg = (math.degrees(math.acos(max(-1.0, min(1.0, across / speed)))) if speed > 0.0
                          else 90.0)
        key = (self.plan.plan_id, from_weather, tuple(round(h) for h in heights_msl_m),
               tuple(round(v, 1) for v in list(east_ms) + list(north_ms)),
               None if temps is None or not from_weather else (tuple(round(h) for h in temps[0]),
                                                                tuple(round(t, 1) for t in temps[1])))
        if key != self._air_key:
            self._air_key = key
            self._layers(temps, heights_msl_m, east_ms, north_ms, from_weather)
        if from_weather:
            self.share = self.stable * weather_share(self.across_ms)
        else:
            self.share = 1.0 if self.across_ms >= MIN_ACROSS_MS else 0.0
        self.active = self.share > 0.0 and self.angle_deg <= MAX_ANGLE_DEG

    def _layers(self, temps, heights_msl_m, east_ms, north_ms, from_weather):
        """The air's layers and the wave they make: trapped, with its trains on the strips, or rising."""
        self._none()
        self.from_weather = from_weather
        if from_weather:
            winds = [e * self.down_e + n * self.down_n for e, n in zip(east_ms, north_ms)]
            air = wa.air_from_weather(self.ref_msl_m, temps or wa.isa_table(), heights_msl_m, winds,
                                      crest_msl_m=self.crest_msl_m)
            cut = wa.trapping(air)
            k = wa.layered_mode(cut)
            if k is not None:
                self.shape = wa.LayeredShape(cut, k)
            self.stable = wa.stability_share(temps or wa.isa_table(), self.crest_msl_m)
        else:
            self.depth_m = max(MIN_HAND_DEPTH_M, self.crest_msl_m - self.ref_msl_m + HAND_ABOVE_CREST_M)
            air = wa.two_layers(self.depth_m, HAND_L_LOWER, HAND_L_UPPER)
            mode = trapped_mode(HAND_L_LOWER, HAND_L_UPPER, self.depth_m)
            k = None
            if mode is not None:
                k, self.m, self.mu = mode
        if k is not None:
            self.kind, self.trapped, self.k = "trapped", True, k
            self.wavelength_m = 2.0 * math.pi / k
            set_trains(self.strips, k, DECAY_WAVELENGTHS * self.wavelength_m)
        else:
            self.kind = "rising"
            self.rising = wa.Rising(air, 0.0)

    @property
    def contributes(self):
        """Is there a lift to sample: the wave, or the last plan's while a new one takes over?"""
        return self.active or self.previous is not None

    def snapshot(self):
        """The wave as it is, to be eased out (a new plan, `Handover`): its strips copied, since the
        next air writes its trains on them (`set_trains`); their ground is shared, never altered."""
        old = copy.copy(self)
        old.strips = [copy.copy(strip) for strip in self.strips]
        return old

    def signature(self):
        """What the lift depends on, besides the place: a change means a handover."""
        return (self.plan.plan_id if self.plan is not None else None, self.active, self.kind, self.k,
                self.m, self.mu, self.depth_m, self.share, id(self.shape), id(self.rising))

    def describe(self):
        """What the wave is, in words, for the menu and the log."""
        if self.plan is None:
            # Astra's review of 2.9: with too little wind no survey starts, and the menu said
            # "probing the ground" for good. SURVEY_MIN_KT is the wind that orients a survey, not the
            # 15 kt across the crest a wave needs.
            if self.no_plan == "calm":
                return f"wind under {SURVEY_MIN_KT:.1f} kt, too weak to survey the ground"
            if self.no_plan == "no ground":
                return "no ground loaded to probe here yet"
            return "probing the ground"
        across = f"{self.across_ms / KT_TO_MS:.0f} kt across the {self.crest_msl_m:.0f} m crest"
        if self.from_weather and self.stable <= 0.0:
            return f"{across}, but the air over the crest is not stable: no wave"
        if self.share <= 0.0:
            return f"{across}, not over {MIN_ACROSS_MS / KT_TO_MS:.0f} kt: no wave"
        if self.angle_deg > MAX_ANGLE_DEG:
            return f"the crest's wind blows {self.angle_deg:.0f} deg off the plan's: no wave"
        strength = f", {self.share:.0%} strength" if self.from_weather else ""
        if self.from_weather and self.stable < 1.0:
            strength += " (the air over the crest barely stable)"
        if self.kind == "trapped":
            return f"{across}: a trapped wave, bands {self.wavelength_m / 1000:.0f} km apart{strength}"
        if self.kind == "rising":
            return f"{across}, nothing traps it: the wave goes up over the ground{strength}"
        return "no wave"

    def layer_top_msl_m(self):
        """As `Wave.layer_top_msl_m`."""
        top = self.shape.duct_m if self.shape is not None else (self.depth_m or 3000.0)
        return self.ref_msl_m + top

    def position(self, lat, lon):
        e, n = self.frame.to_enu(lat, lon)
        return e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n

    def ground_msl_m(self, e, n):
        """The probed ground MSL at (e, n) in the plan's frame, between the two nearest strips; None
        where none of them has ground (`felt_marks`)."""
        if not self.strips:
            return None
        x, s = e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n
        u = s / STRIP_SPACING_M + STRIPS_SIDE
        j = int(math.floor(u))
        t = u - j
        last = len(self.strips) - 1
        a = self.strips[j].ground_at(x) if 0 <= j <= last else None
        b = self.strips[j + 1].ground_at(x) if 0 <= j + 1 <= last else None
        if a is None or b is None:
            return a if b is None else b
        return a + t * (b - a)

    def w_en(self, e, n, msl_m, agl_m, peak_ms):
        return self.w_at(e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n,
                         msl_m, agl_m, peak_ms)

    def _vertical(self, z):
        """The trapped mode's shape at z above the reference level, or the rising wave's (cos, sin)
        of its phase and its fade under a critical level."""
        if self.kind == "trapped":
            if self.shape is not None:
                return self.shape.at(z)
            return profile(z, self.m, self.mu, self.depth_m)
        return None

    def strip_value(self, strip, x, z, vertical=None):
        """The normalized lift on one strip at x and z (before the pilot's peak, share and fades)."""
        if self.kind == "trapped":
            phi = self._vertical(z) if vertical is None else vertical
            return phi * strip.trapped_at(x) if phi else 0.0
        r = self.rising
        if z <= 0.0:
            return 0.0
        fade = wa.ceiling_fade(r.ceiling_m, z)
        if fade == 0.0:
            return 0.0
        p = r.phase(z)
        return fade * strip.rising_at(x, math.cos(p), math.sin(p))

    def advance(self, dt):
        """The handover from the last plan's wave, dt seconds on (each frame the sim runs)."""
        if self.previous is not None:
            self.handover += dt / HANDOVER_S
            if self.handover >= 1.0:
                self.previous, self.handover = None, 1.0

    def w_at(self, x, s, msl_m, agl_m, peak_ms):
        """Vertical air velocity (m/s) at x downwind of the plan's centre and s across, at a height;
        while a new plan takes over, eased from the last one's at the same place."""
        w = self._w_at(x, s, msl_m, agl_m, peak_ms)
        old = self.previous
        if old is None:
            return w
        e = x * self.down_e + s * self.axis_e + self._shift_e
        n = x * self.down_n + s * self.axis_n + self._shift_n
        w_old = old.w_at(e * old.down_e + n * old.down_n, e * old.axis_e + n * old.axis_n, msl_m, agl_m, peak_ms)
        return w_old + self.handover * (w - w_old)

    def _w_at(self, x, s, msl_m, agl_m, peak_ms):
        if not self.active or peak_ms == 0.0 or not self.strips:
            return 0.0
        u = s / STRIP_SPACING_M + STRIPS_SIDE
        last = len(self.strips) - 1
        if u <= -1.0 or u >= last + 1.0:
            return 0.0
        j = int(math.floor(u))
        t = u - j
        z = msl_m - self.ref_msl_m
        if z <= 0.0:
            return 0.0
        vertical = self._vertical(z) if self.kind == "trapped" else None
        if vertical == 0.0:
            return 0.0
        v = 0.0
        if 0 <= j <= last and t < 1.0:
            v += (1.0 - t) * self.strip_value(self.strips[j], x, z, vertical)
        if 0 <= j + 1 <= last and t > 0.0:
            v += t * self.strip_value(self.strips[j + 1], x, z, vertical)
        if v == 0.0:
            return 0.0
        return peak_ms * self.share * v * (1.0 - xp_ridge_fade(agl_m))

    def band_marks(self, s, msl_m, peak_ms, x=0.0):
        """((plan, strip, probe), e, n, w): the bands' best lines at msl_m, as the lift's peaks along each
        strip within BAND_SIDE_STRIPS of the glider's (s across) and BAND_REACH_M of it along the wind
        (x). e, n in the plan's frame; w the lift a glider there would meet (`w_at`): with the fade near
        the probed ground and while a new plan takes over, its blend with the last one's. A mark is kept
        only where that lifts at least BAND_MARK_MIN_MS, so none under the ground or over a slope where
        the wave fades into X-Plane's own lift, and none colour stronger than the air is (Astra's review
        of 2.9: a mark 58 m over the ground shown at 1.9 m/s where the glider met 0.015).

        A trapped wave's marks only past the range's face (`Strip.set_lee`): the bands over the range
        itself come from its broken slopes, zigzag across the strips and were taken for thermal
        columns (Juan Luis's flight at Bishop, 2026-12-12); their lift stays, unmarked. The rising
        wave's best line leans upwind with height, so all of its are kept."""
        if not self.active or peak_ms <= 0.0 or not self.strips:
            return []
        z = msl_m - self.ref_msl_m
        if z <= 0.0:
            return []
        vertical = self._vertical(z) if self.kind == "trapped" else None
        if vertical == 0.0:
            return []
        scale = peak_ms * self.share
        centre = int(round(s / STRIP_SPACING_M)) + STRIPS_SIDE
        marks = []
        for j in range(max(0, centre - BAND_SIDE_STRIPS), min(len(self.strips), centre + BAND_SIDE_STRIPS + 1)):
            strip = self.strips[j]
            lo = max(1, int((x - BAND_REACH_M - strip.x0) / strip.dx))
            if self.kind == "trapped" and strip.lee_i is not None:
                lo = max(lo, strip.lee_i)
            hi = min(strip.n - 2, int((x + BAND_REACH_M - strip.x0) / strip.dx) + 1)
            if hi <= lo:
                continue
            vals = [self.strip_value(strip, strip.x_at(i), z, vertical) for i in range(lo - 1, hi + 2)]
            for i in range(lo, hi + 1):
                a, b, c = vals[i - lo], vals[i - lo + 1], vals[i - lo + 2]
                if b * scale < BAND_MARK_MIN_MS or b < a or b <= c:
                    continue
                bend = a - 2.0 * b + c
                shift = 0.5 * (a - c) / bend if bend < 0.0 else 0.0
                xm = strip.x_at(i) + shift * strip.dx
                ground = strip.ground_at(xm)
                if ground is None:
                    continue
                w = self.w_at(xm, strip.offset_m, msl_m, msl_m - ground, peak_ms)
                if w < BAND_MARK_MIN_MS:
                    continue
                marks.append(((self.plan.plan_id, j, i), xm * self.down_e + strip.offset_m * self.axis_e,
                              xm * self.down_n + strip.offset_m * self.axis_n, w))
        return marks
