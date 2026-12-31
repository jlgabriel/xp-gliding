"""The Soaring Adventures window in X-Plane: the card, the start, the hand over, again, and away.

Usage (X-Plane running, at its main menu or in a flight; XP-Gliding installed):
    python tools/testpilot/check_adventure.py [--shots]

Begins with the Cessna 172 at Tobalaba, as a pilot who was doing something else. Then the window is
opened (the flight has to be left as it was), the adventure started, taken over by the test pilot at
85 km/h for some seconds, started again from the air, and at the end the Cessna again: the pilot's
settings have to be back, and config.json never changed. Prints PASS or FAIL for each.

With nobody on the stick the nose drops where an axis has the trim, as the card says: 105 km/h and
0.5 g after 4 s (2026-12-24). So somebody holds it here.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from check_bishop import stick_centred  # noqa: E402
from check_flight_load import tobalaba, unpause  # noqa: E402
from pilot import Pilot  # noqa: E402
from probe_tow import screenshot  # noqa: E402
from restart_xplane import DEFAULT_DIR  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from xp_gliding.adapter.adventure import find_adventures  # noqa: E402

G, P = "xp_gliding/", "sim/flightmodel/position/"
CESSNA = "Aircraft/Laminar Research/Cessna 172 SP/Cessna_172SP.acf"
CONFIG = os.path.join(DEFAULT_DIR, "Output", "xp-gliding", "config.json")
SETTINGS = ("seed", "wave_ms", "wave_terrain", "wave_lens", "thermals_enabled")
FLOWN_S = 10.0
results = []


def check(what, good, seen):
    results.append(bool(good))
    print(f"{'PASS' if good else 'FAIL'}  {what}: {seen}", flush=True)


def config():
    try:
        with open(CONFIG, "rb") as f:
            return f.read()
    except OSError:
        return None


def place(api):
    return api.get(P + "latitude"), api.get(P + "longitude")


def cessna(api, seconds=300.0):
    init = tobalaba(CESSNA)
    init["runway_start"] = {"airport_id": "SCTB", "runway": "01"}
    del init["weight"]
    api.start_flight(init)
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        time.sleep(1.0)
        try:
            if abs(place(api)[0] + 33.45) < 0.1:
                break
        except (OSError, RuntimeError, KeyError):
            pass
    else:
        sys.exit("the Cessna's flight never came")
    time.sleep(5.0)
    # The menu may come up late, over a flight begun from a pause, and under it nothing is started (2026-12-28).
    for _ in range(10):
        before = api.get("sim/time/total_running_time_sec")
        time.sleep(1.0)
        if api.get("sim/time/total_running_time_sec") > before:
            break
        unpause(api)
        api.command("sim/operation/pause_off")  # a flight begun from a paused one stays paused under the menu
    else:
        sys.exit("the Cessna's flight does not run")
    time.sleep(2.0)


def place_of(folder):
    """An adventure's place in the window's list, from 0: the installed plugin's in their order, then the pilot's own."""
    names = []
    for home in (os.path.join(DEFAULT_DIR, "Resources", "plugins", "PythonPlugins", "xp_gliding", "assets", "adventures"),
                 os.path.join(DEFAULT_DIR, "Output", "xp-gliding", "adventures")):
        names += [os.path.basename(path) for path in find_adventures(home)]
    return names.index(os.path.basename(os.path.normpath(folder)))


def choose(api, folder):
    """The window open on this adventure's card, whichever was left chosen. True if it is."""
    wanted = place_of(folder)
    if not api.get(G + "adventures/page"):
        api.command(G + "adventures/toggle")
        time.sleep(1.5)
    for _ in range(30):
        if api.get(G + "adventures/chosen") == wanted:
            return True
        api.command(G + "adventures/next")
        time.sleep(0.7)
    return False


def until(api, stage, seconds):
    """Seconds until the adventure is at the stage, or None if it stopped or never came."""
    begun = time.monotonic()
    while time.monotonic() < begun + seconds:
        try:
            now = int(api.get(G + "adventures/stage"))
            if now == stage:
                return time.monotonic() - begun
            if now == 5:
                return None
        except (OSError, RuntimeError):  # X-Plane answers nothing while it loads
            pass
        time.sleep(0.25)
    return None


def flown(api, label, shots):
    took = until(api, 3, 420.0)
    check(f"{label}, ready and paused", took is not None and api.get("sim/time/paused"),
          "never" if took is None else f"after {took:.1f} s")
    if took is None:
        return
    lenses, there = int(api.get(G + "wave/lenses")), api.get(P + "elevation")
    api.command(G + "adventures/toggle")  # the window away: what the pilot sees
    time.sleep(1.0)
    if shots:
        screenshot(api, f"{label} ready")
    check(f"{label}, the lenticular there before the pilot has the stick", lenses > 0, f"{lenses} lenses")
    seen = []

    def on_step(v, pilot):
        seen.append((3.6 * 0.514444 * v[P + "indicated_airspeed"], api.get("sim/flightmodel/forces/g_nrml")))

    # The test pilot is there, waiting, when the pause goes: as somebody with a hand on the stick.
    threading.Timer(1.5, lambda: XPlaneWebAPI(timeout=60.0).command(G + "adventures/take_over")).start()
    reason, _ = Pilot(api).run(85.0, FLOWN_S, None, settle_s=1.0, on_step=on_step, quiet=True)
    stick_centred(api)
    kmh, g = zip(*seen)
    check(f"{label}, {FLOWN_S:.0f} s with the test pilot", reason == "time" and 75 < min(kmh) and max(kmh) < 100
          and 0.5 < min(g) and max(g) < 1.5,
          f"{min(kmh):.0f}-{max(kmh):.0f} km/h, {min(g):.2f}-{max(g):.2f} g, "
          f"{api.get(P + 'elevation') - there:+.0f} m, wave {api.get(G + 'wave/w_ms'):+.2f} m/s")


def main(shots):
    api, before = XPlaneWebAPI(timeout=60.0), config()
    cessna(api)
    his = {name: api.get(G + name) for name in SETTINGS}
    here, clock = place(api), api.get("sim/time/local_time_sec")
    if not choose(api, "bishop-first-wave"):
        sys.exit("the card was never chosen: another one would be flown")
    if shots:
        screenshot(api, "card")
    check("the card open, the flight as it was",
          math.dist(place(api), here) < 1e-4 and api.get("sim/time/local_time_sec") - clock < 30
          and his == {name: api.get(G + name) for name in SETTINGS}, "same place, clock and settings")
    flights = int(api.get(G + "adventures/flights"))
    api.command(G + "adventures/fly")
    flown(api, "first", shots)
    check("its settings in use", (api.get(G + "wave_ms"), api.get(G + "thermals_enabled"), api.get(G + "seed")) == (3.0, 0, 7),
          {name: api.get(G + name) for name in SETTINGS})
    api.command(G + "adventures/fly")
    flown(api, "again", shots)
    check("two flights begun", int(api.get(G + "adventures/flights")) == flights + 2, api.get(G + "adventures/flights"))
    check("config.json while it is flown", config() == before, "the pilot's")
    cessna(api)
    now = {name: api.get(G + name) for name in SETTINGS}
    check("another flight: the pilot's settings back", now == his and int(api.get(G + "adventures/stage")) == 0, now)
    check("config.json at the end", config() == before, "the pilot's")
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main("--shots" in sys.argv[1:]))
