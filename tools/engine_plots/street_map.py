"""Thermal streets seen from above, and what a glider meets along and between them.

    .venv/Scripts/python.exe tools/engine_plots/street_map.py --out plots

Draws the lift 24 km across at 0, 10, 20 and 30 kt of west wind, the same sky each time, with a dot
for each thermal that carries a cloud, and prints the mean lift over many skies: on the lines,
midway between them, over the whole area, and at several heights, with the peak met on the lines.
The skies are worked out in several processes. No simulator needed.
"""
import argparse
import math
import os
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from xp_gliding.engine import field as fld, streets as sr  # noqa: E402
from xp_gliding.engine.clouds import CloudParams, carries_cloud  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402

LAT, LON, NOON = 32.7, -103.2, 20.0 * 3600.0  # Hobbs, 13 h local
WSTAR = 3.0
HALF = 12000.0
WINDS_KT = (0, 10, 20, 30)
STEP = 100.0  # along a line, m


def make(kt, seed, zi=2000.0, range_m=18500.0, from_deg=270.0):
    """The sky of a seed in that much wind, the same at every height."""
    a = math.radians(from_deg)
    we, wn = -kt * sr.KT_MS * math.sin(a), -kt * sr.KT_MS * math.cos(a)
    streets = sr.Streets(seed, 305)
    streets.consider(NOON, [0.0, 5000.0], [we, we], [wn, wn], 0.75 * zi, sr.ASPECT * zi, LAT)
    config = fld.FieldConfig(seed=seed, day=305, zi_m=zi, range_m=range_m, sky=fld.SKIES["wide_carriers"],
                             streets=streets)
    field = fld.ThermalField(config, LocalFrame(LAT, LON))
    field.update(NOON, LAT, LON)
    field.build_some(math.inf)  # the tiles of the streets' margin
    return field


def line_points(field, share, spacing):
    """Points along the lines across the area (share 0), or at that share of the way to the next:
    one list of (e, n) per line, for a west wind."""
    streets, frame = field.streets, field.frame
    plan = streets.plans[-1] if streets.active else sr.Plan(1.0, 90.0, spacing)
    _, across0, _, _ = streets._chart(plan, LAT, LON)
    first = math.floor(across0 / spacing)
    rows = []
    for line in range(first - 1, first + 3):
        row = []
        for k in range(int(2 * HALF / STEP) + 1):
            e = -HALF + k * STEP
            along, across, scale, _ = streets._chart(plan, *frame.to_latlon(e, 0.0))
            a, b = streets._line(plan, line, along), streets._line(plan, line + 1, along)
            n = -(a + share * (b - a) - across) * frame.m_per_deg_lat / (math.radians(1.0) * scale / math.cos(math.radians(LAT)))
            row.append((e, n))
        if all(abs(n) <= HALF for _, n in row):
            rows.append(row)
    return rows


def measure(job):
    kt, seed, zi, zzi = job
    field = make(kt, seed, zi)
    z, spacing = zzi * zi, sr.ASPECT * zi
    lift = lambda e, n: field.lift_at(e, n, z, NOON, WSTAR, zi)
    on = [[lift(*p) for p in row] for row in line_points(field, 0.0, spacing)]
    mid = [[lift(*p) for p in row] for row in line_points(field, 0.5, spacing)]
    grid = [lift(-HALF + 300.0 * i, -HALF + 300.0 * j) for i in range(81) for j in range(81)]
    return kt, zi, zzi, on, mid, st.mean(grid)


def draw(job):
    kt, seed = job
    field = make(kt, seed)
    step = 100.0
    xs = [-HALF + step * i for i in range(int(2 * HALF / step) + 1)]
    grid = [[field.lift_at(e, n, 1000.0, NOON, WSTAR, 2000.0) for e in xs] for n in xs]
    params = CloudParams()
    dots = [(th.e / 1e3, th.n / 1e3) for th in field.alive(NOON) if carries_cloud(th, params)]
    return grid, dots, field.streets.plans[-1].strength


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default="plots", help="output directory (default: plots)")
    parser.add_argument("--skies", type=int, default=20, help="skies for the numbers (default 20)")
    parser.add_argument("--seed", type=int, default=1, help="the sky drawn")
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    seeds = range(1, args.skies + 1)
    jobs = [(kt, s, 2000.0, 0.5) for kt in (0, 8, 10, 12, 13, 15, 18, 20, 30) for s in seeds]
    jobs += [(20, s, 2000.0, h) for h in (0.25, 0.65, 0.74, 0.85) for s in seeds]
    jobs += [(0, s, 2000.0, h) for h in (0.74, 0.85) for s in seeds]
    jobs += [(20, s, zi, 0.5) for zi in (1500.0, 3000.0) for s in seeds]
    with ProcessPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        drawn = pool.map(draw, [(kt, args.seed) for kt in WINDS_KT])
        found = {}
        for kt, zi, zzi, on, mid, mean in pool.map(measure, jobs, chunksize=4):
            rows = found.setdefault((kt, zi, zzi), ([], [], []))
            rows[0].extend(on)
            rows[1].extend(mid)
            rows[2].append(mean)
        drawn = list(drawn)
    print(f"w* {WSTAR}, {args.skies} skies, lines {2 * HALF / 1000:.0f} km long; m/s")
    print("  kt    zi  z/zi |  on a line   sd | midway | whole area | on the lines: p99, highest")
    for (kt, zi, zzi), (on, mid, mean) in found.items():
        points = sorted(w for row in on for w in row)
        means = [st.mean(row) for row in on]
        print(f"  {kt:2d}  {zi:4.0f}  {zzi:.2f} |  {st.mean(means):+.2f}      {st.pstdev(means):.2f} | "
              f"{st.mean(w for row in mid for w in row):+.2f}  |  {st.mean(mean):+.3f}    | "
              f"{points[int(0.99 * len(points))]:.1f}  {points[-1]:.1f}")
    field = make(0, 1)
    for kt in (0, 20):
        field = make(kt, 1)
        best = math.inf
        for _ in range(5):
            t0 = time.perf_counter()
            for i in range(2000):
                field.lift_at(i * 3.0, 500.0, 1000.0, NOON, WSTAR, 2000.0)
            best = min(best, (time.perf_counter() - t0) / 2000)
        print(f"  lift_at at {kt} kt: {best * 1e6:.1f} us")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    k = HALF / 1000.0
    fig, axes = plt.subplots(2, 2, figsize=(14, 12.6), constrained_layout=True)
    for ax, kt, (grid, dots, strength) in zip(axes.flat, WINDS_KT, drawn):
        im = ax.imshow(grid, origin="lower", extent=(-k, k, -k, k), cmap="RdBu_r", vmin=-2, vmax=2)
        ax.plot([d[0] for d in dots], [d[1] for d in dots], "k.", ms=4)
        ax.set(xlim=(-k, k), ylim=(-k, k), xlabel="east (km)", ylabel="north (km)",
               title=f"{kt} kt from the west: strength {strength:.2f}")
    fig.colorbar(im, ax=axes, label="air (m/s), 1000 m above the ground, zi 2000 m", shrink=0.7)
    fig.suptitle("The same sky in four winds. Dots: thermals that carry a cloud")
    path = os.path.join(args.out, "streets.png")
    fig.savefig(path, dpi=75)
    print(path)


if __name__ == "__main__":
    main()
