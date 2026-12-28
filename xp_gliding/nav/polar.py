"""A glider's still-air polar, and the speed to fly that a MacCready setting makes of it.

- `Polar.sink`: the still-air sink at an IAS, TAS, bank and mass, from a table measured in level
  flight at sea level by the test pilot (the netto's polar, `adapter/vario.py`), and above the
  table's fastest speed an estimate that carries it on.
- `Polar.speed_to_fly`: the IAS that MacCready's theory gives for a setting and the air the glider
  is in: the speed that makes the most of a glide to the next climb of MC m/s.

The table is straight lines between measured points, right for netto but wrong for the speed to fly:
a tangent to straight lines always touches a corner, so the speed would jump from one measured speed
to the next. The speed to fly uses instead a cubic fitted to the table from its least sink on,
sink(u) = d u^3 + a u^2 + b u + c (u the sea-level speed at the table's mass, m/s): within 0.02 m/s
of every measured point of the polars, where the usual parabola misses the ASK 21's by up to 0.05
and moves its speed to fly by up to 6 km/h. MacCready's glide, the one that loses least height per
metre while the climb ahead gives MC m/s, in air that rises at netto, minimises
(sink(u) + MC - netto) / u: where sink'(u) u - sink(u) = MC - netto, that is
2 d u^3 + a u^2 - c = MC - netto, found by bisection.

Above the table the drag coefficient stays as it is at the last point, so the sink grows as the cube of
the speed: netto in a dive would read low by all the sink the glider gains with speed if the last sink were
kept. The cubic is not used there: a fit need not grow sensibly far from its points, and the ASK 21's gave
1.6 m/s too much at 215 km/h.

Mass scales the polar by sqrt(m / m_ref) in speed and sink; height by TAS / IAS in sink and speed
alike, so at height the setting weighs less against the polar, and the speed to fly in IAS is a little
lower than at sea level for the same MC.

Pure Python: no `xp`, nothing of the engine.
"""

import math


def fit_polynomial(points, degree):
    """Coefficients, constant first, of the least-squares polynomial s(u) through (u, s) points."""
    n = degree + 1
    sums = [sum(u ** k for u, _ in points) for k in range(2 * n - 1)]
    rhs = [sum(s * u ** k for u, s in points) for k in range(n)]
    m = [[sums[i + j] for j in range(n)] + [rhs[i]] for i in range(n)]  # the normal equations
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        for r in range(n):
            if r != col:
                f = m[r][col] / m[col][col]
                m[r] = [x - f * y for x, y in zip(m[r], m[col])]
    return tuple(m[i][n] / m[i][i] for i in range(n))


class Polar:
    """Still-air sink against IAS, bank and mass, from a level-flight table at sea level.

    Turning, the load factor n adds induced sink: k (v_ref / IAS) (n^2 - 1),
    the parabolic polar's term. Mass scales the polar by sqrt(m / m_ref), in
    both speed and sink; density by TAS / IAS.
    """

    __slots__ = ("table", "mass_kg", "turn_k_ms", "turn_v_kmh", "cubic", "slowest_ms", "fastest_ms")

    def __init__(self, table, mass_kg, turn_k_ms, turn_v_kmh):
        self.table = table
        self.mass_kg = mass_kg
        self.turn_k_ms = turn_k_ms
        self.turn_v_kmh = turn_v_kmh
        # The cubic from the table's least sink on: below it a glider is not flown cross-country,
        # and the flat bottom some tables have would bend the fit where it matters. The speed to fly
        # stays between that least sink and the table's fastest speed, beyond which the polar is an estimate.
        least = min(s for _, s in table)
        first = max(k for k, (_, s) in enumerate(table) if s == least)
        self.cubic = fit_polynomial([(v / 3.6, s) for v, s in table[first:]], 3)
        self.slowest_ms = table[first][0] / 3.6
        self.fastest_ms = table[-1][0] / 3.6

    def _level(self, ias_kmh):
        pts = self.table
        if ias_kmh <= pts[0][0]:
            return pts[0][1]
        for (v0, s0), (v1, s1) in zip(pts, pts[1:]):
            if ias_kmh <= v1:
                return s0 + (s1 - s0) * (ias_kmh - v0) / (v1 - v0)
        return pts[-1][1] * (ias_kmh / pts[-1][0]) ** 3

    def sink(self, ias_kmh, tas_ms, bank_deg, mass_kg):
        """Still-air sink (m/s, positive down), or 0 with no meaningful airspeed."""
        if ias_kmh < 20.0 or mass_kg <= 0.0:
            return 0.0
        scale = math.sqrt(mass_kg / self.mass_kg)
        v = ias_kmh / scale
        cos_bank = max(math.cos(math.radians(bank_deg)), 0.26)  # 75 degrees at most
        sink_sl = self._level(v) + self.turn_k_ms * (self.turn_v_kmh / v) * (cos_bank ** -2 - 1.0)
        return sink_sl * scale * tas_ms / (ias_kmh / 3.6)

    def fitted_sink(self, ias_kmh):
        """The cubic's sink (m/s) at this IAS, at sea level and the table's mass."""
        c, b, a, d = self.cubic
        u = ias_kmh / 3.6
        return ((d * u + a) * u + b) * u + c

    def speed_to_fly(self, mc_ms, netto_ms=0.0, mass_kg=None, tas_per_ias=1.0):
        """MacCready's speed to fly (IAS, km/h) for a setting of mc_ms in air rising at netto_ms.

        Air that rises faster than the setting asks the least sink speed; air that sinks, a faster
        glide, up to the fastest speed of the table, beyond which the polar is only an estimate.
        """
        scale = math.sqrt(mass_kg / self.mass_kg) if mass_kg and mass_kg > 0.0 else 1.0
        k = (mc_ms - netto_ms) / (scale * max(tas_per_ias, 0.5))
        c, _, a, d = self.cubic
        low, high = self.slowest_ms, self.fastest_ms
        if (2.0 * d * low + a) * low * low - c >= k:
            return low * 3.6 * scale
        if (2.0 * d * high + a) * high * high - c <= k:
            return high * 3.6 * scale
        for _ in range(30):  # to well under 0.01 km/h
            mid = 0.5 * (low + high)
            if (2.0 * d * mid + a) * mid * mid - c < k:
                low = mid
            else:
                high = mid
        return 0.5 * (low + high) * 3.6 * scale


# The Laminar ASK 21 at 541 kg: level flight measured by the test pilot over KHOB in calm
# air (2026-11-02, X-Plane 12.4.3), the turn term fitted to the logged circles of 2026-11-03.
# 150 to 170 km/h measured the same way on 2026-12-14 (X-Plane 12.4.4, 50 s a speed at 2700 m), for
# the speed to fly; 120 and 140 flown again then agreed within 0.002 m/s. Faster, the test pilot
# porpoised (pitch swinging 0.75 degrees at 180 km/h), so the table ends at 170: in this flight model
# the ASK 21's sink climbs steeply past 150 km/h (glide ratio 17 at 170). In three dives
# with the nose going down slowly and the rudder still (2026-12-25, calm air) it sank 3.23 m/s at 180, 4.52 at
# 200, 5.70 at 215 and 7.07 at 230, and 5.64 held at 215 in a fourth: the cube of the speed from the table's
# last point is within 0.15 m/s of them all.
ASK21_LAMINAR = Polar(((77.0, 0.86), (80.0, 0.86), (90.0, 0.86), (100.0, 0.90),
                       (120.0, 1.11), (140.0, 1.50), (150.0, 1.82), (160.0, 2.23),
                       (170.0, 2.80)), 541.0, 0.85, 90.0)


# The ASG29 (B21, rhb, Windsocks; our XP12 conversion) at 399 kg dry: level flight measured by the test
# pilot over KHOB at 2800 m in calm air (2026-12-16, X-Plane 12.4.4), 40 s to settle and 30 s measured,
# flaps as B21's checklist sets them for each speed (5T, 4/A, 3, 2, 1), so with other flaps netto reads
# the difference. The points at 75 and 175 km/h are of 2026-11-24. The rudder was held centred: with the
# test pilot's yaw damper this glider snakes from about 165 km/h, which had put 0.1 m/s too much sink at
# that speed in the table before this one. With 200 kg of water it flies within 0.06 m/s of this table
# scaled by the mass. The turn term fits within 0.05 m/s three calm circles at flap 5T by the test pilot:
# 40 degrees at 549 kg 98 km/h and at 399 kg 84 km/h (2026-12-07), 45 degrees at 549 kg 103 km/h (2026-12-06).
ASG29_B21 = Polar(((75.3, 0.541), (85.0, 0.528), (95.1, 0.548), (105.0, 0.605),
                   (130.6, 0.842), (150.9, 1.164), (165.5, 1.489), (175.2, 1.745)), 399.2, 0.66, 90.0)


# The ASG29 NG 1.0, whose flaps, tailplane and drag are its own: the same flights, day and mass as the
# plain one's. Up to 150 km/h it sinks within 0.02 m/s of it, faster a little less (0.07 at 165), and it
# loses clearly less in a turn: the turn term is of two calm circles at flap 5T and 90 km/h, 28 degrees
# (0.65 m/s at sea level) and 47 degrees (1.06). It starts at 85 km/h so that the speed to fly never asks
# for less: at 75 km/h it sinks 0.496, near the stall with the flaps of a cruise. With 200 kg of water it
# flies within 0.06 m/s of this table scaled by the mass, up to 196 km/h.
ASG29_B21_NG = Polar(((85.0, 0.508), (95.0, 0.547), (110.2, 0.633), (128.1, 0.798), (140.6, 0.969),
                      (150.5, 1.148), (165.5, 1.419), (174.8, 1.671)), 399.2, 0.45, 90.0)
