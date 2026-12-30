"""Any Soaring Adventure that starts behind the tug, in X-Plane: chosen, loaded, towed and released.

Usage (X-Plane running, at its main menu or in a flight; XP-Gliding installed):
    python tools/testpilot/check_tow_adventure.py <the adventure's folder> [--utc-offset H] [--shots] [--short] [--stay]

Begins with the Cessna 172 at Tobalaba. The card is chosen and flown: the glider on the runway behind the tug, with
the clouds and thermals of the day. The test pilot follows the tug along its whole route, watching the ground
under it, and releases at the height on the card; --short: at 120 m. Then the Cessna again: the pilot's
settings back. The task is not flown. Prints PASS or FAIL for each.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_santiago as cs  # noqa: E402
from check_adventure import G, cessna, check, choose, config, results  # noqa: E402
from probe_tow import screenshot  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.adventure import read_adventure  # noqa: E402

BRAKE, WATER = "sim/flightmodel/controls/parkbrake", "sim/flightmodel/weight/m_jettison"


def the_start(api, label, shots):
    """On the runway behind the tug, which waits: for the wheel brake, or in a pause for a glider that does not
    stand braked. True if paused, None if it did not start."""
    api.command(G + "adventures/fly")
    began, stage = time.monotonic(), 0
    while stage not in (3, 4, 5) and time.monotonic() - began < 420.0:
        time.sleep(0.5)
        try:
            stage = api.get(G + "adventures/stage")
        except (OSError, RuntimeError):  # X-Plane is loading
            pass
    check(f"{label}, there", stage in (3, 4), f"stage {stage} after {time.monotonic() - began:.0f} s")
    if stage not in (3, 4):
        return None
    time.sleep(5.0)
    seen = {name: api.get(name) for name in (BRAKE, cs.TOWING, G + "tug/phase", WATER, "sim/time/paused", cs.AGL)}
    check("the tug waits, no water aboard", not seen[cs.TOWING] and seen[G + "tug/phase"] == 0 and seen[cs.AGL] < 3.0
          and seen[BRAKE] > 0.5 and seen[WATER] < 1.0 and bool(seen["sim/time/paused"]) == (stage == 3), seen)
    check("the computer with the task", api.get(G + "computer/window") == 1 and api.get(cs.NAV) == 0, f"point {api.get(cs.NAV)}")
    if shots:
        screenshot(api, "on the runway")
    return stage == 3


def main(args):
    api, before, adventure = XPlaneWebAPI(timeout=60.0), config(), read_adventure(args.folder)
    since = os.path.getsize(cs.LOG)
    cessna(api)
    his = {name: api.get(G + name) for name in cs.SETTINGS}
    if not choose(api, args.folder):
        sys.exit("the card was never chosen: another one would be flown")
    if args.shots:
        screenshot(api, "card")
    paused = the_start(api, adventure.id, args.shots)
    if paused is None:
        return 1
    with open(cs.LOG, encoding="utf-8", errors="replace") as f:
        f.seek(since)
        log = f.read()
    check("it is this one", f"adventure {adventure.id}, revision" in log and api.get(G + "seed") == adventure.sky["seed"], f"seed {api.get(G + 'seed')}")
    zone = (api.get("sim/time/local_time_sec") - api.get("sim/time/zulu_time_sec")) / 3600.0
    check("the clock's distance from UTC", args.utc_offset is None or abs(zone - args.utc_offset) < 0.01, f"{zone:+.2f} h")
    print("      thermals", {name: api.get(G + name) for name in cs.SKY}, flush=True)
    line = adventure.task.points[0]
    cs.tow(api, adventure.launch["tow_release_m"], (line.lat, line.lon), args.short, args.shots,
           crosses=False, **({"go": G + "adventures/take_over"} if paused else {}))
    if args.shots:
        screenshot(api, "released")
    if args.stay:
        api.command("sim/operation/pause_on")
        print(f"{sum(results)} of {len(results)} pass; left there, paused")
        return 0 if all(results) else 1
    cessna(api)
    now = {name: api.get(G + name) for name in cs.SETTINGS}
    check("another flight: the pilot's settings back", now == his and api.get(G + "adventures/stage") == 0, now)
    check("config.json at the end", config() == before, "the pilot's")
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("folder")
    parser.add_argument("--utc-offset", type=float)
    parser.add_argument("--shots", action="store_true")
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--stay", action="store_true", help="paused after the release, with no flight after it")
    sys.exit(main(parser.parse_args()))
