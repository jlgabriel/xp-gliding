"""The mountain wave's air from X-Plane's weather: Scorer's parameter by layer and the wave it makes.

Stage 1 (`engine/wave.py`) set the air by hand in two layers. Here it comes from the pilot's weather:
X-Plane's 13 temperatures aloft give the stability N, its 13 wind layers the wind across the ridge
U, and Scorer's parameter in each layer is

    l^2 = N^2 / U^2,     N^2 = g / T (dT/dz + g / c_p)

X-Plane's wind goes in a straight line between its layers, so the curvature term of Scorer's
parameter, -U''/U, is zero inside them and is left out (first guess).

The air above the ridge's lee reference level is cut into layers LAYER_M thick up to TOP_MSL_M, in
each of which l is constant; above the last, the top layer's air goes on forever. A wave of
horizontal wavenumber k goes in a layer as cos/sin(m z), m = sqrt(l^2 - k^2), where l > k, or as
cosh/sinh where l < k. A trapped mode is a k for which the solution that is zero at the ground
decays above the top (w' = -mu w, mu = sqrt(k^2 - l_top^2)): found by shooting (`layered_mode`),
the largest such k, the first mode, as in stage 1. Two layers give stage 1's root.

When nothing traps a wave, it goes up above the ridge instead (`Rising`): the hydrostatic wave over
a bell-shaped ridge in uniform flow (Queney 1948), its phase carried up through the layers as the
integral of l. Its lift tilts upwind with height: sink over the lee slope near the ground, lift
downwind of the crest a half vertical wavelength up (about 5-6 km at 20 m/s), over the crest higher
still. That is the wave that takes gliders high when the lee has no train of bands.

Pure Python, no numpy. Computed when the wind or the weather changes (seconds apart); per sample,
`LayeredShape.at` is one layer's cosine and sine.
"""

import math

G = 9.80665
CP = 1004.0  # J / (kg K), dry air
DRY_LAPSE_K_M = G / CP  # 9.8 K / km
LAYER_M = 250.0
TOP_MSL_M = 11000.0  # about the tropopause: above it the stratosphere's own stability (first guess)
MIN_U_MS = 2.0  # a weaker wind across the ridge than this counts as this, for l
CRITICAL_U_MS = 5.0  # above the crest, a wind across this weak (10 kt) or turned back: a critical level (first guess)
MIN_N2 = 1e-6  # neutral or unstable air counts as barely stable: it traps nothing
# A wave needs stable air over the crest: the air's bulk stability from the crest up through
# STABLE_DEPTH_M sets how much of the wave stands (`stability_share`), none where it is dry adiabatic or
# steeper, all of it from N2_FULL (N 0.0077 /s, about -7.9 K/km; the standard atmosphere is 1.1e-4).
# Before, unstable air counted as barely stable, and nothing trapping it, the wave went up at full
# strength (Astra's audit, 2026-12-12). First guesses.
STABLE_DEPTH_M = 4000.0
N2_FULL = 6e-5
NO_DATA_C = -99.0  # X-Plane writes -100 for a layer with no data (the tropopause's -56.5 is data)
MODE_BISECTIONS = 50  # the first mode's k, bisected between l_top and the largest l
NORM_STEP_M = 100.0  # the step the mode's peak is found at, to make it 1
CEILING_FADE_M = 500.0  # a wave, trapped or rising, fades out over this under a critical level


def ceiling_fade(ceiling_m, z):
    """How much of the wave is left at z under a critical level at ceiling_m (both above the
    reference level; None: no critical level): 1 up to CEILING_FADE_M under it, a raised cosine to 0
    at it, 0 above."""
    if ceiling_m is None:
        return 1.0
    under = ceiling_m - z
    if under <= 0.0:
        return 0.0
    if under < CEILING_FADE_M:
        return 0.5 * (1.0 - math.cos(math.pi * under / CEILING_FADE_M))
    return 1.0


def interpolate(z, xs, ys):
    """Linear in a table (xs ascending), held at its ends."""
    if z <= xs[0]:
        return ys[0]
    if z >= xs[-1]:
        return ys[-1]
    lo, hi = 0, len(xs) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if xs[mid] <= z:
            lo = mid
        else:
            hi = mid
    t = (z - xs[lo]) / (xs[hi] - xs[lo])
    return ys[lo] + t * (ys[hi] - ys[lo])


def temperature_table(heights_msl_m, temps_c):
    """X-Plane's temperatures aloft as (heights, kelvins), ascending, without the layers with no data.
    None with fewer than two."""
    pairs = sorted((h, t + 273.15) for h, t in zip(heights_msl_m, temps_c)
                   if math.isfinite(h + t) and t > NO_DATA_C)
    heights, kelvins = [], []
    for h, k in pairs:
        if heights and h <= heights[-1]:
            continue
        heights.append(h)
        kelvins.append(k)
    return (heights, kelvins) if len(heights) >= 2 else None


def isa_table():
    """The standard atmosphere's temperatures, for when X-Plane gives none (-6.5 K/km to 11 km)."""
    return [0.0, 11000.0, 20000.0], [288.15, 216.65, 216.65]


def signed_n2(z_low, z_high, temps):
    """N^2 (1/s^2) of the air between two heights MSL, from a temperature table; below 0 unstable."""
    heights, kelvins = temps
    t_low, t_high = interpolate(z_low, heights, kelvins), interpolate(z_high, heights, kelvins)
    lapse = (t_high - t_low) / (z_high - z_low)
    return G / (0.5 * (t_low + t_high)) * (lapse + DRY_LAPSE_K_M)


def brunt_n2(z_low, z_high, temps):
    """N^2 as `signed_n2`, neutral or unstable air held at MIN_N2 (for Scorer's parameter)."""
    return max(MIN_N2, signed_n2(z_low, z_high, temps))


def stability_share(temps, crest_msl_m, depth_m=STABLE_DEPTH_M):
    """How much of the wave the air over the crest lets stand, 0 to 1 along a smoothstep: none where
    its bulk N^2 from the crest up through depth_m is 0 or less (dry adiabatic or steeper), all of it
    from N2_FULL. A mixed layer under a stable one counts by how much of the depth each takes."""
    u = min(1.0, signed_n2(crest_msl_m, crest_msl_m + depth_m, temps) / N2_FULL)
    if u < 1e-6:  # dry adiabatic but for rounding: none, not a wave of 1e-29
        return 0.0
    return u * u * (3.0 - 2.0 * u)


class Air:
    """The air over a ridge's lee in layers of constant Scorer parameter, from X-Plane's weather.

    bottoms: each layer's bottom above the reference level (m), the first 0; the last layer goes on
    forever. l2: Scorer's parameter squared in each (1/m^2). n, u: the stability and the wind across
    the ridge in each, kept for the words and the tests.
    """

    __slots__ = ("bottoms", "l2", "n", "u", "ref_msl_m", "ceiling_m")

    def __init__(self, bottoms, l2, n=None, u=None, ref_msl_m=0.0, ceiling_m=None):
        self.bottoms = list(bottoms)
        self.l2 = list(l2)
        self.n = list(n) if n is not None else []
        self.u = list(u) if u is not None else []
        self.ref_msl_m = ref_msl_m
        self.ceiling_m = ceiling_m  # a critical level's height above the reference, or None


def air_from_weather(ref_msl_m, temps, wind_heights_msl_m, across_ms, crest_msl_m=None,
                     top_msl_m=TOP_MSL_M, layer_m=LAYER_M):
    """`Air` from a temperature table (`temperature_table` or `isa_table`) and the wind across the
    ridge toward its lee at heights MSL (ascending; negative is a wind from the lee side).

    Below the crest (crest_msl_m) the wind counts as at least the crest's: the air that makes the wave
    is what comes over the ridge, and the weaker wind of the lee's valley under it would make l large
    there and the bands short (test J's 10 kt at 5000 ft gave 8.5 km between bands, not 15).

    Above the crest, a layer where the wind across falls to CRITICAL_U_MS or turns back is a critical
    level: it takes the wave in rather than passing or holding it (Booker and Bretherton 1967). The
    column stops under it, its last layer going on above as any top does, and `ceiling_m` keeps its
    height: the wave, trapped or rising, fades out under it and ends there. Counted at MIN_U_MS instead, its l would be huge
    and trap short spurious waves under it (Gemini's audit, 2026-12-11)."""
    floor_ms = interpolate(crest_msl_m, wind_heights_msl_m, across_ms) if crest_msl_m is not None else 0.0
    bottoms, l2, ns, us = [], [], [], []
    ceiling = None
    z = 0.0
    while ref_msl_m + z < top_msl_m:
        low = ref_msl_m + z
        high = min(low + layer_m, top_msl_m)
        n2 = brunt_n2(low, high, temps)
        u = interpolate(0.5 * (low + high), wind_heights_msl_m, across_ms)
        if crest_msl_m is not None and 0.5 * (low + high) < crest_msl_m:
            u = max(u, floor_ms)
        elif u <= CRITICAL_U_MS and bottoms:
            ceiling = z
            break
        u = max(MIN_U_MS, u)
        bottoms.append(z)
        l2.append(n2 / (u * u))
        ns.append(math.sqrt(n2))
        us.append(u)
        z += layer_m
    return Air(bottoms, l2, ns, us, ref_msl_m, ceiling)


def two_layers(depth_m, l_lower, l_upper):
    """Stage 1's two layers as `Air`."""
    return Air([0.0, depth_m], [l_lower * l_lower, l_upper * l_upper])


def _step(w, dw, q, d, scaled=True):
    """(w, w') carried d up through a layer where w'' = -q w. Where q < 0, scaled (for the shooting,
    where only the sign counts) divides both by exp(g d) to stay finite; the shape needs them unscaled,
    or each such layer would make the mode decay twice as fast (Gemini's audit, 2026-12-11)."""
    if q > 0.0:
        m = math.sqrt(q)
        c, s = math.cos(m * d), math.sin(m * d)
        return w * c + dw * s / m, -w * m * s + dw * c
    if q < 0.0:
        g = math.sqrt(-q)
        if scaled:
            e = math.exp(-g * d)
            ch, sh = 0.5 * (1.0 + e * e), 0.5 * (1.0 - e * e)
        else:
            ch, sh = math.cosh(g * d), math.sinh(g * d)
        return w * ch + dw * sh / g, w * g * sh + dw * ch
    return w + dw * d, dw


def _below_first_mode(air, k):
    """Whether k is below the first trapped mode's (Sturm): the solution w = 0, w' = 1 at the ground
    crosses zero under the top of the layers, or reaches it with w' + mu w < 0. The first mode is the
    one k with w > 0 all the way up and w' = -mu w at the top; above it w' + mu w > 0 with no zero.
    Scaled to stay finite (positive factors, so the signs are kept)."""
    k2 = k * k
    w, dw = 0.0, 1.0
    b = air.bottoms
    for i in range(len(b) - 1):
        q, d = air.l2[i] - k2, b[i + 1] - b[i]
        if q > 0.0 and math.sqrt(q) * d >= math.pi:
            return True  # half a wave or more in one layer: it crosses zero inside
        w, dw = _step(w, dw, q, d)
        if w <= 0.0:
            return True  # less than half a wave per layer: a crossing shows at the layer's top
        scale = w * k + abs(dw)
        w, dw = w / scale, dw / scale
    mu = math.sqrt(max(k2 - air.l2[-1], 0.0))
    return dw + mu * w < 0.0


def trapping(air):
    """The air cut at the layer whose Scorer parameter falls furthest below the largest under it,
    which goes on forever above.

    X-Plane's air turns stable near the tropopause (its temperatures stop falling by 11 km) and the
    wind often weakens above the jet, so l grows again at the top of the column, and taken whole
    nothing would be trapped: the low l of the upper troposphere, where the wind is strongest, is what
    holds a real wave down, letting a little leak up through it. Cut there, the mode is trapped under
    that layer and the leak is left out. The deepest dip is sought rather than the least l above the
    largest anywhere: l large at the column's top would otherwise leave nothing above it to cut at
    (Gemini's audit, 2026-12-11)."""
    l2 = air.l2
    best, cut, under = 0.0, len(l2) - 1, l2[0]
    for i in range(1, len(l2)):
        if under - l2[i] > best:
            best, cut = under - l2[i], i
        under = max(under, l2[i])
    if cut == len(l2) - 1:
        return air
    return Air(air.bottoms[:cut + 1], l2[:cut + 1], air.n[:cut + 1], air.u[:cut + 1], air.ref_msl_m,
               air.ceiling_m)


def layered_mode(air):
    """The first trapped mode's k (1/m), or None when the air traps nothing: bisected between the top
    layer's l and the largest l below it on `_below_first_mode`, which is true below the first mode
    and false above it, so the bisection cannot land on a higher mode, as a scan for a change of sign
    could where modes crowd (Gemini's audit, 2026-12-11). `air` as `trapping` cuts it."""
    l_top = math.sqrt(air.l2[-1])
    l_max = math.sqrt(max(air.l2))
    if l_max <= l_top * (1.0 + 1e-9):
        return None
    lo_k = l_top * (1.0 + 1e-9) + 1e-12
    hi_k = l_max
    if not _below_first_mode(air, lo_k):
        return None
    for _ in range(MODE_BISECTIONS):
        mid = 0.5 * (lo_k + hi_k)
        if _below_first_mode(air, mid):
            lo_k = mid
        else:
            hi_k = mid
    return 0.5 * (lo_k + hi_k)


class LayeredShape:
    """A trapped mode's vertical shape, its peak 1: in each layer w and w' at its bottom, and above
    the last the decay. `air` as `trapping` cuts it, the same as for `layered_mode`; its critical
    level, if any, fades the shape out under it as the rising wave's (the exponential tail would
    otherwise lift through it: ChatGPT's review, 2026-12-11). `at(z)` costs one layer's cosine and
    sine (or exponentials).

    The mode is carried up from the ground and down from the top, and the two are joined where they
    agree best. Carried up alone through a deep stretch where it decays, the rounding grows as the mode
    falls: under a strong inversion with a jet at 10 km the shape came back at the top, 0.2 of its peak
    or as much sink (Neon's audit, 2026-12-23). Carried down there, the mode grows and the error falls.

    duct_m: the top of the air that holds the wave, the turning point over its peak, where l falls to
    k and the mode starts to decay: the depth of stage 1's lower layer. top_m, the top of the layers,
    is where `trapping` cut them, by the jet's core, kilometres up in the decay."""

    __slots__ = ("k", "bottoms", "q", "w0", "dw0", "mu", "scale", "top_m", "duct_m", "even_m", "ceiling_m")

    def __init__(self, air, k):
        self.k = k
        k2 = k * k
        self.bottoms = air.bottoms
        self.q = [l2 - k2 for l2 in air.l2]
        self.mu = math.sqrt(max(-self.q[-1], 0.0))
        b, q = self.bottoms, self.q
        up, down = [(0.0, 1.0)], [(1.0, -self.mu)]
        for i in range(len(b) - 1):
            up.append(_step(*up[-1], q[i], b[i + 1] - b[i], scaled=False))
        for i in range(len(b) - 2, -1, -1):
            down.append(_step(*down[-1], q[i], b[i] - b[i + 1], scaled=False))
        down.reverse()

        def apart(i):  # the sine of the angle between the two at a layer's bottom, as (k w, w')
            (w, dw), (v, dv) = up[i], down[i]
            return abs(k * (w * dv - dw * v)) / (math.hypot(k * w, dw) * math.hypot(k * v, dv))
        join = min(range(len(b)), key=apart)
        (w, dw), (v, dv) = up[join], down[join]
        size = (k2 * w * v + dw * dv) / (k2 * v * v + dv * dv)
        both = up[:join] + [(size * v, size * dv) for v, dv in down[join:]]
        self.w0, self.dw0 = [w for w, _ in both], [dw for _, dw in both]
        self.top_m = b[-1]
        steps = [b[i + 1] - b[i] for i in range(len(b) - 1)]
        self.even_m = steps[0] if steps and all(abs(s - steps[0]) < 1e-6 for s in steps) else 0.0
        # The peak, before any critical level's fade: searched up to the top of the layers and at
        # it, since above it |w| only decays. Past it to 3 / mu, near the trapped/rising threshold
        # (mu -> 0) the search ran for kilometres and took 118 ms (ChatGPT's review, 2026-12-11).
        self.scale = 1.0
        self.ceiling_m = None
        peak, peak_m, n = 0.0, 0.0, 1
        while n * NORM_STEP_M < self.top_m:
            v = self.at(n * NORM_STEP_M)
            if abs(v) > abs(peak):
                peak, peak_m = v, n * NORM_STEP_M
            n += 1
        v = self.at(self.top_m)
        if abs(v) > abs(peak):
            peak, peak_m = v, self.top_m
        self.scale = 1.0 / peak if peak != 0.0 else 0.0
        self.ceiling_m = air.ceiling_m
        self.duct_m = self._turning(peak_m)

    def _turning(self, peak_m):
        """The turning point over the peak: where l^2 - k^2 falls through 0, between the middles of the
        two layers it does so in, so that it moves smoothly as the weather changes and not a layer at
        a time."""
        b, q = self.bottoms, self.q
        i = next((i for i in range(self._layer(peak_m) + 1, len(b)) if q[i] <= 0.0), None)
        if i is None or q[i - 1] <= 0.0:
            return self.top_m
        half = 0.5 * min(b[i] - b[i - 1], LAYER_M)
        return b[i] - half + 2.0 * half * q[i - 1] / (q[i - 1] - q[i])

    def _layer(self, z):
        b = self.bottoms
        if z >= self.top_m:
            return len(b) - 1
        if self.even_m > 0.0:
            return min(int(z / self.even_m), len(b) - 1)
        lo, hi = 0, len(b) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if b[mid] <= z:
                lo = mid
            else:
                hi = mid
        return lo

    def at(self, z):
        """The shape at z above the reference level; 0 at and below it."""
        if z <= 0.0:
            return 0.0
        fade = 1.0
        if self.ceiling_m is not None:
            fade = ceiling_fade(self.ceiling_m, z)
            if fade == 0.0:
                return 0.0
        i = self._layer(z)
        d = z - self.bottoms[i]
        if i == len(self.bottoms) - 1:
            return fade * self.scale * self.w0[i] * math.exp(-self.mu * d)
        return fade * self.scale * _step(self.w0[i], self.dw0[i], self.q[i], d, scaled=False)[0]


class Rising:
    """The wave that goes up above the ridge when nothing traps one: Queney's hydrostatic wave over a
    bell-shaped ridge of half-width a, w = U dh/dx carried up with its phase turning by the integral
    of l, and ending under a critical level (`Air.ceiling_m`) if the air has one. Normalized so its largest lift anywhere is 1: f(x, z) = Re(i a^2 e^(i phase(z)) / (a - i x)^2),
    whose size is a^2 / (a^2 + x^2). At the ground it is the slope's own lift and sink (left to
    X-Plane there); half a vertical wavelength up the lift is downwind of the crest, and at three
    quarters over it."""

    __slots__ = ("half_width_m", "bottoms", "phase0", "l", "ceiling_m")

    def __init__(self, air, half_width_m):
        self.half_width_m = half_width_m
        self.ceiling_m = air.ceiling_m
        self.bottoms = air.bottoms
        self.l = [math.sqrt(l2) for l2 in air.l2]
        phase, p = [], 0.0
        b = self.bottoms
        for i in range(len(b)):
            phase.append(p)
            if i + 1 < len(b):
                p += self.l[i] * (b[i + 1] - b[i])
        self.phase0 = phase

    def phase(self, z):
        if z <= 0.0:
            return 0.0
        b = self.bottoms
        i = len(b) - 1
        if z < b[-1]:
            lo, hi = 0, len(b) - 1
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if b[mid] <= z:
                    lo = mid
                else:
                    hi = mid
            i = lo
        return self.phase0[i] + self.l[i] * (z - b[i])

    def at(self, x, z):
        """The normalized lift at x downwind of the crest (any sign) and z above the reference level."""
        a = self.half_width_m
        fade = ceiling_fade(self.ceiling_m, z)
        if fade == 0.0:
            return 0.0
        p = self.phase(z)
        # i a^2 e^(ip) / (a - ix)^2 = i a^2 e^(ip) (a + ix)^2 / (a^2 + x^2)^2
        re2, im2 = a * a - x * x, 2.0 * a * x  # (a + ix)^2
        c, s = math.cos(p), math.sin(p)
        # i e^(ip) = -s + i c; its product with (re2 + i im2), real part:
        return fade * a * a * (-s * re2 - c * im2) / ((a * a + x * x) ** 2)

    def vertical_wavelength_m(self, z):
        """2 pi / l at z: about 2 pi U / N."""
        i = len(self.bottoms) - 1
        for j in range(len(self.bottoms) - 1):
            if self.bottoms[j + 1] > z:
                i = j
                break
        return 2.0 * math.pi / self.l[i] if self.l[i] > 0.0 else math.inf
