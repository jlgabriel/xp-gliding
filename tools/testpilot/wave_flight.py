"""Set up a mountain-wave hand flight in X-Plane, paused and ready.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/wave_flight.py andes --before
    python tools/testpilot/wave_flight.py andes --in-band --asg29
    python tools/testpilot/wave_flight.py andes --at -32.939 -69.334 6981 339 --kt 41 --asg29
    python tools/testpilot/wave_flight.py bishop --before --probe

Replaces the current flight with an air start on a preset wave day: its place, X-Plane's custom
weather (the wind layers) and the plugin's settings (thermals off, the wave at 3 m/s, "Wave over any
terrain" on, the markers on). The glider starts at the indicated airspeed asked for (--kt) along its
heading through the air, X-Plane's wind added. The sim then runs only as long as the plugin needs to
probe the ground and ease the wave in (about 5 s), with the test pilot holding that speed, wings
level; the wave found is printed and the sim is paused for the pilot. In those seconds the glider
drifts some 150-200 m downwind: to put a pilot back on an exact spot, start that far upwind. The
wave there may differ a little from an earlier flight's, since the plugin probes the ground around
where it starts. Oxygen is left off, as at every new flight: the pilot turns it on.

Presets:
  andes   33 S, lee of the main range toward Mendoza; wind from 270 growing from 10 kt at 5000 ft
          to 80 kt at 33000 ft; the air from X-Plane's weather. Seen in X-Plane 12.4.4 on
          2026-12-12: trapped wave, wavelength 18.2 km, 42 kt across a 5731 m crest over a 1711 m
          reference; the main band at 6000 m between 69.345 W and 69.30 W, +3.4 to +3.7 m/s.
  bishop  the Sierra Nevada at Bishop with test J's wind from 250 (10 kt at 5000 ft to 50 kt at
          25000 ft), the air by hand; the main band 12.9-14.4 km past the crest line set by hand
          (check_wave_terrain.py).

Where: --before starts upwind of the main band, flying toward it (the pilot finds it); --in-band
starts in the main band, nose into wind; --at LAT LON MSL HDG starts anywhere. --probe flies the crossing
downwind with the test pilot instead and prints the wave along it, to find the band for a new
preset (it ends unpaused, with the controls handed back).

Aircraft: the Laminar ASK 21 (default) or, with --asg29, the B21 ASG29 port (one 90 kg pilot,
399 kg in all).

Setup and measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import ASK21, PAYLOAD_KG, air_start, set_airspeed, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

G = "xp_gliding/"
FT = 0.3048
KT_TO_KMH = 1.852
ASG29 = ("Aircraft/Extra Aircraft/ASG29_B21/ASG29_B21.acf", [90.0, 0, 0, 0, 0, 0, 0, 0, 0])
SETTLE_S = 15.0  # paused after the flight loads, as airstart.py does
EASE_S = 5.0  # unpaused after the start: the ground survey (about a second) and the wave eased in
SHOW = ("wave/active", "wave/kind", "wave/wavelength_m", "wave/w_ms", "wave/marks", "wave/crest_msl_m",
        "wave/ref_msl_m", "wave/across_ms")

# Starts are (lat, lon, m MSL, true heading).
PRESETS = {
    "andes": {
        "wind_from": 270.0,
        "wind": ((5000, 10), (13000, 25), (18000, 40), (25000, 60), (33000, 80)),  # ft MSL, kt
        "ground_m": 1600.0,  # the weather definition's elevation
        "settings": {"wave_terrain": 1, "wave_weather": 1, "wave_ms": 3.0, "thermals_enabled": 0,
                     "markers_enabled": 1},
        "before": (-33.0, -69.40, 6700.0, 90.0),
        "in_band": (-33.0, -69.325, 6000.0, 270.0),
        "day_of_year": 345, "hour": 13.0,  # 12 December
    },
    "bishop": {
        "wind_from": 250.0,
        "wind": ((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50)),
        "ground_m": 1250.0,
        "settings": {"wave_terrain": 1, "wave_weather": 0, "wave_ms": 3.0, "thermals_enabled": 0,
                     "markers_enabled": 1},
        # Halfway along engine/wave.py's SIERRA_BISHOP, 7 km and 13.5 km past its crest line along
        # the downwind direction (069.5 degrees).
        "before": (37.3471, -118.6512, 14000.0 * FT, 70.0),
        "in_band": (37.3676, -118.5827, 14000.0 * FT, 250.0),
        "day_of_year": 345, "hour": 13.0,
    },
}


def tas_kmh(ias_kt, msl_m):
    """True airspeed (km/h) for an indicated airspeed at a height, in the ISA troposphere: the air
    start's speed is true, the pilot's is indicated."""
    density_ratio = (1.0 - 2.25577e-5 * msl_m) ** 4.2559
    return ias_kt * KT_TO_KMH / math.sqrt(density_ratio)


def show_wave(api):
    v = {k: api.get(G + k) for k in SHOW}
    kind = {0: "none", 1: "trapped in bands", 2: "going up over the ridge"}.get(int(v["wave/kind"]), "?")
    print(f"wave {'active' if v['wave/active'] else 'NOT active'}: {kind}, wavelength "
          f"{v['wave/wavelength_m'] / 1000:.1f} km, crest {v['wave/crest_msl_m']:.0f} m over "
          f"{v['wave/ref_msl_m']:.0f} m, {v['wave/across_ms'] * 3.6 / KT_TO_KMH:.0f} kt across; "
          f"here {v['wave/w_ms']:+.2f} m/s; band marks {v['wave/marks']:.0f}", flush=True)


def start(api, preset, at, ias_kt, asg29, hour):
    lat, lon, msl, heading = at
    wx = weather(lat, lon, preset["ground_m"], wind=[(ft, kt, preset["wind_from"], 0.0) for ft, kt in preset["wind"]])
    aircraft, payload = ASG29 if asg29 else (ASK21, PAYLOAD_KG)
    tas_ms = tas_kmh(ias_kt, msl) / 3.6
    air_start(api, msl, tas_ms * 3.6, heading, lat, lon, wx, hour=hour, day_of_year=preset["day_of_year"],
              aircraft=aircraft, payload_kg=payload, settle_s=0.0)
    api.command("sim/operation/pause_on")
    time.sleep(SETTLE_S)  # scenery and plugins finish loading
    for name, value in preset["settings"].items():
        api.set(G + name, value)
    set_airspeed(api, tas_ms, heading)  # again, paused, once the wind at the glider has settled
    api.command("sim/operation/pause_off")
    time.sleep(1.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(1.0)


def probe(api, at, seconds):
    """Fly downwind from the start along its heading with the test pilot, printing the wave."""
    from control import LineHold
    from pilot import Pilot
    from xp_gliding.engine.geo import LocalFrame

    lat, lon, _, heading = at
    frame = LocalFrame(lat, lon)
    h = math.radians(heading)
    line = LineHold((0.0, 0.0), (40000.0 * math.sin(h), 40000.0 * math.cos(h)))
    state = {"next": 0.0}
    print("    lat      lon    MSL   AGL  kind left      w   lift  lambda km  marks", flush=True)

    def on_step(v, pilot):
        now = time.monotonic()
        if now < state["next"]:
            return
        state["next"] = now + 1.0
        r = {k: api.get(G + k) for k in ("wave/kind", "wave/survey_left", "wave/w_ms", "lift_ms",
                                          "wave/wavelength_m", "wave/marks")}
        print(f"{api.get('sim/flightmodel/position/latitude'):8.4f} {api.get('sim/flightmodel/position/longitude'):9.4f} "
              f"{api.get('sim/flightmodel/position/elevation'):6.0f} {api.get('sim/flightmodel/position/y_agl'):5.0f}  "
              f"{r['wave/kind']:3.0f} {r['wave/survey_left']:4.0f} {r['wave/w_ms']:+6.2f} {r['lift_ms']:+6.2f}  "
              f"{r['wave/wavelength_m'] / 1000:9.1f}  {r['wave/marks']:5.0f}", flush=True)

    reason, _ = Pilot(api, frame).run(110.0, seconds, line, settle_s=5.0, min_agl=300.0, on_step=on_step, quiet=True)
    print("probe ended:", reason, flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Set up a mountain-wave hand flight in X-Plane, paused and ready.")
    parser.add_argument("preset", choices=sorted(PRESETS), help="wave day: place, weather and plugin settings")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--before", action="store_true", help="upwind of the main band, flying toward it (default)")
    where.add_argument("--in-band", action="store_true", help="in the main band, nose into wind")
    where.add_argument("--at", nargs=4, type=float, metavar=("LAT", "LON", "MSL", "HDG"),
                       help="explicit start: degrees, m MSL, true heading")
    parser.add_argument("--asg29", action="store_true", help="the B21 ASG29 instead of the ASK 21")
    parser.add_argument("--kt", type=float, default=45.0, help="indicated airspeed at the start (kt, default 45)")
    parser.add_argument("--hour", type=float, help="local time (default the preset's, 13.0)")
    parser.add_argument("--probe", action="store_true", help="fly the crossing with the test pilot and print the wave")
    parser.add_argument("--seconds", type=float, default=240.0, help="probe length (s, default 240)")
    args = parser.parse_args(argv)

    preset = PRESETS[args.preset]
    at = tuple(args.at) if args.at else preset["in_band" if args.in_band else "before"]
    api = XPlaneWebAPI(timeout=60.0)
    start(api, preset, at, args.kt, args.asg29, preset["hour"] if args.hour is None else args.hour)
    if args.probe:
        probe(api, at, args.seconds)
        return 0
    from pilot import Pilot
    try:
        Pilot(api).run(args.kt * KT_TO_KMH, EASE_S, None, min_agl=100.0, quiet=True)
    finally:
        api.command("sim/operation/pause_on")
    time.sleep(0.5)
    show_wave(api)
    ias = api.get("sim/flightmodel/position/indicated_airspeed")
    print(f"paused at {api.get('sim/flightmodel/position/latitude'):.4f} "
          f"{api.get('sim/flightmodel/position/longitude'):.4f}, "
          f"{api.get('sim/flightmodel/position/elevation'):.0f} m MSL, heading "
          f"{api.get('sim/flightmodel/position/psi'):.0f}, {ias:.0f} kt IAS "
          f"({ias * KT_TO_KMH:.0f} km/h); oxygen {'on' if api.get(G + 'oxygen_enabled') else 'off'}. "
          f"Press P to fly.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
