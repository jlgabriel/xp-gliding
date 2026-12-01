"""Weather lab: X-Plane's weather read on a grid of places around the aircraft.

Measurement tool, not part of the plugin (experiment E1 of X-Plane's sky). `run_wx.py install`
copies this file to `PythonPlugins/`; restart X-Plane, then drive it with `run_wx.py`.

Writable datarefs under `xpg_wxlab/`:

  grid_n      places per side of the square grid (default 9)
  grid_km     the grid's side (default 40), centred on the aircraft
  grid_msl_m  0 (default): the three heights below; above 0: one height, in metres above sea level
  dump        write a number n > 0: read the weather at every place of the grid, at three heights
              above the ground under the aircraft (300, 1000 and 2000 m), and write it all to
              Output/xp-gliding/wxlab/wx_<n>.json. Done in the next flight loop, paused or not.

  cam_north_m, cam_east_m, cam_alt_m, cam_pitch_deg, cam_heading_deg
              where the camera goes: metres north and east of the aircraft (as it was when `cam`
              was written), metres above sea level, pitch (-90 straight down, +90 straight up)
              and heading
  cam         write 1: take the camera there and hold it; write 0: give it back

Read only: `done` (the last n written), `errors`, `calls`, `call_us_mean`, `call_us_max`,
`cam_lat`, `cam_lon` (where the camera was put, in degrees, as doubles).

`getWeatherAtLocation` is documented as not for every frame; here it is called in one burst on
request, which is what the experiment measures (its cost per call is in the file).
License: GPL-3.0-or-later.
"""

import json
import math
import os
import time
import traceback

import xp

LAB = "xpg_wxlab"
HEIGHTS_AGL_M = (300.0, 1000.0, 2000.0)
M_PER_DEG = 111320.0
# Fields of XPLMWeatherInfo_t as XPPython3 4.8.0 lists them (xp_typing.py).
SCALARS = ("detail_found", "temperature_alt", "dewpoint_alt", "pressure_alt", "precip_rate_alt",
           "wind_dir_alt", "wind_spd_alt", "turbulence_alt", "wave_height", "wave_length", "wave_dir",
           "wave_speed", "visibility", "precip_rate", "thermal_climb", "pressure_sl", "troposphere_alt",
           "troposphere_temp", "age", "radius_nm", "max_altitude_msl_ft", "snow_coverage_pct")
WIND = ("alt_msl", "speed", "direction", "gust_speed", "shear", "turbulence")
# The SDK names the top `alt_top`; XPPython3 4.8.0's xp_typing.py says `alt_type`, which no object has
# (every dump before 2026-11-29 has it null).
CLOUD = ("cloud_type", "coverage", "alt_top", "alt_base")


def plain(info):
    """A weather info object as a dict of numbers and lists, whatever fields it has."""
    out = {name: getattr(info, name, None) for name in SCALARS}
    out["wind_layers"] = [{k: getattr(w, k, None) for k in WIND} for w in getattr(info, "wind_layers", ())]
    out["cloud_layers"] = [{k: getattr(c, k, None) for k in CLOUD} for c in getattr(info, "cloud_layers", ())]
    out["temp_layers"] = list(getattr(info, "temp_layers", ()))
    out["dewp_layers"] = list(getattr(info, "dewp_layers", ()))
    return out


class Lab:
    def __init__(self):
        self.values = {"grid_n": 9.0, "grid_km": 40.0, "grid_msl_m": 0.0, "cam_north_m": 0.0, "cam_east_m": 0.0,
                       "cam_alt_m": 10000.0, "cam_pitch_deg": -90.0, "cam_heading_deg": 0.0}
        self.camera_at = None
        self.pending = []
        self.done = 0
        self.errors = 0
        self.calls = []
        self.refs = []
        self.out_dir = os.path.join(xp.getSystemPath(), "Output", "xp-gliding", "wxlab")
        self.lat = xp.findDataRef("sim/flightmodel/position/latitude")
        self.lon = xp.findDataRef("sim/flightmodel/position/longitude")
        self.msl = xp.findDataRef("sim/flightmodel/position/elevation")
        self.agl = xp.findDataRef("sim/flightmodel/position/y_agl")
        for name in self.values:
            self.refs.append(xp.registerDataAccessor(
                f"{LAB}/{name}", xp.Type_Float, 1, readFloat=lambda n: self.values[n],
                writeFloat=self.write_value, readRefCon=name, writeRefCon=name))
        self.refs.append(xp.registerDataAccessor(
            f"{LAB}/dump", xp.Type_Int, 1, readInt=lambda _: 0, writeInt=self.ask))
        self.refs.append(xp.registerDataAccessor(
            f"{LAB}/cam", xp.Type_Int, 1, readInt=lambda _: int(self.camera_at is not None),
            writeInt=lambda _, v: self.pending.append(-1 if v else -2)))
        for name, k in (("cam_lat", 0), ("cam_lon", 1)):
            self.refs.append(xp.registerDataAccessor(
                f"{LAB}/{name}", xp.Type_Double, 0,
                readDouble=lambda kk: self.camera_at[kk] if self.camera_at else 0.0, readRefCon=k))
        for name, read in (("done", lambda _: self.done), ("errors", lambda _: self.errors),
                           ("calls", lambda _: len(self.calls))):
            self.refs.append(xp.registerDataAccessor(f"{LAB}/{name}", xp.Type_Int, 0, readInt=read))
        for name, read in (("call_us_mean", lambda _: sum(self.calls) / len(self.calls) if self.calls else 0.0),
                           ("call_us_max", lambda _: max(self.calls, default=0.0))):
            self.refs.append(xp.registerDataAccessor(f"{LAB}/{name}", xp.Type_Float, 0, readFloat=read))
        self.floop = xp.createFlightLoop(self.loop, xp.FlightLoop_Phase_BeforeFlightModel, None)
        xp.scheduleFlightLoop(self.floop, -1)

    def write_value(self, name, value):
        self.values[name] = value

    def ask(self, _, value):
        """Writes come at any moment; the work happens in the flight loop."""
        if value > 0:
            self.pending.append(int(value))

    def dump(self, tag):
        lat0 = xp.getDatad(self.lat)
        lon0 = xp.getDatad(self.lon)
        ground = xp.getDatad(self.msl) - xp.getDataf(self.agl)
        n = max(1, int(self.values["grid_n"]))
        side_m = self.values["grid_km"] * 1000.0
        step = side_m / (n - 1) if n > 1 else 0.0
        cos_lat = math.cos(math.radians(lat0))
        msl = self.values["grid_msl_m"]
        heights = (msl - ground,) if msl > 0.0 else HEIGHTS_AGL_M
        samples = []
        self.calls = []
        for i in range(n):
            for j in range(n):
                north = -side_m / 2.0 + i * step
                east = -side_m / 2.0 + j * step
                lat = lat0 + north / M_PER_DEG
                lon = lon0 + east / (M_PER_DEG * cos_lat)
                for h in heights:
                    t0 = time.perf_counter()
                    info = xp.getWeatherAtLocation(lat, lon, ground + h)
                    self.calls.append((time.perf_counter() - t0) * 1e6)
                    samples.append({"i": i, "j": j, "north_m": north, "east_m": east, "lat": lat,
                                    "lon": lon, "alt_m": ground + h, "agl_m": h,
                                    "info": None if info is None else plain(info)})
        os.makedirs(self.out_dir, exist_ok=True)
        path = os.path.join(self.out_dir, f"wx_{tag}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"tag": tag, "lat": lat0, "lon": lon0, "ground_m": ground, "grid_n": n,
                       "grid_km": self.values["grid_km"], "heights_agl_m": heights,
                       "call_us": self.calls, "samples": samples}, f)
        self.done = tag

    def take_camera(self):
        v = self.values
        lat0 = xp.getDatad(self.lat)
        lon0 = xp.getDatad(self.lon)
        lat = lat0 + v["cam_north_m"] / M_PER_DEG
        lon = lon0 + v["cam_east_m"] / (M_PER_DEG * math.cos(math.radians(lat0)))
        self.camera_at = (lat, lon, v["cam_alt_m"], v["cam_pitch_deg"], v["cam_heading_deg"])
        xp.controlCamera(xp.ControlCameraForever, self.camera)

    def release_camera(self):
        xp.dontControlCamera()
        self.camera_at = None

    def camera(self, position, losing, _):
        if losing or position is None or self.camera_at is None:
            return 0
        lat, lon, alt, pitch, heading = self.camera_at
        position[0], position[1], position[2] = xp.worldToLocal(lat, lon, alt)
        position[3], position[4], position[5], position[6] = pitch, heading, 0.0, 1.0
        return 1

    def loop(self, *_):
        try:
            while self.pending:
                job = self.pending.pop(0)
                if job == -1:
                    self.take_camera()
                elif job == -2:
                    self.release_camera()
                else:
                    self.dump(job)
        except Exception:
            self.errors += 1
            xp.log("wxlab: " + traceback.format_exc())
        return -1

    def stop(self):
        xp.dontControlCamera()
        xp.destroyFlightLoop(self.floop)
        for ref in self.refs:
            xp.unregisterDataAccessor(ref)


class PythonInterface:
    def XPluginStart(self):
        self.lab = Lab()
        return "xp-gliding weather lab", "jlgabriel.xp_gliding.wxlab", "X-Plane's weather on a grid."

    def XPluginStop(self):
        self.lab.stop()

    def XPluginEnable(self):
        return 1

    def XPluginDisable(self):
        pass

    def XPluginReceiveMessage(self, inFromWho, inMessage, inParam):
        pass
