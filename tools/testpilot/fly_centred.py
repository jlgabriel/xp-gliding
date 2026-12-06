"""Can a glider climb in X-Plane's sky's thermals when centred? Flown by the test pilot.

Usage (X-Plane running, xp-gliding installed):
    python tools/testpilot/fly_centred.py [--aircraft asg29|ask21] [--kmh 96] [--bank 40]
                                          [--agl 600] [--minutes 4] [--offset 0]

Juan Luis's flight of 2026-12-06 (ASG29 at 549 kg, Hobbs, cumulus Scattered 7500-10000 ft MSL,
5 kt from the north, 400 ft/min, X-Plane's sky medium, 13:00): he held height for six minutes at
150-250 m from a 3.7 m/s core and never climbed. This starts the glider in the same weather and
mass at --agl, flies to the nearest thermal (`xp_gliding/nearest/*`, the plugin's) and circles
it at --kmh and --bank, the orbit's centre the core's place, followed as it drifts, plus
--offset m to the side (to fly his off-centre circle). Prints climb and lift once a circle.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pilot as pl  # noqa: E402
from airstart import KHOB, air_start, weather  # noqa: E402
from control import Gains, OrbitHold  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

FT = 0.3048
AIRCRAFT = {"asg29": "Aircraft/Extra Aircraft/ASG29_B21/ASG29_B21.acf",
            "ask21": "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"}
NEAR_D, NEAR_B, NEAR_CORE = ("xp_gliding/nearest/distance_m", "xp_gliding/nearest/bearing_deg",
                             "xp_gliding/nearest/core_ms")
LIFT = "xp_gliding/lift_ms"
MASS = "sim/flightmodel/weight/m_total"
WATER = "sim/flightmodel/weight/m_jettison"  # the ASG29's ballast (b21_ballast.lua)


class Centred:
    """Fly to the nearest core, then orbit it, its place followed each sample."""

    def __init__(self, bank_deg, offset_m):
        self.bank_deg, self.offset_m = bank_deg, offset_m
        self.orbit = None
        self.ce = self.cn = None
        self.samples = []  # (flown, agl, vs, lift, dist to core)
        self.circle_start = None
        self.heading_turned = 0.0
        self.last_track = None

    def on_step(self, v, p):
        d, b = v[NEAR_D], v[NEAR_B]
        if d is None or d < 0:
            return
        ce = p.east + d * math.sin(math.radians(b))
        cn = p.north + d * math.cos(math.radians(b))
        if self.ce is None:
            self.ce, self.cn = ce, cn
        else:  # the core's place, smoothed: the plugin says it a few times a second
            self.ce += 0.2 * (ce - self.ce)
            self.cn += 0.2 * (cn - self.cn)
        tas = v[pl.TAS]
        radius = tas * tas / (9.80665 * math.tan(math.radians(self.bank_deg)))
        if self.orbit is None:
            self.orbit = OrbitHold((self.ce, self.cn), radius, tas, direction=-1, max_trim=8.0,
                                   max_bank=25.0)
            p.guidance = self.orbit
            print(f"  {p.flown:5.0f}s to the core {d:.0f} m away, core {v[NEAR_CORE]:.2f} m/s; "
                  f"orbit radius {radius:.0f} m", flush=True)
        # the centre, moved to the side by --offset (towards the east, for his off-centre circle)
        self.orbit.ce, self.orbit.cn = self.ce + self.offset_m, self.cn
        in_orbit = abs(self.orbit.distance(p.east, p.north) - radius) < 0.5 * radius
        if in_orbit:
            self.samples.append((p.flown, v[pl.AGL], v[pl.VS], v[LIFT], d))
            if self.last_track is not None:
                self.heading_turned += (pl.track_deg(v) - self.last_track + 180.0) % 360.0 - 180.0
            if self.circle_start is None:
                self.circle_start = len(self.samples) - 1
            if abs(self.heading_turned) >= 360.0:
                self.report(v)
                self.heading_turned = 0.0
                self.circle_start = len(self.samples)
        self.last_track = pl.track_deg(v)

    def report(self, v):
        s = self.samples[self.circle_start:]
        if len(s) < 5:
            return
        t0, z0 = s[0][0], s[0][1]
        t1, z1 = s[-1][0], s[-1][1]
        lift = sum(x[3] for x in s) / len(s)
        dmin, dmax = min(x[4] for x in s), max(x[4] for x in s)
        print(f"  circle at {t1:5.0f}s: {t1 - t0:4.0f} s, AGL {z0:4.0f} -> {z1:4.0f} m, "
              f"climb {(z1 - z0) / (t1 - t0):+.2f} m/s, lift at glider {lift:.2f} m/s, "
              f"core {v[NEAR_CORE]:.2f} m/s, from core {dmin:.0f}-{dmax:.0f} m", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--aircraft", choices=sorted(AIRCRAFT), default="asg29")
    parser.add_argument("--mass", type=float, default=549.0)
    parser.add_argument("--kmh", type=float, default=96.0)  # 52 kt
    parser.add_argument("--bank", type=float, default=40.0)
    parser.add_argument("--agl", type=float, default=600.0)
    parser.add_argument("--minutes", type=float, default=4.0)
    parser.add_argument("--offset", type=float, default=0.0)
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    wx = weather(lat, lon, elev, wind=((3929.0, 5.0, 0.0, 0.0),),
                 clouds=(("cumulus", 0.37, 7500.0, 10000.0),), thermal_fpm=400.0)
    air_start(api, elev + args.agl, args.kmh, 0.0, lat, lon, wx=wx, hour=13.0, thermal_ms=None,
              settle_s=10.0, aircraft=AIRCRAFT[args.aircraft], payload_kg=[90.0] + [0] * 8)
    api.command("sim/operation/pause_on")
    m = api.get(MASS)
    api.set(WATER, max(0.0, api.get(WATER) + args.mass - m))
    time.sleep(1.0)
    print(f"{args.aircraft}: mass {m:.0f} -> {api.get(MASS):.0f} kg, water {api.get(WATER):.0f} kg", flush=True)
    api.set("xp_gliding/xpsky_level", 2)
    api.command("sim/operation/pause_off")
    pl.WATCHED = pl.WATCHED + (NEAR_D, NEAR_B, NEAR_CORE, LIFT)
    p = pl.Pilot(api)
    mission = Centred(args.bank, args.offset)
    reason, _ = p.run(args.kmh, args.minutes * 60.0, guidance=None, settle_s=0.0, min_agl=120.0,
                      bank_limit=60.0, on_step=mission.on_step,
                      gains=Gains(roll_limit=1.0, kphi=0.04, kp=0.03))  # full aileron: 18 m of span
    api.command("sim/operation/pause_on")
    s = mission.samples
    if s:
        t = s[-1][0] - s[0][0]
        print(f"{reason}; circling {t:.0f} s, AGL {s[0][1]:.0f} -> {s[-1][1]:.0f} m, "
              f"mean climb {(s[-1][1] - s[0][1]) / max(t, 1.0):+.2f} m/s", flush=True)


if __name__ == "__main__":
    main()
