"""What the sunny slopes (engine/slopes.py) add to a frame, in X-Plane.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_slopes.py [--kt 4] [--hour 11]

One flight of about a minute and a half: the ASK 21 air-started 1500 m over the hills east of Santiago
on 22 December, a blue day with zi 3000 m, flown north at 100 km/h with the test pilot. The slopes go off
and on in turns, OFF ON ON OFF, 20 s each, so that both see the same sky and the same slow drifts of the
machine; the first 6 s after each switch, when the sky is made again, are told apart.

Prints the plugin's own frame time (`frame_us`, smoothed over about a second), the slowest frame
(`frame_us_max`) of each turn and of each switch, and the slowest reading of the ground.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import air_start, weather  # noqa: E402
from pilot import Pilot  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
HILLS = (-33.45, -70.42, 1500.0)  # lat, lon, about the ground's height (m)
DAY_OF_YEAR = 355
TURNS = (0, 1, 1, 0)
TURN_S, SKIP_S = 20.0, 6.0
SETTINGS = {"hud_enabled": 0, "computer_enabled": 0, "markers_enabled": 0, "blue_day": 1, "thermals_enabled": 1,
            "wave_ms": 0.0, "areas_enabled": 0, "wind_enabled": 1, "weather_base_enabled": 0, "sun_enabled": 1,
            "streets_enabled": 1, "wstar_ms": 3.0, "zi_m": 3000.0, "seed": 1}


def start(api, kt, hour, lat=HILLS[0], lon=HILLS[1], msl_m=HILLS[2] + 1500.0, heading=0.0, kmh=110.0, settle_s=3.0):
    """The ASK 21 in the air over the hills, the wind from the west at every height."""
    wind = [(ft, kt, 270.0, 0.0) for ft in (3000, 6000, 9000, 12000, 16000)]
    air_start(api, msl_m, kmh, heading, lat, lon, weather(lat, lon, HILLS[2], wind=wind), hour=hour,
              day_of_year=DAY_OF_YEAR, settle_s=settle_s)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(1.0)


def costs(api):
    turns, switches = [[] for _ in TURNS], []
    state = {"t0": None, "turn": -1, "reset": False, "next": 0.0}

    def on_step(v, _):
        now = time.monotonic()
        state["t0"] = state["t0"] or now
        t = now - state["t0"]
        k = int(t // TURN_S)
        if now < state["next"] or k >= len(TURNS):
            return
        state["next"] = now + 0.25
        if k != state["turn"]:
            state["turn"], state["reset"] = k, False
            api.set(G + "frame_us_max", 0.0)
            api.set(G + "slopes/ground_us_max", 0.0)
            api.set(G + "slopes_enabled", TURNS[k])
        elif t - k * TURN_S < SKIP_S:
            pass
        elif not state["reset"]:
            state["reset"] = True
            switches.append((api.get(G + "frame_us_max"), api.get(G + "slopes/ground_us_max")))
            api.set(G + "frame_us_max", 0.0)
        else:
            turns[k].append([api.get(name) for name in (
                G + "frame_us", G + "frame_us_max", G + "slopes/alive", G + "slopes/ground_left",
                "sim/time/framerate_period", G + "lift_ms")])

    reason, _ = Pilot(api, LocalFrame(*HILLS[:2])).run(100.0, TURN_S * len(TURNS), None, settle_s=0.0, min_agl=200.0,
                                                       on_step=on_step, quiet=True)
    print(f"flight ended: {reason}")
    print("slopes  frame us  slowest us  at the switch  ground us  alive  left   fps  lift m/s")
    for on, rows, (switch, ground) in zip(TURNS, turns, switches):
        if rows:
            print(f"{'on' if on else 'off':6s} {statistics.fmean(r[0] for r in rows):9.0f} {rows[-1][1]:11.0f} {switch:14.0f} "
                  f"{ground:10.0f} {rows[-1][2]:6.0f} {rows[-1][3]:5.0f} {1.0 / statistics.fmean(r[4] for r in rows):5.0f}  "
                  f"{min(r[5] for r in rows):+.1f} to {max(r[5] for r in rows):+.1f}")
    means = [statistics.fmean(r[0] for on, rows in zip(TURNS, turns) if on == s for r in rows) for s in (0, 1)]
    print(f"the slopes add {means[1] - means[0]:+.0f} us to a frame of {means[0]:.0f} us; ground that never answered: "
          f"{api.get(G + 'slopes/ground_missed')} points")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--kt", type=float, default=4.0)
    parser.add_argument("--hour", type=float, default=11.0)
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=240.0)
    start(api, args.kt, args.hour)
    before = {name: api.get(G + name) for name in (*SETTINGS, "slopes_enabled")}
    try:
        for name, value in SETTINGS.items():
            api.set(G + name, value)
        costs(api)
    finally:
        for name, value in before.items():
            api.set(G + name, value)
        api.command("sim/operation/pause_on")


if __name__ == "__main__":
    main()
