"""Can a plugin start a prepared flight from inside X-Plane, and start it again?

Measurement plugin, not part of XP-Gliding. The command `xpg_flightprobe/start` reads
`Output/xpg-flightprobe/request.json`:

  {"label": "first", "init": {...Flight Initialization API...},
   "datarefs": {"xp_gliding/seed": 7}, "hour": 13.0, "marks_s": [20, 60]}

and, in the next frame before the flight model, writes the datarefs and calls `xp.initFlight`.
Everything seen from then on goes to `events.jsonl` in the same folder, one line each with the
wall clock: the call and what it gave, each message X-Plane sends, twice a second the state of
the flight, and at each mark (seconds of the day after `hour`) the thermals XP-Gliding writes
(`xp_gliding/debug/write_thermals`), kept as `thermals-<label>-<mark>.json`.

License: GPL-3.0-or-later.
"""

import json
import os
import shutil
import time
import traceback

from XPPython3 import xp

TAG = "[xpg-flightprobe]"
SAMPLE_S = 0.5
P = "sim/flightmodel/position/"
G = "xp_gliding/"
FLOATS = {
    "theta": P + "theta", "psi": P + "psi", "agl": P + "y_agl", "ias": P + "indicated_airspeed",
    "gs": P + "groundspeed", "hour_s": "sim/time/local_time_sec", "zulu_s": "sim/time/zulu_time_sec",
    "wind_x": "sim/weather/aircraft/wind_now_x_msc", "wind_z": "sim/weather/aircraft/wind_now_z_msc",
    "brake": "sim/cockpit2/controls/parking_brake_ratio", "mass": "sim/flightmodel/weight/m_total",
    "zi_m": G + "zi_m", "wstar": G + "wstar_ms", "release_m": G + "tow_release_m",
    "drift_dlat": G + "wind/dlat_deg", "drift_dlon": G + "wind/dlon_deg",
    "sky_wind_e": G + "wind/e_ms", "sky_wind_n": G + "wind/n_ms",
    "streets": G + "streets/strength", "tug_height": G + "tug/height_m",
}
INTS = {
    "paused": "sim/time/paused", "day": "sim/time/local_date_days",
    "towing": "sim/flightmodel2/misc/tow_in_progress",
    "seed": G + "seed", "active": G + "active", "tug_phase": G + "tug/phase",
    "tug_route": G + "tug/route", "route_choice": G + "tow/route_choice", "tow_state": G + "tow/state",
    "oxygen": G + "oxygen_enabled", "clouds": G + "clouds/count",
}
DOUBLES = {"lat": P + "latitude", "lon": P + "longitude", "msl": P + "elevation"}
MESSAGES = {getattr(xp, name): name for name in dir(xp) if name.startswith("MSG_")}


class PythonInterface:
    def XPluginStart(self):
        self.folder = os.path.join(xp.getSystemPath(), "Output", "xpg-flightprobe")
        os.makedirs(self.folder, exist_ok=True)
        self.pending = None
        self.label, self.marks, self.hour_s = "", [], 0.0
        self.copy = None
        self.next_sample = 0.0
        self.refs = {}
        self.cmd = xp.createCommand("xpg_flightprobe/start", "XP-Gliding flight probe: start the requested flight")
        xp.registerCommandHandler(self.cmd, self.on_start, 1, None)
        self.loop = xp.createFlightLoop(self.frame, xp.FlightLoop_Phase_BeforeFlightModel, None)
        return "XP-Gliding flight probe", "xpgliding.flightprobe", "Starts a prepared flight and records it"

    def XPluginEnable(self):
        xp.scheduleFlightLoop(self.loop, -1, 1)
        return 1

    def XPluginDisable(self):
        xp.scheduleFlightLoop(self.loop, 0, 1)

    def XPluginStop(self):
        xp.unregisterCommandHandler(self.cmd, self.on_start, 1, None)
        xp.destroyFlightLoop(self.loop)

    def XPluginReceiveMessage(self, who, message, param):
        if self.label:
            self.write("message", name=MESSAGES.get(message, str(message)),
                       param=param if isinstance(param, int) else str(param))

    def write(self, kind, **values):
        line = {"wall": round(time.monotonic(), 3), "label": self.label, "kind": kind, **values}
        with open(os.path.join(self.folder, "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")

    def on_start(self, command, phase, refcon):
        if phase == xp.CommandBegin:
            try:
                with open(os.path.join(self.folder, "request.json"), encoding="utf-8") as f:
                    self.pending = json.load(f)
            except (OSError, ValueError) as exc:
                print(f"{TAG} no request: {exc}")
        return 1

    def ref(self, name):
        found = self.refs.get(name)
        if found is None:
            found = self.refs[name] = xp.findDataRef(name)
        return found

    def state(self):
        out = {}
        for table, read in ((FLOATS, xp.getDataf), (INTS, xp.getDatai), (DOUBLES, xp.getDatad)):
            for key, name in table.items():
                ref = self.ref(name)
                if ref:
                    out[key] = round(read(ref), 6)
        return out

    def begin(self, request):
        self.label = request["label"]
        self.hour_s = 3600.0 * request["hour"]
        self.marks = sorted(request["marks_s"])
        self.copy = None
        self.write("before", **self.state())
        for name, value in request["datarefs"].items():
            ref = self.ref(name)
            if not ref:
                self.write("no dataref", name=name)
            elif isinstance(value, int):
                xp.setDatai(ref, value)
            else:
                xp.setDataf(ref, value)
        t0 = time.monotonic()
        try:
            result = xp.initFlight(request["init"])
            self.write("initFlight", result=result, took_s=round(time.monotonic() - t0, 3))
        except Exception as exc:
            self.marks = []
            self.write("initFlight failed", error=type(exc).__name__, code=str(getattr(exc, "code", "")),
                       text=str(getattr(exc, "message", exc)), took_s=round(time.monotonic() - t0, 3))
        self.write("after", **self.state())

    def frame(self, since, elapsed, counter, refcon):
        try:
            if self.pending is not None:
                request, self.pending = self.pending, None
                self.begin(request)
                return -1
            if not self.label:
                return -1
            now = time.monotonic()
            if self.copy is not None:  # the thermals asked for in the last frame
                mark, self.copy = self.copy, None
                shutil.copyfile(os.path.join(xp.getSystemPath(), "Output", "xp-gliding", "thermals.json"),
                                os.path.join(self.folder, f"thermals-{self.label}-{mark}.json"))
                self.write("mark", mark=mark, **self.state())
            hour_s = xp.getDataf(self.ref(FLOATS["hour_s"]))
            if self.marks and self.hour_s + self.marks[0] <= hour_s < self.hour_s + self.marks[0] + 30.0:
                self.copy = self.marks.pop(0)
                xp.commandOnce(xp.findCommand("xp_gliding/debug/write_thermals"))
            if now >= self.next_sample:
                self.next_sample = now + SAMPLE_S
                self.write("sample", **self.state())
        except Exception:
            print(f"{TAG} stopped:\n" + traceback.format_exc())
            self.label = ""
        return -1
