"""Check the vario, the track and a task's start in X-Plane's turbulence, and around a pause.

Usage (X-Plane running with xp-gliding installed, nobody touching the stick):
    python tools/testpilot/check_gusts.py [--turbulence 0 0.5 3] [--seconds 15] [--out FILE.csv]
    python tools/testpilot/check_gusts.py --read FILE.csv

The ASK 21 started over KHOB (`airstart.py`), the thermals off and the Glide Computer on. For each turbulence
(X-Plane's own scale, 0 to 10, in every layer) level flight at 110 km/h by the test pilot. From the same
samples, some eight a second, the plugin's vario (`adapter/vario.py`) is worked out twice: with the glider's
velocity and X-Plane's wind, as the HUD gives it, and with the true airspeed alone; beside them, what the HUD
showed, and whether the track started over (`computer/track_epoch`). The air's own rise and fall is in all of them.

Then a pause: which of X-Plane's clocks stand still in it, and a task loaded in it (through the link to an instrument
in the cockpit) with its start line a few metres ahead, to be crossed as the flight goes on. And a PLN with a damaged
point: refused, with the reason in the list. The two files are written to the tasks folder and taken away.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import base64
import csv
import math
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import pilot  # noqa: E402
from airstart import air_start  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.vario import ASK21_LAMINAR, Vario  # noqa: E402
from xp_gliding.nav.geodesy import destination  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
TASKS = os.path.join(XPLANE, "Output", "xp-gliding", "tasks")
G, POS, AIR = "xp_gliding/", "sim/flightmodel/position/", "sim/weather/aircraft/"
RUNNING, FLIGHT = "sim/time/total_running_time_sec", "sim/time/total_flight_time_sec"
REGION = "sim/weather/region/turbulence"
COLUMNS = {
    "t": RUNNING, "msl": POS + "elevation", "tas": POS + "true_airspeed", "ias_kt": POS + "indicated_airspeed",
    "bank": POS + "phi", "mass": "sim/flightmodel/weight/m_total",
    "vx": POS + "local_vx", "vy": POS + "local_vy", "vz": POS + "local_vz",
    "wx": AIR + "wind_now_x_msc", "wy": AIR + "wind_now_y_msc", "wz": AIR + "wind_now_z_msc",
    "te": G + "hud/te_ms", "netto": G + "hud/netto_ms", "epoch": G + "computer/track_epoch", "track_n": G + "computer/track_n",
    "gauge_fpm": "sim/cockpit2/gauges/indicators/total_energy_fpm",
}
SETTLE_S, KMH, MSL_M = 6.0, 110.0, 2800.0
CUP, PLN = "xpg-check-start.cup", "xpg-check-damaged.pln"
DAMAGED = """<?xml version="1.0" encoding="UTF-8"?>
<SimBase.Document Type="AceXML" version="1,0"><FlightPlan.FlightPlan><Title>Damaged</Title>
<ATCWaypoint id="A"><WorldPosition>N32° 0' 0.00",W103° 0' 0.00",+003000.00</WorldPosition></ATCWaypoint>
<ATCWaypoint id="*Start"><WorldPosition>N32° 1' 0.00",W103° 0' 0.00",+003000.00</WorldPosition></ATCWaypoint>
<ATCWaypoint id="Turn"><WorldPosition>N32° 9</WorldPosition></ATCWaypoint>
<ATCWaypoint id="*Finish"><WorldPosition>N32° 5' 0.00",W103° 0' 0.00",+003000.00</WorldPosition></ATCWaypoint>
<ATCWaypoint id="B"><WorldPosition>N32° 0' 0.00",W103° 0' 0.00",+003000.00</WorldPosition></ATCWaypoint>
</FlightPlan.FlightPlan></SimBase.Document>
"""


def leave_menu(api):
    """12.4.4: a start through the API can leave the main menu up, and one toggle may not be enough."""
    for _ in range(15):
        before = api.get(FLIGHT)
        time.sleep(0.7)
        if api.get(FLIGHT) > before:
            return
        api.command("sim/operation/toggle_main_menu")
        time.sleep(1.0)
        if api.get("sim/time/paused"):
            api.command("sim/operation/pause_off")
    raise RuntimeError("the flight does not run")


def fly(api, levels, seconds, out):
    rows = []
    pilot.WATCHED = tuple(dict.fromkeys((*pilot.WATCHED, *COLUMNS.values())))
    api.set("sim/weather/region/update_immediately", 1)
    try:
        for level in levels:
            api.set(REGION, [level] * 13)
            for _ in range(40):  # X-Plane takes it only while it runs, and late
                if abs(api.get(AIR + "turbulence")[0] - level) < 0.05:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError(f"turbulence {api.get(AIR + 'turbulence')[0]:.1f} at the glider, not {level}")

            def on_step(v, p, level=level):
                if p.flown > SETTLE_S:
                    rows.append([level, *(v[c] for c in COLUMNS.values())])

            reason, _ = pilot.Pilot(api).run(KMH, SETTLE_S + seconds, bank_limit=65.0, on_step=on_step, quiet=True)
            print(f"turbulence {level:g}: {reason}", flush=True)
    finally:
        api.set(REGION, [0.0] * 13)
        with open(out, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([["turbulence", *COLUMNS], *rows])
        print(f"{len(rows)} samples in {out}")


def read(path):
    groups = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            groups.setdefault(float(r["turbulence"]), []).append({k: float(v) for k, v in r.items()})
    print("| Turbulence | samples a second | TAS less V - W, most | TE spread / jumps: airspeed | V - W | HUD | X-Plane's gauge | track started over |")
    for level, rows in groups.items():
        cells, most = [], 0.0
        for whole in (False, True):
            vario, te = Vario(ASK21_LAMINAR), []
            for r in rows:
                ground, wind = (r["vx"], r["vy"], r["vz"]), (r["wx"], r["wy"], r["wz"])
                most = max(most, abs(r["tas"] - math.dist(ground, wind)))
                vario.update(r["t"], r["msl"], r["tas"], r["ias_kt"] * 1.852, r["bank"], r["mass"],
                             *((ground, wind) if whole else ()))
                if vario.valid:
                    te.append(vario.te_ms)
            cells.append(f"{statistics.pstdev(te):.2f} m/s / {vario.jumps}")
        rate = (len(rows) - 1) / (rows[-1]["t"] - rows[0]["t"])
        epochs = sum(a["epoch"] != b["epoch"] for a, b in zip(rows, rows[1:]))
        print(f"| {level:g} | {rate:.1f} | {most:.2f} m/s | {cells[0]} | {cells[1]} | "
              f"{statistics.pstdev(r['te'] for r in rows):.2f} m/s | {statistics.pstdev(r['gauge_fpm'] for r in rows) * 0.00508:.2f} m/s | {epochs} |")


class Link:
    """The plugin's link to an instrument in the cockpit (`adapter/link.py`), from outside."""

    def __init__(self, api):
        self.api = api

    def text(self, name):
        return base64.b64decode(self.api.get(G + "link/" + name)).split(b"\0")[0].decode("utf-8")

    def wait(self, seconds):
        for _ in range(round(seconds / 0.25)):
            self.api.set(G + "link/ask", 1)
            time.sleep(0.25)

    def state(self):
        return dict(line.split("\t", 1) for line in self.text("state").splitlines() if "\t" in line)

    def do(self, *words):
        text = "\t".join((self.state()["flight"], *map(str, words)))
        self.api.set(G + "link/do", base64.b64encode(text.encode("utf-8")).decode("ascii"))
        self.wait(1.0)


def angle(value, letters, width):
    d, m = divmod(abs(value) * 60.0, 60.0)
    return f"{int(d):0{width}d}{m:06.3f}{letters[value < 0]}"


def pause(api):
    api.command("sim/operation/pause_on")
    time.sleep(0.5)
    before = api.get(RUNNING), api.get(FLIGHT)
    time.sleep(3.0)
    print("in a pause of 3 s: running time +%.2f s, flight time +%.2f s"
          % tuple(b - a for a, b in zip(before, (api.get(RUNNING), api.get(FLIGHT)))))
    lat, lon = api.get(POS + "latitude"), api.get(POS + "longitude")
    way = math.degrees(math.atan2(api.get(POS + "local_vx"), -api.get(POS + "local_vz"))) % 360.0
    points = [destination(lat, lon, way, d) for d in (4.0, 8000.0, 12000.0)]
    names = ("Start", "Turn", "Goal")
    lines = ["name,code,country,lat,lon,elev,style"]
    lines += [f'"{n}",,,{angle(p[0], "NS", 2)},{angle(p[1], "EW", 3)},1100m,1' for n, p in zip(names, points)]
    lines += ["-----Related Tasks-----", '"Check","Start","Start","Turn","Goal","Goal"']
    files = {CUP: "\n".join(lines) + "\n", PLN: DAMAGED}
    link = Link(api)
    was = link.state().get("task_rev")
    try:
        for name, text in files.items():
            with open(os.path.join(TASKS, name), "x", encoding="utf-8") as f:
                f.write(text)
        link.wait(1.0)
        link.do("list")
        listed = link.text("tasks").splitlines()
        print("the damaged PLN:", [line for line in listed if PLN in line])
        rows = [line.split("\t") for line in listed if line.startswith("row\t")]
        row = next(i for i, cells in enumerate(rows, start=1) if CUP in cells)
        link.do("load", row, listed[0].split("\t")[1])
        before = link.state()
        print("loaded in the pause:", before.get("task_rev") != was, "- to point", before.get("nav_index"))
        api.command("sim/operation/pause_off")
        link.wait(2.0)
        after = link.state()
        print("2 s after going on: to point", after.get("nav_index"), "- started", after.get("nav_started"))
    finally:
        api.command("sim/operation/pause_on")
        for name in files:
            if os.path.exists(os.path.join(TASKS, name)):
                os.remove(os.path.join(TASKS, name))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--turbulence", type=float, nargs="+", default=[0.0, 0.5, 3.0])
    p.add_argument("--seconds", type=float, default=15.0, help="of each flight, once settled")
    p.add_argument("--out", default="gusts.csv")
    p.add_argument("--read", help="only read a file already flown")
    p.add_argument("--pause-only", action="store_true", help="the flight is on: only the pause and the tasks")
    a = p.parse_args()
    if a.read:
        return read(a.read)
    api = XPlaneWebAPI()
    if not a.pause_only:
        air_start(api, MSL_M, KMH * 1.13, 0.0, settle_s=3.0)
        leave_menu(api)
        for name, value in (("thermals_enabled", 0), ("hud_enabled", 1), ("computer_enabled", 1)):
            api.set(G + name, value)
        fly(api, a.turbulence, a.seconds, a.out)
        read(a.out)
    pause(api)


if __name__ == "__main__":
    main()
