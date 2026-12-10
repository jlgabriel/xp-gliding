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
    reference level and the Scorer parameter of each.
    """

    __slots__ = ("name", "lat1", "lon1", "lat2", "lon2", "crest_msl_m", "ref_msl_m",
                 "depth_m", "l_lower", "l_upper")

    def __init__(self, name, lat1, lon1, lat2, lon2, crest_msl_m, ref_msl_m, depth_m, l_lower, l_upper):
        self.name = name
        self.lat1, self.lon1, self.lat2, self.lon2 = lat1, lon1, lat2, lon2
        self.crest_msl_m = crest_msl_m
        self.ref_msl_m = ref_msl_m
        self.depth_m = depth_m
        self.l_lower = l_lower
        self.l_upper = l_upper


# Stage 1's ridge: the Sierra Nevada's crest west of Bishop, California, from the Palisades to
# north of Mount Tom, fitted to SRTM's highest points on parallels 37.1-37.5 N (2026-12-10). Its
# axis runs about 340 degrees: a wind from about 250 degrees is square onto it. The Owens Valley's
# floor near Bishop is about 1250 m. The layers: a lower layer to 3000 m above the valley (about
# the crest's height plus 450 m) with l = 7.5e-4 /m, over l = 3.8e-4 /m: X-Plane's standard
# stability (N about 0.011 /s) with 29 kt at the crest and 56 kt aloft, a classic wave day. They
# give about 15 km between bands, and a wave that fades aloft over about 6 km (first guesses).
SIERRA_BISHOP = Ridge("Sierra Nevada at Bishop", 37.10, -118.62, 37.55, -118.83,
                      crest_msl_m=3800.0, ref_msl_m=1250.0, depth_m=3000.0,
                      l_lower=7.5e-4, l_upper=3.8e-4)


class Wave:
    """The wave over one ridge. `set_wind` every few seconds; `w_at` for each sample, each frame."""

    __slots__ = ("ridge", "frame", "length_m", "axis_e", "axis_n", "normal_e", "normal_n",
                 "k", "m", "mu", "wavelength_m", "trapped",
                 "across_ms", "angle_deg", "down_e", "down_n", "active")

    def __init__(self, ridge):
        self.ridge = ridge
        self.frame = LocalFrame(ridge.lat1, ridge.lon1)
        e2, n2 = self.frame.to_enu(ridge.lat2, ridge.lon2)
        self.length_m = math.hypot(e2, n2)
        self.axis_e, self.axis_n = e2 / self.length_m, n2 / self.length_m
        self.normal_e, self.normal_n = self.axis_n, -self.axis_e  # the axis turned 90 degrees right
        mode = trapped_mode(ridge.l_lower, ridge.l_upper, ridge.depth_m)
        self.trapped = mode is not None
        self.k, self.m, self.mu = mode if mode else (0.0, 0.0, 0.0)
        self.wavelength_m = 2.0 * math.pi / self.k if self.k > 0.0 else 0.0
        self.across_ms = 0.0  # the wind across the ridge at its crest, toward the lee
        self.angle_deg = 0.0  # how far the wind is from square onto the ridge
        self.down_e = self.down_n = 0.0  # unit vector toward the lee
        self.active = False

    def set_wind(self, east_ms, north_ms):
        """The wind at the crest (where it goes, m/s): which side the lee is, and whether a wave stands."""
        across = east_ms * self.normal_e + north_ms * self.normal_n
        speed = math.hypot(east_ms, north_ms)
        self.across_ms = abs(across)
        self.angle_deg = math.degrees(math.acos(min(1.0, self.across_ms / speed))) if speed > 0.0 else 90.0
        side = 1.0 if across >= 0.0 else -1.0
        self.down_e, self.down_n = side * self.normal_e, side * self.normal_n
        self.active = (self.trapped and self.across_ms >= MIN_ACROSS_MS
                       and self.angle_deg <= MAX_ANGLE_DEG)

    def clear(self):
        self.active = False
        self.across_ms = self.angle_deg = 0.0

    def position(self, lat, lon):
        """(x, s): metres downwind of the crest, and along the ridge from its first point."""
        e, n = self.frame.to_enu(lat, lon)
        return e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n

    def w_en(self, e, n, msl_m, agl_m, peak_ms):
        """`w_at` at (e, n) in the ridge's own frame (`frame`, east-north from its first point)."""
        return self.w_at(e * self.down_e + n * self.down_n, e * self.axis_e + n * self.axis_n,
                         msl_m, agl_m, peak_ms)

    def w_at(self, x, s, msl_m, agl_m, peak_ms):
        """Vertical air velocity (m/s) at x downwind and s along the ridge, at a height."""
        if not self.active or peak_ms == 0.0 or x <= 0.0:
            return 0.0
        lam = self.wavelength_m
        if x > 10.0 * DECAY_WAVELENGTHS * lam:
            return 0.0
        e = ends(s, self.length_m)
        if e == 0.0:
            return 0.0
        r = self.ridge
        phi = profile(msl_m - r.ref_msl_m, self.m, self.mu, r.depth_m)
        if phi == 0.0:
            return 0.0
        return (-peak_ms * phi * math.cos(self.k * x) * train(x, lam) * e
                * (1.0 - xp_ridge_fade(agl_m)))
