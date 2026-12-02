"""Check the thermals on the view from above (`xpio.ThermalOverview`): drawn, where they should be, cheaply.

Usage (X-Plane running with xp-gliding installed):
    python tools/testpilot/check_view_thermals.py [--heading 60] [--level 2] [--out DIR]

The ASK 21 started over Tobalaba at 13:00 local under cumulus 0.38 at 8000-11000 ft MSL, calm (Juan
Luis's flight of 2026-12-02), heading as given, X-Plane's sky at the level. Once the plugin's cloud
map is in use: the training markers on, the overview's check cross on (`view/thermals_check`: the
first thermal drawn straight as well as through the drawing's turn), and the view from above. Then
the overview's datarefs, X-Plane's own projection against the overview's scale (the horizontal field
of view: `projection_matrix_3d[0]` is 1/tan of half of it), and a screenshot, flying and paused.
Everything back as it was at the end. Measurement tool, not part of the plugin.
License: GPL-3.0-or-later.
"""
import argparse
import math
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "wxlab"))

from airstart import air_start, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402
from run_wx import screenshot  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
OUTPUT = os.path.join(XPLANE, "Output", "xp-gliding")
G = "xp_gliding/"
SCTB = (-33.4558, -70.5469, 650.0)


def wait_map(api, sweeps0, limit_s=120.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        if api.get(G + "xpsky/map_sweeps") > sweeps0 and api.get(G + "xpsky/cloud_spots") > 0:
            return time.monotonic() - t0
        time.sleep(0.5)
    raise RuntimeError(f"no cloud map within {limit_s:.0f} s")


def report(api, label):
    names = ("view/from_above_on", "view/thermals_shown", "view/thermals_count", "view/thermals_spots",
             "view/thermals_px_per_km", "view/thermals_draw_us", "view/thermals_record_us",
             "view/thermals_choose_us", "frame_us", "frame_us_max")
    values = {n: api.get(G + n) for n in names}
    print(label + ": " + ", ".join(f"{n.split('/')[-1]} {v:.4g}" for n, v in values.items()), flush=True)
    return values


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--heading", type=float, default=60.0)
    p.add_argument("--level", type=int, default=2)
    p.add_argument("--out", default=os.path.join(OUTPUT, "check-view-thermals"))
    args = p.parse_args()
    os.makedirs(args.out, exist_ok=True)
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = SCTB
    wx = weather(lat, lon, elev, clouds=(("cumulus", 0.38, 8000.0, 11000.0),))
    before = {}
    view_on = False
    try:
        air_start(api, elev + 1300.0, 90.0, args.heading, lat, lon, wx=wx, hour=13.0, thermal_ms=None,
                  settle_s=10.0)
        for name in ("xpsky_level", "markers_enabled"):
            before[name] = api.get(G + name)
        sweeps0 = api.get(G + "xpsky/map_sweeps")
        api.set(G + "xpsky_level", 0)
        time.sleep(2.0)
        api.set(G + "xpsky_level", args.level)
        print(f"cloud map in use after {wait_map(api, sweeps0):.0f} s: {api.get(G + 'xpsky/cloud_spots'):.0f} cells",
              flush=True)
        time.sleep(5.0)  # the new sky loads in the slow update after the map
        api.set(G + "markers_enabled", 1)
        api.set(G + "view/thermals_check", 1)
        api.command(G + "view/from_above")
        view_on = True
        time.sleep(6.0)
        api.set(G + "frame_us_max", 0.0)
        time.sleep(6.0)
        values = report(api, "flying")
        fov = api.get("sim/graphics/view/field_of_view_deg")
        width = api.get("sim/graphics/view/window_width")
        proj = api.get("sim/graphics/view/projection_matrix_3d")
        print(f"field of view {fov:.2f} deg, window {width:.0f} px; X-Plane's projection [0] {proj[0]:.4f} "
              f"against 1/tan(fov/2) {1.0 / math.tan(math.radians(fov / 2.0)):.4f}; heading "
              f"{api.get('sim/flightmodel/position/psi'):.1f}", flush=True)
        shots = [("flying", screenshot(api))]
        api.command("sim/operation/pause_on")
        time.sleep(3.0)
        report(api, "paused")
        shots.append(("paused", screenshot(api)))
        for label, path in shots:
            if path:
                dest = os.path.join(args.out, f"view-thermals-{label}.png")
                shutil.copyfile(path, dest)
                print(f"{label} picture: {dest}", flush=True)
        if not values["view/thermals_shown"] or values["view/thermals_count"] <= 0:
            raise RuntimeError("no thermals on the view from above")
    finally:
        try:
            api.set(G + "view/thermals_check", 0)
            if view_on and api.get(G + "view/from_above_on"):
                api.command(G + "view/from_above")
            for name, v in before.items():
                api.set(G + name, v)
            api.command("sim/operation/pause_on")
        except Exception as e:  # the check's own error matters more
            print(f"restoring failed: {e}", flush=True)


if __name__ == "__main__":
    main()
