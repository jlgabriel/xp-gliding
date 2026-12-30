"""An adventure X-Plane refuses, in X-Plane: the flight there was goes on as it was.

Usage (X-Plane running, at its main menu or in a flight; XP-Gliding installed):
    python tools/testpilot/check_refused_adventure.py

Makes an adventure of its own in the pilot's folder, `zz-refused`, and removes it at the end. With an airfield that
does not exist it is refused: first in a paused flight with the Cessna 172 at Tobalaba. Then it is Bishop's, flown,
and its file changed under it, so that asking for it again is refused: ready and paused, with the oxygen turned on
then as the card says, and taken over. At the end the Cessna again. Prints PASS or FAIL for each.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from check_adventure import G, SETTINGS, cessna, check, choose, config, place, results, until  # noqa: E402
from restart_xplane import DEFAULT_DIR  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

SHIPPED = os.path.join(os.path.dirname(os.path.dirname(HERE)), "xp_gliding", "assets", "adventures")
OURS = os.path.join(DEFAULT_DIR, "Output", "xp-gliding", "adventures", "zz-refused")
LOG = os.path.join(DEFAULT_DIR, "XPPython3Log.txt")
PAUSED, OXYGEN = "sim/time/paused", G + "oxygen_enabled"


def write(nowhere):
    source = "santiago-first-triangle" if nowhere else "bishop-first-wave"
    with open(os.path.join(SHIPPED, source, "flight.json"), encoding="utf-8") as f:
        data = json.load(f)
    data.update(id="zz-refused", name="A test, removed at its end")
    if nowhere:
        data["start"]["airport_id"] = "ZZZZ9"
        shutil.copy(os.path.join(SHIPPED, source, "task.cup"), OURS)
    with open(os.path.join(OURS, "flight.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)


def refused(api, label, stage):
    """Asked for, and refused: the stage, the settings, the place and the pause as before."""
    names = SETTINGS + ("tow_release_m", "computer_enabled", "oxygen_enabled", "adventures/flights")
    before = {name: api.get(G + name) for name in names}
    here, paused = place(api), api.get(PAUSED)
    since = os.path.getsize(LOG)
    api.command(G + "adventures/fly")
    said, end = "", time.monotonic() + 60.0
    while "not started" not in said and time.monotonic() < end:
        time.sleep(0.5)
        with open(LOG, encoding="utf-8", errors="replace") as f:
            f.seek(since)
            said = f.read()
    time.sleep(0.5)
    print("     ", said.strip().replace("\n", "\n      "), flush=True)
    now = {name: api.get(G + name) for name in names}
    check(f"{label}: refused", "not started" in said and "Traceback" not in said, f"stage {api.get(G + 'adventures/stage')}")
    check(f"{label}: as it was", now == before and api.get(PAUSED) == paused and api.get(G + "adventures/stage") == stage
          and max(abs(a - b) for a, b in zip(place(api), here)) < 0.02, dict(now, paused=api.get(PAUSED)))


def main():
    api, before = XPlaneWebAPI(timeout=60.0), config()
    os.makedirs(OURS)  # an error if there is one already: not ours to write over
    try:
        write(nowhere=True)
        cessna(api)
        his = {name: api.get(G + name) for name in SETTINGS}
        if not choose(api, OURS):
            sys.exit("the card was never chosen: another one would be flown")
        check("the card chosen", True, api.get(G + "adventures/chosen"))
        api.command("sim/operation/pause_on")
        time.sleep(1.0)
        refused(api, "the Cessna, paused", 5)
        api.command("sim/operation/pause_off")
        write(nowhere=False)
        api.command(G + "adventures/fly")
        took = until(api, 3, 420.0)
        check("Bishop, ready and paused", took is not None and api.get(PAUSED), took)
        check("its settings in use", (api.get(G + "wave_ms"), api.get(G + "thermals_enabled"), api.get(G + "seed")) == (3.0, 0, 7), "")
        api.command(G + "oxygen/toggle")
        time.sleep(1.0)
        check("the oxygen on in the pause", api.get(OXYGEN) == 1, api.get(OXYGEN))
        write(nowhere=True)
        refused(api, "ready", 3)
        api.command(G + "adventures/take_over")
        time.sleep(1.0)
        check("taken over, the oxygen still on", api.get(G + "adventures/stage") == 4 and api.get(OXYGEN) == 1, api.get(OXYGEN))
        refused(api, "flown", 4)
        cessna(api)
        now = {name: api.get(G + name) for name in SETTINGS}
        check("another flight: the pilot's settings back", now == his and api.get(G + "adventures/stage") == 0, now)
        check("config.json at the end", config() == before, "the pilot's")
    finally:
        shutil.rmtree(OURS)
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
