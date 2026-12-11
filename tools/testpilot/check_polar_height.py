"""The still-air sink at height, against the HUD's polar (`adapter/vario.py`), and the pilot's oxygen.

Usage (X-Plane running with the XP-Gliding plugin):
    python tools/testpilot/check_polar_height.py [--asg29] [--legs 2700:120,5000:120]

Wave flying is high flying, and the HUD's netto read about 1.1 m/s low at 5000 m and 120 km/h IAS
in the ASK 21 with no wave (2026-12-10). Each leg air-starts the glider over Hobbs, NM, in calm,
clear air at the given height (m MSL) and IAS (km/h), lets it settle, and flies it wings level for
50 s. Its total-energy rate is fitted over the leg (height plus TAS^2 / 2g, a straight line through
the samples) and set against the polar's sink at that IAS and TAS, scaled by TAS / IAS as the HUD
does. With --wind, check_wave's wind blows, flown downwind as there. Our thermals are off and the wave is none. At each leg the oxygen datarefs are read too:
with "Oxygen for the pilot" on, the override is set and the felt altitude held at 8000 ft at most.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from airstart import ASK21, KHOB, PAYLOAD_KG, air_start, weather  # noqa: E402
from pilot import Pilot  # noqa: E402
from xp_gliding.adapter.vario import ASG29_B21, ASK21_LAMINAR, G  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

ASG29 = "Aircraft/Extra Aircraft/ASG29_B21/ASG29_B21.acf"
ASG29_PAYLOAD_KG = [90.0, 0, 0, 0, 0, 0, 0, 0, 0]
KT_TO_KMH = 1.852
FLY_S = 50.0


def unpause(api):
    time.sleep(3.0)
    if api.get("sim/time/paused"):  # 12.4.4: an API start can leave the main menu up
        api.command("sim/operation/toggle_main_menu")
        time.sleep(2.0)


def slope(ts, ys):
    n = len(ts)
    mt, my = sum(ts) / n, sum(ys) / n
    return sum((t - mt) * (y - my) for t, y in zip(ts, ys)) / sum((t - mt) ** 2 for t in ts)


def wave_wind():
    """check_wave.py's: test J's classic wave day, from 250 degrees, 26 kt at 11000 ft to 50 kt at 25000 ft."""
    return [(alt_ft, kt, 250.0, 0.0) for alt_ft, kt in ((5000, 10), (8000, 18), (11000, 26), (13000, 32),
                                                          (16000, 38), (20000, 44), (25000, 50))]


BISHOP = (37.30, -118.45, 1250.0)  # over the Owens Valley, 20 km east of the Sierra's crest


def leg(api, msl_m, kmh, aircraft, payload, polar, wind=False, heading=0.0, place=KHOB):
    wx = weather(place[0], place[1], place[2], wind=wave_wind() if wind else ())
    air_start(api, msl_m, kmh, heading, place[0], place[1], aircraft=aircraft, payload_kg=payload, wx=wx)
    unpause(api)
    api.set("xp_gliding/thermals_enabled", 0)
    api.set("xp_gliding/wave_ms", 0.0)
    rows = []

    def on_step(v, pilot):
        if pilot.flown < 15.0:
            return
        if rows and time.monotonic() - rows[-1]["wall"] < 0.5:
            return
        rows.append({"wall": time.monotonic(), "t": api.get("sim/time/total_running_time_sec"),
                     "msl": api.get("sim/flightmodel/position/elevation"),
                     "tas": api.get("sim/flightmodel/position/true_airspeed"),
                     "ias": api.get("sim/flightmodel/position/indicated_airspeed") * KT_TO_KMH,
                     "mass": api.get("sim/flightmodel/weight/m_total"),
                     "netto": api.get("xp_gliding/hud/netto_ms")})

    reason, _ = Pilot(api).run(kmh, FLY_S + 15.0, None, settle_s=10.0, min_agl=300.0, on_step=on_step, quiet=True)
    o2 = api.get("sim/operation/override/override_oxygen_system")
    felt = api.get("sim/cockpit2/oxygen/indicators/pilot_felt_altitude_ft")
    ts = [r["t"] for r in rows]
    te = slope(ts, [r["msl"] + r["tas"] ** 2 / (2.0 * G) for r in rows])
    n = len(rows)
    ias = sum(r["ias"] for r in rows) / n
    tas = sum(r["tas"] for r in rows) / n
    mass = sum(r["mass"] for r in rows) / n
    netto = sum(r["netto"] for r in rows[n // 3:]) / (n - n // 3)
    model = polar.sink(ias, tas, 0.0, mass)
    print(f"{msl_m:5.0f} m {kmh:4.0f} km/h ({reason}, {n} samples): IAS {ias:5.1f} km/h, TAS {tas * 3.6:5.1f} "
          f"km/h, {mass:.0f} kg; sink {-te:.2f} m/s, polar {model:.2f} (x{-te / model:.2f}); HUD netto "
          f"{netto:+.2f}; oxygen override {o2}, felt {felt:.0f} ft", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--asg29", action="store_true")
    parser.add_argument("--legs", default="2700:120,5000:120,5000:90")
    parser.add_argument("--wind", action="store_true", help="check_wave's wind, flown downwind (070)")
    parser.add_argument("--bishop", action="store_true", help="over the Owens Valley, not Hobbs")
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=60.0)
    aircraft, payload, polar = ((ASG29, ASG29_PAYLOAD_KG, ASG29_B21) if args.asg29
                                else (ASK21, PAYLOAD_KG, ASK21_LAMINAR))
    for item in args.legs.split(","):
        msl, kmh = (float(x) for x in item.split(":"))
        leg(api, msl, kmh, aircraft, payload, polar, args.wind, 70.0 if args.wind else 0.0,
            BISHOP if args.bishop else KHOB)
    return 0


if __name__ == "__main__":
    sys.exit(main())
