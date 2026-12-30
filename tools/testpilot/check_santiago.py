"""Santiago: First Triangle in X-Plane: the start behind the tug, the tow, the task round, home, and again.

Usage (X-Plane running, at its main menu or in a flight; XP-Gliding installed):
    python tools/testpilot/check_santiago.py [--shots] [--short]

Begins with the Cessna 172 at Tobalaba. Then the card is chosen and flown: the glider on the runway behind the
tug, not paused. The test pilot follows the tug along its whole route and releases at the height on the card
(some four minutes). The way round is not flown: the glider is put before the start line and before each point,
on its way, and flown through each, then put on the runway. The window has to say it is completed. Then the
same start again, for the same thermals at the same minute, and the Cessna: the pilot's settings back and
config.json never changed. --short: released at 120 m instead, for the rest in some three minutes. Prints PASS or FAIL for each.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

from check_adventure import G, P, cessna, check, choose, config, results, until  # noqa: E402
from check_bishop import stick_centred  # noqa: E402
from check_launches import fly as follow  # noqa: E402
from pilot import AGL, IAS, KT_TO_KMH, OVERRIDES, Pilot, release  # noqa: E402
from probe_tow import screenshot  # noqa: E402
from probe_tug_winch import BASE, GX, GY, GZ, PSI, SIM_TIME, TOWING, TX, TY, TZ, clamp  # noqa: E402
from restart_xplane import DEFAULT_DIR  # noqa: E402
from xpweb import XPlaneStream, XPlaneWebAPI  # noqa: E402

from xp_gliding.adapter.adventure import read_adventure  # noqa: E402
from xp_gliding.nav.geodesy import bearing_deg, destination, distance_m  # noqa: E402

FOLDER = os.path.join(os.path.dirname(os.path.dirname(HERE)), "xp_gliding", "assets", "adventures", "santiago-first-triangle")
LOG = os.path.join(DEFAULT_DIR, "XPPython3Log.txt")
SETTINGS = ("seed", "wstar_ms", "zi_m", "tow/route_choice", "tow_release_m", "computer_enabled", "hud_enabled")
LAT, LON, MSL = P + "latitude", P + "longitude", P + "elevation"
WX, WZ = "sim/weather/aircraft/wind_now_x_msc", "sim/weather/aircraft/wind_now_z_msc"
SKY = ("thermals_alive", "nearest/distance_m", "nearest/bearing_deg", "nearest/core_ms")
NAV, HEIGHT, PHASE = G + "computer/nav_index", G + "tug/height_m", G + "tug/phase"
# (before the point m, on the way to it; height m) for the start line and each point after it
WAY = ((400.0, 1300.0), (1000.0, 1950.0), (1000.0, 1500.0), (1000.0, 1150.0))


def said(since):
    with open(LOG, encoding="utf-8", errors="replace") as f:
        f.seek(since)
        return [line.strip() for line in f if "adventure santiago" in line or "Traceback" in line or "error" in line]


def the_start(api, label, shots):
    """Asked and there. {sky dataref: value} some seconds after, on the runway, or None."""
    api.command(G + "adventures/fly")
    took = until(api, 4, 420.0)
    if took is None:
        check(f"{label}, on the runway", False, f"stage {api.get(G + 'adventures/stage')}")
        return None
    begun = api.get("sim/time/local_time_sec")
    time.sleep(6.0)
    check(f"{label}, on the runway and running", not api.get("sim/time/paused")
          and api.get("sim/time/local_time_sec") - begun > 3.0 and api.get(AGL) < 3.0, f"after {took:.1f} s")
    check(f"{label}, the tug ours and waiting", api.get(PHASE) == 0 and not api.get(TOWING),
          f"phase {api.get(PHASE)}, route {api.get(G + 'tug/route')}")
    check(f"{label}, the computer with the task", api.get(G + "computer/window") == 1 and api.get(NAV) == 0
          and api.get(G + "computer_enabled") == 1, f"point {api.get(NAV)}")
    if shots:
        screenshot(api, f"{label}, on the runway")
    while api.get("sim/time/local_time_sec") < 14 * 3600 + 25.0:
        time.sleep(0.2)
    return dict({name: api.get(G + name) for name in SKY}, t=api.get("sim/time/local_time_sec"))


def tow(api, release_m, line, short=False, shots=False, go="sim/flight_controls/park_brake_release", crosses=True):
    """The whole tow, released 3 s after the tug is at its height. go: the command that lets the tug off.
    crosses: the circuit goes over the start line, as Santiago's does; crossings are counted in its direction."""
    names = BASE + (LAT, LON, MSL, WX, WZ, NAV, HEIGHT, PHASE, G + "wind/dlat_deg", G + "wind/dlon_deg")
    stream = XPlaneStream(api, names)
    stream.wait_for(names, timeout=10.0)
    time.sleep(0.5)
    v, _ = stream.snapshot()
    runway, begun, top, winds, crossed, points = v[PSI], v[SIM_TIME], None, [], 0, set()
    here = v[LAT], v[LON]
    stream.set_many({name: 1 for name in OVERRIDES})
    try:
        api.command(go)
        shown = not shots
        # The Super Cub climbs with the ASK 21 at 2.2 m/s.
        end, airborne, before = time.monotonic() + max(420.0, 120.0 + release_m / 1.8), False, None
        while time.monotonic() < end:
            time.sleep(0.02)
            v, _ = stream.snapshot()
            airborne = airborne or v[AGL] > 1.0
            heading = math.degrees(math.atan2(v[TX] - v[GX], -(v[TZ] - v[GZ]))) if airborne else runway
            pitch = (clamp(3.0 + 0.4 * (v[TY] + 2.0 - v[GY]), 12.0) if airborne
                     else None if v[IAS] * KT_TO_KMH < 70.0 else 10.0)
            stream.set_many(follow(v, heading, pitch))
            if airborne and not shown:
                shown = True
                api.command("sim/operation/screenshot")
            winds.append((v[MSL], math.hypot(v[WX], v[WZ])))
            points.add(int(v[NAV]))
            ahead = math.cos(math.radians(bearing_deg(*line, v[LAT], v[LON]) - 344.0)) > 0.0
            crossed += before is False and ahead and distance_m(*line, v[LAT], v[LON]) < 1000.0
            before = ahead
            if top is None and v[HEIGHT] >= release_m - 3.0:
                top = v[SIM_TIME]
            if airborne and not v[TOWING] or short and v[AGL] > 120.0 or top is not None and v[SIM_TIME] - top > 3.0:
                break
        api.command("sim/flight_controls/glider_tow_release")
        time.sleep(1.5)
        v, _ = stream.snapshot()
    finally:
        stream.close()
        release(api)
    took, off = v[SIM_TIME] - begun, distance_m(*here, v[LAT], v[LON])
    speeds = [w for _, w in winds]
    check("the tow", not v[TOWING] and (short or top is not None and abs(v[HEIGHT] - release_m) < 80.0),
          f"released after {took:.0f} s at {v[MSL]:.0f} m, {v[HEIGHT]:.0f} m over the field, {v[AGL]:.0f} m over the ground, {off / 1000.0:.1f} km "
          f"toward {bearing_deg(*here, v[LAT], v[LON]):.0f} from the start of the roll")
    if crosses:
        check("the line crossed with the tug is no start", (crossed > 0 or short) and points == {0}, f"{crossed} times, points seen {points}")
    else:
        check("no start on the tow", points == {0}, f"points seen {points}")
    drift = math.hypot(v[G + "wind/dlat_deg"] * 111195.0, v[G + "wind/dlon_deg"] * 111195.0 * math.cos(math.radians(here[0])))
    print(f"      wind at the glider {min(speeds) / 0.514444:.1f}-{max(speeds) / 0.514444:.1f} kt; "
          f"the sky's offset {drift:.0f} m", flush=True)


def put(api, lat, lon, msl, heading, kmh):
    """The glider elsewhere, level, in a pause. Flat-earth from where it is, near enough here."""
    api.command("sim/operation/pause_on")
    time.sleep(0.4)
    a, b = api.get(LAT), api.get(LON)
    d, away = distance_m(a, b, lat, lon), math.radians(bearing_deg(a, b, lat, lon))
    x, y, z = (api.get(name) for name in (GX, GY, GZ))
    psi, half, v = math.radians(heading), math.radians(heading) / 2.0, kmh / 3.6
    wx, wz = (api.get(WX), api.get(WZ)) if kmh else (0.0, 0.0)
    api.set(P + "q", [math.cos(half), 0.0, 0.0, math.sin(half)])
    for name, value in ((GX, x + d * math.sin(away)), (GY, y + msl - api.get(MSL)), (GZ, z - d * math.cos(away)),
                        (P + "local_vx", v * math.sin(psi) + wx), (P + "local_vy", 0.0),
                        (P + "local_vz", -v * math.cos(psi) + wz), (P + "P", 0.0), (P + "Q", 0.0), (P + "R", 0.0)):
        api.set(name, value)
    api.command("sim/operation/pause_off")


def way_round(api, points, shots):
    for i, (before, msl) in enumerate(WAY):
        course = 344.0 if i == 0 else bearing_deg(*points[i - 1], *points[i])
        lat, lon = destination(*points[i], course + 180.0, before)
        put(api, lat, lon, msl, course, 125.0)
        reason, _ = Pilot(api).run(110.0, 60.0, settle_s=1.0, min_agl=100.0, bank_limit=60.0, quiet=True,
                                   until=lambda v, pilot, i=i: pilot.flown > (30.0 if i == len(WAY) - 1 else 5.0)
                                   and (i == len(WAY) - 1 or api.get(NAV) != i))
        time.sleep(0.5)
        if i < len(WAY) - 1:  # the finish has no next point: the window tells it
            check(f"point {i} taken by flying it", api.get(NAV) != i, f"{reason}; now to point {api.get(NAV)}")
        if shots and i == 1:
            api.command(G + "adventures/toggle")
            time.sleep(1.0)
            screenshot(api, "on the way, the window opened")
            api.command(G + "adventures/toggle")


def main(shots, short):
    api, before = XPlaneWebAPI(timeout=60.0), config()
    since = os.path.getsize(LOG)
    santiago = read_adventure(FOLDER)
    points = [(p.lat, p.lon) for p in santiago.task.points]
    cessna(api)
    his = {name: api.get(G + name) for name in SETTINGS}
    chosen = choose(api, FOLDER)
    if not chosen:
        sys.exit("the card was never chosen: another one would be flown")
    if shots:
        screenshot(api, "card")
    check("the card chosen, nothing changed", chosen
          and his == {name: api.get(G + name) for name in SETTINGS}, his)
    first = the_start(api, "first", shots)
    if first is None:
        return 1
    home = [api.get(name) for name in (LAT, LON, MSL, PSI)]
    check("config.json while it is flown", config() == before, "the pilot's")
    tow(api, santiago.launch["tow_release_m"], points[0], short, shots)
    if shots:
        screenshot(api, "released")
    way_round(api, points, shots)
    put(api, home[0], home[1], home[2] + 30.0, home[3], 0.0)  # near first: the earth is not flat
    time.sleep(0.3)
    put(api, home[0], home[1], home[2] + 0.3, home[3], 0.0)
    stick_centred(api)
    time.sleep(6.0)
    if shots:
        screenshot(api, "landed")
    lines = said(since)
    check("completed and landed, told", any("Completed" in line and "Landed at" in line for line in lines), lines[-3:])
    again = the_start(api, "again", shots)
    if again is not None:
        check("the same thermals at the same minute", first["thermals_alive"] == again["thermals_alive"]
              and abs(first["nearest/distance_m"] - again["nearest/distance_m"]) < 15.0
              and abs(first["nearest/core_ms"] - again["nearest/core_ms"]) < 0.05, f"{first} / {again}")
    cessna(api)
    now = {name: api.get(G + name) for name in SETTINGS}
    check("another flight: the pilot's settings back", now == his and api.get(G + "adventures/stage") == 0, now)
    check("config.json at the end", config() == before, "the pilot's")
    wrong = [line for line in said(since) if "Traceback" in line or "error" in line]
    check("no error in the log", not wrong, wrong[:3])
    print(f"{sum(results)} of {len(results)} pass")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main("--shots" in sys.argv[1:], "--short" in sys.argv[1:]))
