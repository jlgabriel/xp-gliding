"""Can the ASG29 climb in each strength class of thermal? Flown by the test pilot.

Usage (X-Plane running, xp-gliding installed):
    python tools/testpilot/fly_colours.py circle [--bank 40] [--kmh 93] [--seconds 60]
    python tools/testpilot/fly_colours.py climb --colour yellow [--sky default] [--agl 600]
                                          [--bank 40] [--kmh 93] [--minutes 3] [--offset 0]

The training markers colour a thermal by the lift at its core at the glider's height
(`engine/markers.STRENGTH_LIMITS_MS`): white under 2 m/s, yellow 2-3, orange 3-4, red above 4.

circle: still air (the plugin's `debug/uniform_ms` at a hair above 0), a steady bank (0: level) and
speed, to tune the bank hold on a glider with 18 m of span and read its circling sink.

climb: a normal flight (our own clouds), calm, the ASG29 at 549 kg over Hobbs at 13:00. The
plugin writes the thermals within 15 km (`debug/write_thermals`); the nearest one whose core at
--agl is in --colour's class is picked, the glider is started 300 m from it at --agl, flies to it
and circles its core (its place from the thermal's position, followed by `nearest/*` once it is
the nearest) at --kmh and --bank, plus --offset m to the side. Prints climb and lift once a
circle. --sky picks the width (`engine/field.SKIES`: default 1.0, medium_carriers 1.5,
wide_carriers 2.0 for the thermals that carry a cloud).

The kind of flight is set to normal for the test (`xpsky_level` 0) and put back at the end.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pilot as pl  # noqa: E402
from airstart import KHOB, air_start, weather  # noqa: E402
from control import Circle, Gains, OrbitHold  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from xp_gliding.engine.geo import LocalFrame  # noqa: E402
from xp_gliding.engine.field import SKY_NAMES  # noqa: E402

ASG29 = "Aircraft/Extra Aircraft/ASG29_B21/ASG29_B21.acf"
P = "xp_gliding/"
NEAR_D, NEAR_B, NEAR_CORE = P + "nearest/distance_m", P + "nearest/bearing_deg", P + "nearest/core_ms"
LIFT = P + "lift_ms"
NETTO = P + "hud/netto_ms"  # the HUD's netto (the HUD must be on)
MASS = "sim/flightmodel/weight/m_total"
WATER = "sim/flightmodel/weight/m_jettison"  # the ASG29's ballast (b21_ballast.lua)
DRY_KG = 399.0  # the ASG29 with its 90 kg pilot, no water (m_total in flight)
TRIM = "sim/cockpit2/controls/elevator_trim"
FLAP_HANDLE = "sim/cockpit2/controls/flap_ratio"
# The ASG29's handle: 1, 2, 3, 4/A, 5T, 6T, L = 0, 1/6 ... 1 (B21's detents); 5T to circle.
FLAPS = {"1": 0.0, "2": 1 / 6, "3": 2 / 6, "4/A": 3 / 6, "5T": 4 / 6, "6T": 5 / 6}
OUT = r"D:\Laminar\XP12-Last-Release\X-Plane 12\Output\xp-gliding"
CLASSES = {"white": (0.0, 2.0), "yellow": (2.0, 3.0), "orange": (3.0, 4.0), "red": (4.0, 99.0)}


def gains(args):
    return Gains(pitch_limit=1.0, roll_limit=args.roll_limit, kphi=args.kphi, kp=args.kp, kphi_i=args.kphi_i,
                 phi_i_window=args.phi_window)


def start(api, agl, kmh, heading, lat, lon, mass, flap="5T", trim=1.0):
    """Air start: ASG29 at `mass`, calm and clear, 13:00 on 2 November, normal flight."""
    elev = KHOB[2]
    wx = weather(lat, lon, elev, clouds=(), thermal_fpm=0.0)
    air_start(api, elev + agl, kmh, heading, lat, lon, wx=wx, hour=13.0, thermal_ms=None,
              settle_s=10.0, aircraft=ASG29, payload_kg=[90.0] + [0] * 8)
    api.command("sim/operation/pause_on")
    api.set(WATER, max(0.0, mass - DRY_KG))
    api.set(FLAP_HANDLE, FLAPS[flap])
    api.set(TRIM, trim)  # nose up: 5T and a steep circle need more elevator than the stick has
    time.sleep(1.0)
    print(f"ASG29: water {api.get(WATER):.0f} kg, flap {flap}, trim {api.get(TRIM):+.2f}", flush=True)


def normal_flight(api, args):
    """Start once so the plugin's datarefs exist (the web API knows them only after a flight
    loads), then make it a normal flight; returns the kind of flight to put back."""
    start(api, args.agl, args.kmh, 0.0, KHOB[0], KHOB[1], args.mass, args.flap, args.trim)
    level = int(api.get(P + "xpsky_level"))
    api.set(P + "xpsky_level", 0)
    return level


def run_circle(api, args):
    level = normal_flight(api, args)
    try:
        api.set(P + "debug/uniform_ms", 1e-4)
        api.command("sim/operation/pause_off")
        pl.WATCHED = pl.WATCHED + (NETTO,)
        p = pl.Pilot(api)
        rows = []

        def on_step(v, pilot):
            if pilot.flown > args.settle:
                rows.append((v[pl.PHI], v[pl.IAS] * pl.KT_TO_KMH, v[pl.VS], v[pl.TE] * 0.00508,
                             v[NETTO]))

        reason, _ = p.run(args.kmh, args.seconds, guidance=Circle(-args.bank), settle_s=0.0,
                          min_agl=150.0, bank_limit=args.bank + 25.0, on_step=on_step,
                          gains=gains(args))
        api.command("sim/operation/pause_on")
        if rows:
            n = len(rows)
            phi = [abs(r[0]) for r in rows]
            ias = [r[1] for r in rows]
            print(f"{reason}: after {args.settle:.0f} s, {n} samples: bank {sum(phi) / n:.1f} "
                  f"({min(phi):.1f}-{max(phi):.1f}), IAS {sum(ias) / n:.1f} ({min(ias):.1f}-{max(ias):.1f}) km/h, "
                  f"vs {sum(r[2] for r in rows) / n:+.2f} m/s, TE {sum(r[3] for r in rows) / n:+.2f} m/s, "
                  f"netto {sum(r[4] for r in rows) / n:+.2f} ({min(r[4] for r in rows):+.2f}.."
                  f"{max(r[4] for r in rows):+.2f}) m/s, "
                  f"roll trim {p.ctrl.roll_trim:+.3f}", flush=True)
    finally:
        api.set(P + "debug/uniform_ms", 0.0)
        api.set(P + "xpsky_level", level)


def pick(api, colour, agl, sky_index):
    """Write the thermals around KHOB and pick the nearest whose core at `agl` is of `colour`."""
    lo, hi = CLASSES[colour]
    path = os.path.join(OUT, "thermals.json")
    before = os.path.getmtime(path) if os.path.exists(path) else 0.0
    api.command(P + "debug/write_thermals")
    for _ in range(50):
        time.sleep(0.1)
        if os.path.exists(path) and os.path.getmtime(path) > before:
            break
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data


class Climb:
    """Fly to the thermal's core, then orbit it, its place followed each sample."""

    def __init__(self, frame, core_en, bank_deg, offset_m, kmh, follow=False):
        self.kmh = kmh
        self.frame = frame
        self.follow = follow
        self.max_trim = 10.0  # in calm air the core stays where it was written
        self.ce, self.cn = core_en
        self.bank_deg, self.offset_m = bank_deg, offset_m
        self.orbit = None
        self.samples = []  # (flown, agl, vs, lift, dist to core, core)
        self.circle_start = None
        self.turned = 0.0
        self.last_track = None
        self.circles = []

    def on_step(self, v, p):
        d, b = v[NEAR_D], v[NEAR_B]
        if d is not None and d >= 0:
            ce = p.east + d * math.sin(math.radians(b))
            cn = p.north + d * math.cos(math.radians(b))
            if self.follow and math.hypot(ce - self.ce, cn - self.cn) < 150.0:  # ours: follow it
                self.ce += 0.2 * (ce - self.ce)
                self.cn += 0.2 * (cn - self.cn)
        if self.orbit is None:
            tas = self.kmh / 3.6 * v[pl.TAS] / max(1.0, v[pl.IAS] * pl.KT_TO_KMH / 3.6)
            self.radius = radius = tas * tas / (9.80665 * math.tan(math.radians(self.bank_deg)))
            self.orbit = OrbitHold((self.ce, self.cn), radius, tas, direction=-1, max_trim=self.max_trim, k_r=1.0 / 30.0,
                                   max_bank=40.0)
            p.guidance = self.orbit
        self.orbit.ce, self.orbit.cn = self.ce + self.offset_m, self.cn
        radius = self.radius
        dc = math.hypot(p.east - self.ce, p.north - self.cn)
        if abs(self.orbit.distance(p.east, p.north) - radius) < 0.5 * radius:
            self.samples.append((p.flown, v[pl.AGL], v[pl.VS], v[LIFT], dc, v[NEAR_CORE],
                                 v[pl.TE] * 0.00508))
            if self.last_track is not None:
                self.turned += (pl.track_deg(v) - self.last_track + 180.0) % 360.0 - 180.0
            if self.circle_start is None:
                self.circle_start = len(self.samples) - 1
            if abs(self.turned) >= 360.0:
                self.report(v)
                self.turned = 0.0
                self.circle_start = len(self.samples)
        self.last_track = pl.track_deg(v)

    def report(self, v):
        s = self.samples[self.circle_start:]
        if len(s) < 5:
            return
        t0, z0, t1, z1 = s[0][0], s[0][1], s[-1][0], s[-1][1]
        lift = sum(x[3] for x in s) / len(s)
        dmin, dmax = min(x[4] for x in s), max(x[4] for x in s)
        climb = (z1 - z0) / (t1 - t0)
        te = sum(x[6] for x in s) / len(s)
        self.circles.append((t1, z1, climb, lift, dmin, dmax, te))
        print(f"  circle at {t1:5.0f}s: {t1 - t0:4.0f} s, AGL {z0:4.0f} -> {z1:4.0f} m, "
              f"climb {climb:+.2f} m/s, TE {te:+.2f}, lift at glider {lift:.2f}, core {s[-1][5]:.2f} m/s, "
              f"from core {dmin:.0f}-{dmax:.0f} m", flush=True)


def run_climb(api, args):
    sky = SKY_NAMES.index(args.sky)
    level = normal_flight(api, args)
    try:
        # The field around KHOB, then the thermal picked.
        api.set(P + "sky_index", sky)
        api.command("sim/operation/pause_off")  # the plugin makes the new sky while flying
        for _ in range(30):  # until the normal sky is there: X-Plane's sky's is much sparser
            time.sleep(1.0)
            data = pick(api, args.colour, args.agl, sky)
            seen = {round(t.get("gain", 1.0), 3) for t in data["thermals"]}
            if len(data["thermals"]) > 100 and seen <= {1.0, 0.6} | ({1.0} if sky == 0 else set()):
                break
        else:
            print("the normal sky did not come", flush=True)
            return
        api.command("sim/operation/pause_on")
        lo, hi = CLASSES[args.colour]
        frame0 = LocalFrame(data["lat"], data["lon"])
        found = []
        for th in data["thermals"]:
            if th["death_s"] < args.minutes * 60.0 + 120.0 or th["birth_s"] > 0.0:
                continue
            found.append(th)
        print(f"{len(found)} thermals live long enough; zi {data['zi_m']:.0f} m", flush=True)
        if not found:
            return
        # The core at --agl is asked of the plugin by flying there: here only the mid-height core
        # (`core_ms`, at zi/2) is known, so try the nearest few and keep the first of the colour.
        # In the wide and medium skies a thermal with no cloud is weaker (`blue_gain`); the paper's
        # sky makes no difference between them.
        kinds = {"any": lambda t: True, "cloud": lambda t: t["stretch"] > 1.0 and t.get("gain", 1.0) == 1.0,
                 "blue": lambda t: t.get("gain", 1.0) < 1.0, "paper": lambda t: t["stretch"] == 1.0}
        candidates = sorted((t for t in found if lo - 0.5 <= t["core_ms"] < hi + 0.5
                             and kinds[args.kind](t)), key=lambda t: t["distance_m"])
        for th in candidates[: args.tries]:
            e, n = frame0.to_enu(th["lat"], th["lon"])
            print(f"  candidate {th['key']}: {th['distance_m']:.0f} m, core at zi/2 {th['core_ms']:.2f}, "
                  f"width {th['stretch']:.2f}, lives {th['death_s']:.0f} s more", flush=True)
            # start 300 m south of it, heading north
            lat, lon = frame0.to_latlon(e, n - 300.0)
            start(api, args.agl, args.kmh, 0.0, lat, lon, args.mass, args.flap, args.trim)
            api.set(P + "sky_index", sky)
            api.command("sim/operation/pause_off")
            time.sleep(2.0)
            core, d = api.get(NEAR_CORE), api.get(NEAR_D)
            print(f"    mass in flight {api.get(MASS):.0f} kg", flush=True)
            here = LocalFrame(th["lat"], th["lon"]).to_enu(api.get(pl.LAT), api.get(pl.LON))
            to_it = math.hypot(*here)
            print(f"    at {args.agl:.0f} m: nearest {d:.0f} m (this one {to_it:.0f} m), core {core:.2f} m/s",
                  flush=True)
            if abs(d - to_it) < 20.0 and lo <= core < hi:
                break
        else:
            print("no thermal of that colour among the candidates", flush=True)
            return
        pl.WATCHED = pl.WATCHED + (NEAR_D, NEAR_B, NEAR_CORE, LIFT)
        p = pl.Pilot(api, frame=LocalFrame(th["lat"], th["lon"]))  # the core at (0, 0)
        cl = None

        def on_step(v, pilot):
            nonlocal cl
            if cl is None:
                cl = Climb(pilot.frame, (0.0, 0.0), args.bank, args.offset, args.kmh)
            cl.on_step(v, pilot)

        reason, _ = p.run(args.kmh, args.minutes * 60.0, guidance=None, settle_s=0.0, min_agl=100.0,
                          bank_limit=70.0, on_step=on_step, gains=gains(args), quiet=not args.verbose)
        api.command("sim/operation/pause_on")
        s = cl.samples if cl else []
        if s:
            t = s[-1][0] - s[0][0]
            print(f"{args.colour} {args.kind} {args.sky}, {args.bank:.0f} deg {args.kmh:.0f} km/h: {reason}; circling {t:.0f} s, AGL {s[0][1]:.0f} -> {s[-1][1]:.0f} m, "
                  f"mean climb {(s[-1][1] - s[0][1]) / max(t, 1.0):+.2f} m/s, mean TE {sum(x[6] for x in s) / len(s):+.2f}, "
                  f"lift at glider {sum(x[3] for x in s) / len(s):.2f}, from core {min(x[4] for x in s):.0f}-"
                  f"{max(x[4] for x in s):.0f} m", flush=True)
    finally:
        api.set(P + "xpsky_level", level)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("circle", "climb"))
    parser.add_argument("--colour", choices=sorted(CLASSES), default="yellow")
    parser.add_argument("--sky", choices=SKY_NAMES, default="default")
    parser.add_argument("--kind", choices=("any", "cloud", "blue", "paper"), default="any",
                        help="cloud: under a cloud, blue: no cloud (weaker), paper: the paper's width")
    parser.add_argument("--flap", choices=sorted(FLAPS), default="5T")
    parser.add_argument("--trim", type=float, default=1.0)
    parser.add_argument("--mass", type=float, default=549.0)
    parser.add_argument("--kmh", type=float, default=93.0)  # 50 kt
    parser.add_argument("--bank", type=float, default=40.0)
    parser.add_argument("--agl", type=float, default=600.0)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--settle", type=float, default=20.0)
    parser.add_argument("--minutes", type=float, default=2.5)
    parser.add_argument("--offset", type=float, default=0.0)
    parser.add_argument("--tries", type=int, default=6)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--roll-limit", type=float, default=1.0)
    parser.add_argument("--kphi", type=float, default=0.03)
    parser.add_argument("--kp", type=float, default=0.03)
    parser.add_argument("--kphi-i", type=float, default=0.01)
    parser.add_argument("--phi-window", type=float, default=20.0)
    args = parser.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    if args.mode == "circle":
        run_circle(api, args)
    else:
        run_climb(api, args)


if __name__ == "__main__":
    main()
