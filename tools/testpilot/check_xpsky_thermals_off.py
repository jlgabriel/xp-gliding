"""Check X-Plane's sky with Thermals unticked across a half hour: nothing asked of X-Plane's clouds.

Usage (X-Plane running with xp-gliding):
    python tools/testpilot/check_xpsky_thermals_off.py [--level 2] [--before S] [--after S] [--move KM]

An outside review of 2.9.1: with a cloud map in use and Thermals unticked, the plugin still loaded
the next half-hour slot's thermals two minutes ahead, and asked X-Plane's cloud at 360 places for the
map's. The ASK 21 is started over Hobbs under cumulus 0.4 at 2500-3500 m MSL, calm, held still
with time running, the clock set `--before` seconds before a zulu half hour (the field's slots are
zulu half hours) before X-Plane's sky starts, so the half hour comes after the map is in use. The
wave is set to 3 m/s (it stands only at Bishop, so here it only keeps the plugin's work as in a
wave flight). Once the map is in use, Thermals is unticked; the half hour passes (and with `--move`
the glider is set some km east, onto ground whose places the plugin never asked ahead); the sweeps
and the places asked must not move, nor the cloud spots. Ticked `--after` seconds past the half hour, the
places of the thermals due are asked a few a frame (`xpsky/probe_calls`), none while loading
(`xpsky/probe_calls_loading`, published again once ticked), the thermals come back, and the
plugin's slowest frame is reported. Then the settings back as they were.
Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""
import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO, "tools", "wxlab"))

from airstart import KHOB, air_start, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402
from run_wx import hold_still  # noqa: E402

FT = 0.3048
G = "xp_gliding/"
ZULU = "sim/time/zulu_time_sec"
SLOT_S = 1800.0
COUNTS = ("xpsky/map_sweeps", "xpsky/cloud_spots", "xpsky/probe_calls", "xpsky/probe_calls_loading")


def counts(api):
    return {name: api.get(G + name) for name in COUNTS}


def wait_map(api, sweeps0, limit_s):
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        if api.get(G + "xpsky/map_sweeps") > sweeps0 and api.get(G + "xpsky/cloud_spots") > 0:
            return time.monotonic() - t0
        time.sleep(0.5)
    raise RuntimeError(f"no cloud map within {limit_s:.0f} s")


def to_slot(zulu):
    """Seconds from zulu to the next half hour."""
    return SLOT_S - zulu % SLOT_S


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--level", type=int, default=2)
    p.add_argument("--before", type=float, default=300.0, help="the clock this many s before a half hour")
    p.add_argument("--after", type=float, default=20.0, help="Thermals ticked this many s past it")
    p.add_argument("--move", type=float, default=0.0,
                   help="km east in 4 km steps while unticked, past the half hour: ground whose thermals' "
                        "places were never asked ahead, so ticked again they are asked then")
    args = p.parse_args()
    api = XPlaneWebAPI(timeout=30.0)
    lat, lon, elev = KHOB
    wx = weather(lat, lon, elev, clouds=(("cumulus", 0.4, 2500.0 / FT, 3500.0 / FT),))
    before = {}
    ok = True
    try:
        air_start(api, elev + 900.0, 90.0, 90.0, lat, lon, wx=wx, hour=14.0, thermal_ms=None, settle_s=0.0)
        hold_still(api, 1)
        before = {name: api.get(G + name) for name in ("xpsky_level", "thermals_enabled", "wave_ms")}
        api.set(G + "xpsky_level", 0)
        api.set(G + "thermals_enabled", 1)
        zulu = api.get(ZULU)
        api.set(ZULU, (zulu + to_slot(zulu) - args.before) % 86400.0)
        time.sleep(3.0)
        sweeps0 = api.get(G + "xpsky/map_sweeps")
        api.set(G + "wave_ms", 3.0)
        api.set(G + "xpsky_level", args.level)
        api.command("sim/operation/pause_off")
        t_map = wait_map(api, sweeps0, 90.0)
        time.sleep(6.0)  # its sky, and the places of its thermals asked ahead
        on = counts(api)
        alive_on = api.get(G + "thermals_alive")
        print(f"map in use after {t_map:.0f} s: {on}; thermals alive {alive_on:.0f}; "
              f"half hour in {to_slot(api.get(ZULU)):.0f} s", flush=True)

        api.set(G + "thermals_enabled", 0)
        time.sleep(1.0)
        off = counts(api)
        api.set(G + "frame_us_max", 0.0)
        while to_slot(api.get(ZULU)) < SLOT_S - args.after:  # until `after` s past the half hour
            if api.get(G + "active") != 1:
                ok = False
                print("plugin not active while Thermals was unticked", flush=True)
                break
            time.sleep(1.0)
        moved = 0.0
        while moved < args.move * 1000.0:  # held still: written, the place stays (under 5 km a slow update)
            step = min(4000.0, args.move * 1000.0 - moved)
            api.set("sim/flightmodel/position/local_x", api.get("sim/flightmodel/position/local_x") + step)
            moved += step
            time.sleep(3.0)
        passed = counts(api)
        print(f"Thermals unticked across the half hour: {off} -> {passed}; slowest plugin frame "
              f"{api.get(G + 'frame_us_max') / 1000:.1f} ms", flush=True)
        for name in ("xpsky/map_sweeps", "xpsky/cloud_spots", "xpsky/probe_calls"):
            if passed[name] != off[name]:
                ok = False
                print(f"  FAIL: {name} moved while unticked", flush=True)

        api.set(G + "frame_us_max", 0.0)
        api.set(G + "slow_us_max", 0.0)
        api.set(G + "thermals_enabled", 1)
        t0 = time.monotonic()
        back = None
        series = []
        while time.monotonic() - t0 < 30.0:
            c = counts(api)
            alive = api.get(G + "thermals_alive")
            series.append((round(time.monotonic() - t0, 1), c["xpsky/probe_calls"], alive,
                           round(api.get(G + "frame_us_max") / 1000, 1), round(api.get(G + "slow_us_max") / 1000, 1),
                           c["xpsky/map_sweeps"]))
            if back is None and c["xpsky/probe_calls"] > passed["xpsky/probe_calls"] and alive > 0:
                back = time.monotonic() - t0
            time.sleep(0.5)
        ticked = counts(api)
        print(f"ticked again: {ticked}; places asked {ticked['xpsky/probe_calls'] - passed['xpsky/probe_calls']:.0f}, "
              f"while loading {ticked['xpsky/probe_calls_loading'] - on['xpsky/probe_calls_loading']:.0f} more "
              f"than before unticking; thermals alive {api.get(G + 'thermals_alive'):.0f}; slowest plugin frame "
              f"{api.get(G + 'frame_us_max') / 1000:.1f} ms", flush=True)
        print("  (s, places asked, thermals alive, slowest frame ms, slowest slow update ms, sweeps):\n    "
              + "\n    ".join(str(x) for x in series[:12] + series[12::4]), flush=True)
        if ticked["xpsky/probe_calls_loading"] != on["xpsky/probe_calls_loading"]:
            ok = False
            print("  FAIL: places asked while loading", flush=True)
        if api.get(G + "thermals_alive") <= 0:
            ok = False
            print("  FAIL: no thermals back", flush=True)
        print("PASS" if ok else "FAIL", flush=True)
    finally:
        hold_still(api, 0)
        for name, v in before.items():
            api.set(G + name, v)
        api.command("sim/operation/pause_on")


if __name__ == "__main__":
    main()
