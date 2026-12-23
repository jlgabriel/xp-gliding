"""Mountain wave: Scorer's trapped lee wave over one ridge (two-layer model).

Linear, steady, two-dimensional flow over a ridge (Scorer 1949, Durran 1990). In a layer of
constant Scorer parameter l the vertical velocity of a wave of horizontal wavenumber k goes as
sin(m z) with m = sqrt(l^2 - k^2). With a lower layer of depth H and parameter l_lower over an
upper one of l_upper < l_lower, a wave is trapped in the lower layer when

    l_lower^2 - l_upper^2 > pi^2 / (4 H^2)

and its wavenumber k is the root of tan(m H) = -m / mu, mu = sqrt(k^2 - l_upper^2), between
l_upper and l_lower (first mode: m H between pi/2 and pi; `trapped_mode`). Above the lower layer
the wave decays as exp(-mu (z - H)).

The shape the glider meets, with x the distance downwind of the crest across the ridge and z the
height above the lee's reference level (the valley floor, fixed: the wave does not bump with the
ground under the glider):

    w(x, z) = -W phi(z) cos(k x) d(x) e(s) g(agl)

- phi(z): the mode's vertical shape, its peak 1 (in the lower layer, since m H > pi/2);
- W: the peak updraft, the pilot's setting (linear theory's own amplitude is not to be trusted
  when N h / U is near 1 or more, as over real mountains);
- d(x): none upwind of the crest, ramping in over the first quarter wavelength, then decaying
  downwind over a few wavelengths (real trains show a handful of crests);
- e(s): 1 along the ridge, fading past its ends;
- g(agl): 1 - X-Plane's own ridge fade, so near the ground X-Plane's slope lift and sink rule
  and aloft the wave does: the wave is a difference from X-Plane's ridge, never a second one.

The phase was checked against the full linear solution (two layers, a bell-shaped ridge, the
radiation condition above; `tests/test_wave.py` holds it): the first updraft is half a wavelength
downwind of the crest and the next downdraft one wavelength, after sink over the lee slope
itself. That first sink is left to X-Plane, whose lee slopes sink as their windward ones lift: the
ramp of d(x) keeps the wave out of it.

The wave is fixed to the ground (sampled where the glider is over the ground, not in the air that
carries the thermals) and has no seed: the same wind gives the same wave.

Pure Python, no numpy: per sample a cosine, an exponential and a sine.
"""

import copy
import math

from .geo import LocalFrame

KT_TO_MS = 0.514444
# The least wind across the ridge, at its crest, that makes a wave, and how far from square onto
# the ridge it may blow. First guesses.
MIN_ACROSS_MS = 15.0 * KT_TO_MS
MAX_ANGLE_DEG = 30.0
DECAY_WAVELENGTHS = 4.0  # the train's e-folding length downwind, in wavelengths (first guess)
END_FADE_M = 5000.0  # past the ridge's ends the wave fades over this (first guess)
# X-Plane's ridge lift fades with height above the ground: about 1 near it, 0.5 at 500 m and 0 by
# about 1000-1100 m (measured, test H, 2026-11-03). A raised cosine that ends at XP_RIDGE_TOP_M
# gives 0.54 at 500 m.
XP_RIDGE_TOP_M = 1050.0
# The training markers along the bands (`Wave.band_marks`): the first bands' best lines, a mark every
# BAND_MARK_STEP_M along the ridge near the glider, where the wave lifts at least BAND_MARK_MIN_MS at
# its height. Hand flight 2026-12-10: the first band was crossed at speed unseen.
BAND_MARKS = 3  # bands
BAND_MARK_STEP_M = 1500.0
BAND_MARK_SIDE = 3  # marks each side of the glider along the ridge
BAND_MARK_MIN_MS = 0.5
BAND_MARK_REACH_M = 100e3  # no marks for a glider further than this across the ridge
# When X-Plane's weather changes the wave (a wind over or under 15 kt, a trapped wave turning into
# one that goes up, a new strength), the old wave is eased out and the new one in over this, along
# a smoothstep, at the same place over the ground (`Handover`): the glider meets no step in the lift.
# A step of 2.1 m/s in one frame before (Astra's audit, 2026-12-12). Turning the wave off, or
# X-Plane's winds lost, still ends it at once.
AIR_HANDOVER_S = 5.0
HANDOVER_LEVELS = 4  # at most this many waves eased out at once (the air is read each 5 s)


def _toward_one(h):
    return 1.0 if h >= 1.0 - 1e-9 else h  # a sum of frames' steps falls a hair short


def ease(h):
    """A smoothstep from 0 to 1 over h in [0, 1]: no kink in the lift where a handover starts or ends."""
    return h * h * (3.0 - 2.0 * h)


class Handover:
    """The waves the air has just changed from, eased out over `seconds` while the new one comes in.

    `push` the wave as it was (`Wave.snapshot`) when a change of air changes it; the lift is then the
    weighted sum of each wave's lift at the same place (`weights`): right after a change, what it
    was; `seconds` later, the new wave's alone. A change in the middle of a handover starts from
    the lift as it is then, the older waves still easing out under it."""

    __slots__ = ("levels", "h", "seconds")

    def __init__(self, seconds=AIR_HANDOVER_S):
        self.seconds = seconds
        self.clear()

    def clear(self):
        self.levels = []  # [wave as it was, its own handover from the one before], oldest first
        self.h = 1.0  # the current wave's handover from the last of them

    def push(self, wave):
        if len(self.levels) >= HANDOVER_LEVELS:
            del self.levels[0]  # never reached at one change each 5 s
        self.levels.append([wave, self.h])
        self.h = 0.0

    def advance(self, dt):
        if not self.levels:
            return
        step = dt / self.seconds
        for level in self.levels:
            level[1] = _toward_one(level[1] + step)
        self.h = _toward_one(self.h + step)
        if self.h >= 1.0:
            self.levels = []
            return
        done = max((i for i in range(1, len(self.levels)) if self.levels[i][1] >= 1.0), default=0)
        if done:
            del self.levels[:done]

    def weights(self):
        """Each eased-out wave's weight in the lift, oldest first, and last the current wave's; they
        add up to 1."""
        if not self.levels:
            return [1.0]
        out = [1.0]
        for _, h in self.levels[1:]:
            s = ease(h)
            out = [c * (1.0 - s) for c in out] + [s]
        s = ease(self.h)
        return [c * (1.0 - s) for c in out] + [s]


def felt_marks(wave, handover, lat, lon, msl_m, peak_ms):
    """The wave's band marks around the glider at (lat, lon) and msl_m (`band_marks`), each with the
    lift a glider would meet there: while a change of air eases the last waves out (`Handover`), the
    same weighted sum the injector applies, at the mark's height over the ground. Only the marks where
    that is at least BAND_MARK_MIN_MS. ((key), e, n, w), e and n in the wave's frame."""
    e, n = wave.frame.to_enu(lat, lon)
    marks = wave.band_marks(e * wave.axis_e + n * wave.axis_n, msl_m, peak_ms, e * wave.down_e + n * wave.down_n)
    levels = handover.levels if handover is not None else ()
    if not levels or not marks:
        return marks
    weights = handover.weights()
    felt = []
    for key, me, mn, w in marks:
        ground = wave.ground_msl_m(me, mn)
        agl = XP_RIDGE_TOP_M if ground is None else msl_m - ground
        here = wave.frame.to_latlon(me, mn)
        total = weights[-1] * w
        for (old, _), c in zip(levels, weights):
            if c > 0.0 and old.contributes and old.frame is not None:
                oe, on = old.frame.to_enu(*here)
                total += c * old.w_en(oe, on, msl_m, agl, peak_ms)
        if total >= BAND_MARK_MIN_MS:
            felt.append((key, me, mn, total))
    return felt


def trapped(l_lower, l_upper, depth_m):
    """Does the two-layer air trap a lee wave in its lower layer?"""
    return (depth_m > 0.0 and l_lower > l_upper >= 0.0
            and l_lower * l_lower - l_upper * l_upper > (math.pi / (2.0 * depth_m)) ** 2)


def trapped_mode(l_lower, l_upper, depth_m):
    """(k, m, mu) of the first trapped mode, in 1/m; None when nothing is trapped.

    Root of m cos(m H) + mu sin(m H) = 0 (tan(m H) = -m / mu without its poles) by bisection on
    m between pi / (2 H), where it is mu > 0, and the smaller of pi / H and sqrt(l_lower^2 -
    l_upper^2), where it is below 0.
    """
    if not trapped(l_lower, l_upper, depth_m):
        return None
    span2 = l_lower * l_lower - l_upper * l_upper

    def f(m):
        return m * math.cos(m * depth_m) + math.sqrt(max(span2 - m * m, 0.0)) * math.sin(m * depth_m)

    lo, hi = math.pi / (2.0 * depth_m), min(math.pi / depth_m, math.sqrt(span2))
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if f(mid) > 0.0:
            lo = mid
        else:
            hi = mid
    m = 0.5 * (lo + hi)
    k = math.sqrt(l_lower * l_lower - m * m)
    return k, m, math.sqrt(max(k * k - l_upper * l_upper, 0.0))


def profile(z, m, mu, depth_m):
    """The mode's vertical shape at z above the reference level, its peak 1; 0 below the level."""
    if z <= 0.0:
        return 0.0
    if z <= depth_m:
        return math.sin(m * z)
    return math.sin(m * depth_m) * math.exp(-mu * (z - depth_m))


def train(x, wavelength_m):
    """d(x): how much of the wave stands at x downwind of the crest."""
    if x <= 0.0:
        return 0.0
    ramp = 0.25 * wavelength_m
    d = math.exp(-x / (DECAY_WAVELENGTHS * wavelength_m))
    if x < ramp:
        u = x / ramp
        d *= u * u * (3.0 - 2.0 * u)  # smoothstep
    return d


def ends(s, length_m):
    """e(s): 1 along the ridge (0 <= s <= length), fading to 0 over END_FADE_M past its ends."""
    past = -s if s < 0.0 else s - length_m
    if past <= 0.0:
        return 1.0
    if past >= END_FADE_M:
        return 0.0
    return 0.5 * (1.0 + math.cos(math.pi * past / END_FADE_M))


def xp_ridge_fade(agl_m):
    """X-Plane's own ridge lift at this height above the ground, as a share of the surface's."""
    if agl_m <= 0.0:
        return 1.0
    if agl_m >= XP_RIDGE_TOP_M:
        return 0.0
    return 0.5 * (1.0 + math.cos(math.pi * agl_m / XP_RIDGE_TOP_M))


class Ridge:
    """A ridge as a straight crest line between two points, with the lee's reference level.

    The air's two layers are set by hand with it (stage 1): the lower layer's depth above the
    reference level and the Scorer parameter of each. half_width_m is the bell that stands for the
    ridge in the wave that goes up above it (`wave_air.Rising`), from the air of X-Plane's weather.
    """

    __slots__ = ("name", "lat1", "lon1", "lat2", "lon2", "crest_msl_m", "ref_msl_m",
                 "depth_m", "l_lower", "l_upper", "half_width_m")

    def __init__(self, name, lat1, lon1, lat2, lon2, crest_msl_m, ref_msl_m, depth_m, l_lower, l_upper,
                 half_width_m=5000.0):
        self.name = name
        self.lat1, self.lon1, self.lat2, self.lon2 = lat1, lon1, lat2, lon2
        self.crest_msl_m = crest_msl_m
        self.ref_msl_m = ref_msl_m
        self.depth_m = depth_m
        self.l_lower = l_lower
        self.l_upper = l_upper
        self.half_width_m = half_width_m


# Stage 1's ridge: the Sierra Nevada's crest west of Bishop, California, from the Palisades to
# north of Mount Tom, fitted to SRTM's highest points on parallels 37.1-37.5 N (2026-12-10). Its
# axis runs about 340 degrees: a wind from about 250 degrees is square onto it. The Owens Valley's
# floor near Bishop is about 1250 m. The layers: a lower layer to 3000 m above the valley (about
# the crest's height plus 450 m) with l = 7.5e-4 /m, over l = 3.8e-4 /m: X-Plane's standard
# stability (N about 0.011 /s) with 29 kt at the crest and 56 kt aloft, a classic wave day. They
# give about 15 km between bands, and a wave that fades aloft over about 6 km (first guesses). Its
# east face falls from the crest to half its height over the valley in about 5 km (half_width_m).
SIERRA_BISHOP = Ridge("Sierra Nevada at Bishop", 37.10, -118.62, 37.55, -118.83,
                      crest_msl_m=3800.0, ref_msl_m=1250.0, depth_m=3000.0,
                      l_lower=7.5e-4, l_upper=3.8e-4, half_width_m=5000.0)

# The air from X-Plane's weather (stage 2, `set_weather`): the wave's strength scales with the wind
# across the crest, from none at MIN_ACROSS_MS to the pilot's setting at FULL_ACROSS_MS and a quarter
# more at most beyond (first guesses: linear theory's amplitude grows with U, but is not trusted).
FULL_ACROSS_MS = 30.0 * KT_TO_MS
MAX_SHARE = 1.25
RISING_GRID = 61  # the rising wave's best line at a height: its lift on this many points across,
RISING_REFINE = 20  # then refined around the best by golden section (to under 1 m)
GOLDEN = 0.6180339887498949


def weather_share(across_ms):
    """The wave's strength from the weather's wind across the crest, before the air's stability."""
    return min(MAX_SHARE, max(0.0, (across_ms - MIN_ACROSS_MS) / (FULL_ACROSS_MS - MIN_ACROSS_MS)))


class Wave:
    """The wave over one ridge. `set_wind` every few seconds; `w_at` for each sample, each frame.

    Its air is the ridge's two layers set by hand (stage 1), or, after `set_weather`, X-Plane's
    temperatures and winds (stage 2, `engine/wave_air.py`): a trapped wave if they trap one, else the
    wave that goes up above the ridge. `kind` says which: "trapped" or "rising"; `trapped` is True for
    the first.
    """

    __slots__ = ("ridge", "frame", "length_m", "axis_e", "axis_n", "normal_e", "normal_n",
                 "k", "m", "mu", "wavelength_m", "trapped", "kind", "shape", "rising", "share",
                 "from_weather", "across_ms", "angle_deg", "down_e", "down_n", "active", "wind_read",
                 "stable", "_hand")

    def __init__(self, ridge):
        self.ridge = ridge
        self.frame = LocalFrame(ridge.lat1, ridge.lon1)
        e2, n2 = self.frame.to_enu(ridge.lat2, ridge.lon2)
        self.length_m = math.hypot(e2, n2)
        self.axis_e, self.axis_n = e2 / self.length_m, n2 / self.length_m
        self.normal_e, self.normal_n = self.axis_n, -self.axis_e  # the axis turned 90 degrees right
        mode = trapped_mode(ridge.l_lower, ridge.l_upper, ridge.depth_m)
        self._hand = mode
        self.rising = None
        self.from_weather = False
        self._use_hand()
        self.across_ms = 0.0  # the wind across the ridge at its crest, toward the lee
        self.angle_deg = 0.0  # how far the wind is from square onto the ridge
        self.down_e = self.down_n = 0.0  # unit vector toward the lee
        self.active = False
        self.wind_read = False  # a wind has been read since the last `clear` (calm reads 0 kt)

    def _use_hand(self):
        """Stage 1: the ridge's two layers set by hand, at the pilot's strength."""
        mode = self._hand
        self.trapped = mode is not None
        self.kind = "trapped" if self.trapped else "none"
        self.k, self.m, self.mu = mode if mode else (0.0, 0.0, 0.0)
        self.wavelength_m = 2.0 * math.pi / self.k if self.k > 0.0 else 0.0
        self.shape = None
        self.rising = None
        self.share = 1.0
        self.stable = 1.0
        self.from_weather = False

    def set_wind(self, east_ms, north_ms):
        """The wind at the crest (where it goes, m/s): which side the lee is, and whether a wave stands.
        Leaves the air as it was: the ridge's by hand, or the weather's last `set_weather`."""
        across = east_ms * self.normal_e + north_ms * self.normal_n
        speed = math.hypot(east_ms, north_ms)
        self.across_ms = abs(across)
        self.angle_deg = math.degrees(math.acos(min(1.0, self.across_ms / speed))) if speed > 0.0 else 90.0
        side = 1.0 if across >= 0.0 else -1.0
        self.down_e, self.down_n = side * self.normal_e, side * self.normal_n
        self.wind_read = True
        self._set_active()

    def _set_active(self):
        """Whether a wave stands, from the wind at the crest as read (not rounded): by hand, over
        MIN_ACROSS_MS; from the weather, its strength growing from MIN_ACROSS_MS to FULL_ACROSS_MS."""
        if self.from_weather:
            self.share = self.stable * weather_share(self.across_ms)
            self.active = self.kind != "none" and self.share > 0.0 and self.angle_deg <= MAX_ANGLE_DEG  # at 15 kt itself, none
        else:
            self.active = (self.kind != "none" and self.across_ms >= MIN_ACROSS_MS
                           and self.angle_deg <= MAX_ANGLE_DEG)

    @property
    def contributes(self):
        """Is there a lift to sample? (`TerrainWave`'s is also while a new plan takes over.)"""
        return self.active

    def snapshot(self):
        """The wave as it is, to be eased out (`Handover`) when the air changes it: its air objects are
        replaced on a change, never altered."""
        return copy.copy(self)

    def signature(self):
        """What the lift depends on, besides the place: a change means a handover."""
        return (self.active, self.kind, self.k, self.m, self.mu, self.share, self.down_e, self.down_n,
                id(self.shape), id(self.rising))

    def set_air_by_hand(self, east_ms, north_ms):
        """Stage 1's air, with the wind at the crest."""
        self._use_hand()
        self.set_wind(east_ms, north_ms)

    def set_weather(self, temps, heights_msl_m, east_ms, north_ms):
        """Stage 2: the air from X-Plane's weather. temps: `wave_air.temperature_table` (None: the
        standard atmosphere's); the wind's layers at heights MSL, ascending, where they go (m/s). The
        wind at the crest sets the lee's side as `set_wind` does."""
        from . import wave_air as wa  # here: stage 1 alone needs none of it
        r = self.ridge
        self.set_wind(*(wa.interpolate(r.crest_msl_m, heights_msl_m, v) for v in (east_ms, north_ms)))
        across = [e * self.down_e + n * self.down_n for e, n in zip(east_ms, north_ms)]
        air = wa.air_from_weather(r.ref_msl_m, temps or wa.isa_table(), heights_msl_m, across,
                                  crest_msl_m=r.crest_msl_m)
        cut = wa.trapping(air)
        k = wa.layered_mode(cut)
        self.from_weather = True
        self.stable = wa.stability_share(temps or wa.isa_table(), r.crest_msl_m)
        self.m = self.mu = 0.0
        if k is not None:
            self.kind, self.trapped, self.k = "trapped", True, k
            self.wavelength_m = 2.0 * math.pi / k
            self.shape = wa.LayeredShape(cut, k)
            self.rising = None
        else:
            self.kind, self.trapped, self.k, self.wavelength_m = "rising", False, 0.0, 0.0
            self.shape = None
            self.rising = wa.Rising(air, r.half_width_m)
        self._set_active()

    def describe(self):
        """What the wave is, in words, for the menu and the log."""
        across = f"{self.across_ms / KT_TO_MS:.0f} kt across the crest"
        if self.across_ms < MIN_ACROSS_MS or (self.from_weather and self.share <= 0.0 and self.stable > 0.0):
            return f"{across}, not over {MIN_ACROSS_MS / KT_TO_MS:.0f} kt: no wave"  # calm too
        if self.from_weather and self.stable <= 0.0:
            return f"{across}, but the air over the crest is not stable: no wave"
        if self.angle_deg > MAX_ANGLE_DEG:
            return f"the wind blows {self.angle_deg:.0f} deg off square: no wave"
        strength = f", {self.share:.0%} strength" if self.from_weather else ""
        if self.from_weather and self.stable < 1.0:
            strength += " (the air over the crest barely stable)"
        if self.kind == "trapped":
            return f"{across}: a trapped wave, bands {self.wavelength_m / 1000:.0f} km apart{strength}"
        if self.kind == "rising":
            return f"{across}, nothing traps it: the wave goes up over the ridge{strength}"
        return "no wave"

    def clear(self):
        self.active = False
        self.wind_read = False
        self.across_ms = self.angle_deg = 0.0

    def layer_top_msl_m(self):
        """The top of the air the wave is trapped in (MSL), where the band marks' columns reach and the
        lenses stand: in the weather's air the turning point over the mode's peak, or stage 1's lower
        layer; the rising wave's, stage 1's too."""
        r = self.ridge
        top = self.shape.duct_m if self.shape is not None else r.depth_m
        return r.ref_msl_m + top

    def position(self, lat, lon):
        """(x, s): metres downwind of the crest, and along the ridge from its first point."""
        e, n = self.frame.to_enu(lat, lon)
        return e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n

    def ground_msl_m(self, e, n):
        """The ground under (e, n): not known to the fixed ridge, whose marks stay as they are, taken
        above X-Plane's own lift (`band_marks`)."""
        return None

    def w_en(self, e, n, msl_m, agl_m, peak_ms):
        """`w_at` at (e, n) in the ridge's own frame (`frame`, east-north from its first point)."""
        return self.w_at(e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n,
                         msl_m, agl_m, peak_ms)

    def band_x(self, band, msl_m=0.0):
        """Metres downwind of the crest of a band's best line (0: the first). Trapped: half a
        wavelength past each crest of the cosine's sink, where -cos(k x) peaks. Rising: the one best
        line, where its lift is largest at msl_m (it tilts upwind with height)."""
        if self.kind == "rising":
            a = self.ridge.half_width_m
            z = msl_m - self.ridge.ref_msl_m
            f = self.rising.at
            step = 6.0 * a / (RISING_GRID - 1)
            best = max((a * -3.0 + step * i for i in range(RISING_GRID)), key=lambda x: f(x, z))
            lo, hi = best - step, best + step  # refined by golden section: no steps of the grid's size
            for _ in range(RISING_REFINE):
                m1, m2 = hi - GOLDEN * (hi - lo), lo + GOLDEN * (hi - lo)
                if f(m1, z) < f(m2, z):
                    lo = m1
                else:
                    hi = m2
            return 0.5 * (lo + hi)
        return (band + 0.5) * self.wavelength_m

    def band_marks(self, s, msl_m, peak_ms, x=0.0):
        """((band, step), e, n, w) for the training markers: the first BAND_MARKS bands' best lines
        (the rising wave's one), a mark every BAND_MARK_STEP_M along the ridge within BAND_MARK_SIDE
        steps of s (the glider's place along it), on the ridge, where the wave at msl_m lifts at least
        BAND_MARK_MIN_MS. e, n in the ridge's own frame; w the lift there aloft, X-Plane's slope fade
        left out. A mark keeps its key while the glider moves along the band, so it is not made again.
        x: the glider's place across the ridge; none for a glider beyond BAND_MARK_REACH_M."""
        if not self.active or peak_ms <= 0.0 or abs(x) > BAND_MARK_REACH_M:
            return []
        marks = []
        first = int(round(s / BAND_MARK_STEP_M))
        for band in range(1 if self.kind == "rising" else BAND_MARKS):
            x = self.band_x(band, msl_m)
            for step in range(first - BAND_MARK_SIDE, first + BAND_MARK_SIDE + 1):
                along = step * BAND_MARK_STEP_M
                w = self.w_at(x, along, msl_m, XP_RIDGE_TOP_M, peak_ms)
                if w >= BAND_MARK_MIN_MS:
                    marks.append(((band, step), x * self.down_e + along * self.axis_e,
                                  x * self.down_n + along * self.axis_n, w))
        return marks

    def w_at(self, x, s, msl_m, agl_m, peak_ms):
        """Vertical air velocity (m/s) at x downwind and s along the ridge, at a height."""
        if not self.active or peak_ms == 0.0:
            return 0.0
        r = self.ridge
        if self.kind == "rising":
            a = r.half_width_m
            if abs(x) > 20.0 * a:
                return 0.0
            e = ends(s, self.length_m)
            if e == 0.0:
                return 0.0
            return (peak_ms * self.share * self.rising.at(x, msl_m - r.ref_msl_m) * e
                    * (1.0 - xp_ridge_fade(agl_m)))
        if x <= 0.0:
            return 0.0
        lam = self.wavelength_m
        if x > 10.0 * DECAY_WAVELENGTHS * lam:
            return 0.0
        e = ends(s, self.length_m)
        if e == 0.0:
            return 0.0
        z = msl_m - r.ref_msl_m
        phi = self.shape.at(z) if self.shape is not None else profile(z, self.m, self.mu, r.depth_m)
        if phi == 0.0:
            return 0.0
        return (-peak_ms * self.share * phi * math.cos(self.k * x) * train(x, lam) * e
                * (1.0 - xp_ridge_fade(agl_m)))
