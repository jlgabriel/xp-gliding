"""The tow of an imported Soaring Adventure, held against what the importer reckons when it chooses the sky.

Usage (X-Plane running, at its main menu or in a flight; XP-Gliding installed):
    python tools/testpilot/check_import_tow.py <the adventure's folder> [--shots]

The adventure is chosen in the window and flown. On the runway the wind is held against the file's. The test pilot follows the tug
to the release on the card, and flies on until 7 minutes after the start, when `choose_seed` first counts clouds. Told: the
tow's height against `climbed`, how far the sky has gone against `carried`, and the clouds within 3 km of the
runway, those the plugin draws against the seed's count: the one kept when it was imported, and one made again with the
ground, the clock and the wind of this flight. Then those the pilot has: within 3 km of the glider, and the nearest, at the
release and at the end. X-Plane is left paused. Prints PASS or FAIL for each.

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
CALM_KT = 0.5  # asked for less than this, the wind has no direction
TOW_OFF_M = 75.0  # from `climbed` on the tow: seen up to 50 m under it, 12 s of climb


def the_sky(api, begun):
    """The plugin's thermals now, read before another writing of the same file: (s after the start, the glider's place, them)."""
    s, here = api.get(CLOCK) - begun, (api.get(cs.LAT), api.get(cs.LON))
    api.command(G + "debug/write_thermals")
    time.sleep(0.5)
    with open(os.path.join(DEFAULT_DIR, "Output", "xp-gliding", "thermals.json"), encoding="utf-8") as f:
        return s, here, json.load(f)["thermals"]


def clouds_round(thermals, lat, lon):
    """(thermals within 3 km, those with a cloud drawn, those of them grown as `choose_seed` counts, m to the nearest grown
    at any distance or None)."""
    frame, rows = geo.LocalFrame(lat, lon), []
    for th in thermals:
        grown = th["cloud"] and 0.15 <= th["birth_s"] / (th["birth_s"] - th["death_s"]) <= 0.75
        rows.append((math.hypot(*frame.to_enu(th["lat"], th["lon"])), bool(th["cloud"]), grown))
    near = [row for row in rows if row[0] < NEAR_M]
    return len(near), sum(row[1] for row in near), sum(row[2] for row in near), min((row[0] for row in rows if row[2]), default=None)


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
    if not a.on_tow:
        sys.exit(f"{a.name} begins in the air: this is for a tow")
    chosen = choose(api, folder)
    check("the card chosen", chosen, a.name)
    if not chosen:  # another one would be flown
        return 1
    if shots:
        screenshot(api, "card")
    if the_start(api, a.id, shots) is None:
        return 1
    x, z = api.get(cs.WX), api.get(cs.WZ)
    blows, asked = (math.hypot(x, z) / KT_TO_MS, math.degrees(math.atan2(-x, z)) % 360.0), a.wind_at(a.msl_m)
    wanted = math.hypot(*asked) / KT_TO_MS, math.degrees(math.atan2(-asked[0], -asked[1])) % 360.0
    as_asked = blows[0] < 2.0 * CALM_KT if wanted[0] < CALM_KT else (
        abs((blows[1] - wanted[1] + 180.0) % 360.0 - 180.0) < 15.0 and 0.4 * wanted[0] < blows[0] < 1.2 * wanted[0])
    check("the wind at the field", as_asked,
          f"{blows[0]:.1f} kt from {blows[1]:.0f}, asked for {wanted[0]:.1f} from {wanted[1]:.0f}; runway {a.runway}, "
          f"heading {api.get(P + 'psi'):.0f}")
    ground = api.get(P + "elevation") - api.get(P + "y_agl")
    trace, line, release = Trace(3600.0 * a.hour), a.task.points[0], a.launch["tow_release_m"]
    time.sleep(1.0)
    cs.tow(api, release, (line.lat, line.lon), crosses=False)
    at_release = the_sky(api, trace.begun)
    left = COUNTED_S - (api.get(CLOCK) - trace.begun)
    if left > 5.0:
        Pilot(api).run(95.0, left, Course(api.get(P + "psi")), settle_s=1.0, min_agl=150.0, quiet=True)
        stick_centred(api)
    at_end = the_sky(api, trace.begun)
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
    zero, on_tow, worst = trace.rows[0], 0.0, 0.0
    for t, (east, north) in zip(times, ssc.carried(wind, base, times, release)):
        row = trace.at(t)
        gone = ((row[DLON]) * 111132.0 * math.cos(math.radians(a.lat)), row[DLAT] * 111132.0)
        apart = row[cs.MSL] - a.msl_m - ssc.climbed(t, release), math.hypot(gone[0] - east, gone[1] - north)
        worst = max(worst, apart[1])
        if t <= off["s"]:
            on_tow = max(on_tow, abs(apart[0]))
        print(f"      {t:4.0f}: {row[cs.MSL] - a.msl_m:4.0f} / {ssc.climbed(t, release):4.0f} m; "
              f"({gone[0]:+.0f}, {gone[1]:+.0f}) / ({east:+.0f}, {north:+.0f}) m, {apart[1]:.0f} apart")
    print(f"      the sky's offset as the trace begins, {zero['s']:.0f} s: ({zero[DLON] * 111132.0 * math.cos(math.radians(a.lat)):+.0f}, {zero[DLAT] * 111132.0:+.0f}) m")
    check(f"the tow as high as reckoned, to {TOW_OFF_M:.0f} m", on_tow <= TOW_OFF_M, f"{on_tow:.0f} m at most up to the release")
    check("the sky where it was reckoned, to 500 m", worst < 500.0, f"{worst:.0f} m at most")

    if a.sky["blue_day"] or not a.sky["thermals_enabled"]:
        print("      no cumulus in this day: none counted")
        return told()
    for when, (s, here, thermals) in (("the release", at_release), ("the end", at_end)):
        _, _, grown, nearest = clouds_round(thermals, *here)
        print(f"      from the glider at {when}, {s:.0f} s, {here[0]:.5f} {here[1]:.5f}: {grown} clouds grown within 3 km, "
              + ("none in the sky" if nearest is None else f"the nearest at {nearest / 1000.0:.1f} km"))
    clock, _, thermals = at_end
    near, drawn, grown, _ = clouds_round(thermals, a.lat, a.lon)
    with open(os.path.join(folder, ssc.IMPORT_FILE), encoding="utf-8") as f:
        kept = json.load(f).get("reckoned", {})  # not in one imported before 2026-12-30
    print(f"      reckoned when imported: {kept or 'not kept'}; in this flight UTC{api_zone(api) / 3600.0:+g}, ground {ground:.1f} m")
    way = [(ssc.TOW_S + extra, a.lat, a.lon) for extra in (0.0, 180.0, 420.0)]
    _, counted = run(ssc.choose_seed(way, a.day_of_year, 3600.0 * a.hour - api_zone(api), a.sky["zi_m"], wind, base, [a.sky["seed"]], release))
    check("clouds near the field as the seed's count", abs(grown - counted[0]) <= 1, f"at {clock:.0f} s {near} thermals within 3 km of the runway, "
          f"{drawn} with a cloud drawn, {grown} of those grown; `choose_seed` counts {counted} for 7, 10 and 14 minutes")
    return told()


def told():
    print(f"{sum(results)} of {len(results)} pass; left there, paused")
    return 0 if all(results) else 1


def api_zone(api):
    """The place's clock from UTC (s)."""
    zone = api.get(CLOCK) - api.get("sim/time/zulu_time_sec")
    return round((zone + 43200.0) % 86400.0 - 43200.0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], "--shots" in sys.argv[2:]))
