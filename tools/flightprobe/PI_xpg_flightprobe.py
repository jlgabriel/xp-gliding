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

With an "air" block the glider is flown from the air (Bishop's wave, 2026-12-24):

  "ready": {"wind_aloft_ms": [15.4, 0.5], "mass": [541, 2]},      asked, and how far it may be
  "air": {"place": true, "lat": , "lon": , "msl": , "heading": , "ias_kmh": 85,
          "settle": true, "theta": 5.4, "sink_ms": 1.0, "trim": 0.39, "wave": true, "record_s": 30}

`ready` is looked at every frame after loading, and the flight goes on when all of it has held for
READY_FRAMES: no fixed wait. Then `place` puts the glider in the air (`xp.placeUserAtLocation`),
or, without it, the "init" was already an air start. With `settle` the glider is held in steady
flight, its speed through the air, attitude and trim written every frame while the sim runs, until
the wind at the glider is the one of its height, the airspeed indicator reads what was asked (it
starts from zero and takes some seconds) and, with `wave`, the wave stands; then it is let go. A
pause does not do: X-Plane brings the wind at a new place only once it runs (2026-12-24). Without
`settle` X-Plane's own first seconds are left as they are. Every frame of `record_s` goes to `air-<label>.csv`, and the first frame at which each part
of the wave is there to `events.jsonl`.

License: GPL-3.0-or-later.
"""

import csv
import json
import math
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
# Every frame of the first seconds in the air.
FAST = {
    "t_sim": "sim/time/total_flight_time_sec", "ias_kt": P + "indicated_airspeed", "tas": P + "true_airspeed",
    "theta": P + "theta", "phi": P + "phi", "psi": P + "psi", "alpha": P + "alpha", "beta": P + "beta",
    "g_nrml": "sim/flightmodel/forces/g_nrml", "g_axil": "sim/flightmodel/forces/g_axil",
    "g_side": "sim/flightmodel/forces/g_side", "vy": P + "local_vy", "vx": P + "local_vx", "vz": P + "local_vz",
    "wind_x": "sim/weather/aircraft/wind_now_x_msc", "wind_z": "sim/weather/aircraft/wind_now_z_msc",
    "mass": "sim/flightmodel/weight/m_total", "trim": "sim/cockpit2/controls/elevator_trim",
    "wave_w": G + "wave/w_ms", "lift": G + "lift_ms", "wavelength": G + "wave/wavelength_m",
}
FAST_INTS = {
    "paused": "sim/time/paused", "wave_active": G + "wave/active", "wave_marks": G + "wave/marks",
    "wave_lenses": G + "wave/lenses", "survey_left": G + "wave/survey_left", "surveys": G + "wave/surveys",
}
READY_FRAMES = 10
READY_TIMEOUT_S = 90.0
SETTLE_TIMEOUT_S = 15.0
DOUBLES = {"lat": P + "latitude", "lon": P + "longitude", "msl": P + "elevation"}
MESSAGES = {getattr(xp, name): name for name in dir(xp) if name.startswith("MSG_")}


class PythonInterface:
    def XPluginStart(self):
        self.folder = os.path.join(xp.getSystemPath(), "Output", "xpg-flightprobe")
        os.makedirs(self.folder, exist_ok=True)
        self.pending = None
        self.label, self.marks, self.hour_s = "", [], 0.0
        self.copy = None
        self.stage, self.air, self.ready = "", None, {}
        self.fast, self.seen, self.held, self.t0 = [], set(), 0, 0.0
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

    def wind_aloft(self, msl_m):
        """(m/s toward the east, toward the south) X-Plane's layers give at this height, or None."""
        alts, speeds, froms = [], [], []
        xp.getDatavf(self.ref("sim/weather/aircraft/wind_altitude_msl_m"), alts, 0, 13)
        xp.getDatavf(self.ref("sim/weather/aircraft/wind_speed_kts"), speeds, 0, 13)
        xp.getDatavf(self.ref("sim/weather/aircraft/wind_direction_degt"), froms, 0, 13)
        layers = []
        for alt, speed, deg in zip(alts, speeds, froms):
            if layers and alt <= layers[-1][0]:
                break
            a = math.radians(deg)
            speed_ms = speed * 0.514444
            layers.append((alt, -speed_ms * math.sin(a), speed_ms * math.cos(a)))
        if not layers:
            return None
        if msl_m <= layers[0][0]:
            return layers[0][1:]
        for low, high in zip(layers, layers[1:]):
            if msl_m <= high[0]:
                k = (msl_m - low[0]) / (high[0] - low[0])
                return tuple(a + k * (b - a) for a, b in zip(low[1:], high[1:]))
        return layers[-1][1:]

    def asked_for(self):
        """What `ready` asks, as seen now: {name: (seen, is it as asked)}."""
        now = self.state()
        aloft = self.wind_aloft(self.air["msl"] if self.air else now["msl"])
        now["wind_aloft_ms"] = math.hypot(*aloft) if aloft else -1.0
        return {name: (round(now[name], 3), abs(now[name] - value) <= tolerance)
                for name, (value, tolerance) in self.ready.items()}

    def first(self, name, **values):
        """The first time something is seen in this flight, with the seconds since the last stage began."""
        if name not in self.seen:
            self.seen.add(name)
            self.write("first seen", what=name, stage=self.stage, after_s=round(time.monotonic() - self.t0, 3), **values)

    def enter(self, stage):
        self.stage, self.t0, self.held, self.seen = stage, time.monotonic(), 0, set()

    def set_flying(self):
        """The speed asked for, through the wind at the glider now; the attitude and the trim if given."""
        air = self.air
        density = (1.0 - 2.25577e-5 * air["msl"]) ** 4.2559  # over sea level's, ISA
        tas = air["ias_kmh"] / 3.6 / math.sqrt(density)
        h, down = math.radians(air["heading"]), air.get("sink_ms", 0.0)
        xp.setDataf(self.ref(P + "local_vx"), tas * math.sin(h) + xp.getDataf(self.ref(FLOATS["wind_x"])))
        xp.setDataf(self.ref(P + "local_vy"), -down)
        xp.setDataf(self.ref(P + "local_vz"), -tas * math.cos(h) + xp.getDataf(self.ref(FLOATS["wind_z"])))
        if "theta" in air:
            a, b = 0.5 * h, math.radians(0.5 * air["theta"])
            xp.setDatavf(self.ref(P + "q"), [math.cos(a) * math.cos(b), -math.sin(a) * math.sin(b),
                                             math.cos(a) * math.sin(b), math.sin(a) * math.cos(b)], 0, 4)
            for name in ("P", "Q", "R"):
                xp.setDataf(self.ref(P + name), 0.0)
        if "trim" in air:
            xp.setDataf(self.ref(FAST["trim"]), air["trim"])
        return tas

    def fly_stage(self):
        """One frame of the way to the air: loaded, ready, placed, let go, recorded."""
        air, after = self.air, time.monotonic() - self.t0
        if self.stage == "loaded":
            seen = self.asked_for()
            for name, (value, ok) in seen.items():
                if ok:
                    self.first(name, value=value)
            self.held = self.held + 1 if all(ok for _, ok in seen.values()) else 0
            if self.held < READY_FRAMES and after < READY_TIMEOUT_S:
                return
            self.write("ready" if self.held >= READY_FRAMES else "not ready", after_s=round(after, 3),
                       seen={name: value for name, (value, _) in seen.items()})
            if self.held < READY_FRAMES or air is None:
                self.stage = ""
                return
            if air.get("place"):
                t = time.monotonic()
                xp.placeUserAtLocation(air["lat"], air["lon"], air["msl"], air["heading"], air.get("speed_ms", 28.0))
                self.write("placed", took_s=round(time.monotonic() - t, 3), **self.state())
            self.enter("settling" if air.get("settle") else "flying")
            self.fast = []
        elif self.stage == "settling":
            aloft = self.wind_aloft(air["msl"])
            off = (math.hypot(xp.getDataf(self.ref(FLOATS["wind_x"])) - aloft[0],
                              xp.getDataf(self.ref(FLOATS["wind_z"])) - aloft[1]) if aloft else 99.0)
            ias = xp.getDataf(self.ref(FLOATS["ias"])) * 1.852
            stands = not air.get("wave") or (xp.getDatai(self.ref(FAST_INTS["wave_active"])) == 1
                                             and xp.getDatai(self.ref(FAST_INTS["survey_left"])) == 0)
            for name, ok in (("the wind here", off < 0.5), ("the airspeed", abs(ias - air["ias_kmh"]) < 1.5),
                             ("the wave", stands)):
                if ok:
                    self.first(name)
                else:
                    self.held = -1
            self.held += 1
            tas = self.set_flying()
            if self.held < READY_FRAMES and after < SETTLE_TIMEOUT_S:
                return
            self.write("let go", settled=self.held >= READY_FRAMES, after_s=round(after, 3), wind_off_ms=round(off, 3),
                       ias_kmh=round(ias, 1), tas=round(tas, 2), lat=xp.getDatad(self.ref(DOUBLES["lat"])),
                       lon=xp.getDatad(self.ref(DOUBLES["lon"])), msl=xp.getDatad(self.ref(DOUBLES["msl"])))
            self.enter("flying")
        if self.stage == "flying":
            row = {key: xp.getDataf(self.ref(name)) for key, name in FAST.items()}
            row.update({key: xp.getDatai(self.ref(name)) for key, name in FAST_INTS.items()})
            row.update({key: xp.getDatad(self.ref(name)) for key, name in DOUBLES.items()})
            row["wall"] = round(time.monotonic() - self.t0, 4)
            self.fast.append(row)
            if row["surveys"] and not row["survey_left"]:
                self.first("the ground probed", surveys=row["surveys"])
            if row["wave_active"]:
                self.first("the wave stands", w=round(row["wave_w"], 3))
            if row["wave_active"] and abs(row["wave_w"]) > 0.05:
                self.first("the wave lifts here", w=round(row["wave_w"], 3))
            if row["wave_marks"]:
                self.first("the band's marks", marks=row["wave_marks"])
            if row["wave_lenses"]:
                self.first("the lenticular", lenses=row["wave_lenses"])
            if self.fast[-1]["t_sim"] - self.fast[0]["t_sim"] >= air["record_s"]:
                with open(os.path.join(self.folder, f"air-{self.label}.csv"), "w", newline="", encoding="utf-8") as f:
                    out = csv.DictWriter(f, fieldnames=list(self.fast[0]))
                    out.writeheader()
                    out.writerows({k: round(v, 6) for k, v in r.items()} for r in self.fast)
                self.write("recorded", frames=len(self.fast), **self.state())
                self.stage = ""

    def begin(self, request):
        self.label = request["label"]
        self.hour_s = 3600.0 * request["hour"]
        self.marks = sorted(request["marks_s"])
        self.copy = None
        self.air, self.ready = request.get("air"), request.get("ready", {})
        self.stage = ""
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
            self.marks, self.air, self.ready = [], None, {}
            self.write("initFlight failed", error=type(exc).__name__, code=str(getattr(exc, "code", "")),
                       text=str(getattr(exc, "message", exc)), took_s=round(time.monotonic() - t0, 3))
        self.write("after", **self.state())
        if self.ready:
            self.enter("loaded")

    def frame(self, since, elapsed, counter, refcon):
        try:
            if self.pending is not None:
                request, self.pending = self.pending, None
                self.begin(request)
                return -1
            if not self.label:
                return -1
            if self.stage:
                self.fly_stage()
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
            self.label = self.stage = ""
        return -1
