"""What the thermal streets (engine/streets.py) add to a frame, in X-Plane.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_streets_cost.py [--kt 20]
    python tools/testpilot/check_streets_cost.py --slowest on|off

One flight of about a minute and a half: the ASK 21 air-started 1000 m over the plain at Hobbs at 13:30,
in a wind of 20 kt from the west at every height, flown downwind at 100 km/h with the test pilot.
The streets go off and on in turns, OFF ON ON OFF, 20 s each, so that both see the same sky and the
same slow drifts of the machine; the first 6 s after each switch, when the sky is made again, are
left out.

--slowest flies as long with the streets on (or off, to compare) and lists the plugin's slow frames,
over 2.5 ms, with when they were. At 65 s, past the first minute in which a change of wind makes the
sky again, X-Plane's wind turns 90 degrees: the births to come are drawn again.

Prints the plugin's own frame time (`frame_us`, smoothed over about a second) and the slowest frame
(`frame_us_max`) of each turn. The HUD, the computers, the markers and the wave are off, the clouds on.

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

from airstart import KHOB, air_start, weather  # noqa: E402
from pilot import Pilot  # noqa: E402
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
R = "sim/weather/region/"
TURNS = (0, 1, 1, 0)
TURN_S, SKIP_S = 20.0, 6.0
WIND_AT_S, SLOWEST_S, SLOW_US = 65.0, 85.0, 2500.0
SETTINGS = {"hud_enabled": 0, "computer_enabled": 0, "markers_enabled": 0, "clouds_enabled": 1,
            "thermals_enabled": 1, "wave_ms": 0.0, "areas_enabled": 0, "wind_enabled": 1,
            "weather_base_enabled": 0, "sun_enabled": 1, "wstar_ms": 3.0, "zi_m": 2000.0, "seed": 1}


def costs(api, pilot):
    turns = [[] for _ in TURNS]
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
            api.set(G + "streets_enabled", TURNS[k])
        elif t - k * TURN_S < SKIP_S:
            pass
        elif not state["reset"]:
            state["reset"] = True
            api.set(G + "frame_us_max", 0.0)
        else:
            turns[k].append([api.get(name) for name in (
                G + "frame_us", G + "frame_us_max", G + "streets/strength", G + "streets/axis_deg",
                "sim/time/framerate_period", G + "clouds/count", G + "lift_ms")])

    reason, _ = pilot.run(100.0, TURN_S * len(TURNS), None, settle_s=0.0, min_agl=200.0, on_step=on_step,
                          quiet=True)
    print(f"flight ended: {reason}")
    print("streets  frame us  slowest us  strength  axis   fps  clouds  lift m/s")
    for on, rows in zip(TURNS, turns):
        if rows:
            print(f"{'on' if on else 'off':7s} {statistics.fmean(r[0] for r in rows):9.0f} {rows[-1][1]:11.0f} "
                  f"{rows[-1][2]:9.2f} {rows[-1][3]:5.0f} {1.0 / statistics.fmean(r[4] for r in rows):5.0f} "
                  f"{rows[-1][5]:7.0f}  {min(r[6] for r in rows):+.1f} to {max(r[6] for r in rows):+.1f}")
    means = [statistics.fmean(r[0] for on, rows in zip(TURNS, turns) if on == s for r in rows) for s in (0, 1)]
    print(f"the streets add {means[1] - means[0]:+.0f} us to a frame of {means[0]:.0f} us")


def slowest(api, pilot, on):
    api.set(G + "streets_enabled", on)
    slow = []
    state = {"t0": None, "next": 0.0, "wind": False}

    def on_step(v, _):
        now = time.monotonic()
        state["t0"] = state["t0"] or now
        t = now - state["t0"]
        if now < state["next"]:
            return
        state["next"] = now + 0.2
        us = api.get(G + "frame_us_max")
        api.set(G + "frame_us_max", 0.0)
        if us > SLOW_US:
            slow.append((t, us))
        if t >= WIND_AT_S and not state["wind"]:
            state["wind"] = True
            api.set(R + "wind_direction_degt", [0.0] * 13)
            api.set(R + "update_immediately", 1)

    reason, _ = pilot.run(100.0, SLOWEST_S, None, settle_s=0.0, min_agl=200.0, on_step=on_step, quiet=True)
    print(f"flight ended: {reason}; streets {'on' if on else 'off'}, wind turned at {WIND_AT_S:.0f} s, now from "
          f"{api.get('sim/weather/aircraft/wind_direction_degt')[0]:.0f}; streets of the births now: strength "
          f"{api.get(G + 'streets/strength'):.2f}, axis {api.get(G + 'streets/axis_deg'):.0f}")
    print(f"frames over {SLOW_US / 1000:.1f} ms: " + (", ".join(f"{us / 1000:.1f} at {t:.0f} s" for t, us in slow)
                                                     or "none"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--kt", type=float, default=20.0)
    parser.add_argument("--slowest", choices=("on", "off"))
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, ground = KHOB
    wind = [(ft, args.kt, 270.0, 0.0) for ft in (3000, 6000, 9000, 12000, 16000)]
    air_start(api, ground + 1000.0, 110.0, 90.0, lat, lon, weather(lat, lon, ground, wind=wind), hour=13.5)
    time.sleep(3.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)
    before = {name: api.get(G + name) for name in (*SETTINGS, "streets_enabled")}
    for name, value in SETTINGS.items():
        api.set(G + name, value)
    pilot = Pilot(api, LocalFrame(lat, lon))
    try:
        if args.slowest:
            slowest(api, pilot, int(args.slowest == "on"))
        else:
            costs(api, pilot)
    finally:
        for name, value in before.items():
            api.set(G + name, value)
        api.command("sim/operation/pause_on")


if __name__ == "__main__":
    main()
