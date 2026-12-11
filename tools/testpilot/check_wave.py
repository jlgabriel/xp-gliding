"""Check in X-Plane of the mountain wave (engine/wave.py) over the Sierra Nevada at Bishop.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_wave.py [--control]

One crossing, about two and a half minutes: the ASK 21 air-started 2.5 km downwind of the ridge's
crest line, halfway along it, at 5000 m MSL (about 3700 m above the Owens Valley, where X-Plane's
own slope lift is gone), flown downwind at 120 km/h IAS through the first band to the next sink.
The weather is test J's classic wave day: wind from 250 degrees growing from 26 kt at 11000 ft to
50 kt at 25000 ft. Our thermals are off and the wave is at 3 m/s.

Checks, every half second: the plugin's wave stands (`wave/active`), with the wind across the
crest X-Plane gives; where the glider is downwind of the crest (`wave/x_m`) against the engine's
own reckoning from the glider's latitude and longitude; the wave's lift there (`wave/w_ms`)
against the engine's model at that place and height; the lift the plugin applies (`lift_ms`); and
the HUD's netto, X-Plane's total energy less the polar, which should read the wave. At the end,
the frame cost (`frame_us_max` is reset at the start).

--control flies the same crossing with no wave and prints X-Plane's own vertical air along it,
from the energy's rate over 10 s windows plus the polar's sink (the polar holds at this height and
speed in calm air: check_polar_height.py, 2026-12-11).

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import air_start, weather  # noqa: E402
from control import LineHold  # noqa: E402
from pilot import Pilot  # noqa: E402
from xp_gliding.adapter.vario import ASK21_LAMINAR  # noqa: E402
from xp_gliding.engine import wave as wv  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
WIND_FROM = 250.0
PEAK_MS = 3.0
MSL_M = 5000.0
KMH = 120.0
START_X_M, END_X_M = 2500.0, 12500.0
SECONDS = 170.0
WATCH = ("wave/active", "wave/across_ms", "wave/angle_deg", "wave/wavelength_m", "wave/w_ms", "wave/x_m",
         "wave/s_m", "lift_ms", "hud/netto_ms", "hud/te_ms", "frame_us", "frame_us_max")


def wind():
    return [(alt_ft, kt, WIND_FROM, 0.0)
            for alt_ft, kt in ((5000, 10), (8000, 18), (11000, 26), (13000, 32),
                               (16000, 38), (20000, 44), (25000, 50))]


def unpause(api):
    time.sleep(3.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)


def main():
    args = sys.argv[1:]
    control = "--control" in args
    # --from X --to Y (km downwind of the crest; negative upwind) moves the crossing, for --control.
    start_x = float(args[args.index("--from") + 1]) * 1000.0 if "--from" in args else START_X_M
    end_x = float(args[args.index("--to") + 1]) * 1000.0 if "--to" in args else END_X_M
    api = XPlaneWebAPI()
    ridge = wv.SIERRA_BISHOP
    model = wv.Wave(ridge)
    b = math.radians(WIND_FROM)
    model.set_wind(-30.0 * wv.KT_TO_MS * math.sin(b), -30.0 * wv.KT_TO_MS * math.cos(b))
    frame = model.frame
    mid = 0.5 * model.length_m

    def point(x):
        return (mid * model.axis_e + x * model.down_e, mid * model.axis_n + x * model.down_n)

    start, end = point(start_x), point(end_x)
    line = LineHold(start, end)
    lead = 600.0
    lat, lon = frame.to_latlon(start[0] - line.ue * lead, start[1] - line.un * lead)
    # The weather defined where the glider starts ("--far": at the ridge's first point, as before).
    wx = (weather(ridge.lat1, ridge.lon1, ridge.ref_msl_m, wind=wind()) if "--far" in args
          else weather(lat, lon, ridge.ref_msl_m, wind=wind()))
    air_start(api, MSL_M + 30.0, KMH, line.course, lat, lon, wx)
    unpause(api)
    api.set(G + "thermals_enabled", 0)
    api.set(G + "wave_ms", 0.0 if control else PEAK_MS)
    api.set(G + "frame_us_max", 0.0)
    rows = []
    state = {"next": 0.0}

    def on_step(v, pilot):
        now = time.monotonic()
        if now < state["next"]:
            return
        state["next"] = now + 0.5
        row = {name: api.get(G + name) for name in WATCH}
        row["lat"] = api.get("sim/flightmodel/position/latitude")
        row["lon"] = api.get("sim/flightmodel/position/longitude")
        row["msl"] = api.get("sim/flightmodel/position/elevation")
        row["agl"] = api.get("sim/flightmodel/position/y_agl")
        row["t"] = api.get("sim/time/total_running_time_sec")
        row["tas"] = api.get("sim/flightmodel/position/true_airspeed")
        row["ias"] = api.get("sim/flightmodel/position/indicated_airspeed") * 1.852
        row["phi"] = api.get("sim/flightmodel/position/phi")
        row["beta"] = api.get("sim/flightmodel/position/beta")
        rows.append(row)

    def past_end(v, p):
        return line.along_cross(p.east, p.north)[0] > line.length

    pilot = Pilot(api, frame)
    # --level flies wings level instead of holding the line (the heading drifts a little).
    reason, _ = pilot.run(KMH, SECONDS, None if "--level" in args else line, settle_s=10.0, min_agl=150.0, until=past_end,
                          on_step=on_step, quiet=True)
    print(f"flight ended: {reason}; {len(rows)} samples", flush=True)

    if control:
        lift = max(abs(r["lift_ms"]) for r in rows)
        print(f"no wave: lift applied at most {lift:.3f} m/s", flush=True)
        # X-Plane's own vertical air along the crossing: the energy's rate over 10 s windows plus
        # the polar's sink, against the distance from the crest and the height above the ground.
        print(" x km  AGL m   air m/s  (energy rate + polar)", flush=True)
        step = 20  # samples, 10 s
        for i in range(0, len(rows) - step, step // 2):
            win = rows[i:i + step]
            ts = [r["t"] for r in win]
            es = [r["msl"] + r["tas"] ** 2 / (2.0 * 9.80665) for r in win]
            mt, me = sum(ts) / len(ts), sum(es) / len(es)
            rate = sum((t - mt) * (e - me) for t, e in zip(ts, es)) / sum((t - mt) ** 2 for t in ts)
            mid = win[len(win) // 2]
            x, _ = model.position(mid["lat"], mid["lon"])
            sink = ASK21_LAMINAR.sink(mid["ias"], mid["tas"], 0.0, 541.0)
            phi = max(abs(r["phi"]) for r in win)
            beta = sum(r["beta"] for r in win) / len(win)
            print(f"{x / 1000:5.2f}  {mid['agl']:5.0f}  {rate + sink:+6.2f}   bank up to {phi:4.1f}, "
                  f"slip {beta:+5.1f} deg, IAS {mid['ias']:5.1f}", flush=True)
        return 0
    ok = True
    first = next((r for r in rows if r["wave/active"]), None)
    if first is None:
        print("FAIL: the wave never stood", flush=True)
        return 1
    print(f"wind across the crest {first['wave/across_ms'] / wv.KT_TO_MS:.1f} kt, "
          f"{first['wave/angle_deg']:.1f} deg off square, wavelength {first['wave/wavelength_m'] / 1000:.2f} km",
          flush=True)
    model.set_wind(*[c * first["wave/across_ms"] for c in (model.down_e, model.down_n)])
    worst_x = worst_w = worst_lift = 0.0
    netto_err = []
    print(" x km   w plugin  w model   lift   netto   AGL m", flush=True)
    for r in rows:
        if not r["wave/active"]:
            continue
        x, s = model.position(r["lat"], r["lon"])
        w = model.w_at(x, s, r["msl"], r["agl"], PEAK_MS)
        worst_x = max(worst_x, abs(x - r["wave/x_m"]))
        worst_w = max(worst_w, abs(w - r["wave/w_ms"]))
        worst_lift = max(worst_lift, abs(r["lift_ms"] - r["wave/w_ms"]))
        netto_err.append(r["hud/netto_ms"] - r["wave/w_ms"])
        print(f"{x / 1000:5.2f}  {r['wave/w_ms']:+7.2f}  {w:+7.2f}  {r['lift_ms']:+6.2f}  "
              f"{r['hud/netto_ms']:+6.2f}  {r['agl']:6.0f}", flush=True)
    peak = max(rows, key=lambda r: r["wave/w_ms"])
    print(f"strongest lift {peak['wave/w_ms']:+.2f} m/s at {peak['wave/x_m'] / 1000:.2f} km "
          f"(model's band: {0.5 * model.wavelength_m / 1000:.2f} km)", flush=True)
    checks = (
        ("place matches the engine's (m)", worst_x, 30.0),
        ("wave matches the model (m/s)", worst_w, 0.05),
        # The span's average: the wing, crabbed into the wind, spans a little of the band's slope.
        ("lift applied is the wave's (m/s)", worst_lift, 0.05),
        ("band where the model puts it (km)", abs(peak["wave/x_m"] - 0.5 * model.wavelength_m) / 1000, 0.6),
    )
    for label, value, limit in checks:
        good = value <= limit
        ok &= good
        print(f"{label}: {value:.3f} (limit {limit}) {'PASS' if good else 'FAIL'}", flush=True)
    steady = netto_err[len(netto_err) // 4:]
    mean = sum(steady) / len(steady)
    rms = math.sqrt(sum(e * e for e in steady) / len(steady))
    print(f"HUD netto minus wave, after the first quarter: mean {mean:+.2f}, rms {rms:.2f} m/s", flush=True)
    print(f"frame: {rows[-1]['frame_us']:.0f} us now, {rows[-1]['frame_us_max']:.0f} us at most", flush=True)
    print("PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
