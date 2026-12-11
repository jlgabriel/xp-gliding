"""Check in X-Plane of the wave over the real terrain (engine/wave_terrain.py, stage 3).

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_wave_terrain.py [--andes]

Default, Bishop: check_wave.py's crossing (the ASK 21 at 5000 m MSL, 120 km/h IAS, flown downwind
from 2.5 km past the Sierra's crest line to 20 km, test J's wind from 250 degrees, our thermals off, the wave
at 3 m/s with the air by hand), now with "Wave over any terrain" on. The plugin probes X-Plane's
ground on strips along the wind around the glider; once they are in, the wave comes from them, not
from the ridge set by hand. Checked: the survey finishes within SURVEY_S, its crest and reference
level are the Sierra's and the Owens Valley's, the lift applied is the wave's, the lift changes
smoothly along the crossing (no step over STEP_MS between samples half a second apart, the plan made
again on the way included), the strongest lift stands in BAND_KM past the crest line set by hand:
just past the real east face's foot, which at 37.33 N is about 6 km east of that line (SRTM along
the same line, worked offline 2026-12-11: the main band 12.9-14.4 km for wavelengths of 12-18 km),
and the frame's cost: the survey's slowest frame and the plugin's.

--andes: the same over the Andes at 33 S, the glider air-started over the Argentine side 8 km past
the main crest at 6500 m MSL, flown east toward Mendoza with a west wind growing with height (30 kt
at 13000 ft, 60 kt at 18000 ft) and the air from X-Plane's weather: the survey's crest must be the
Andes' (over 4500 m), the wave must stand, and the lift along the crossing is printed.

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
from xp_gliding.engine import wave as wv  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
PEAK_MS = 3.0
KMH = 120.0
SECONDS = 330.0
SURVEY_S = 15.0
BAND_KM = (11.5, 16.0)
STEP_MS = 0.25
WATCH = ("wave/active", "wave/kind", "wave/strips", "wave/w_ms", "lift_ms", "roll_nm", "wave/wavelength_m",
         "wave/survey_left", "frame_us", "frame_us_max", "wave/survey_us_max")
TEST_J = ((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50))
STEEP = ((5000, 10), (13000, 30), (18000, 60))
ANDES_LAT, ANDES_LON = -33.0, -69.37  # 8 km east of the crest of the profile in tests/data at 33 S


def unpause(api):
    time.sleep(3.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)


def fly(api, frame, start, end, msl_m, wind_from, day, ground_m, from_weather):
    line = LineHold(start, end)
    lead = 600.0
    lat, lon = frame.to_latlon(start[0] - line.ue * lead, start[1] - line.un * lead)
    wx = weather(lat, lon, ground_m, wind=[(ft, kt, wind_from, 0.0) for ft, kt in day])
    air_start(api, msl_m + 30.0, KMH, line.course, lat, lon, wx)
    unpause(api)
    api.set(G + "thermals_enabled", 0)
    api.set(G + "wave_weather", 1 if from_weather else 0)
    api.set(G + "wave_terrain", 1)
    api.set(G + "wave_ms", PEAK_MS)
    api.set(G + "frame_us_max", 0.0)
    api.set(G + "wave/survey_us_max", 0.0)
    t0 = time.monotonic()
    rows = []
    state = {"next": 0.0, "surveyed": None}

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
        row["phi"] = api.get("sim/flightmodel/position/phi")
        if state.get("steady") is None and state["surveyed"] is not None and now - t0 > state["surveyed"] + 20.0:
            # the plugin's slowest frame from here on: past the air start's scenery loading
            api.set(G + "frame_us_max", 0.0)
            state["steady"] = now - t0
        if state["surveyed"] is None and row["wave/strips"] > 0:
            state["surveyed"] = now - t0
            state["crest"] = api.get(G + "wave/crest_msl_m")
            state["ref"] = api.get(G + "wave/ref_msl_m")
        rows.append(row)

    def past_end(v, p):
        return line.along_cross(p.east, p.north)[0] > line.length

    pilot = Pilot(api, frame)
    try:
        reason, _ = pilot.run(KMH, SECONDS, line, settle_s=10.0, min_agl=150.0, until=past_end,
                              on_step=on_step, quiet=True)
    except RuntimeError as error:  # out of the test pilot's envelope: the last samples say why
        reason = f"LOST: {error}"
        state["lost"] = True
        print(" t-   w plugin   lift   roll N.m   bank   AGL m", flush=True)
        for i, r in enumerate(rows[-24:]):
            print(f"{24 - i:3d}  {r['wave/w_ms']:+7.2f}  {r['lift_ms']:+6.2f}  {r['roll_nm']:+8.0f}  "
                  f"{r['phi']:+6.1f}  {r['agl']:6.0f}", flush=True)
    print(f"flight ended: {reason}; {len(rows)} samples", flush=True)
    return rows, state


def report(rows, state, position):
    """Common checks; returns (ok, rows with the wave in)."""
    ok = not state.get("lost")
    if state["surveyed"] is None:
        print("FAIL: the ground was never surveyed", flush=True)
        return False, []
    print(f"surveyed {state['surveyed']:.1f} s after the settings: crest {state['crest']:.0f} m, "
          f"reference {state['ref']:.0f} m", flush=True)
    ok &= state["surveyed"] <= SURVEY_S
    live = [r for r in rows if r["wave/strips"] > 0 and r["wave/active"]]
    if not live:
        print("FAIL: the wave never stood over the surveyed ground", flush=True)
        return False, []
    print(f"kind {int(live[0]['wave/kind'])}, wavelength {live[0]['wave/wavelength_m'] / 1000:.1f} km", flush=True)
    print(" x km   w plugin   lift   AGL m", flush=True)
    for r in live[::4]:
        print(f"{position(r) / 1000:6.2f}  {r['wave/w_ms']:+7.2f}  {r['lift_ms']:+6.2f}  {r['agl']:6.0f}", flush=True)
    worst_lift = max(abs(r["lift_ms"] - r["wave/w_ms"]) for r in live)
    good = worst_lift <= 0.05
    ok &= good
    step = max(abs(a["wave/w_ms"] - b["wave/w_ms"]) for a, b in zip(live, live[1:]))
    good = step <= STEP_MS
    ok &= good
    print(f"largest step between samples {step:.2f} m/s (limit {STEP_MS}) {'PASS' if good else 'FAIL'}", flush=True)
    print(f"lift applied is the wave's: {worst_lift:.3f} m/s (limit 0.05) {'PASS' if good else 'FAIL'}", flush=True)
    survey_ms = max(r["wave/survey_us_max"] for r in rows) / 1000.0
    frame_ms = rows[-1]["frame_us_max"] / 1000.0  # from 20 s after the survey (`fly`)
    good = survey_ms < 8.0
    ok &= good
    print(f"survey's slowest frame {survey_ms:.2f} ms, plugin's slowest frame from 20 s after it {frame_ms:.2f} ms "
          f"{'PASS' if good else 'FAIL'}", flush=True)
    return ok, live


def bishop(api):
    ridge = wv.SIERRA_BISHOP
    model = wv.Wave(ridge)
    b = math.radians(250.0)
    model.set_air_by_hand(-30.0 * wv.KT_TO_MS * math.sin(b), -30.0 * wv.KT_TO_MS * math.cos(b))
    mid = 0.5 * model.length_m

    def point(x):
        return (mid * model.axis_e + x * model.down_e, mid * model.axis_n + x * model.down_n)

    rows, state = fly(api, model.frame, point(2500.0), point(20000.0), 5000.0, 250.0, TEST_J,
                      ridge.ref_msl_m, False)

    def position(r):
        return model.position(r["lat"], r["lon"])[0]

    ok, live = report(rows, state, position)
    if not live:
        return False
    good = 3500.0 < state["crest"] < 4400.0 and 1000.0 < state["ref"] < 1600.0
    ok &= good
    print(f"crest and reference are the Sierra's and the valley's {'PASS' if good else 'FAIL'}", flush=True)
    peak = max(live, key=lambda r: r["wave/w_ms"])
    x = position(peak)
    good = BAND_KM[0] <= x / 1000.0 <= BAND_KM[1] and peak["wave/w_ms"] > 1.0
    ok &= good
    print(f"strongest lift {peak['wave/w_ms']:+.2f} m/s at {x / 1000:.2f} km past the crest line set by hand "
          f"(expected {BAND_KM[0]}-{BAND_KM[1]} km; that ridge's own first band: {0.5 * model.wavelength_m / 1000:.2f} km) "
          f"{'PASS' if good else 'FAIL'}", flush=True)
    return ok


def andes(api):
    frame = LocalFrame(ANDES_LAT, ANDES_LON)
    rows, state = fly(api, frame, (0.0, 0.0), (14000.0, 0.0), 6500.0, 270.0, STEEP, 2500.0, True)

    def position(r):
        return frame.to_enu(r["lat"], r["lon"])[0] + 8000.0

    ok, live = report(rows, state, position)
    if not live:
        return False
    good = state["crest"] > 4500.0
    ok &= good
    print(f"crest is the Andes' {'PASS' if good else 'FAIL'}", flush=True)
    best = max(r["wave/w_ms"] for r in live)
    good = best > 0.5
    ok &= good
    print(f"strongest lift on the crossing {best:+.2f} m/s {'PASS' if good else 'FAIL'}", flush=True)
    return ok


def main():
    api = XPlaneWebAPI(timeout=120.0)
    ok = andes(api) if "--andes" in sys.argv[1:] else bishop(api)
    print("PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
