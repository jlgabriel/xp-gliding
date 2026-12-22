"""Fly along and across a thermal street (engine/streets.py) in X-Plane and compare with the engine.

Usage:
    python tools/testpilot/check_streets.py --plan              # no simulator: choose the paths
    python tools/testpilot/check_streets.py along [--off]       # X-Plane running with the plugin
    python tools/testpilot/check_streets.py across
    python tools/testpilot/check_streets.py base | cloud

Each flight is the ASK 21 air-started over the plain at Hobbs at 14:00, 20 kt from the west at every
height, w* 3 m/s, zi 2000 m, seed 1, flown at 100 km/h for two minutes and a half at most on a
straight line in the air's frame. The engine chooses the paths, so they are not a fair sample of
the sky: along the stretch of street with the most thermals over one another within 12 km (at 0.5 zi;
`base`, just under the clouds' base, and `cloud`, at 0.85 zi, are over the same stretch), and
`across`, from midway on one side of a street to midway on the other and on.

Compared: the lift the plugin applies at the glider's centre against the engine's own for the same
place, height and time, worked out here; and the HUD's netto, X-Plane's total energy less the polar,
against the same lift through the vario's lag. Also the plugin's frame time (`frame_us`) against how
many thermals reach the glider. `along --off` flies the sky without streets, for that, over the
stretch of its own with the most thermals over one another, found the same way.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import json
import math
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import DAY_OF_YEAR, KHOB, air_start, weather  # noqa: E402
from control import LineHold  # noqa: E402
from xp_gliding.engine import field as fld, streets as sr  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xp_gliding.engine.sun import SUN_MIN_DEG  # noqa: E402

G = "xp_gliding/"
P = "sim/flightmodel/position/"
KT, HOUR, T0 = 20.0, 14.0, 21.0 * 3600.0  # Hobbs is seven hours behind zulu on that day
ZI, WSTAR, SEED, KMH = 2000.0, 3.0, 1, 100.0
TAS = 30.5  # m/s, 100 km/h indicated some 2100 m up
SECONDS = {"along": 140.0, "across": 150.0, "base": 100.0, "cloud": 100.0}
HEIGHT = {"along": 0.5, "across": 0.5, "base": 0.72, "cloud": 0.85}
WATCH = (P + "latitude", P + "longitude", P + "elevation", P + "y_agl", P + "true_psi", "sim/time/zulu_time_sec",
         G + "wind/dlat_deg", G + "wind/dlon_deg", G + "lift_centre_ms", G + "lift_ms", G + "hud/netto_ms",
         G + "frame_us", G + "frame_us_max", G + "day/wstar_ms", G + "streets/strength", G + "streets/here",
         G + "streets/wave", G + "streets/axis_deg")
SETTINGS = {"hud_enabled": 1, "computer_enabled": 0, "markers_enabled": 0, "clouds_enabled": 1,
            "thermals_enabled": 1, "wave_ms": 0.0, "areas_enabled": 0, "wind_enabled": 1, "lean_enabled": 0,
            "wind_at_clouds": 0, "edge_enabled": 0, "weather_base_enabled": 0, "sun_enabled": 1,
            "wstar_ms": WSTAR, "zi_m": ZI, "seed": SEED, "sky_index": fld.SKY_NAMES.index("wide_carriers")}


def engine_sky(on, lat, lon, t, range_m=10000.0):
    """The plugin's sky for these flights (`Injector._new_field`)."""
    streets = None
    config = fld.FieldConfig(seed=SEED, day=DAY_OF_YEAR, zi_m=ZI, range_m=range_m, sky=fld.SKIES["wide_carriers"],
                             sun_min_deg=SUN_MIN_DEG, depth_cycle=True)
    if on:
        streets = sr.Streets(SEED, DAY_OF_YEAR)
        base = config.sky.cloud_base_zzi * ZI * config.cycle().depth_share(lat, lon, t)
        streets.consider(t, [0.0, 5000.0], [KT * sr.KT_MS] * 2, [0.0, 0.0], base, sr.ASPECT * ZI, lat)
        config.streets = streets
    field = fld.ThermalField(config, LocalFrame(lat, lon))
    field.update(t, lat, lon)
    field.build_some(math.inf)
    return field


def reaching(field, e, n, t):
    """How many thermals alive reach (e, n), about."""
    return sum(1 for th in field.alive(t) if math.hypot(th.e - e, th.n - n) < 0.14 * ZI * th.stretch)


def street_n(field, line, e):
    """That street's place north of the field's origin, e metres east of it (m)."""
    streets, frame = field.streets, field.frame
    plan, n = streets.plans[0], 0.0
    for _ in range(3):
        along, across, scale, _ = streets._chart(plan, *frame.to_latlon(e, n))
        n += (across - streets._line(plan, line, along)) * math.cos(math.radians(frame.lat0)) * 6371000.0 / scale
    return n


def choose():
    """The paths: {name: (lat, lon, course)}."""
    lat, lon, _ = KHOB
    field = engine_sky(True, lat, lon, T0, 20000.0)
    streets, frame, plan = field.streets, field.frame, field.streets.plans[0]
    wstar = WSTAR * field.cycle.strength_share(lat, lon, T0)

    def line_n(line, e):
        return street_n(field, line, e)

    line0 = math.floor(streets._chart(plan, lat, lon)[1] / plan.spacing_m)
    length = TAS * SECONDS["along"]
    best = None
    for line in range(line0 - 2, line0 + 4):
        for k in range(-24, 25 - int(length / 500.0)):
            e0 = 500.0 * k
            n0, n1 = line_n(line, e0), line_n(line, e0 + length)
            if max(abs(n0), abs(n1)) > 12000.0:
                continue
            steps = [(i / 40.0) for i in range(41)]
            count = [reaching(field, e0 + u * length, n0 + u * (n1 - n0), T0 + u * SECONDS["along"]) for u in steps]
            score = statistics.fmean(count) + max(count)
            if best is None or score > best[0]:
                best = (score, line, e0, n0, n1, max(count), statistics.fmean(count))
    best_on, line, e0, n0, n1, most, mean = best
    course = math.degrees(math.atan2(length, n1 - n0)) % 360.0
    start = frame.to_latlon(e0, n0)
    print(f"along: from {start[0]:.4f}, {start[1]:.4f}, course {course:.0f}, {mean:.1f} thermals at a time, {most} at most")
    # Across: from midway to the street on its south side, over that street's middle, northwards.
    half = TAS * SECONDS["across"]
    e = e0 + 0.5 * length
    south = 0.5 * (line_n(line, e) + min(line_n(line - 1, e), line_n(line + 1, e)))
    if line_n(line, e) < south:
        raise RuntimeError("the lines are numbered the other way")
    paths = {name: (*start, course) for name in ("along", "base", "cloud")}
    plain = engine_sky(False, lat, lon, T0, 20000.0)
    best = max(((statistics.fmean(c) + max(c), e0, n0) for n0 in range(-12000, 12001, 500)
                for e0 in range(-12000, 10001, 500)
                for c in [[reaching(plain, e0 + TAS * 2 * k, n0, T0 + 2 * k) for k in range(35)]]))
    print(f"without streets: {best[0]:.1f} (mean plus most) against {best_on:.1f}")
    paths["off"] = (*frame.to_latlon(best[1], best[2]), 90.0)
    paths["across"] = (*frame.to_latlon(e, south - 500.0), 0.0)
    for name in SECONDS:
        la, lo, crs = paths[name]
        e1, n1 = frame.to_enu(la, lo)
        a = math.radians(crs)
        n = int(SECONDS[name] / 2.0)
        for on in (True, False):
            f = field if on else engine_sky(False, lat, lon, T0, 20000.0)
            w = [f.lift_at(e1 + TAS * 2 * k * math.sin(a), n1 + TAS * 2 * k * math.cos(a), HEIGHT[name] * ZI,
                           T0 + 2 * k, wstar, ZI) for k in range(n)]
            print(f"{name:7s} streets {'on ' if on else 'off'}: mean {statistics.fmean(w):+.2f}, {min(w):+.1f} to {max(w):+.1f} m/s")
    print(f"zi now {field.depth_share * ZI:.0f} m, base {0.75 * field.depth_share * ZI:.0f} m, w* now {wstar:.2f}, across {half:.0f} m")
    return paths


class AirLine:
    """The line in the air's frame: the wind carries the glider and the sky alike."""

    def __init__(self, frame, course):
        a = math.radians(course)
        self.line, self.frame = LineHold((0.0, 0.0), (10000.0 * math.sin(a), 10000.0 * math.cos(a))), frame
        self.e = self.n = 0.0
        self.heading = course

    def bank(self, track_deg, east_m, north_m):
        return self.line.bank(self.heading, self.e, self.n)


def fly(name, on, path, out):
    seconds = SECONDS[name] if on else 70.0
    from pilot import Pilot
    from xpweb import XPlaneStream, XPlaneWebAPI

    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, course = path
    ground = KHOB[2]
    try:  # a new flight in the same aircraft keeps the sky's offset of the one before: start there
        lat, lon = lat + api.get(G + "wind/dlat_deg"), lon + api.get(G + "wind/dlon_deg")
    except (KeyError, RuntimeError):
        pass  # no flight yet: no offset
    wind = [(ft, KT, 270.0, 0.0) for ft in (3000, 6000, 9000, 12000, 16000)]
    air_start(api, ground + HEIGHT[name] * ZI, TAS * 3.6, course, lat, lon, weather(lat, lon, ground, wind=wind),
              hour=HOUR, settle_s=0.0)
    api.command("sim/operation/pause_on")
    before = {k: api.get(G + k) for k in (*SETTINGS, "streets_enabled")}
    stream = None
    rows = []
    try:
        for k, value in {**SETTINGS, "streets_enabled": int(on)}.items():
            api.set(G + k, value)
        time.sleep(8.0)
        h = math.radians(course)
        api.set(P + "local_vx", TAS * math.sin(h) + KT * sr.KT_MS)
        api.set(P + "local_vy", 0.0)
        api.set(P + "local_vz", -TAS * math.cos(h))
        api.command("sim/operation/pause_off")
        time.sleep(1.0)
        if api.get("sim/time/paused"):
            api.command("sim/operation/toggle_main_menu")
        stream = XPlaneStream(api, WATCH)
        stream.wait_for(WATCH)
        first = stream.snapshot()[0]
        frame = LocalFrame(first[WATCH[0]] - first[G + "wind/dlat_deg"], first[WATCH[1]] - first[G + "wind/dlon_deg"])
        line = AirLine(frame, course)

        def on_step(v, pilot):
            r = stream.snapshot()[0]
            line.e, line.n = frame.to_enu(r[WATCH[0]] - r[G + "wind/dlat_deg"], r[WATCH[1]] - r[G + "wind/dlon_deg"])
            line.heading = r[P + "true_psi"]
            if not rows or r["sim/time/zulu_time_sec"] - rows[-1][5] >= 0.2:
                rows.append([r[k] for k in WATCH])

        reason, _ = Pilot(api, LocalFrame(lat, lon)).run(KMH, seconds, line, settle_s=0.0, min_agl=200.0,
                                                         on_step=on_step, quiet=True)
        print(f"{name}, streets {'on' if on else 'off'}: ended by {reason}, {len(rows)} samples", flush=True)
    finally:
        if stream is not None:
            stream.close()
        for k, value in before.items():
            api.set(G + k, value)
        api.command("sim/operation/pause_on")
        with open(os.path.join(out, f"streets-{name}-{'on' if on else 'off'}.json"), "w", encoding="utf-8") as f:
            json.dump({"name": name, "on": on, "watch": WATCH, "rows": rows}, f)
    report(name, on, rows)


def report(name, on, rows):
    from xp_gliding.adapter.vario import Vario

    c = {k: i for i, k in enumerate(WATCH)}
    la0 = rows[0][0] - rows[0][c[G + "wind/dlat_deg"]]
    lo0 = rows[0][1] - rows[0][c[G + "wind/dlon_deg"]]
    t0 = rows[0][5]
    field = engine_sky(on, la0, lo0, t0)
    field.floor_m = rows[0][2] - rows[0][3]
    for th in field.thermals():
        th.floor_m = field.floor_m
    lag = Vario().tau_s
    slow, last, table = None, None, []
    for r in rows:
        t = r[5]
        e, n = field.frame.to_enu(r[0] - r[c[G + "wind/dlat_deg"]], r[1] - r[c[G + "wind/dlon_deg"]])
        w = field.lift_at(e, n, r[3], t, r[c[G + "day/wstar_ms"]], ZI, r[2] - r[3])
        slow = w if slow is None else slow + min(1.0, (t - last) / lag) * (w - slow)
        last = t
        table.append((t - t0, e, n, r[3], w, r[c[G + "lift_centre_ms"]], slow, r[c[G + "hud/netto_ms"]],
                      r[c[G + "frame_us"]], reaching(field, e, n, t), r[c[G + "streets/wave"]], r[c[G + "streets/here"]]))
    print("   s  east m north m  AGL  engine plugin  netto  thermals  frame us  street wave")
    for row in table[::max(1, len(table) // 16)]:
        print(f"{row[0]:4.0f} {row[1]:7.0f} {row[2]:7.0f} {row[3]:5.0f} {row[4]:+6.2f} {row[5]:+6.2f} {row[7]:+6.2f} "
              f"{row[9]:7d} {row[8]:10.0f} {row[11]:7.2f} {row[10]:+5.2f}")
    kept = [row for row in table if row[0] > 12.0]  # the start's transient left out

    def line(label, values):
        rms = math.sqrt(statistics.fmean(v * v for v in values))
        print(f"{label}: mean {statistics.fmean(values):+.3f}, rms {rms:.3f} m/s")

    line("plugin's lift minus the engine's", [row[5] - row[4] for row in kept])
    line("netto minus the engine's lift", [row[7] - row[6] for row in kept])
    print(f"mean along the path: engine {statistics.fmean(row[6] for row in kept):+.2f}, netto "
          f"{statistics.fmean(row[7] for row in kept):+.2f} m/s; {kept[0][3]:.0f} to {kept[-1][3]:.0f} m AGL, "
          f"base {0.75 * field.depth_share * ZI:.0f} m; street strength {rows[-1][c[G + 'streets/strength']]:.2f}")
    print("frame us by thermals over the glider: " + ", ".join(
        f"{k}: {statistics.fmean(v):.0f} ({len(v)})" for k in range(12)
        if (v := [row[8] for row in kept if row[9] == k])) + f"; all {statistics.fmean(row[8] for row in kept):.0f}, "
        f"highest {max(row[8] for row in kept):.0f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("name", nargs="?", choices=tuple(SECONDS))
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--off", action="store_true")
    parser.add_argument("--out", default=".")
    args = parser.parse_args()
    paths = choose()
    if args.name and not args.plan:
        fly(args.name, not args.off, paths["off" if args.off else args.name], args.out)


if __name__ == "__main__":
    main()
