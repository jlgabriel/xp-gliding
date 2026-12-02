"""Check X-Plane's sky, stage 4 in calm: are the thermals of the cloud spots under X-Plane's clouds?

Usage (X-Plane running, xp-gliding and the weather lab `tools/wxlab/PI_xpg_wxlab.py` installed):
    python tools/testpilot/check_xpsky_clouds.py [--level 2] [--base 2500] [--top 3500] [--cover 0.4] [--wind KT] [--wait S] [--out DIR]

The ASK 21 started over Hobbs at 14:00 local under cumulus 0.4 at 2500-3500 m MSL (or as given), calm, X-Plane's
sky at the level, held still with time running (as E2). It waits for the plugin's cloud map
(`xp_gliding/xpsky/map_sweeps`), and the second one after the second reading of the weather,
watching the plugin's frame time while RADR streams; then asks the plugin to write its thermals
(`xp_gliding/debug/write_thermals`) and takes the lab's picture straight down 15 km over the tops.
Each thermal is laid on the picture's cloud mask on the base (E7's projection): the share of the
spots' thermals with cloud over more than a tenth of the 600 m square around them (a square, not a
distance), against the random field's and the picture's cloud share. It counts sweeps from where the
plugin's counter stood, so a second run in the same session waits for its own, and stops with an
error if one does not come in time.
Then the kind of flight back as it was. Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "wxlab"))

from airstart import KHOB, air_start, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402
import e7analyze  # noqa: E402
from run_wx import FOV, hold_still, screenshot  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
LOG = os.path.join(XPLANE, "XPPython3Log.txt")
OUTPUT = os.path.join(XPLANE, "Output", "xp-gliding")
FT = 0.3048
G = "xp_gliding/"
BASE, TOP = 2500.0, 3500.0
ABOVE = 15000.0


def log_length():
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return len(f.read().splitlines())


def log_since(mark):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        return [line for line in f.read().splitlines()[mark:] if "[xp-gliding]" in line]


def wait_sweeps(api, n, limit_s, frame_us):
    """Until the plugin's sweep counter reaches n and its map is in use; the seconds it took."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        frame_us.append(api.get(G + "frame_us"))
        if api.get(G + "xpsky/map_sweeps") >= n and api.get(G + "xpsky/cloud_spots") > 0:
            return time.monotonic() - t0
        time.sleep(0.5)
    raise RuntimeError(f"no cloud map number {n} within {limit_s:.0f} s")


def under_cloud(mask, plane, lat, lon, half_m=300.0):
    e, n = plane.en(lat, lon)
    if not plane.inside(e, n, half_m):
        return None
    return e7analyze.share_around(mask, plane, e, n, half_m)


def overlay(path, plane, thermals, out_path):
    from PIL import Image, ImageDraw

    im = Image.open(path).convert("RGB")
    d = ImageDraw.Draw(im)
    for t in thermals:
        e, n = plane.en(t["lat"], t["lon"])
        if not plane.inside(e, n):
            continue
        x, y = e / plane.m_px + plane.w_m / plane.m_px / 2.0, plane.h_m / plane.m_px / 2.0 - n / plane.m_px
        r = 9
        colour = (255, 40, 40) if t["spot"] else (40, 160, 255)
        d.ellipse((x - r, y - r, x + r, y + r), outline=colour, width=4)
    im.thumbnail((1600, 1600))
    im.save(out_path, quality=85)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--level", type=int, default=2)
    p.add_argument("--base", type=float, default=BASE, help="cumulus base, m MSL")
    p.add_argument("--top", type=float, default=TOP, help="cumulus top, m MSL")
    p.add_argument("--cover", type=float, default=0.4, help="cumulus coverage, 0-1")
    p.add_argument("--wind", type=float, default=0.0, help="kt from 250 at 1500, 3000 and 5000 m MSL; 0: calm")
    p.add_argument("--wait", type=float, default=0.0, help="seconds more before the thermals and the picture")
    p.add_argument("--out", default=os.path.join(OUTPUT, "check-xpsky-clouds"))
    args = p.parse_args()
    base, top = args.base, args.top
    os.makedirs(args.out, exist_ok=True)
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    wind = tuple((alt / FT, args.wind, 250.0, 0.0) for alt in (1500.0, 3000.0, 5000.0)) if args.wind > 0.0 else ()
    wx = weather(lat, lon, elev, wind=wind, clouds=(("cumulus", args.cover, base / FT, top / FT),))
    result = {}
    fov_before = level_before = None
    try:
        # The plugins' datarefs reach the web API once a flight is loaded.
        air_start(api, elev + 900.0, 90.0, 90.0, lat, lon, wx=wx, hour=14.0, thermal_ms=None, settle_s=0.0)
        mark = log_length()
        hold_still(api, 1)
        level_before = api.get(G + "xpsky_level")
        sweeps0 = api.get(G + "xpsky/map_sweeps")  # the counter goes on across kinds of flight
        api.set(G + "xpsky_level", 0)
        time.sleep(2.0)
        api.set(G + "xpsky_level", args.level)  # a new X-Plane's sky in this weather
        api.command("sim/operation/pause_off")
        frame_us = []
        slowest = {}
        api.set(G + "frame_us_max", 0.0)
        api.set(G + "slow_us_max", 0.0)
        t1 = wait_sweeps(api, sweeps0 + 1, 90.0, frame_us)
        time.sleep(4.0)  # the new sky loads in the slow update after the map
        slowest["first map"] = api.get(G + "frame_us_max")
        print(f"first cloud map after {t1} s; spots {api.get(G + 'xpsky/cloud_spots')}, "
              f"points {api.get(G + 'xpsky/map_points')}; slowest plugin frame since the start "
              f"{slowest['first map'] / 1000:.1f} ms", flush=True)
        api.set(G + "frame_us_max", 0.0)
        time.sleep(20.0)
        slowest["quiet 20 s"] = api.get(G + "frame_us_max")
        api.set(G + "frame_us_max", 0.0)
        t2 = wait_sweeps(api, sweeps0 + 2, 150.0, frame_us)
        time.sleep(4.0)
        slowest["second map"] = api.get(G + "frame_us_max")
        print(f"second cloud map {t2} s later; spots {api.get(G + 'xpsky/cloud_spots')}; slowest plugin frame: "
              f"quiet 20 s {slowest['quiet 20 s'] / 1000:.1f} ms, around the second map "
              f"{slowest['second map'] / 1000:.1f} ms", flush=True)
        print(f"plugin active {api.get(G + 'active'):.0f}; zi {api.get(G + 'day/zi_m'):.0f} m; "
              f"thermals alive {api.get(G + 'thermals_alive'):.0f}", flush=True)
        print(f"plugin frame (smoothed) while waiting: max {max(frame_us):.0f} us, "
              f"median {sorted(frame_us)[len(frame_us) // 2]:.0f} us", flush=True)
        costs = {name: api.get(G + name) for name in ("xpsky/map_us", "xpsky/probe_calls",
                                                       "xpsky/probe_calls_loading", "slow_us_max",
                                                       "field_builds", "floors_us_max")}
        print(f"last map made in {costs['xpsky/map_us'] / 1000:.1f} ms; X-Plane's cloud asked "
              f"{costs['xpsky/probe_calls']:.0f} times ahead, {costs['xpsky/probe_calls_loading']:.0f} while "
              f"loading; slowest slow update {costs['slow_us_max'] / 1000:.1f} ms; {costs['field_builds']:.0f} skies "
              f"loaded over several frames; slowest floors {costs['floors_us_max'] / 1000:.1f} ms", flush=True)
        if args.wait > 0.0:
            api.set(G + "frame_us_max", 0.0)
            time.sleep(args.wait)
            print(f"after {args.wait:.0f} s more: slowest plugin frame {api.get(G + 'frame_us_max') / 1000:.1f} ms; "
                  f"plugin active {api.get(G + 'active'):.0f}; sweeps {api.get(G + 'xpsky/map_sweeps') - sweeps0:.0f}",
                  flush=True)
        api.command(G + "debug/write_thermals")
        time.sleep(2.0)
        with open(os.path.join(OUTPUT, "thermals.json"), encoding="utf-8") as f:
            thermals = json.load(f)
        # The picture: the lab's camera straight down over the aircraft.
        fov_before = api.get(FOV)
        api.set(FOV, 110.0)
        for name, v in (("cam_north_m", 0.0), ("cam_east_m", 0.0), ("cam_alt_m", top + ABOVE),
                        ("cam_pitch_deg", -90.0), ("cam_heading_deg", 0.0)):
            api.set("xpg_wxlab/" + name, v)
        api.set("xpg_wxlab/cam", 1)
        time.sleep(8.0)
        shot = screenshot(api)
        series = {"window": [api.get("sim/graphics/view/window_width"), api.get("sim/graphics/view/window_height")],
                  "cam_alt_m": top + ABOVE, "fov": 110.0,
                  "cam_lat": api.get("xpg_wxlab/cam_lat"), "cam_lon": api.get("xpg_wxlab/cam_lon")}
        result = {"t_first_s": t1, "t_second_s": t2, "frame_us": frame_us, "slowest_us": slowest, "costs": costs,
                  "thermals": thermals, "shot": shot,
                  "series": series, "log": log_since(mark)}
        mask = e7analyze.cloud_mask(shot)
        plane = e7analyze.Plane(series, mask, base)
        for kind, flag in (("cloud spots", True), ("random field", False)):
            shares = [under_cloud(mask, plane, t["lat"], t["lon"]) for t in thermals["thermals"] if t["spot"] == flag]
            shares = [s for s in shares if s is not None]
            if shares:
                hit = sum(1 for s in shares if s > 0.1) / len(shares)
                print(f"{kind}: {len(shares)} thermals in the picture, over a tenth cloud in the 600 m "
                      f"square around {hit:.0%} of them (mean cloud share {sum(shares) / len(shares):.2f})",
                      flush=True)
                result[kind] = {"n": len(shares), "hit": hit}
        print(f"picture cloud share {mask.mean():.2f}", flush=True)
        overlay(shot, plane, thermals["thermals"], os.path.join(args.out, "thermals-over-clouds.jpg"))
        for line in result["log"]:
            print("  " + line.split("[xp-gliding] ", 1)[1], flush=True)
    finally:
        api.set("xpg_wxlab/cam", 0)
        if fov_before is not None:
            api.set(FOV, fov_before)
        hold_still(api, 0)
        if level_before is not None:
            api.set(G + "xpsky_level", level_before)  # the pilot's choice as it was
        api.command("sim/operation/pause_on")
        with open(os.path.join(args.out, "result.json"), "w", encoding="utf-8") as f:
            json.dump(result, f)


if __name__ == "__main__":
    main()
