"""Experiment E8 of X-Plane's sky: how fast and where to do X-Plane's clouds drift, for other winds than
E2's one (15 kt from 250 at every height), and which height's wind carries them?

Usage (from the repository root, X-Plane running with the lab plugin `PI_xpg_wxlab.py`):
    python tools/wxlab/e8_drift.py [--only A,B] [--every 180] [--out FILE]

As E2 and E7: the Cessna 172 held still over Hobbs with time running, cumulus 0.4 at 2500-3500 m MSL,
static weather. For each wind case, 75 s to settle, then `precip_rate_alt` at 2600 m MSL (100 m over
the base, where it finds the most cloud; or as the case sets the base and the place) on an 81 x 81 grid 30 km wide (375 m), twice, `--every`
seconds apart. The drift is the shift that best lays the second grid on the first (correlation of the
values, every shift up to half the grid, the peak refined to a fraction of a step), over the time
between the two. Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "testpilot"))

import run_wx as rw  # noqa: E402
from airstart import KHOB, air_start  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

M_FT = 0.3048
BASE, TOP, PROBE = 2500.0, 3500.0, 2600.0
GRID_N, GRID_KM = 81, 30.0
KIPL = (32.8342, -115.5786, -16.0)  # Imperial, California: the ground at sea level
# Wind layers: (m MSL, kt, from deg). Hobbs is at 1121 m. Optional: (base m MSL, place).
CASES = {
    "A": ("8 kt from 250 at every height", ((1500, 8, 250), (3000, 8, 250), (5000, 8, 250))),
    "B": ("25 kt from 250 at every height", ((1500, 25, 250), (3000, 25, 250), (5000, 25, 250))),
    "D": ("speed shear: 5 kt from 250 low, 25 kt above", ((1500, 5, 250), (3000, 25, 250), (5000, 25, 250))),
    "E": ("turning: 15 kt from 250 low, from 340 above", ((1500, 15, 250), (3000, 15, 340), (5000, 15, 340))),
    # D's winds under a base 2000 m higher: does the height follow the base?
    "F": ("D's winds, base 4500 m", ((1500, 5, 250), (3000, 25, 250), (5000, 25, 250)), 4500.0),
    # D's winds over the ground at sea level: does the height follow the ground?
    "G": ("D's winds, ground at sea level", ((1500, 5, 250), (3000, 25, 250), (5000, 25, 250)), 2500.0, KIPL),
}


def grid(api, tag, probe=PROBE):
    api.set("xpg_wxlab/grid_msl_m", probe)
    t = api.get("sim/time/total_running_time_sec")
    g = rw.dump(api, GRID_N, GRID_KM, tag)
    values = [[0.0] * GRID_N for _ in range(GRID_N)]
    for s in g["samples"]:
        v = (s["info"] or {}).get("precip_rate_alt")
        values[s["i"]][s["j"]] = v if isinstance(v, (int, float)) and math.isfinite(v) else 0.0
    return t, values


def drift(a, b):
    """(north_m, east_m) that b moved against a: the shift of b that matches a best."""
    import numpy as np

    a, b = np.array(a), np.array(b)
    a, b = a - a.mean(), b - b.mean()
    n = a.shape[0]
    half = n // 2
    best = {}
    for di in range(-half + 1, half):
        for dj in range(-half + 1, half):
            # b[i + di, j + dj] against a[i, j]: the cloud at a's (i, j) is at b's (i + di, j + dj)
            ai = a[max(0, -di):n - max(0, di), max(0, -dj):n - max(0, dj)]
            bi = b[max(0, di):n - max(0, -di), max(0, dj):n - max(0, -dj)]
            if ai.size < n * n // 4:
                continue
            den = math.sqrt(float((ai * ai).sum() * (bi * bi).sum()))
            best[(di, dj)] = float((ai * bi).sum()) / den if den > 0 else -1.0
    (di, dj), peak = max(best.items(), key=lambda kv: kv[1])

    def refine(c_minus, c0, c_plus):
        d = c_minus - 2.0 * c0 + c_plus
        return 0.0 if d >= 0.0 else 0.5 * (c_minus - c_plus) / d

    fi = refine(best.get((di - 1, dj), peak), peak, best.get((di + 1, dj), peak))
    fj = refine(best.get((di, dj - 1), peak), peak, best.get((di, dj + 1), peak))
    step = GRID_KM * 1000.0 / (GRID_N - 1)
    unmoved = best.get((0, 0), float("nan"))
    return (di + fi) * step, (dj + fj) * step, peak, unmoved


def wind_vector(kt, from_deg):
    """(north, east) m/s the air moves toward."""
    v = kt * 1852.0 / 3600.0
    to = math.radians(from_deg + 180.0)
    return v * math.cos(to), v * math.sin(to)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="")
    p.add_argument("--every", type=float, default=180.0)
    p.add_argument("--out", default=os.path.join(rw.DUMPS, "e8.json"))
    args = p.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    result = {}
    try:
        for key, case in CASES.items():
            if args.only and key not in args.only.split(","):
                continue
            label, layers = case[:2]
            base = case[2] if len(case) > 2 else BASE
            la, lo, el = case[3] if len(case) > 3 else KHOB
            wind = [(alt / M_FT, kt, deg, 0.0) for alt, kt, deg in layers]
            wx = rw.cumulus(la, lo, el, base, base + TOP - BASE, wind=wind)
            air_start(api, max(el + 1500.0, 1500.0), 180.0, 90.0, la, lo, wx=wx, thermal_ms=None, settle_s=0.0,
                      aircraft=rw.C172, payload_kg=rw.C172_PAYLOAD)
            api.command("sim/operation/pause_on")
            rw.hold_still(api, 1)
            api.command("sim/operation/pause_off")
            time.sleep(75.0)
            t0, g0 = grid(api, int(time.time()) % 100000 * 10, base + 100.0)
            time.sleep(args.every)
            t1, g1 = grid(api, int(time.time()) % 100000 * 10 + 1, base + 100.0)
            dn, de, peak, unmoved = drift(g0, g1)
            dt = t1 - t0
            vn, ve = dn / dt, de / dt
            speed, toward = math.hypot(vn, ve), math.degrees(math.atan2(ve, vn)) % 360.0
            cloudy = sum(1 for row in g0 for v in row if v > 0.02) / GRID_N ** 2
            print(f"{key} {label}: clouds moved {math.hypot(dn, de):.0f} m in {dt:.0f} s, {speed:.1f} m/s toward "
                  f"{toward:.0f} (correlation {peak:.2f}, unmoved {unmoved:.2f}; cloud at {cloudy:.0%} of points)",
                  flush=True)
            for alt, kt, deg in layers:
                wn, we = wind_vector(kt, deg)
                w = math.hypot(wn, we)
                along = (vn * wn + ve * we) / w
                print(f"    wind at {alt} m MSL {w:.1f} m/s toward {(deg + 180) % 360:.0f}: drift / wind "
                      f"{speed / w:.2f}, along it {along / w:.2f}", flush=True)
            result[key] = {"label": label, "layers": layers, "dt_s": dt, "drift_m": [dn, de],
                           "speed_ms": speed, "toward_deg": toward, "peak": peak, "unmoved": unmoved,
                           "cloudy": cloudy, "grids": [g0, g1]}
    finally:
        api.set("xpg_wxlab/grid_msl_m", 0.0)
        rw.hold_still(api, 0)
        api.command("sim/operation/pause_on")
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f)


if __name__ == "__main__":
    main()
