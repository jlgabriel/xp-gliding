"""Experiment E1 of X-Plane's sky: what X-Plane's weather gives, and whether any of it varies at
the scale of one cloud.

Usage (from the repository root, with the repository's venv):
    python tools/wxlab/run_wx.py install          # copy the lab plugin; then restart X-Plane
    python tools/wxlab/run_wx.py run [--only TEXT] [--out FILE]
    python tools/wxlab/run_wx.py analyze FILE
    python tools/wxlab/run_wx.py e1b [--santiago]   # E1b: pictures against the cover field
    python tools/wxlab/run_wx.py heights [--above 8000,15000,25000,40000]   # pictures from higher up
    python tools/wxlab/run_wx.py e2 [--minutes 6]    # E2: do the clouds move, change, come back?
    python tools/wxlab/run_wx.py e2analyze [FILE]
    python tools/wxlab/run_wx.py e7 [--wind-after 120]   # E7: X-Plane's RADR points and precip_rate_alt
    python tools/wxlab/run_wx.py e7analyze [FILE] [--pictures DIR]   #     against a picture from above
    python tools/wxlab/run_wx.py uninstall

`run` starts each case in the air in the Laminar Cessna 172 (not a glider, so xp-gliding leaves
X-Plane's thermal rate alone), pauses, waits for the weather to arrive, reads every weather dataref
through the web API, asks the lab plugin (`PI_xpg_wxlab.py`) to read `getWeatherAtLocation` on a
9 x 9 grid 40 km wide at 300, 1000 and 2000 m above the ground, and saves it all in one JSON file.
`analyze` prints, per case, the datarefs that matter and how much each field of the grid varies.

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import glob
import json
import math
import os
import shutil
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "tools", "testpilot"))

from airstart import KHOB, air_start, weather  # noqa: E402
from xpweb import XPlaneWebAPI  # noqa: E402

XPLANE = os.environ.get("XPLANE_DIR", r"D:\Laminar\XP12-Last-Release\X-Plane 12")
PLUGINS = os.path.join(XPLANE, "Resources", "plugins", "PythonPlugins")
LAB_FILE = os.path.join(PLUGINS, "PI_xpg_wxlab.py")
DUMPS = os.path.join(XPLANE, "Output", "xp-gliding", "wxlab")
C172 = "Aircraft/Laminar Research/Cessna 172 SP/Cessna_172SP.acf"
C172_PAYLOAD = [85.0, 0, 0, 0, 0, 0, 0, 0, 0]
SANTIAGO = (-33.46, -70.55, 560.0)
FT = 0.3048
A = "sim/weather/aircraft/"
R = "sim/weather/region/"
DATAREFS = (
    A + "cloud_type", A + "cloud_coverage_percent", A + "cloud_base_msl_m", A + "cloud_tops_msl_m",
    A + "temperatures_aloft_deg_c", A + "dewpoint_deg_c", A + "wind_altitude_msl_m", A + "wind_speed_kts",
    A + "wind_direction_degt", A + "shear_speed_kts", A + "shear_direction_degt", A + "turbulence",
    A + "thermal_rate_ms", A + "relative_humidity_sealevel_percent", A + "temperature_ambient_deg_c",
    A + "tropo_alt_m", A + "tropo_temp_c", A + "visibility_reported_sm",
    R + "cloud_type", R + "cloud_coverage_percent", R + "cloud_base_msl_m", R + "cloud_tops_msl_m",
    R + "temperature_altitude_msl_m", R + "atmosphere_alt_levels_m", R + "temperatures_aloft_deg_c",
    R + "dewpoint_deg_c", R + "thermal_rate_ms", R + "rain_percent", R + "variability_pct",
    R + "change_mode", R + "weather_source", R + "weather_preset", R + "storm_dim", R + "storm_points",
    R + "sealevel_temperature_c", R + "visibility_reported_sm",
    "sim/flightmodel/position/elevation", "sim/flightmodel/position/y_agl",
    "sim/flightmodel/position/latitude", "sim/flightmodel/position/longitude",
)


def cumulus(lat, lon, elev, base_m, top_m, cover=0.4, thermal_fpm=0.0, wind=(), variation=0.0,
            temperature_c=None):
    wx = weather(lat, lon, elev, wind=wind, clouds=(("cumulus", cover, base_m / FT, top_m / FT),),
                 thermal_fpm=thermal_fpm, temperature_c=temperature_c)
    wx["variation_across_region_percentage"] = variation
    return wx


def cases():
    lat, lon, elev = KHOB
    wind = tuple((alt / FT, 15.0, 250.0, 0.0) for alt in (1500.0, 3000.0, 5000.0))
    return (
        ("khob_cu40", (lat, lon, elev), cumulus(lat, lon, elev, 2500.0, 3500.0)),
        ("khob_cu40_th400_wind", (lat, lon, elev),
         cumulus(lat, lon, elev, 2500.0, 3500.0, thermal_fpm=400.0, wind=wind)),
        ("khob_cu40_var50", (lat, lon, elev), cumulus(lat, lon, elev, 2500.0, 3500.0, variation=50.0)),
        ("khob_warm30_cu", (lat, lon, elev), cumulus(lat, lon, elev, 3000.0, 4000.0, cover=0.3,
                                                     temperature_c=30.0)),
        ("khob_real", (lat, lon, elev), "use_real_weather"),
        ("santiago_real", SANTIAGO, "use_real_weather"),
    )


def weather_arrived(api):
    dew = [d for d in api.get(A + "dewpoint_deg_c") if d > -99.0]
    return len(dew) >= 2


def run_case(api, label, place, wx, tag):
    la, lo, el = place
    print(f"== {label}", flush=True)
    air_start(api, el + 1500.0, 180.0, 90.0, la, lo, wx=wx, thermal_ms=None, settle_s=0.0,
              aircraft=C172, payload_kg=C172_PAYLOAD)
    api.command("sim/operation/pause_on")
    t0 = time.monotonic()
    time.sleep(8.0)
    while not weather_arrived(api) and time.monotonic() - t0 < 120.0:
        time.sleep(5.0)
    if wx == "use_real_weather":
        time.sleep(30.0)  # real weather has been seen to arrive in steps (phase5.md)
    print(f"  weather after {time.monotonic() - t0:.0f} s", flush=True)
    refs = {}
    for name in DATAREFS:
        try:
            refs[name] = api.get(name)
        except (KeyError, RuntimeError) as exc:
            refs[name] = f"error: {exc}"
    before = api.get("xpg_wxlab/done")
    api.set("xpg_wxlab/dump", tag)
    for _ in range(60):
        time.sleep(1.0)
        if api.get("xpg_wxlab/done") == tag:
            break
    else:
        raise TimeoutError(f"the lab did not dump (done {before}, errors {api.get('xpg_wxlab/errors')})")
    with open(os.path.join(DUMPS, f"wx_{tag}.json"), encoding="utf-8") as f:
        grid = json.load(f)
    print(f"  grid read: {len(grid['samples'])} calls, mean {statistics.mean(grid['call_us']):.0f} us, "
          f"max {max(grid['call_us']):.0f} us", flush=True)
    return {"label": label, "weather": wx, "datarefs": refs, "grid": grid}


def run(only, out):
    api = XPlaneWebAPI(timeout=30.0)
    results = []
    try:
        for k, (label, place, wx) in enumerate(cases(), start=1):
            if only and only not in label:
                continue
            results.append(run_case(api, label, place, wx, int(time.time()) % 100000 * 10 + k))
            with open(out, "w", encoding="utf-8") as f:
                json.dump(results, f)
    finally:
        api.command("sim/operation/pause_on")
    print("saved", out, flush=True)


def spread(values):
    vals = [v for v in values if isinstance(v, (int, float)) and not math.isnan(v)]
    if not vals:
        return "none"
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-6:
        return f"{lo:.3f} (constant)"
    return f"{lo:.3f} .. {hi:.3f} (sd {statistics.pstdev(vals):.3f})"


def fmt(v):
    if isinstance(v, list):
        return "[" + ", ".join(f"{x:.1f}" if isinstance(x, float) else str(x) for x in v) + "]"
    return f"{v:.3f}" if isinstance(v, float) else str(v)


def analyze(path):
    with open(path, encoding="utf-8") as f:
        results = json.load(f)
    show = (A + "cloud_type", A + "cloud_coverage_percent", A + "cloud_base_msl_m", A + "cloud_tops_msl_m",
            R + "temperature_altitude_msl_m", A + "temperatures_aloft_deg_c", A + "dewpoint_deg_c",
            A + "wind_speed_kts", A + "wind_direction_degt", R + "thermal_rate_ms", A + "thermal_rate_ms",
            R + "rain_percent", R + "variability_pct", R + "change_mode", R + "weather_source",
            R + "weather_preset", R + "storm_dim", "sim/flightmodel/position/elevation",
            "sim/flightmodel/position/y_agl")
    for case in results:
        print(f"\n=== {case['label']}")
        refs = case["datarefs"]
        for name in show:
            print(f"  {name.replace('sim/weather/', '')}: {fmt(refs.get(name))}")
        storms = refs.get(R + "storm_points")
        if isinstance(storms, list) and any(storms):
            print(f"  region/storm_points (nonzero): {fmt([s for s in storms if s])}")
        grid = case["grid"]
        print(f"  grid {grid['grid_n']}x{grid['grid_n']} over {grid['grid_km']} km, ground {grid['ground_m']:.0f} m; "
              f"call mean {statistics.mean(grid['call_us']):.0f} us, max {max(grid['call_us']):.0f} us")
        for h in grid["heights_agl_m"]:
            at = [s["info"] for s in grid["samples"] if s["agl_m"] == h and s["info"]]
            missing = sum(1 for s in grid["samples"] if s["agl_m"] == h and not s["info"])
            print(f"  -- {h:.0f} m AGL: {len(at)} answers, {missing} none")
            for field in ("detail_found", "thermal_climb", "temperature_alt", "dewpoint_alt", "wind_spd_alt",
                          "wind_dir_alt", "turbulence_alt", "precip_rate", "visibility", "age", "radius_nm"):
                print(f"     {field}: {spread([s.get(field) for s in at])}")
            for k in range(3):
                cov = [s["cloud_layers"][k]["coverage"] for s in at if len(s["cloud_layers"]) > k]
                base = [s["cloud_layers"][k]["alt_base"] for s in at if len(s["cloud_layers"]) > k]
                kind = [s["cloud_layers"][k]["cloud_type"] for s in at if len(s["cloud_layers"]) > k]
                top = [s["cloud_layers"][k].get("alt_top") for s in at if len(s["cloud_layers"]) > k]
                if any(c for c in cov if isinstance(c, (int, float))):
                    print(f"     cloud {k}: type {spread(kind)}; cover {spread(cov)}; base {spread(base)}; "
                          f"top {spread(top)}")
            if at:
                temps = at[len(at) // 2].get("temp_layers")
                dews = at[len(at) // 2].get("dewp_layers")
                print(f"     centre temp_layers {fmt(temps)}")
                print(f"     centre dewp_layers {fmt(dews)}")


SHOTS = os.path.join(XPLANE, "Output", "screenshots")
FOV = "sim/graphics/view/field_of_view_deg"


def screenshot(api):
    before = set(glob.glob(os.path.join(SHOTS, "*.png")))
    api.command("sim/operation/screenshot")
    for _ in range(50):
        time.sleep(0.2)
        new = set(glob.glob(os.path.join(SHOTS, "*.png"))) - before
        if new:
            path = new.pop()
            size = -1
            while size != os.path.getsize(path):  # X-Plane may still be writing it
                size = os.path.getsize(path)
                time.sleep(1.0)
            return path
    return None


def dump(api, n, km, tag):
    api.set("xpg_wxlab/grid_n", float(n))
    api.set("xpg_wxlab/grid_km", km)
    api.set("xpg_wxlab/dump", tag)
    for _ in range(60):
        time.sleep(1.0)
        if api.get("xpg_wxlab/done") == tag:
            break
    with open(os.path.join(DUMPS, f"wx_{tag}.json"), encoding="utf-8") as f:
        return json.load(f)


def cumulus_cover(info):
    """Cover of the layers that are mostly cumulus (type 1.5 or more) at one place."""
    return sum(c["coverage"] for c in info["cloud_layers"] if c["cloud_type"] >= 1.5)


def shoot(api, north, east, alt, pitch, settle_s):
    api.set("xpg_wxlab/cam_north_m", north)
    api.set("xpg_wxlab/cam_east_m", east)
    api.set("xpg_wxlab/cam_alt_m", alt)
    api.set("xpg_wxlab/cam_pitch_deg", pitch)
    api.set("xpg_wxlab/cam_heading_deg", 0.0)
    api.set("xpg_wxlab/cam", 1)
    time.sleep(settle_s)
    path = screenshot(api)
    return {"north_m": north, "east_m": east, "alt_m": alt, "pitch_deg": pitch, "heading_deg": 0.0,
            "lat": api.get("xpg_wxlab/cam_lat"), "lon": api.get("xpg_wxlab/cam_lon"), "file": path}


def e1b(out, place, settle_s, down_above_m):
    """Real weather: the cover field on a 20 km grid, then one picture straight down over all of it
    and one straight up from near the ground under its most and least cloudy points."""
    api = XPlaneWebAPI(timeout=30.0)
    la, lo, el = place
    air_start(api, el + 1500.0, 180.0, 90.0, la, lo, wx="use_real_weather", thermal_ms=None, settle_s=0.0,
              aircraft=C172, payload_kg=C172_PAYLOAD)
    api.command("sim/operation/pause_on")
    time.sleep(40.0)
    grid = dump(api, 41, 20.0, 990)
    at = {(s["i"], s["j"]): s for s in grid["samples"] if s["agl_m"] == 1000.0}
    inner = [s for (i, j), s in at.items() if 5 <= i <= 35 and 5 <= j <= 35]
    high = max(inner, key=lambda s: cumulus_cover(s["info"]))
    low = min(inner, key=lambda s: cumulus_cover(s["info"]))
    bases = [b for b, c in zip(api.get(A + "cloud_base_msl_m"), api.get(A + "cloud_coverage_percent")) if c > 0]
    tops = [t for t, c in zip(api.get(A + "cloud_tops_msl_m"), api.get(A + "cloud_coverage_percent")) if c > 0]
    fov = api.get(FOV)
    result = {"place": place, "grid_tag": 990, "fov_deg": fov,
              "window": [api.get("sim/graphics/view/window_width"), api.get("sim/graphics/view/window_height")],
              "layers": {"type": api.get(A + "cloud_type"), "cover": api.get(A + "cloud_coverage_percent"),
                         "base": api.get(A + "cloud_base_msl_m"), "top": api.get(A + "cloud_tops_msl_m")},
              "ground_m": grid["ground_m"], "shots": {}}
    print(f"  fov {fov:.1f}, layers bases {bases} tops {tops}", flush=True)
    print(f"  most cloudy {cumulus_cover(high['info']):.2f} at N {high['north_m']:.0f} E {high['east_m']:.0f}; "
          f"least {cumulus_cover(low['info']):.2f} at N {low['north_m']:.0f} E {low['east_m']:.0f}", flush=True)
    try:
        top = max(tops) if tops else 4000.0
        result["shots"]["down"] = shoot(api, 0.0, 0.0, top + down_above_m, -90.0, settle_s)
        for name, s in (("up_high", high), ("up_low", low)):
            result["shots"][name] = shoot(api, s["north_m"], s["east_m"], grid["ground_m"] + 300.0, 90.0, settle_s)
            result["shots"][name]["cumulus_cover"] = cumulus_cover(s["info"])
            result["shots"][name]["thermal_climb"] = s["info"]["thermal_climb"]
        for name, shot in result["shots"].items():
            print(f"  {name}: {shot['file']}", flush=True)
    finally:
        api.set("xpg_wxlab/cam", 0)
        api.command("sim/operation/pause_on")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f)
    print("saved", out, flush=True)


def heights(out, above_list, fov, variation, settle_s):
    """Weather set in X-Plane (cumulus 0.4 at 2500-3500 m over Hobbs): one picture straight down
    over the aircraft from each height above the clouds' tops, at one field of view."""
    api = XPlaneWebAPI(timeout=30.0)
    la, lo, el = KHOB
    top = 3500.0
    air_start(api, el + 1500.0, 180.0, 90.0, la, lo, wx=cumulus(la, lo, el, 2500.0, top, variation=variation),
              thermal_ms=None, settle_s=0.0, aircraft=C172, payload_kg=C172_PAYLOAD)
    api.command("sim/operation/pause_on")
    time.sleep(75.0)  # X-Plane's clouds take about a minute to settle
    fov0 = api.get(FOV)
    result = {"top_m": top, "base_m": 2500.0, "variation": variation, "fov": fov,
              "window": [api.get("sim/graphics/view/window_width"), api.get("sim/graphics/view/window_height")],
              "visibility_terrain_m": None, "shots": []}
    try:
        api.set(FOV, fov)
        for above in above_list:
            shot = shoot(api, 0.0, 0.0, top + above, -90.0, settle_s)
            shot["above_tops_m"] = above
            shot["visibility_terrain_m"] = api.get("sim/graphics/view/visibility_terrain_m")
            result["shots"].append(shot)
            print(f"  {above:6.0f} m above the tops: {shot['file']}", flush=True)
    finally:
        api.set("xpg_wxlab/cam", 0)
        api.set(FOV, fov0)
        api.command("sim/operation/pause_on")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f)
    print("saved", out, flush=True)


PLANEPATH = "sim/operation/override/override_planepath"


def hold_still(api, on):
    path = api.get(PLANEPATH)
    path[0] = on
    api.set(PLANEPATH, path)


def e2_series(api, label, wx, minutes, every_s, above_m, fov, settle_s=75.0):
    """One series: the C172 started at Hobbs and held still (`override_planepath`) while time runs,
    the camera fixed straight down `above_m` over the tops, one picture every `every_s`."""
    la, lo, el = KHOB
    print(f"== {label}", flush=True)
    air_start(api, el + 1500.0, 180.0, 90.0, la, lo, wx=wx, thermal_ms=None, settle_s=0.0,
              aircraft=C172, payload_kg=C172_PAYLOAD)
    api.command("sim/operation/pause_on")
    hold_still(api, 1)  # the aircraft stays where it is; the weather's time still runs
    fov_before = api.get(FOV)  # only there once a flight is loaded
    api.set(FOV, fov)
    api.set("xpg_wxlab/cam_north_m", 0.0)
    api.set("xpg_wxlab/cam_east_m", 0.0)
    api.set("xpg_wxlab/cam_alt_m", 3500.0 + above_m)
    api.set("xpg_wxlab/cam_pitch_deg", -90.0)
    api.set("xpg_wxlab/cam_heading_deg", 0.0)
    api.set("xpg_wxlab/cam", 1)
    api.command("sim/operation/pause_off")
    time.sleep(settle_s)  # X-Plane's clouds take about a minute to settle
    shots = []
    t0 = time.monotonic()
    for k in range(int(minutes * 60 / every_s) + 1):
        while time.monotonic() < t0 + k * every_s:
            time.sleep(0.2)
        path = screenshot(api)
        shots.append({"t_s": time.monotonic() - t0, "sim_s": api.get("sim/time/total_running_time_sec"),
                      "file": path})
        print(f"  {shots[-1]['t_s']:5.0f} s  {path}", flush=True)
    api.command("sim/operation/pause_on")
    return {"label": label, "fov_before": fov_before, "cam_lat": api.get("xpg_wxlab/cam_lat"), "cam_lon": api.get("xpg_wxlab/cam_lon"),
            "cam_alt_m": 3500.0 + above_m, "base_m": 2500.0, "top_m": 3500.0, "fov": fov,
            "window": [api.get("sim/graphics/view/window_width"), api.get("sim/graphics/view/window_height")],
            "wx": wx, "shots": shots}


def e2(out, minutes, every_s, above_m, fov):
    """Do X-Plane's clouds move and change in time, and come back the same on a reload?
    Calm, then 15 kt from 250 at every height, then the calm weather loaded again (one picture)."""
    api = XPlaneWebAPI(timeout=30.0)
    la, lo, el = KHOB
    wind = tuple((alt / FT, 15.0, 250.0, 0.0) for alt in (1500.0, 3000.0, 5000.0))
    result = {"series": []}
    try:
        result["series"].append(e2_series(api, "calm", cumulus(la, lo, el, 2500.0, 3500.0),
                                          minutes, every_s, above_m, fov))
        result["series"].append(e2_series(api, "wind 15 kt from 250", cumulus(la, lo, el, 2500.0, 3500.0, wind=wind),
                                          minutes, every_s, above_m, fov))
        result["series"].append(e2_series(api, "calm again", cumulus(la, lo, el, 2500.0, 3500.0),
                                          0.0, every_s, above_m, fov))
    finally:
        api.set("xpg_wxlab/cam", 0)
        hold_still(api, 0)
        if result["series"]:
            api.set(FOV, result["series"][0]["fov_before"])
        api.command("sim/operation/pause_on")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f)
        print("saved", out, flush=True)


def cloud_mask(path, step=4):
    """Bright and grey pixels (E1b's threshold: max channel over 0.75, saturation under 0.15),
    every `step`-th pixel."""
    import numpy as np
    from PIL import Image

    rgb = np.asarray(Image.open(path).convert("RGB"), dtype=np.float32)[::step, ::step] / 255.0
    hi, lo = rgb.max(axis=2), rgb.min(axis=2)
    return (hi > 0.75) & ((hi - lo) / np.maximum(hi, 1e-6) < 0.15)


def shift_between(a, b):
    """The shift (rows, cols) that best lays mask b on mask a, by phase correlation."""
    import numpy as np

    fa, fb = np.fft.fft2(a.astype(float)), np.fft.fft2(b.astype(float))
    r = fa * np.conj(fb)
    c = np.fft.ifft2(r / np.maximum(np.abs(r), 1e-9)).real
    i, j = np.unravel_index(np.argmax(c), c.shape)
    h, w = c.shape
    return (i - h if i > h // 2 else i), (j - w if j > w // 2 else j)


def iou(a, b):
    import numpy as np

    union = np.logical_or(a, b).sum()
    return float(np.logical_and(a, b).sum() / union) if union else 1.0


def e2_analyze(path, step=4):
    import numpy as np

    with open(path, encoding="utf-8") as f:
        result = json.load(f)
    first = {}
    for s in result["series"]:
        width_px = s["window"][0]
        dist = s["cam_alt_m"] - 0.5 * (s["base_m"] + s["top_m"])  # to the clouds' middle
        m_per_px = 2.0 * dist * math.tan(math.radians(s["fov"] / 2.0)) / width_px * step
        masks = [cloud_mask(sh["file"], step) for sh in s["shots"] if sh["file"]]
        first[s["label"]] = masks[0]
        print(f"== {s['label']}: {len(masks)} pictures, {m_per_px:.0f} m per cell, "
              f"cloud cover in picture {masks[0].mean():.2f}")
        t = [sh["t_s"] for sh in s["shots"]]
        for k in range(1, len(masks)):
            dy, dx = shift_between(masks[k], masks[0])
            moved = np.roll(masks[0], (dy, dx), axis=(0, 1))
            east, north = dx * m_per_px, -dy * m_per_px
            dt = t[k] - t[0]
            print(f"  {dt:5.0f} s: moved E {east:+6.0f} N {north:+6.0f} m ({math.hypot(east, north) / dt:4.1f} m/s, "
                  f"toward {math.degrees(math.atan2(east, north)) % 360:3.0f}); same as first, unmoved "
                  f"{iou(masks[k], masks[0]):.2f}, moved {iou(masks[k], moved):.2f}; "
                  f"against the last {iou(masks[k], masks[k - 1]):.2f}")
    if "calm" in first and "calm again" in first:
        a, b = first["calm"], first["calm again"]
        dy, dx = shift_between(b, a)
        print(f"== reload: first calm picture against the calm loaded again: IoU {iou(a, b):.2f}, "
              f"best shift ({dx}, {dy}) cells gives {iou(b, np.roll(a, (dy, dx), axis=(0, 1))):.2f}")


RADR_PORT = 49000
RADR_FIELDS = ("lon", "lat", "base_m", "top_m", "clouds", "precip")
M_PER_DEG = 111320.0


def radr_capture(seconds, per_frame=100, host="127.0.0.1"):
    """X-Plane's weather radar output (Laminar, "Exchanging Data with X-Plane", RADR): ask for
    `per_frame` points a frame, listen for `seconds`, ask for 0. Each point: lon, lat, cloud base and
    top (m MSL), clouds as seen from above and precipitation (ratios). Packets are "RADR", one byte,
    then whole points of six little-endian floats. The socket only ever waits for its own timeout:
    this runs outside X-Plane."""
    import socket
    import struct

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", 0))
    sock.settimeout(0.5)
    points, sizes, packets = {}, {}, 0
    t0 = time.monotonic()
    try:
        sock.sendto(b"RADR\x00" + str(per_frame).encode() + b"\x00", (host, RADR_PORT))
        while time.monotonic() - t0 < seconds:
            try:
                data, _ = sock.recvfrom(65536)
            except socket.timeout:
                continue
            sizes[len(data)] = sizes.get(len(data), 0) + 1
            if data[:4] != b"RADR":
                continue
            packets += 1
            body = data[5:]
            for k in range(len(body) // 24):
                p = dict(zip(RADR_FIELDS, struct.unpack_from("<6f", body, 24 * k)))
                p["t_s"] = time.monotonic() - t0
                points[(round(p["lat"] * 600), round(p["lon"] * 600))] = p  # the latest at each place
    finally:
        sock.sendto(b"RADR\x00" + b"0\x00", (host, RADR_PORT))
        sock.close()
    return {"points": list(points.values()), "packets": packets, "sizes": {str(k): v for k, v in sizes.items()},
            "seconds": seconds, "per_frame": per_frame}


def xplane_cpu_s():
    """X-Plane's process CPU time so far, in seconds (Windows)."""
    import subprocess

    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "(Get-Process X-Plane).TotalProcessorTime.TotalSeconds"],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip().splitlines()[0].replace(",", "."))


def radr_cost(seconds=20.0, per_frame=100):
    """X-Plane's CPU (cores busy, process total) over `seconds` without RADR, then with it on.
    The frame time says nothing at the 60 fps cap, so the process time is the measure."""
    def busy(fn):
        c0, t0 = xplane_cpu_s(), time.monotonic()
        fn()
        return (xplane_cpu_s() - c0) / (time.monotonic() - t0)

    off = busy(lambda: time.sleep(seconds))
    on = busy(lambda: radr_capture(seconds, per_frame))
    off2 = busy(lambda: time.sleep(seconds))
    print(f"  X-Plane CPU, cores busy: RADR off {off:.2f}, on ({per_frame} a frame) {on:.2f}, off again {off2:.2f}",
          flush=True)
    return {"off": off, "on": on, "off_again": off2, "seconds": seconds, "per_frame": per_frame}


def e7_capture(api, label, grid_alts, grid_n, grid_km, radr_s):
    """Now: one picture straight down from the held camera, X-Plane's RADR points, and
    `getWeatherAtLocation` on a grid at each height in `grid_alts` (m MSL)."""
    t = time.monotonic()
    shot = screenshot(api)
    print(f"  {label}: picture {shot}", flush=True)
    radr = radr_capture(radr_s)
    print(f"  {label}: RADR {len(radr['points'])} points in {radr['packets']} packets, sizes {radr['sizes']}",
          flush=True)
    grids = []
    for k, alt in enumerate(grid_alts):
        api.set("xpg_wxlab/grid_msl_m", alt)
        g = dump(api, grid_n, grid_km, int(time.time()) % 100000 * 10 + k)
        grids.append({"alt_m": alt, "lat": g["lat"], "lon": g["lon"], "call_us_mean": statistics.mean(g["call_us"]),
                      "samples": [{"north_m": s["north_m"], "east_m": s["east_m"], "lat": s["lat"], "lon": s["lon"],
                                   "precip_rate_alt": (s["info"] or {}).get("precip_rate_alt"),
                                   "cover": cumulus_cover(s["info"]) if s["info"] else None}
                                  for s in g["samples"]]})
        print(f"  {label}: grid at {alt:.0f} m, {len(g['samples'])} calls", flush=True)
    api.set("xpg_wxlab/grid_msl_m", 0.0)
    return {"label": label, "t_wall": t, "sim_s": api.get("sim/time/total_running_time_sec"), "file": shot,
            "radr": radr, "grids": grids}


def e7_series(api, label, wx, at_s, above_m, fov, grid_alts, grid_n, grid_km, radr_s, settle_s=75.0,
              cost_check=False):
    """The C172 held still over Hobbs with time running (as E2), the camera straight down
    `above_m` over the tops; a capture at each time in `at_s` after the clouds settle."""
    la, lo, el = KHOB
    print(f"== {label}", flush=True)
    air_start(api, el + 1500.0, 180.0, 90.0, la, lo, wx=wx, thermal_ms=None, settle_s=0.0,
              aircraft=C172, payload_kg=C172_PAYLOAD)
    api.command("sim/operation/pause_on")
    hold_still(api, 1)
    fov_before = api.get(FOV)
    api.set(FOV, fov)
    api.set("xpg_wxlab/cam_north_m", 0.0)
    api.set("xpg_wxlab/cam_east_m", 0.0)
    api.set("xpg_wxlab/cam_alt_m", 3500.0 + above_m)
    api.set("xpg_wxlab/cam_pitch_deg", -90.0)
    api.set("xpg_wxlab/cam_heading_deg", 0.0)
    api.set("xpg_wxlab/cam", 1)
    api.command("sim/operation/pause_off")
    time.sleep(settle_s)
    t0 = time.monotonic()
    caps = []
    for k, t in enumerate(at_s):
        while time.monotonic() < t0 + t:
            time.sleep(0.2)
        caps.append(e7_capture(api, f"{label} +{t:.0f} s", grid_alts, grid_n, grid_km, radr_s))
    cost = radr_cost() if cost_check else None
    api.command("sim/operation/pause_on")
    return {"label": label, "fov_before": fov_before, "cam_lat": api.get("xpg_wxlab/cam_lat"),
            "cam_lon": api.get("xpg_wxlab/cam_lon"), "cam_alt_m": 3500.0 + above_m, "base_m": 2500.0,
            "top_m": 3500.0, "fov": fov,
            "window": [api.get("sim/graphics/view/window_width"), api.get("sim/graphics/view/window_height")],
            "wx": wx, "captures": caps, "radr_cost": cost}


def e7(out, above_m, fov, wind_after_s, radr_s, grid_n, grid_km):
    """Does X-Plane say where it draws its clouds? RADR points and `precip_rate_alt` against a
    picture straight down: calm cumulus 0.4 at 2500-3500 m, then the same in 15 kt from 250 with a
    second capture `wind_after_s` later (do the RADR points follow the drifting clouds?)."""
    api = XPlaneWebAPI(timeout=30.0)
    la, lo, el = KHOB
    wind = tuple((alt / FT, 15.0, 250.0, 0.0) for alt in (1500.0, 3000.0, 5000.0))
    alts = (2600.0, 3000.0)
    result = {"series": []}
    try:
        result["series"].append(e7_series(api, "calm", cumulus(la, lo, el, 2500.0, 3500.0), (0.0,),
                                          above_m, fov, alts, grid_n, grid_km, radr_s, cost_check=True))
        result["series"].append(e7_series(api, "wind 15 kt from 250", cumulus(la, lo, el, 2500.0, 3500.0, wind=wind),
                                          (0.0, wind_after_s), above_m, fov, alts, grid_n, grid_km, radr_s))
    finally:
        api.set("xpg_wxlab/cam", 0)
        hold_still(api, 0)
        if result["series"]:
            api.set(FOV, result["series"][0]["fov_before"])
        api.command("sim/operation/pause_on")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(result, f)
        print("saved", out, flush=True)


def install():
    shutil.copy(os.path.join(HERE, "PI_xpg_wxlab.py"), PLUGINS)
    print("installed", LAB_FILE, "- restart X-Plane to load it")


def uninstall():
    if os.path.exists(LAB_FILE):
        os.remove(LAB_FILE)
    for cached in glob.glob(os.path.join(PLUGINS, "__pycache__", "PI_xpg_wxlab*")):
        os.remove(cached)
    print("removed the lab from", PLUGINS)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("install")
    sub.add_parser("uninstall")
    r = sub.add_parser("run")
    r.add_argument("--only", default="")
    r.add_argument("--out", default=os.path.join(DUMPS, "e1.json"))
    a = sub.add_parser("analyze")
    a.add_argument("path")
    b = sub.add_parser("e1b")
    b.add_argument("--out", default=os.path.join(DUMPS, "e1b.json"))
    b.add_argument("--santiago", action="store_true", help="at Santiago instead of Hobbs")
    b.add_argument("--settle", type=float, default=8.0, help="seconds for the view to draw before a shot")
    b.add_argument("--above", type=float, default=10000.0, help="metres above the clouds' tops, looking down")
    c = sub.add_parser("heights")
    c.add_argument("--out", default=os.path.join(DUMPS, "heights.json"))
    c.add_argument("--above", default="8000,15000,25000,40000", help="metres above the tops, comma-separated")
    c.add_argument("--fov", type=float, default=110.0)
    c.add_argument("--variation", type=float, default=0.0)
    c.add_argument("--settle", type=float, default=10.0)
    d = sub.add_parser("e2")
    d.add_argument("--out", default=os.path.join(DUMPS, "e2.json"))
    d.add_argument("--minutes", type=float, default=6.0)
    d.add_argument("--every", type=float, default=30.0)
    d.add_argument("--above", type=float, default=15000.0, help="metres above the tops, looking down")
    d.add_argument("--fov", type=float, default=110.0)
    e = sub.add_parser("e2analyze")
    e.add_argument("path", nargs="?", default=os.path.join(DUMPS, "e2.json"))
    g = sub.add_parser("e7")
    g.add_argument("--out", default=os.path.join(DUMPS, "e7.json"))
    g.add_argument("--above", type=float, default=15000.0, help="metres above the tops, looking down")
    g.add_argument("--fov", type=float, default=110.0)
    g.add_argument("--wind-after", type=float, default=120.0, help="seconds between the two wind captures")
    g.add_argument("--radr", type=float, default=30.0, help="seconds to listen to RADR per capture")
    g.add_argument("--grid-n", type=int, default=49)
    g.add_argument("--grid-km", type=float, default=24.0)
    h = sub.add_parser("e7analyze")
    h.add_argument("path", nargs="?", default=os.path.join(DUMPS, "e7.json"))
    h.add_argument("--pictures", default="", help="folder for overlay pictures")
    args = p.parse_args()
    if args.cmd == "e7":
        e7(args.out, args.above, args.fov, args.wind_after, args.radr, args.grid_n, args.grid_km)
        return
    if args.cmd == "e7analyze":
        import e7analyze
        e7analyze.analyze(args.path, args.pictures)
        return
    if args.cmd == "e2":
        e2(args.out, args.minutes, args.every, args.above, args.fov)
        return
    if args.cmd == "e2analyze":
        e2_analyze(args.path)
        return
    if args.cmd == "heights":
        heights(args.out, [float(x) for x in args.above.split(",")], args.fov, args.variation, args.settle)
        return
    if args.cmd == "e1b":
        e1b(args.out, SANTIAGO if args.santiago else KHOB, args.settle, args.above)
        return
    if args.cmd == "install":
        install()
    elif args.cmd == "uninstall":
        uninstall()
    elif args.cmd == "run":
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        run(args.only, args.out)
    else:
        analyze(args.path)


if __name__ == "__main__":
    main()
