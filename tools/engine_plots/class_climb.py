"""Can an ASG29 climb in each strength class of thermal, and at each width? Offline.

Usage:
    python tools/engine_plots/class_climb.py [--seed 1] [--wstar 3] [--zi 2000] [--hour 19.1]
        [--sink 0.85] [--bank 40] [--kmh 93]

The training markers colour a thermal by the lift at its core at the glider's height
(`engine/markers.STRENGTH_LIMITS_MS`): white under 2 m/s, yellow 2-3, orange 3-4, red above 4.
For every thermal alive within 10 km of KHOB, at a few heights and for each sky of
`engine/field.SKIES` (their thermals under a cloud 1.0, 1.5 and 2.0 times Allen's width), the
lift is averaged over a circle at the radius the glider flies at --bank and --kmh, centred on
the core and moved 30 and 60 m off it, minus the glider's circling sink at that bank and speed
(--sink, at sea-level density, scaled by TAS/IAS: measured by the test pilot in X-Plane).
Prints per sky, height and class the number of thermals and the median climb at each offset.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import math
import os
import statistics
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from xp_gliding.engine.field import SKIES, FieldConfig, ThermalField  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xp_gliding.engine.markers import STRENGTH_LIMITS_MS  # noqa: E402

G = 9.80665
KHOB_LAT, KHOB_LON, KHOB_ELEV = 32.6875, -103.2170, 1115.0
HEIGHTS = (400.0, 700.0, 1000.0, 1300.0)
OFFSETS = (0.0, 30.0, 60.0)
POINTS = 48
NAMES = ("white", "yellow", "orange", "red")


def density_ratio(msl_m):
    return (1.0 - 2.25577e-5 * msl_m) ** 4.2559


def colour(core):
    for i, limit in enumerate(STRENGTH_LIMITS_MS):
        if core < limit:
            return i
    return len(STRENGTH_LIMITS_MS)


def circle_mean(field, e, n, z, t, wstar, zi, radius):
    total = 0.0
    for k in range(POINTS):
        a = 2.0 * math.pi * k / POINTS
        total += field.lift_at(e + radius * math.cos(a), n + radius * math.sin(a), z, t, wstar, zi)
    return total / POINTS


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--day", type=int, default=305)
    parser.add_argument("--hour", type=float, default=19.1, help="zulu hour")
    parser.add_argument("--wstar", type=float, default=3.0)
    parser.add_argument("--zi", type=float, default=2000.0)
    parser.add_argument("--within", type=float, default=10000.0)
    parser.add_argument("--bank", type=float, default=40.0)
    parser.add_argument("--kmh", type=float, default=93.0)
    parser.add_argument("--sink", type=float, default=0.97, help="circling sink at sea level, m/s")
    args = parser.parse_args(argv)
    frame = LocalFrame(KHOB_LAT, KHOB_LON)
    t = args.hour * 3600.0
    print(f"seed {args.seed}, w* {args.wstar}, zi {args.zi:.0f} m, {args.bank:.0f} deg at "
          f"{args.kmh:.0f} km/h, circling sink {args.sink:.2f} m/s at sea level")
    print("\n| Sky | AGL (m) | Radius (m) | Class | Thermals | Width, median | Core, median | Climb centred "
          "| 30 m off | 60 m off |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for sky_name, sky in SKIES.items():
        field = ThermalField(FieldConfig(seed=args.seed, day=args.day, sky=sky), frame)
        field.update(t, KHOB_LAT, KHOB_LON)
        alive = [th for th in field.alive(t) if math.hypot(th.e, th.n) <= args.within]
        for z in HEIGHTS:
            sigma = density_ratio(KHOB_ELEV + z)
            tas = args.kmh / 3.6 / math.sqrt(sigma)
            radius = tas * tas / (G * math.tan(math.radians(args.bank)))
            sink = args.sink / math.sqrt(sigma)
            rows = [[] for _ in NAMES]
            for th in alive:
                core = field.lift_at(th.e, th.n, z, t, args.wstar, args.zi)
                climbs = [circle_mean(field, th.e + off, th.n, z, t, args.wstar, args.zi, radius) - sink
                          for off in OFFSETS]
                rows[colour(core)].append((core, climbs, th.stretch))
            for i, name in enumerate(NAMES):
                r = rows[i]
                if not r:
                    continue
                med = [statistics.median(c[1][k] for c in r) for k in range(len(OFFSETS))]
                print(f"| {sky_name} | {z:.0f} | {radius:.0f} | {name} | {len(r)} "
                      f"| {statistics.median(c[2] for c in r):.2f} | {statistics.median(c[0] for c in r):.1f} | "
                      + " | ".join(f"{m:+.2f}" for m in med) + " |")


if __name__ == "__main__":
    main()
