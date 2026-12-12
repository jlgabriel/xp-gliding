"""Check in X-Plane that the mountain wave eases out and back in when the weather changes it.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_wave_air_change.py

The ASK 21 air-started in the first band of the wave over the Sierra Nevada at Bishop
(engine/wave.py, the air by hand), at 5000 m MSL, flown along the band. The weather is
check_wave.py's: test J's wind from 250 degrees, about 29 kt across the crest. After a steady
stretch the wind of X-Plane's region is cut to a third at every height (about 10 kt at the crest,
under the wave's 15 kt); X-Plane brings the wind at the glider to it gradually (about 1.7 kt each
5 s, 2026-12-12), so the check waits for the wave to stop, holds HOLD_S, puts the wind back and
waits for the wave to stand again.

Before, the plugin's lift went from about +2 m/s to nothing in one frame when its next read of the
wind (each 5 s) found it under 15 kt, and back the same way. Checks, about 10 times a second:
the wave stops and stands again (`wave/active`), and the wave's lift (`wave/w_ms`) and the lift
applied (`lift_ms`) change by no more than STEP_MS between samples while it does, going from the
band's lift to none and back over about the plugin's 5 s handover.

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
from check_wave import KMH, MSL_M, PEAK_MS, unpause, wind  # noqa: E402
from control import LineHold  # noqa: E402
from pilot import Pilot  # noqa: E402
from xp_gliding.engine import wave as wv  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
R = "sim/weather/region/"
CUT_AT_S, HOLD_S, SECONDS = 25.0, 10.0, 360.0
CUT = 1.0 / 3.0
STEP_MS = 0.25  # the most the lift may change between two samples (a tenth of a second or so)
WATCH = ("wave/active", "wave/across_ms", "wave/w_ms", "lift_ms", "wave/x_m")


def main():
    api = XPlaneWebAPI()
    ridge = wv.SIERRA_BISHOP
    model = wv.Wave(ridge)
    b = math.radians(250.0)
    model.set_wind(-30.0 * wv.KT_TO_MS * math.sin(b), -30.0 * wv.KT_TO_MS * math.cos(b))
    frame, mid, x = model.frame, 0.5 * model.length_m, model.band_x(0)

    def point(along):
        return (along * model.axis_e + x * model.down_e, along * model.axis_n + x * model.down_n)

    start, end = point(mid - 6000.0), point(mid + 6000.0)
    line = LineHold(start, end)
    lat, lon = frame.to_latlon(start[0] - line.ue * 600.0, start[1] - line.un * 600.0)
    air_start(api, MSL_M + 30.0, KMH, line.course, lat, lon, weather(lat, lon, ridge.ref_msl_m, wind=wind()))
    unpause(api)
    api.set(G + "thermals_enabled", 0)
    api.set(G + "wave_weather", 0)
    api.set(G + "wave_terrain", 0)
    api.set(G + "wave_ms", PEAK_MS)
    rows = []
    state = {"t0": None, "speeds": None, "phase": "before", "next": 0.0, "since": None, "done": False}

    def set_wind(scale):
        api.set(R + "wind_speed_msc", [v * scale for v in state["speeds"]])
        api.set(R + "update_immediately", 1)

    def on_step(v, pilot):
        now = time.monotonic()
        if now < state["next"]:
            return
        state["next"] = now + 0.1
        if state["t0"] is None:
            state["t0"] = now
            state["speeds"] = list(api.get(R + "wind_speed_msc"))
        t = now - state["t0"]
        if state["phase"] == "before" and t >= CUT_AT_S:
            set_wind(CUT)
            state["phase"] = "cut"
            print(f"{t:5.1f} s: the region's wind cut to a third", flush=True)
        row = {name: api.get(G + name) for name in WATCH}
        row["t"], row["phase"] = t, state["phase"]
        rows.append(row)
        wanted = {"cut": 0, "back": 1}.get(state["phase"])
        if wanted is None:
            return
        if bool(row["wave/active"]) == bool(wanted) and (wanted == 0 or row["wave/w_ms"] > 1.0):
            if state["since"] is None:
                state["since"] = t
                print(f"{t:5.1f} s: the wave {'stopped' if wanted == 0 else 'stands again'}", flush=True)
            elif t - state["since"] >= HOLD_S:
                state["since"] = None
                if state["phase"] == "cut":
                    set_wind(1.0)
                    state["phase"] = "back"
                    print(f"{t:5.1f} s: the region's wind put back", flush=True)
                else:
                    state["done"] = True

    pilot = Pilot(api, frame)
    reason, _ = pilot.run(KMH, SECONDS, line, settle_s=10.0, min_agl=150.0, on_step=on_step, quiet=True,
                          until=lambda v, p: state["done"])
    if state["speeds"] is not None:
        set_wind(1.0)
    print(f"flight ended: {reason}; {len(rows)} samples", flush=True)
    print("   t s  phase   active  across kt   w_ms   lift", flush=True)
    for r in rows[::10]:
        print(f"{r['t']:6.1f}  {r['phase']:6}  {r['wave/active']:4.0f}  {r['wave/across_ms'] / wv.KT_TO_MS:8.1f}  "
              f"{r['wave/w_ms']:+6.2f}  {r['lift_ms']:+6.2f}", flush=True)
    ok = True

    def check(label, good, detail):
        nonlocal ok
        ok &= good
        print(f"{label}: {detail} {'PASS' if good else 'FAIL'}", flush=True)

    before = [r for r in rows if r["phase"] == "before" and r["t"] > 15.0]
    check("the wave stands in the band before", bool(before) and min(r["wave/w_ms"] for r in before) > 1.0,
          f"{min((r['wave/w_ms'] for r in before), default=0.0):+.2f} m/s at least")
    cut = [r for r in rows if r["phase"] == "cut"]
    stopped = next((r for r in cut if not r["wave/active"]), None)
    check("the wave stops under 15 kt", stopped is not None,
          f"at {stopped['t']:.1f} s, {stopped['wave/across_ms'] / wv.KT_TO_MS:.1f} kt" if stopped else "never")
    check("and is gone before the wind comes back", bool(cut) and abs(cut[-1]["wave/w_ms"]) < 0.01,
          f"{cut[-1]['wave/w_ms']:+.3f} m/s" if cut else "no samples")
    back = [r for r in rows if r["phase"] == "back"]
    check("it stands again", bool(back) and back[-1]["wave/active"] and back[-1]["wave/w_ms"] > 1.0,
          f"{back[-1]['wave/w_ms']:+.2f} m/s at the end" if back else "no samples")
    for name in ("wave/w_ms", "lift_ms"):
        steps = [(abs(b[name] - a[name]), b["t"]) for a, b in zip(rows, rows[1:]) if a["t"] > 15.0]
        worst, at = max(steps, default=(0.0, 0.0))
        check(f"{name} between samples", worst <= STEP_MS, f"at most {worst:.3f} m/s (at {at:.1f} s, limit {STEP_MS})")
    for label, phase in (("eased out over", cut), ("eased in over", back)):
        moving = [r["t"] for a, r in zip(phase, phase[1:]) if abs(r["wave/w_ms"] - a["wave/w_ms"]) > 0.02]
        span = moving[-1] - moving[0] if len(moving) > 1 else 0.0
        check(label, 3.0 <= span <= 8.0, f"{span:.1f} s (the handover is {wv.AIR_HANDOVER_S:.0f} s)")
    print("PASS" if ok else "FAIL", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
