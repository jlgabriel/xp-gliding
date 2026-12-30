"""Any Soaring Adventure that starts in the air, in X-Plane: chosen, held, taken over and flown on for a while.

Usage (X-Plane running, in a flight; XP-Gliding installed):
    python tools/testpilot/check_air_adventure.py <the adventure's folder> [--utc-offset H] [--fly S] [--trims 0,0.4]
                                                  [--shots] [--cessna]

The card is chosen and flown. Ready and paused, what the pilot will see is looked at: the day, the clock, the task in
the computer, the clouds or the lens. Then the test pilot takes over at the adventure's own speed and holds it on
its heading. The last seconds with each trim tell the pitch, the sink through the air and the stick that go with
it: what flight.json asks for in pitch_deg, sink_ms and trim. --cessna: begins and ends with the Cessna 172 at
Tobalaba, for the pilot's settings. Prints PASS or FAIL for each.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_santiago as cs  # noqa: E402
from check_adventure import G, P, cessna, check, choose, config, results, until  # noqa: E402
from check_bishop import stick_centred  # noqa: E402
from pilot import PAUSED, THETA, VS, YOKE, Pilot  # noqa: E402
from probe_tow import screenshot  # noqa: E402
from slope_flight import AIRCRAFT, Course  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.adventure import read_adventure  # noqa: E402

TRIM = "sim/cockpit2/controls/elevator_trim"
SETTLED_S = 12.0  # with a new trim, before it is measured
IAS = P + "indicated_airspeed"


def ready(api, a, args):
    api.command(G + "adventures/fly")
    took = until(api, 3, 420.0)
    with open(cs.LOG, encoding="utf-8", errors="replace") as f:
        f.seek(args.since)
        said = [line.strip() for line in f if f"adventure {a.id}" in line or "Traceback" in line or "xp-gliding] error" in line]
    check("ready and paused", took is not None and api.get(PAUSED), "never" if took is None else f"after {took:.0f} s")
    print("     ", "\n      ".join(said), flush=True)
    if took is None:
        return False
    check("its settings in use", api.get(G + "seed") == a.sky["seed"] and api.get(G + "thermals_enabled") == a.sky["thermals_enabled"]
          and abs(api.get(G + "wave_ms") - a.sky["wave_ms"]) < 1e-3, f"seed {api.get(G + 'seed')}")
    zone = (api.get("sim/time/local_time_sec") - api.get("sim/time/zulu_time_sec")) / 3600.0
    zone = (zone + 12.0) % 24.0 - 12.0 if abs(zone) > 14.0 else zone
    check("the clock's distance from UTC", args.utc_offset is None or abs(zone - args.utc_offset) < 0.01, f"{zone:+.2f} h")
    if a.task is not None:
        check("the computer with the task", api.get(G + "computer/window") == 1 and api.get(cs.NAV) == 0, f"point {api.get(cs.NAV)}")
    if a.sky["wave_ms"] > 0.0:
        lenses = int(api.get(G + "wave/lenses"))
        check("the lens as the card says", (lenses > 0) == bool(a.sky["wave_lens"]), f"{lenses} lenses")
    if a.sky["thermals_enabled"] and not a.sky["blue_day"]:
        check("clouds there before the pilot has the stick", api.get(G + "clouds/count") > 0, f"{api.get(G + 'clouds/count')} clouds, "
              f"the nearest {api.get(G + 'clouds/nearest_m'):.0f} m away, {api.get(G + 'clouds/waiting')} waiting")
    if api.get(G + "adventures/page"):
        api.command(G + "adventures/toggle")  # the window away: what the pilot sees
        time.sleep(1.0)
    if args.shots:
        screenshot(api, "ready")
    return True


def flown(api, a, args):
    kmh, trims = 3.6 * a.ias_ms, [float(t) for t in args.trims.split(",")] if args.trims else [a.trim]
    ng = "29" in a.acf
    seconds = args.fly if not args.trims else len(trims) * (SETTLED_S + 8.0)
    each, seen = seconds / len(trims), [[] for _ in trims]
    now = [-1]

    def on_step(v, pilot):
        i = min(len(trims) - 1, int(pilot.flown / each))
        if i != now[0]:
            now[0] = i
            if args.trims:
                api.set(TRIM, trims[i])
        seen[i].append((pilot.flown, v[IAS] * 1.852, v[THETA], pilot.lift - v[VS], pilot.stick, pilot.lift))

    class Watched(Pilot):
        stick = lift = 0.0

    pilot = Watched(api)
    threading.Timer(1.5, lambda: XPlaneWebAPI(timeout=60.0).command(G + "adventures/take_over")).start()
    yoke = {"on": True}

    def watch():  # the stick as X-Plane has it, and our lift
        other = XPlaneWebAPI(timeout=60.0)
        while yoke["on"]:
            try:
                pilot.stick, pilot.lift = other.get(YOKE[0]), other.get(G + "lift_ms")
            except (OSError, RuntimeError):
                pass
            time.sleep(0.05)
    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    there = api.get(P + "elevation")
    try:
        reason, _ = pilot.run(kmh, seconds, Course(a.heading), settle_s=1.0, on_step=on_step, quiet=True,
                              gains=AIRCRAFT["ng"][2] if ng else None)
    finally:
        yoke["on"] = False
        api.command("sim/operation/pause_on")
        stick_centred(api)
    speeds = [row[1] for rows in seen for row in rows]
    check(f"{seconds:.0f} s with the test pilot", reason == "time" and kmh - 20 < min(speeds) and max(speeds) < kmh + 25,
          f"{min(speeds):.0f}-{max(speeds):.0f} km/h, {api.get(P + 'elevation') - there:+.0f} m")
    for trim, rows in zip(trims, seen):
        end = rows[-1][0]
        late = [row for row in rows if row[0] > end - 8.0]
        mean = [sum(col) / len(late) for col in zip(*late)]
        print(f"      trim {trim:+.2f}: {mean[1]:.0f} km/h, pitch {mean[2]:+.1f}, sink through the air {mean[3]:.2f} m/s, "
              f"stick {mean[4]:+.3f}, lift {mean[5]:+.2f} m/s", flush=True)


def main(args):
    api, before, a = XPlaneWebAPI(timeout=60.0), config(), read_adventure(args.folder)
    args.since = os.path.getsize(cs.LOG)
    if args.cessna:
        cessna(api)
        his = {name: api.get(G + name) for name in cs.SETTINGS}
    if not choose(api, args.folder):
        sys.exit("the card was never chosen: another one would be flown")
    check("the card chosen", True, a.name)
    if args.shots:
        screenshot(api, "card")
    if ready(api, a, args) and args.fly > 0.0:
        flown(api, a, args)
    check("config.json while it is flown", config() == before, "the pilot's")
    if args.cessna:
        api.command("sim/operation/pause_off")  # it would go on into the next flight
        cessna(api)
        now = {name: api.get(G + name) for name in cs.SETTINGS}
        check("another flight: the pilot's settings back", now == his and api.get(G + "adventures/stage") == 0, now)
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder")
    parser.add_argument("--utc-offset", type=float)
    parser.add_argument("--fly", type=float, default=30.0, help="seconds with the test pilot; 0 for none")
    parser.add_argument("--trims", help="trims to measure with, in turn")
    parser.add_argument("--shots", action="store_true")
    parser.add_argument("--cessna", action="store_true")
    sys.exit(main(parser.parse_args()))
