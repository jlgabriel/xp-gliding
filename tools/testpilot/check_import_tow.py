"""The tow of an imported Soaring Adventure, held against what the importer reckons when it chooses the sky.

Usage (X-Plane running, at its main menu or in a flight; XP-Gliding installed):
    python tools/testpilot/check_import_tow.py <the adventure's folder> [--shots]

The adventure is chosen in the window and flown. On the runway the wind is held against the file's. The test pilot follows the tug
to the release on the card, and flies on until 7 minutes after the start, when `choose_seed` first counts clouds. Told: the
tow's height against `climbed`, how far the sky has gone against `carried`, and the clouds within 3 km of the
runway, those the plugin draws against the seed's count. X-Plane is left paused. Prints PASS or FAIL for each.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import json
import math
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

import check_santiago as cs  # noqa: E402
from check_adventure import G, P, check, choose, results  # noqa: E402
from check_bishop import stick_centred  # noqa: E402
from check_tow_adventure import the_start  # noqa: E402
from pilot import Pilot  # noqa: E402
from probe_tow import screenshot  # noqa: E402
from restart_xplane import DEFAULT_DIR  # noqa: E402
from slope_flight import Course  # noqa: E402
from xpweb import XPlaneStream, XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.adventure import KT_TO_MS, read_adventure  # noqa: E402
from xp_gliding.engine import daycycle, geo  # noqa: E402
from xp_gliding.engine.streets import wanted as wanted_streets  # noqa: E402
from xp_gliding.ssc import flight as ssc  # noqa: E402
from xp_gliding.ssc import run  # noqa: E402

CLOCK = "sim/time/local_time_sec"
DLAT, DLON = G + "wind/dlat_deg", G + "wind/dlon_deg"
SEEN = (CLOCK, cs.LAT, cs.LON, cs.MSL, cs.HEIGHT, cs.TOWING, cs.WX, cs.WZ, DLAT, DLON)
COUNTED_S = 420.0  # the first count of `choose_seed`
NEAR_M = 3000.0


class Trace:
    """What the flight does, twice a second, from before the tug goes."""

    def __init__(self, begun):
        self.begun, self.rows, self.on = begun, [], True
        self.thread = threading.Thread(target=self._watch, daemon=True)
        self.thread.start()

    def _watch(self):
        stream = XPlaneStream(XPlaneWebAPI(timeout=60.0), SEEN)
        try:
            stream.wait_for(SEEN, timeout=10.0)
            while self.on:
                v, _ = stream.snapshot()
                self.rows.append({"s": v[CLOCK] - self.begun, **v})
                time.sleep(0.5)
        finally:
            stream.close()

    def stop(self):
        self.on = False
        self.thread.join(timeout=5.0)

    def at(self, s):
        return min(self.rows, key=lambda row: abs(row["s"] - s))


def main(folder, shots):
    api, a = XPlaneWebAPI(timeout=60.0), read_adventure(folder)
    check("the card chosen", choose(api, folder), a.name)
    if shots:
        screenshot(api, "card")
    if the_start(api, a.id, shots) is None:
        return 1
    x, z = api.get(cs.WX), api.get(cs.WZ)
    blows, asked = (math.hypot(x, z) / KT_TO_MS, math.degrees(math.atan2(-x, z)) % 360.0), a.wind_at(a.msl_m)
    wanted = math.hypot(*asked) / KT_TO_MS, math.degrees(math.atan2(-asked[0], -asked[1])) % 360.0
    check("the wind at the field", abs((blows[1] - wanted[1] + 180.0) % 360.0 - 180.0) < 15.0 and 0.4 * wanted[0] < blows[0] < 1.2 * wanted[0],
          f"{blows[0]:.1f} kt from {blows[1]:.0f}, asked for {wanted[0]:.1f} from {wanted[1]:.0f}; runway {a.runway}, "
          f"heading {api.get(P + 'psi'):.0f}")
    ground = api.get(P + "elevation") - api.get(P + "y_agl")
    trace, line, release = Trace(3600.0 * a.hour), a.task.points[0], a.launch["tow_release_m"]
    time.sleep(1.0)
    cs.tow(api, release, (line.lat, line.lon), crosses=False)
    left = COUNTED_S - (api.get(CLOCK) - trace.begun)
    if left > 5.0:
        Pilot(api).run(95.0, left, Course(api.get(P + "psi")), settle_s=1.0, min_agl=150.0, quiet=True)
        stick_centred(api)
    api.command(G + "debug/write_thermals")
    clock = api.get(CLOCK) - trace.begun
    time.sleep(0.5)
    api.command("sim/operation/pause_on")
    trace.stop()
    if shots:
        screenshot(api, "when the clouds are counted")

    wind = ssc.over([(alt, kt, deg) for alt, kt, deg in a.wind], ground)
    first_base = ssc.BASE_ZZI * a.sky["zi_m"] * daycycle.DayCycle(a.day_of_year).depth_share(a.lat, a.lon, 3600.0 * a.hour - api_zone(api))
    print(f"      the ground at the start {ground:.0f} m, the field's height {a.msl_m:.0f}; streets {api.get(G + 'streets/strength'):.2f}, reckoned {wanted_streets(*wind, first_base)[0]:.2f}")
    towed = [row for row in trace.rows if row[cs.TOWING]]
    begun, off = towed[0]["s"], towed[-1]
    late = next(row["s"] for row in towed if row[cs.HEIGHT] > 100.0) - (ssc.TAKEOFF_S + 100.0 / ssc.tugs.CLIMB_MS)
    print(f"      the tug went {begun:.0f} s after the start; released at {off['s']:.0f} s, tug {off[cs.HEIGHT]:.0f} m, glider {off[cs.MSL] - a.msl_m:.0f} m over the field, "
          f"at {off[cs.LAT]:.5f} {off[cs.LON]:.5f}; 100 m passed {late:+.0f} s from `climbed`")
    print("      s after the start: glider over the field / climbed; the sky gone (east, north) / carried")
    base = a.sky["zi_m"] * ssc.BASE_ZZI * daycycle.DayCycle(a.day_of_year).depth_share(a.lat, a.lon, 3600.0 * a.hour - api_zone(api) + ssc.BASE_AFTER_S)
    times = [t for t in (60.0, 120.0, 180.0, 240.0, 300.0, 360.0, 420.0) if t <= trace.rows[-1]["s"] + 1.0]
    zero, worst = trace.rows[0], (0.0, 0.0)
    for t, (east, north) in zip(times, ssc.carried(wind, base, times, release)):
        row = trace.at(t)
        gone = ((row[DLON]) * 111132.0 * math.cos(math.radians(a.lat)), row[DLAT] * 111132.0)
        apart = row[cs.MSL] - a.msl_m - ssc.climbed(t, release), math.hypot(gone[0] - east, gone[1] - north)
        worst = max(worst[0], abs(apart[0])), max(worst[1], apart[1])
        print(f"      {t:4.0f}: {row[cs.MSL] - a.msl_m:4.0f} / {ssc.climbed(t, release):4.0f} m; "
              f"({gone[0]:+.0f}, {gone[1]:+.0f}) / ({east:+.0f}, {north:+.0f}) m, {apart[1]:.0f} apart")
    print(f"      the sky's offset as the trace begins, {zero['s']:.0f} s: ({zero[DLON] * 111132.0 * math.cos(math.radians(a.lat)):+.0f}, {zero[DLAT] * 111132.0:+.0f}) m")
    check("the sky where it was reckoned, to 500 m", worst[1] < 500.0, f"{worst[1]:.0f} m at most")

    with open(os.path.join(DEFAULT_DIR, "Output", "xp-gliding", "thermals.json"), encoding="utf-8") as f:
        sky = json.load(f)
    frame = geo.LocalFrame(a.lat, a.lon)
    near = [th for th in sky["thermals"] if math.hypot(*frame.to_enu(th["lat"], th["lon"])) < NEAR_M]
    drawn = [th for th in near if th["cloud"]]
    grown = [th for th in drawn if 0.15 <= th["birth_s"] / (th["birth_s"] - th["death_s"]) <= 0.75]
    way = [(ssc.TOW_S + extra, a.lat, a.lon) for extra in (0.0, 180.0, 420.0)]
    _, counted = run(ssc.choose_seed(way, a.day_of_year, 3600.0 * a.hour - api_zone(api), a.sky["zi_m"], wind, base, [a.sky["seed"]], release))
    check("clouds near the field as the seed's count", abs(len(grown) - counted[0]) <= 1, f"at {clock:.0f} s {len(near)} thermals within 3 km of the runway, "
          f"{len(drawn)} with a cloud drawn, {len(grown)} of those grown; `choose_seed` counted {counted} for 7, 10 and 14 minutes")
    print(f"{sum(results)} of {len(results)} pass; left there, paused")
    return 0 if all(results) else 1


def api_zone(api):
    """The place's clock from UTC (s)."""
    zone = api.get(CLOCK) - api.get("sim/time/zulu_time_sec")
    return round((zone + 43200.0) % 86400.0 - 43200.0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "--shots" in sys.argv[2:]))
