"""Smoke test of the XPPython3 plugin with a minimal fake `xp` module.

Not a simulation of X-Plane: it checks that the plugin starts, registers its
datarefs and commands, adds its force to the `*_plug_acf` datarefs once per
frame, respects pause, holds the native thermal setting at 0 and restores it,
and creates, moves and destroys the instances of the training markers and clouds.
"""

import importlib
import itertools
import json
import math
import os
import shutil
import struct
import sys
import time
import types

import pytest

from xp_gliding.engine.areas import factors as area_factors
from xp_gliding.engine.airstart import pick_cloud, thermal_key
from xp_gliding.engine.clouds import SCALE_RANGE, carries_cloud, feeding_window, shade_keeps
from xp_gliding.engine.field import INHERIT_KEY, SPOT_KEY, sky_named
from xp_gliding.engine.geo import LocalFrame

DATA = {
    "sim/operation/misc/frame_rate_period": 0.016,
    "sim/flightmodel/position/latitude": 32.6875,
    "sim/flightmodel/position/longitude": -103.217,
    "sim/flightmodel/position/y_agl": 800.0,
    "sim/flightmodel/position/elevation": 1916.0,
    "sim/flightmodel/position/local_x": 0.0,
    "sim/flightmodel/position/local_y": 916.0,
    "sim/flightmodel/position/local_z": 0.0,
    "sim/flightmodel/position/psi": 90.0,
    "sim/flightmodel/position/phi": 0.0,
    "sim/flightmodel/position/alpha": 0.0,
    "sim/flightmodel/position/beta": 0.0,
    "sim/flightmodel/position/Rrad": 0.0,
    "sim/flightmodel/position/true_airspeed": 28.0,
    "sim/flightmodel/weight/m_total": 541.0,
    "sim/weather/rho": 1.0,
    # Early afternoon at Hobbs, with the sun up and thermals born (engine/sun.py), late enough
    # for clouds in every sky: the daily cycle leaves the morning blue (engine/daycycle.py).
    "sim/time/zulu_time_sec": 75600.0,
    "sim/time/local_time_sec": 50400.0,
    "sim/time/local_date_days": 305,
    "sim/time/paused": 0,
    "sim/time/is_in_replay": 0,
    "sim/flightmodel/forces/faxil_plug_acf": 0.0,
    "sim/flightmodel/forces/fside_plug_acf": 0.0,
    "sim/flightmodel/forces/fnrml_plug_acf": 0.0,
    "sim/flightmodel/forces/L_plug_acf": 0.0,
    "sim/weather/region/thermal_rate_ms": 0.62,
    "sim/time/total_running_time_sec": 100.0,
    "sim/time/total_flight_time_sec": 100.0,
    "sim/operation/misc/frame_rate_period": 1 / 60,
    "sim/flightmodel/position/indicated_airspeed": 48.6,
    "sim/aircraft/engine/acf_num_engines": 0,
    "sim/aircraft2/metadata/is_glider": 1,
    "sim/flightmodel/position/local_vx": 0.0,
    "sim/flightmodel/position/local_vy": 0.0,
    "sim/flightmodel/position/local_vz": -28.0,
    "sim/weather/aircraft/wind_now_x_msc": 0.0,
    "sim/weather/aircraft/wind_now_y_msc": 0.0,
    "sim/weather/aircraft/wind_now_z_msc": 0.0,
    # Thirteen layers from near the ground up, 15 kt from the west in all of them by default.
    "sim/weather/aircraft/wind_altitude_msl_m": [300.0 + 500.0 * k for k in range(13)],
    "sim/weather/aircraft/wind_speed_kts": [15.0] * 13,
    "sim/weather/aircraft/wind_direction_degt": [270.0] * 13,
    # X-Plane's cloud layers and rain: a clear sky, unless a test sets them (engine/shade.py).
    "sim/weather/aircraft/cloud_type": [0.0] * 3,
    "sim/weather/aircraft/cloud_coverage_percent": [0.0] * 3,
    "sim/weather/aircraft/cloud_base_msl_m": [4876.8, 4876.8, 4876.8],
    "sim/weather/aircraft/cloud_tops_msl_m": [6096.0, 6096.0, 6096.0],
    "sim/weather/region/rain_percent": 0.0,
    "sim/cockpit2/switches/total_energy_audio": 0,
    "sim/graphics/VR/enabled": 0,
    # The pilot's weather settings, the region's: what tells the guard a new weather came.
    "sim/weather/region/weather_source": 2,
    "sim/weather/region/update_immediately": 0,
    "sim/weather/region/cloud_type": [0.0] * 3,
    "sim/weather/region/cloud_coverage_percent": [0.0] * 3,
    "sim/weather/region/cloud_base_msl_m": [4876.8, 4876.8, 4876.8],
    "sim/weather/region/cloud_tops_msl_m": [6096.0, 6096.0, 6096.0],
    "sim/weather/region/wind_altitude_msl_m": [300.0 + 500.0 * k for k in range(13)],
    "sim/weather/region/wind_speed_msc": [7.7] * 13,
    "sim/weather/region/wind_direction_degt": [270.0] * 13,
    "sim/weather/region/sealevel_temperature_c": 15.0,
    "sim/weather/region/sealevel_pressure_pas": 101325.0,
    "sim/weather/region/variability_pct": 0.0,
    # Launches (engine/tug.py, engine/winch.py): none set up, X-Plane's winch as it comes.
    "sim/flightmodel/misc/line_aircraft_xyz": [0.0] * 3,
    "sim/flightmodel/misc/line_payload_xyz": [0.0] * 3,
    "sim/flightmodel/misc/line_force_xyz": [0.0] * 3,
    "sim/flightmodel2/misc/tow_in_progress": 0,
    "sim/flightmodel/controls/parkbrake": 1.0,
    "sim/aircraft/view/acf_Vs": 35.0,
    "sim/multiplayer/position/plane1_x": 0.0,
    "sim/multiplayer/position/plane1_y": 0.0,
    "sim/multiplayer/position/plane1_z": 0.0,
    "sim/multiplayer/position/plane1_psi": 0.0,
    "sim/multiplayer/position/plane1_the": 0.0,
    "sim/multiplayer/position/plane1_phi": 0.0,
    "sim/multiplayer/position/plane1_v_x": 0.0,
    "sim/multiplayer/position/plane1_v_y": 0.0,
    "sim/multiplayer/position/plane1_v_z": 0.0,
    "sim/operation/override/override_planepath": [0] * 20,
    "sim/world/winch/winch_speed_knots": 55.0,
    "sim/world/winch/winch_max_bhp": 300.0,
    "sim/world/winch/winch_ramp_up_time_sec": 10.0,
    "sim/world/winch/winch_initial_length": 1425.0,
    "sim/flightmodel/forces/wake_turbulence_effect": 1.0,
}


XPSKY_ITEMS = [f"X-Plane's sky, {level} difficulty" for level in ("low", "medium", "high")]
OWN_STYLES = "xp-gliding-cloud-styles"  # in the fake X-Plane's folder, for the pilot's cloud styles
ADAPTER_MODULES = ("xp_gliding.adapter.xpio", "xp_gliding.adapter.hud", "xp_gliding.adapter.link",
                   "xp_gliding.adapter.computer",
                   "xp_gliding.adapter.styles", "xp_gliding.adapter.briefing", "xp_gliding.adapter.adventure_window",
                   "xp_gliding.adapter.plugin")


def make_fake_xp(tmp_path, data):
    xp = types.ModuleType("xp")
    xp.accessors = {}
    xp.handlers = {}
    for name in ("Type_Int", "Type_Float", "Type_Data", "FlightLoop_Phase_BeforeFlightModel", "CommandBegin",
                 "Menu_Checked", "Menu_Unchecked", "MSG_PLANE_LOADED", "MSG_AIRPORT_LOADED",
                 "MSG_PLANE_UNLOADED", "MSG_ENTERED_VR",
                 "FlightLoop_Phase_AfterFlightModel", "WindowDecorationNone",
                 "WindowLayerFlightOverlay"):
        setattr(xp, name, name)
    xp.findDataRef = lambda name: name
    xp.ControlCameraUntilViewChanges = 1
    xp.camera = None  # the camera callback while the plugin holds the camera

    def control_camera(how_long, func, refcon=None):
        xp.camera = func

    def release_camera():
        xp.camera = None

    xp.controlCamera = control_camera
    xp.findCommand = lambda name: name
    xp.commands_run = []  # commands the plugin ran (commandOnce)
    xp.commandOnce = xp.commands_run.append
    xp.dontControlCamera = release_camera
    xp.getDataf = xp.getDatad = lambda ref: float(data[ref])
    xp.getDatai = lambda ref: int(data[ref])
    xp.setDataf = lambda ref, v: data.__setitem__(ref, v)
    xp.setDatai = lambda ref, v: data.__setitem__(ref, int(v))
    xp.setDatad = lambda ref, v: data.__setitem__(ref, float(v))

    def set_vector_i(ref, values, offset, count):
        data[ref][offset:offset + count] = [int(v) for v in values[:count]]

    xp.setDatavi = set_vector_i
    xp.commands_run = []
    xp.findCommand = lambda name: name
    xp.NO_PLUGIN_ID = -1
    xp.PLUGIN_XPLANE = 0
    xp.countAircraft = lambda: (2, 2, data.get("ai_controller", -1))
    xp.commandOnce = xp.commands_run.append
    xp.spoken = []
    xp.speakString = xp.spoken.append

    def get_vector(ref, values, offset, count):
        values.extend(data[ref][offset:offset + count])
        return count

    xp.getDatavf = get_vector
    xp.getSystemPath = lambda: str(tmp_path)
    xp.getNthAircraftModel = lambda i: ("ASK21.acf", data.get("acf_path", "ASK21.acf"))

    def register(name, kind, writable, readInt=None, writeInt=None, readFloat=None,
                 writeFloat=None, readRefCon=None, writeRefCon=None, readData=None, writeData=None):
        xp.accessors[name] = (readInt or readFloat or readData, writeInt or writeFloat or writeData, readRefCon, writeRefCon)
        return name

    xp.registerDataAccessor = register
    xp.unregisterDataAccessor = lambda ref: xp.accessors.pop(ref)
    xp.createCommand = lambda name, desc: name
    xp.registerCommandHandler = lambda cmd, h, before, refcon: xp.handlers.__setitem__(cmd, (h, refcon))
    xp.unregisterCommandHandler = lambda cmd, h, before, refcon: xp.handlers.pop(cmd)
    xp.findPluginsMenu = lambda: "plugins"
    xp.menus = {}  # title -> {"handler", "items": [(label, refcon)], "checked": {index}}

    def create_menu(title, parent, item, handler, refcon):
        xp.menus[title] = {"handler": handler, "items": [], "checked": set(), "disabled": set()}
        return title

    def append_item(menu, name, refcon):
        if menu not in xp.menus:
            return 0
        xp.menus[menu]["items"].append((name, refcon))
        return len(xp.menus[menu]["items"]) - 1

    def check_item(menu, index, check):
        if check == xp.Menu_Checked:
            xp.menus[menu]["checked"].add(index)
        else:
            xp.menus[menu]["checked"].discard(index)

    xp.appendMenuItem = append_item
    xp.createMenu = create_menu
    xp.appendMenuItemWithCommand = lambda menu, name, cmd: append_item(menu, name, cmd)
    xp.appendMenuSeparator = lambda menu: append_item(menu, "-", None)  # X-Plane counts it as an item
    xp.checkMenuItem = check_item

    def rename_item(menu, index, name):
        _, refcon = xp.menus[menu]["items"][index]
        xp.menus[menu]["items"][index] = (name, refcon)

    xp.setMenuItemName = rename_item

    def enable_item(menu, index, enabled):
        (xp.menus[menu]["disabled"].discard if enabled else xp.menus[menu]["disabled"].add)(index)

    xp.enableMenuItem = enable_item
    xp.destroyMenu = lambda menu: xp.menus.pop(menu)
    xp.removeMenuItem = lambda menu, index: None
    xp.createFlightLoop = lambda cb, phase, refcon: "loop"
    xp.scheduleFlightLoop = lambda loop, interval, relative: None
    xp.destroyFlightLoop = lambda loop: None

    # Objects and instances: enough to count them and see their last position.
    xp.objects = {}  # reference -> path
    xp.instances = {}  # reference -> [object reference, position]
    xp.calls = {"worldToLocal": 0, "loadObject": 0}
    xp.bad_object = None
    xp.told = None  # a list keeps every position set, with its values
    xp.deliveries = None  # a list holds the async loads back until they are delivered
    counter = itertools.count(1)

    def load_object(path):
        xp.calls["loadObject"] += 1
        if xp.bad_object and xp.bad_object in path:
            return None
        ref = f"obj{next(counter)}"
        xp.objects[ref] = path
        return ref

    def create_instance(obj, dataRefs=None):
        assert obj in xp.objects
        ref = f"inst{next(counter)}"
        xp.instances[ref] = [obj, None, None, dataRefs]
        return ref

    def world_to_local(lat, lon, alt=0.0):
        xp.calls["worldToLocal"] += 1
        return (lon + 103.0) * 90000.0, alt - 1000.0, -(lat - 32.0) * 110000.0

    def set_position(instance, position, data=None):
        assert len(position) == 6
        xp.instances[instance][1] = tuple(position)
        xp.instances[instance][2] = None if data is None else tuple(data)
        if xp.told is not None:
            xp.told.append((tuple(position), tuple(data)))
        if xp.instances[instance][3]:
            assert data is not None and len(data) == len(xp.instances[instance][3])

    def load_object_async(path, loaded, refCon=None):
        delivery = lambda: loaded(load_object(path), refCon)  # noqa: E731
        if xp.deliveries is None:
            delivery()
        else:
            xp.deliveries.append(delivery)

    xp.loadObjectAsync = load_object_async
    xp.unloadObject = lambda obj: xp.objects.pop(obj)
    xp.createInstance = create_instance
    xp.destroyInstance = lambda instance: xp.instances.pop(instance)
    xp.worldToLocal = world_to_local
    xp.instanceSetPosition = set_position

    # Terrain probes: the ground is xp.ground(lat, lon), or None where none is loaded.
    xp.ground = lambda lat, lon: 1116.0
    xp.wet = lambda lat, lon: False
    xp.ProbeY = 0
    xp.ProbeHitTerrain = 0
    xp.probes = []

    def create_probe(kind):
        xp.probes.append(kind)
        return f"probe{len(xp.probes)}"

    def probe_terrain(probe, x, y, z):
        assert probe is not None
        lat, lon = 32.0 - z / 110000.0, x / 90000.0 - 103.0
        ground = xp.ground(lat, lon)
        return types.SimpleNamespace(result=2 if ground is None else 0, is_wet=xp.wet(lat, lon), locationX=x,
                                     locationY=(ground or 0.0) - 1000.0, locationZ=z)

    xp.createProbe = create_probe
    xp.destroyProbe = lambda probe: xp.probes.pop()
    xp.probeTerrainXYZ = probe_terrain
    xp.localToWorld = lambda x, y, z: (32.0 - z / 110000.0, x / 90000.0 - 103.0, y + 1000.0)
    xp.shifted = set()
    xp.instanceSetAutoShift = xp.shifted.add
    return xp


def run_plugin(tmp_path, monkeypatch):
    data = dict(DATA)
    xp = make_fake_xp(tmp_path, data)
    monkeypatch.setitem(sys.modules, "xp", xp)
    for mod in ADAPTER_MODULES:
        sys.modules.pop(mod, None)
    plugin_mod = importlib.import_module("xp_gliding.adapter.plugin")
    # Beside the package would be the repository: the pilot's styles go under X-Plane's fake folder.
    plugin_mod.OWN_STYLES = str(tmp_path / OWN_STYLES)
    pi = plugin_mod.PythonInterface()
    pi.XPluginStart()
    pi.XPluginEnable()
    yield pi, xp, data
    pi.XPluginDisable()
    pi.XPluginStop()
    assert not xp.instances and not xp.objects  # nothing left behind
    assert not xp.handlers  # every command handler registered at start unregistered at stop
    for mod in ADAPTER_MODULES:
        sys.modules.pop(mod, None)


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    yield from run_plugin(tmp_path, monkeypatch)


def dataref(xp, name, value=None):
    read, write, refcon, write_refcon = xp.accessors["xp_gliding/" + name]
    if value is not None:
        write(write_refcon, value)
    return read(refcon)


def narrow_sky(pi):
    """The narrow sky, whose cloud base the numbers in these tests were worked out for."""
    pi.settings.sky = "default"


def frame(pi, data, settle=True):
    """A frame. With settle, as many more as a new sky it began takes to load and be in use
    (`Injector.build`, a little a frame, and its floors), so that a test sees the new sky after one."""
    for k in ("faxil", "fside", "fnrml", "L"):
        data[f"sim/flightmodel/forces/{k}_plug_acf"] = 0.0  # X-Plane clears them every frame
    assert pi.flight_loop(0.016, 0.016, 0, None) == -1
    for _ in range(1000 if settle else 0):
        if pi.injector.pending is None and not pi.injector._floors_left:
            break
        frame(pi, data, settle=False)


def test_uniform_lift_is_added_once_per_frame(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "debug/uniform_ms", 1.0) == 1.0
    data["sim/flightmodel/forces/faxil_plug_acf"] = -10.0  # another plugin's force, same frame
    pi.flight_loop(0.016, 0.016, 0, None)
    expected = -541.0 * 9.80665 * 1.0 / 28.0
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == pytest.approx(expected - 10.0)
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == pytest.approx(expected)
    assert dataref(xp, "active") == 1
    assert dataref(xp, "force_n") == pytest.approx(-expected)
    assert dataref(xp, "lift_ms") == 1.0
    assert dataref(xp, "span_m") > 10.0


def test_pause_and_toggle_stop_the_force(plugin):
    pi, xp, data = plugin
    dataref(xp, "debug/uniform_ms", 1.0)
    data["sim/time/paused"] = 1
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == 0.0 and dataref(xp, "active") == 0
    data["sim/time/paused"] = 0
    handler, attr = xp.handlers["xp_gliding/toggle"]
    handler("xp_gliding/toggle", xp.CommandBegin, attr)
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == 0.0 and dataref(xp, "enabled") == 0


def test_native_thermals_held_at_zero_while_active_and_restored(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    assert data["sim/weather/region/thermal_rate_ms"] == 0.0
    assert dataref(xp, "native_saved_ms") == pytest.approx(0.62)
    assert data["sim/weather/region/update_immediately"] == 0  # set only for the write, then put back
    dataref(xp, "thermals_enabled", 0)
    frame(pi, data)
    assert data["sim/weather/region/thermal_rate_ms"] == pytest.approx(0.62)


OVERRIDE_O2 = "sim/operation/override/override_oxygen_system"
FELT_FT = "sim/cockpit2/oxygen/indicators/pilot_felt_altitude_ft"


def test_oxygen_holds_the_felt_altitude_down_and_gives_the_system_back(plugin):
    """Oxygen for the pilot (off by default, turned on by the pilot): X-Plane's hypoxia blacked the
    screen out at 16000 ft in the ASK 21, which has no bottle (2026-12-10)."""
    pi, xp, data = plugin
    data["sim/flightmodel/position/elevation"] = 5000.0
    frame(pi, data)
    assert dataref(xp, "oxygen_enabled") == 0 and data.get(OVERRIDE_O2, 0) == 0  # off: X-Plane's hypoxia
    handler, attr = xp.handlers["xp_gliding/oxygen/toggle"]
    handler("xp_gliding/oxygen/toggle", xp.CommandBegin, attr)  # the pilot's button
    assert dataref(xp, "oxygen_enabled") == 1
    frame(pi, data)  # held in the next frame
    assert data[OVERRIDE_O2] == 1 and data[FELT_FT] == pytest.approx(8000.0)
    data["sim/flightmodel/position/elevation"] = 1500.0  # below it the felt altitude is the real one
    pi.next_lean = 0.0
    frame(pi, data)
    assert data[FELT_FT] == pytest.approx(1500.0 / 0.3048)
    handler("xp_gliding/oxygen/toggle", xp.CommandBegin, attr)  # given back at once, not in 5 s
    assert data[OVERRIDE_O2] == 0 and dataref(xp, "oxygen_enabled") == 0
    dataref(xp, "oxygen_enabled", 1)
    frame(pi, data)  # held again in the next frame
    assert data[OVERRIDE_O2] == 1
    dataref(xp, "enabled", 0)  # the plugin off: X-Plane's own system back at once
    frame(pi, data)
    assert data[OVERRIDE_O2] == 0



def test_a_new_flight_turns_the_oxygen_off_and_a_pause_keeps_it(plugin):
    """Off at the start of every flight, new or restarted, X-Plane's system given back at once; the
    pilot turns it on again (Juan Luis, 2026-12-11). A pause keeps it, and so does the plugin's own
    move near a cloud, which X-Plane takes as a new flight."""
    pi, xp, data = plugin
    data["sim/flightmodel/position/elevation"] = 5000.0
    dataref(xp, "oxygen_enabled", 1)
    frame(pi, data)
    assert data[OVERRIDE_O2] == 1
    data["sim/time/paused"] = 1
    frame(pi, data)
    assert dataref(xp, "oxygen_enabled") == 1 and data[OVERRIDE_O2] == 1  # paused: kept
    data["sim/time/paused"] = 0
    pi.placing, pi.placed_at = True, time.monotonic()  # the plugin's own move: the same flight
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert dataref(xp, "oxygen_enabled") == 1 and data[OVERRIDE_O2] == 1
    for message in (xp.MSG_AIRPORT_LOADED, xp.MSG_PLANE_LOADED):  # a restarted flight, a new one
        dataref(xp, "oxygen_enabled", 1)
        frame(pi, data)
        assert data[OVERRIDE_O2] == 1
        pi.XPluginReceiveMessage(0, message, 0)
        assert dataref(xp, "oxygen_enabled") == 0 and pi.settings.oxygen_enabled is False
        assert data[OVERRIDE_O2] == 0
        frame(pi, data)
        assert data[OVERRIDE_O2] == 0  # stays X-Plane's

def test_powered_aircraft_is_left_alone(plugin):
    pi, xp, data = plugin
    data["sim/aircraft/engine/acf_num_engines"] = 1
    data["sim/aircraft2/metadata/is_glider"] = 0
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    dataref(xp, "debug/uniform_ms", 1.0)
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == 0.0
    assert data["sim/weather/region/thermal_rate_ms"] == pytest.approx(0.62)


def test_a_motor_glider_filed_as_a_glider_gets_the_lift(plugin):
    pi, xp, data = plugin
    data["sim/aircraft/engine/acf_num_engines"] = 1
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    dataref(xp, "debug/uniform_ms", 1.0)
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] < 0.0 and dataref(xp, "active") == 1
    assert data["sim/weather/region/thermal_rate_ms"] == 0.0


def test_a_glider_not_filed_as_one_is_known_by_its_lack_of_engines(plugin):
    pi, xp, data = plugin
    data["sim/aircraft2/metadata/is_glider"] = 0
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    frame(pi, data)
    assert dataref(xp, "active") == 1


def glider_item(xp):
    """(checked, enabled) of the menu's "Treat this aircraft as a glider"."""
    menu = xp.menus["XP-Gliding"]
    index = next(i for i, (name, _) in enumerate(menu["items"]) if name == "Treat this aircraft as a glider")
    return index in menu["checked"], index not in menu["disabled"]


def test_the_pilot_can_treat_a_motor_glider_as_a_glider_and_it_is_saved(plugin):
    pi, xp, data = plugin
    data["sim/aircraft/engine/acf_num_engines"] = 1
    data["sim/aircraft2/metadata/is_glider"] = 0
    data["acf_path"] = "Aircraft/VSKYLABS/Falke/VSL SF-25C.acf"
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    frame(pi, data)
    assert dataref(xp, "active") == 0 and glider_item(xp) == (False, True)
    handler, refcon = xp.handlers["xp_gliding/aircraft/glider/toggle"]
    handler("xp_gliding/aircraft/glider/toggle", xp.CommandBegin, refcon)
    frame(pi, data)
    assert dataref(xp, "active") == 1 and glider_item(xp) == (True, True)
    with open(pi.config_path, encoding="utf-8") as f:
        assert json.load(f)["also_gliders"] == ["VSL SF-25C.acf"]
    # Loaded again, by a path in another case: still a glider.
    data["acf_path"] = "Aircraft/VSKYLABS/Falke/vsl sf-25c.ACF"
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    frame(pi, data)
    assert dataref(xp, "active") == 1
    # Another powered aircraft is not.
    data["acf_path"] = "Aircraft/Laminar Research/Cessna 172/Cessna_172SP.acf"
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    frame(pi, data)
    assert dataref(xp, "active") == 0 and glider_item(xp) == (False, True)
    # And back to the Falke, to take it off the list.
    data["acf_path"] = "Aircraft/VSKYLABS/Falke/VSL SF-25C.acf"
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    handler("xp_gliding/aircraft/glider/toggle", xp.CommandBegin, refcon)
    frame(pi, data)
    assert dataref(xp, "active") == 0 and pi.settings.also_gliders == []


def test_a_glider_cannot_be_taken_off_from_the_menu(plugin):
    pi, xp, data = plugin
    assert glider_item(xp) == (True, False)
    handler, refcon = xp.handlers["xp_gliding/aircraft/glider/toggle"]
    handler("xp_gliding/aircraft/glider/toggle", xp.CommandBegin, refcon)
    frame(pi, data)
    assert dataref(xp, "active") == 1 and pi.settings.also_gliders == []


def test_at_the_main_menu_there_is_no_aircraft_to_treat_as_a_glider(plugin):
    pi, xp, data = plugin
    data["sim/aircraft/engine/acf_num_engines"] = 1
    data["sim/aircraft2/metadata/is_glider"] = 0
    data["acf_path"] = str(xp.getSystemPath())
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    assert glider_item(xp) == (False, False)
    handler, refcon = xp.handlers["xp_gliding/aircraft/glider/toggle"]
    handler("xp_gliding/aircraft/glider/toggle", xp.CommandBegin, refcon)
    assert pi.settings.also_gliders == []


def test_without_the_category_dataref_only_the_engines_count(plugin):
    pi, xp, data = plugin
    pi.io._is_glider = None  # an X-Plane without sim/aircraft2/metadata/is_glider
    data["sim/aircraft/engine/acf_num_engines"] = 1
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    frame(pi, data)
    assert dataref(xp, "active") == 0


def test_an_error_stops_the_effect_without_raising(plugin, capsys):
    pi, xp, data = plugin
    frame(pi, data)
    del data["sim/flightmodel/position/y_agl"]
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert "error in the flight loop" in capsys.readouterr().out
    assert data["sim/weather/region/thermal_rate_ms"] == pytest.approx(0.62)


@pytest.mark.parametrize("name", ["sim/flightmodel/position/latitude",
                                  "sim/weather/aircraft/wind_now_x_msc"])
def test_a_frame_with_a_reading_not_a_number_is_skipped_and_the_sky_is_kept(plugin, name):
    # A NaN place would stop the plugin in the slow update; a NaN wind would stay in the drift.
    pi, xp, data = plugin
    dataref(xp, "debug/uniform_ms", 1.0)
    frame(pi, data)
    good = data[name]
    data[name] = math.nan
    pi.next_slow = 0.0  # the slow update due this frame
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == 0.0 and not pi.failed
    assert dataref(xp, "bad_frames") == 1
    data[name] = good
    frame(pi, data)
    drift = pi.injector.drift
    assert math.isfinite(drift.dlat_deg + drift.dlon_deg)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] < 0.0  # the force is back


def enabled_label(xp):
    return xp.menus["XP-Gliding"]["items"][0][0]


def test_an_error_shows_in_the_menu_and_the_loop_starts_again(plugin, capsys):
    pi, xp, data = plugin
    plugin_mod = sys.modules["xp_gliding.adapter.plugin"]
    scheduled = []
    xp.scheduleFlightLoop = lambda loop, interval, relative: scheduled.append(interval)
    frame(pi, data)
    assert enabled_label(xp) == "Enabled"
    y_agl = data.pop("sim/flightmodel/position/y_agl")
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert enabled_label(xp) == plugin_mod.FAILED_LABEL
    data["sim/flightmodel/position/y_agl"] = y_agl
    # A new flight with the same aircraft starts it again, from a clean state.
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert scheduled == [-1] and enabled_label(xp) == "Enabled" and not pi.failed
    frame(pi, data)
    assert dataref(xp, "active") == 1
    # So does a new aircraft, and unticking and ticking Enabled.
    for start_again in (lambda: pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0),
                        lambda: [pi.on_toggle("xp_gliding/toggle", xp.CommandBegin, "enabled") for _ in "ab"]):
        del data["sim/flightmodel/position/y_agl"]
        assert pi.flight_loop(0.016, 0.016, 0, None) == 0
        data["sim/flightmodel/position/y_agl"] = y_agl
        start_again()
        assert not pi.failed and pi.settings.enabled
    assert scheduled == [-1, -1, -1] and pi.failures == 3
    # After one error more than MAX_RESTARTS, only enabling the plugin again starts it.
    del data["sim/flightmodel/position/y_agl"]
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert "only when the plugin is re-enabled" in capsys.readouterr().out
    data["sim/flightmodel/position/y_agl"] = y_agl
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    assert pi.failed and scheduled == [-1, -1, -1] and enabled_label(xp) == plugin_mod.FAILED_LABEL
    pi.XPluginDisable()
    pi.XPluginEnable()
    assert not pi.failed and pi.failures == 0 and enabled_label(xp) == "Enabled"


def test_inert_at_the_main_menu(plugin):
    pi, xp, data = plugin
    data["acf_path"] = str(xp.getSystemPath())  # what X-Plane reports with no aircraft
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    dataref(xp, "debug/uniform_ms", 1.0)
    frame(pi, data)
    assert data["sim/flightmodel/forces/faxil_plug_acf"] == 0.0
    assert data["sim/weather/region/thermal_rate_ms"] == pytest.approx(0.62)


def status_line(xp):
    """The menu's last line, greyed out."""
    menu = xp.menus["XP-Gliding"]
    index = len(menu["items"]) - 1
    assert index in menu["disabled"]
    return menu["items"][index][0]


def test_the_menu_says_why_there_are_no_thermals(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    # 14:00 local at Hobbs: the day is not quite as deep as it will be (the daily cycle's depth).
    zi_now = pi.injector.zi_now_m
    assert 1800.0 < zi_now < 1995.0
    assert status_line(xp).startswith("Active: ")
    assert f"thermals within reach, zi {zi_now:.0f} m, 2000 m by mid-afternoon" in status_line(xp)
    pi.on_toggle("xp_gliding/thermals/toggle", xp.CommandBegin, "thermals_enabled")
    assert status_line(xp) == "No thermals: Thermals is unticked"
    pi.on_toggle("xp_gliding/thermals/toggle", xp.CommandBegin, "thermals_enabled")
    pi.on_toggle("xp_gliding/toggle", xp.CommandBegin, "enabled")
    assert status_line(xp) == "Off: Enabled is unticked"
    pi.on_toggle("xp_gliding/toggle", xp.CommandBegin, "enabled")
    # Night: no thermal alive and the sun under the cutoff.
    pi.injector.nearest.alive = 0
    pi.injector.sun_elevation_deg = 2.0
    pi.update_status()
    assert status_line(xp) == "No thermals: the sun is under 10 degrees"
    pi.injector.sun_elevation_deg = 40.0
    pi.update_status()
    assert status_line(xp) == "No thermals within reach"
    # An aircraft with engines, then none at all.
    data["sim/aircraft/engine/acf_num_engines"] = 1
    data["sim/aircraft2/metadata/is_glider"] = 0
    data["acf_path"] = "Aircraft/Laminar Research/Cessna 172/Cessna_172SP.acf"
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    assert status_line(xp).startswith("Inactive: this aircraft has engines")
    data["acf_path"] = str(xp.getSystemPath())
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    assert status_line(xp) == "Waiting for an aircraft"


def test_an_error_shows_in_the_status_line(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    del data["sim/flightmodel/position/y_agl"]
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert status_line(xp) == "Stopped by an error, see XPPython3Log.txt"


def test_the_menu_is_set_again_only_when_it_changes(plugin):
    # Once a second the slow path asks for the menu: with nothing changed, no SDK calls.
    pi, xp, data = plugin
    frame(pi, data)
    calls = []
    xp.checkMenuItem = lambda *a: calls.append(a)
    pi.refresh_menu()
    assert calls == []
    pi.settings.markers_enabled = not pi.settings.markers_enabled  # as a dataref write would
    pi.refresh_menu()
    assert calls


def test_a_jump_starts_the_vario_over(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    pi.hud.vario.average_ms = -7.7
    data["sim/flightmodel/position/latitude"] += 0.2  # 22 km: the map
    pi.next_slow = 0.0
    frame(pi, data)
    assert pi.hud.vario.average_ms == 0.0 and not pi.hud.vario.valid
    pi.hud.vario.average_ms = -7.7
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert pi.hud.vario.average_ms == 0.0


# --- training markers -----------------------------------------------------------

def markers_tick(pi, data):
    """Run the frame of a marker update (half a second after the slow path's frame).

    The clouds' turn comes before the markers' in a frame, and the plugin's clock is the wall's:
    on a slow machine the slow path's frame can outlast the clouds' period (seen on CI, 2026-11-11),
    so the clouds are held back for the markers' frame."""
    frame(pi, data)  # the slow path, if due
    next_clouds = pi.next_clouds
    pi.next_slow = pi.next_clouds = float("inf")
    pi.next_markers = 0.0
    frame(pi, data)
    pi.next_clouds = next_clouds
    pi.next_slow = 0.0


def test_the_wave_lifts_in_its_band_and_its_markers_line_the_bands(plugin):
    """Mountain wave at Bishop with a west wind (engine/wave.py): its lift at the glider in the first
    band, and with the training markers on a ring and a column on each band's best line nearby,
    with our thermals off."""
    from xp_gliding.engine import wave as wv
    pi, xp, data = plugin
    dataref(xp, "thermals_enabled", 0)
    data["sim/weather/aircraft/wind_speed_kts"] = [30.0] * 13
    data["sim/weather/aircraft/wind_direction_degt"] = [250.0] * 13
    model = wv.Wave(wv.SIERRA_BISHOP)
    model.set_wind(30.0 * wv.KT_TO_MS * 0.94, 30.0 * wv.KT_TO_MS * 0.34)  # toward 070
    mid, x = 0.5 * model.length_m, model.band_x(0)
    lat, lon = model.frame.to_latlon(mid * model.axis_e + x * model.down_e, mid * model.axis_n + x * model.down_n)
    data.update({"sim/flightmodel/position/latitude": lat, "sim/flightmodel/position/longitude": lon,
                 "sim/flightmodel/position/elevation": 4500.0, "sim/flightmodel/position/y_agl": 3250.0})
    dataref(xp, "wave_ms", 3.0)
    pi.next_lean = 0.0
    for _ in range(3):
        frame(pi, data)
    pi.injector.advance_wave(wv.AIR_HANDOVER_S)  # eased in from no wave
    frame(pi, data)
    assert dataref(xp, "wave/active") == 1
    w = model.w_at(x, mid, 4500.0, 3250.0, 3.0)
    assert dataref(xp, "wave/w_ms") == pytest.approx(w, abs=0.01) and w > 2.0
    assert dataref(xp, "lift_ms") == pytest.approx(w, abs=0.05)
    assert dataref(xp, "wave/marks") == 0 and not xp.instances  # the markers are off
    dataref(xp, "markers_enabled", 1)
    for _ in range(3):
        pi.next_wave_marks = 0.0
        frame(pi, data)
    marks = dataref(xp, "wave/marks")
    assert marks == len(model.band_marks(mid, 4500.0, 3.0)) and marks >= 9
    assert len(xp.instances) == 2 * marks
    rings = [v for v in xp.instances.values() if "ring_" in xp.objects[v[0]]]
    assert {v[1][1] for v in rings} == {4500.0 - 1000.0}  # at the glider's height (fake local y)
    pi.new_wind()  # a new flight: the last one's marks go at once, paused too
    assert dataref(xp, "wave/marks") == 0 and not xp.instances
    for _ in range(3):
        pi.next_wave_marks = 0.0
        frame(pi, data)
    assert dataref(xp, "wave/marks") == marks
    dataref(xp, "wave_ms", 0.0)  # no wave, no marks, at once
    assert dataref(xp, "wave/marks") == 0 and not xp.instances and dataref(xp, "wave/active") == 0


def lens_flight(pi, xp, data):
    dataref(xp, "thermals_enabled", 0)
    data["sim/weather/aircraft/wind_speed_kts"] = [30.0] * 13
    data["sim/weather/aircraft/wind_direction_degt"] = [250.0] * 13
    data.update({"sim/flightmodel/position/latitude": 37.35, "sim/flightmodel/position/longitude": -118.45,
                 "sim/flightmodel/position/elevation": 4500.0, "sim/flightmodel/position/y_agl": 3250.0})
    dataref(xp, "wave_ms", 3.0)
    frame(pi, data)
    pi.injector.advance_wave(10.0)
    frame(pi, data)
    assert dataref(xp, "wave_lens") == 0 and not xp.objects
    dataref(xp, "wave_lens", 1)
    for _ in range(3):
        pi.next_lens = 0.0
        frame(pi, data)


def test_lens_is_fixed_above_the_wave_with_markers_and_thermals_off(plugin):
    pi, xp, data = plugin
    lens_flight(pi, xp, data)
    # One lens on each of the fixed ridge's three marked bands.
    assert len(xp.instances) == 1 and dataref(xp, "wave/lenses") == 3 and dataref(xp, "wave/marks") == 0
    (instance, (obj, *_)), = xp.instances.items()
    assert xp.objects[obj].endswith("wave-objects/lenticular/sky.obj") and instance in xp.shifted

    def fed(seconds=6.0):
        """The poses the lenses are fed at."""
        xp.told = []
        data["sim/time/zulu_time_sec"] += seconds
        for _ in range(12):
            frame(pi, data)
        told, xp.told = xp.told, None
        return {position for position, values in told if any(values[:-1])}
    poses = fed()
    assert len(poses) == 3
    assert all(pos[1] == 3300.0 and pos[4] == pytest.approx(69.5, abs=0.1) for pos in poses)
    wave = pi.injector.wave
    xs = sorted(wave.position(site.lat, site.lon)[0] for site in pi.lens.sites)
    assert xs == pytest.approx([wave.band_x(band) + wave.wavelength_m / 4 for band in range(3)])
    data["sim/flightmodel/position/elevation"] += 200.0
    data["sim/flightmodel/position/latitude"] += 0.02
    pi.next_lens = 0.0
    frame(pi, data)
    fed(20.0)  # through its rest
    pi.next_lens = 0.0
    fed()
    assert fed() == poses
    dataref(xp, "wave_lens", 0)
    assert not xp.instances and dataref(xp, "wave/lenses") == 0 and dataref(xp, "wave/active") == 1
    dataref(xp, "wave_lens", 1)
    for _ in range(3):
        frame(pi, data)
    assert len(xp.instances) == 1
    dataref(xp, "wave_ms", 0.0)
    assert not xp.instances


@pytest.mark.parametrize("height", [None, 4050.0])
def test_lens_needs_clearance_at_the_cloud_itself(plugin, height):
    pi, xp, data = plugin
    xp.ground = lambda lat, lon: height
    lens_flight(pi, xp, data)
    assert not xp.instances and not xp.objects and dataref(xp, "wave/active") == 1


def test_lens_goes_in_calm_air_and_leaves_x_planes_sky_alone(plugin):
    pi, xp, data = plugin
    lens_flight(pi, xp, data)
    assert len(xp.instances) == 1
    data["sim/weather/aircraft/wind_speed_kts"] = [0.0] * 13
    pi.next_lean = 0.0
    frame(pi, data)
    frame(pi, data)
    assert not xp.instances
    air(data)
    dataref(xp, "xpsky_level", 1)
    data["sim/weather/aircraft/wind_speed_kts"] = [30.0] * 13
    pi.next_lean = 0.0
    frame(pi, data)
    pi.injector.advance_wave(10.0)
    pi.next_lens = 0.0
    frame(pi, data)
    assert dataref(xp, "wave/active") == 1 and not xp.instances


def test_late_lens_load_is_released_and_missing_art_leaves_the_wave_flying(plugin):
    pi, xp, data = plugin
    xp.deliveries = []
    lens_flight(pi, xp, data)
    deliver, = xp.deliveries
    pi.new_wind()
    deliver()
    assert not xp.objects and not xp.instances
    xp.deliveries = None
    xp.bad_object = "wave-objects/lenticular"
    for _ in range(4):
        pi.next_lens = 0.0
        frame(pi, data)
    assert xp.calls["loadObject"] == 2 and not xp.instances and dataref(xp, "wave/active") == 1


def test_the_view_from_above_shows_the_waves_band_marks(plugin):
    """Juan Luis, 2026-12-12, flying the wave over Bishop on the view from above: "puedes hacer que
    se vean aca las columnas". With the markers on and our thermals off, the band marks are drawn
    on it as diamonds, at the glider's height, with no thermals' range circle; gone with the wave."""
    from xp_gliding.engine import wave as wv
    pi, xp, data = plugin
    windows = fake_windows(xp)
    data["sim/graphics/view/field_of_view_deg"] = 60.0
    calls = []
    xp.CursorDefault = "cursor"
    xp.transformPush = xp.transformPop = lambda: None
    xp.transformTranslate = xp.transformScale = lambda x, y: None
    xp.transformRotate = lambda x, y, angle: None
    xp.polygon = lambda color, points: calls.append(("polygon", color, points))
    xp.lineLoopWithWidth = lambda color, width, points: calls.append(("loop", color, width, points))
    xp.bringWindowToFront = lambda wid: None
    xp.beginRetainedDrawing = lambda: calls.append(("begin",))
    xp.endRetainedDrawing = lambda: 1
    xp.drawRetained = xp.destroyRetainedDrawing = lambda d: None
    dataref(xp, "thermals_enabled", 0)
    dataref(xp, "markers_enabled", 1)
    data["sim/weather/aircraft/wind_speed_kts"] = [30.0] * 13
    data["sim/weather/aircraft/wind_direction_degt"] = [250.0] * 13
    model = wv.Wave(wv.SIERRA_BISHOP)
    model.set_wind(30.0 * wv.KT_TO_MS * 0.94, 30.0 * wv.KT_TO_MS * 0.34)
    mid, x = 0.5 * model.length_m, model.band_x(0)
    lat, lon = model.frame.to_latlon(mid * model.axis_e + x * model.down_e, mid * model.axis_n + x * model.down_n)
    data.update({"sim/flightmodel/position/latitude": lat, "sim/flightmodel/position/longitude": lon,
                 "sim/flightmodel/position/elevation": 4500.0, "sim/flightmodel/position/y_agl": 3250.0})
    dataref(xp, "wave_ms", 3.0)
    for _ in range(3):
        frame(pi, data)
    assert dataref(xp, "wave/active") == 1
    view(xp)
    overview_frame(pi, data)
    assert dataref(xp, "view/bands_count") == 0  # the wave turned on eases in: no marks over none yet
    pi.injector.advance_wave(wv.AIR_HANDOVER_S)
    pi.next_overview = 0.0
    overview_frame(pi, data)
    bands = dataref(xp, "view/bands_count")
    assert bands == len(model.band_marks(mid, 4500.0, 3.0)) and bands >= 9
    assert dataref(xp, "view/thermals_count") == 0 and dataref(xp, "view/thermals_shown") == 1
    assert pi.sky_view.overview.marks[2] == pytest.approx(4500.0)  # the plane at the glider's height
    wid, (_, _, draw) = max(windows.items())
    calls.clear()
    draw(wid, None)
    assert not pi.sky_view.overview.failed
    assert not [c for c in calls if c[0] == "loop"]  # no thermals: no range circle, no rings
    diamonds = [c for c in calls if c[0] == "polygon" and len(c[2]) == 4]
    assert len(diamonds) == 2 * bands  # rim, then its strength's colour
    dataref(xp, "wave_ms", 0.0)
    overview_frame(pi, data)
    assert dataref(xp, "view/bands_count") == 0 and dataref(xp, "view/thermals_shown") == 0


def wave_line(xp):
    menu = xp.menus["Mountain wave"]
    return next(name for name, _ in menu["items"] if name.startswith("Wave:"))


def test_the_waves_air_from_x_planes_weather(plugin, capsys):
    """Stage 2: X-Plane's temperatures and winds aloft decide the wave, said in the menu."""
    pi, xp, data = plugin
    dataref(xp, "thermals_enabled", 0)
    assert wave_line(xp) == "Wave: none chosen"
    data["sim/weather/region/temperature_altitude_msl_m"] = [k * 1000.0 for k in range(13)]
    data["sim/weather/aircraft/temperatures_aloft_deg_c"] = [max(15.0 - 6.5 * k, -56.5) for k in range(13)]
    data["sim/weather/aircraft/dewpoint_deg_c"] = [-30.0] * 13

    def wind(day):
        data["sim/weather/aircraft/wind_altitude_msl_m"] = [ft * 0.3048 for ft, _ in day] + [-1.0] * (13 - len(day))
        data["sim/weather/aircraft/wind_speed_kts"] = [kt for _, kt in day] + [-1.0] * (13 - len(day))
        data["sim/weather/aircraft/wind_direction_degt"] = [250.0] * 13
        pi.next_lean = 0.0
        frame(pi, data)

    dataref(xp, "wave_ms", 3.0)
    wind(((5000, 10), (13000, 30), (18000, 60)))
    assert dataref(xp, "wave/kind") == 1 and dataref(xp, "wave/trapped") == 1  # by hand: stage 1's
    assert wave_line(xp) == "Wave: 29 kt across the crest: a trapped wave, bands 15 km apart"
    dataref(xp, "wave_weather", 1)
    wind(((5000, 10), (13000, 30), (18000, 60)))
    assert dataref(xp, "wave/kind") == 1 and 12e3 < dataref(xp, "wave/wavelength_m") < 18e3
    assert "strength" in wave_line(xp) and dataref(xp, "wave/share") > 0.8
    wind(((5000, 10), (8000, 18), (11000, 26), (13000, 32), (16000, 38), (20000, 44), (25000, 50)))
    assert dataref(xp, "wave/kind") == 1  # test J's wind traps one too
    wind(((5000, 10), (13000, 30), (25000, 30)))  # the same wind above the crest: nothing traps
    assert dataref(xp, "wave/kind") == 2 and "goes up over the ridge" in wave_line(xp)
    wind(((5000, 5), (13000, 10), (25000, 20)))
    assert dataref(xp, "wave/kind") == 0 and "no wave" in wave_line(xp)
    assert "Sierra Nevada at Bishop: Wave:" in capsys.readouterr().out  # each change in the log
    dataref(xp, "wave_ms", 0.0)
    wind(((5000, 10), (13000, 30), (18000, 60)))
    assert wave_line(xp) == "Wave: none chosen"
    # Back on in the same weather: the wave is worked out again, in the next frame (Gemini's audit).
    dataref(xp, "wave_ms", 3.0)
    frame(pi, data)
    assert dataref(xp, "wave/kind") == 1 and "trapped wave" in wave_line(xp)
    wind(((5000, 0), (13000, 0), (25000, 0)))  # calm is a wind read, not none
    assert wave_line(xp) == "Wave: 0 kt across the crest, not over 15 kt: no wave"



def test_the_wave_over_the_terrain(plugin, capsys):
    """Stage 3: the ground probed on strips along the wind, a few points a frame, then the
    wave from it; a new flight forgets it, and unticked the wave is the ridge's at Bishop again."""
    pi, xp, data = plugin
    dataref(xp, "thermals_enabled", 0)
    xp.ground = lambda lat, lon: 1116.0 + 2500.0 * 5000.0 ** 2 / (((lon + 103.4) * 93700.0) ** 2 + 5000.0 ** 2)
    data["sim/weather/aircraft/wind_altitude_msl_m"] = [ft * 0.3048 for ft in (5000, 13000, 18000)] + [-1.0] * 10
    data["sim/weather/aircraft/wind_speed_kts"] = [10.0, 30.0, 60.0] + [-1.0] * 10
    data["sim/weather/aircraft/wind_direction_degt"] = [270.0] * 13
    dataref(xp, "wave_ms", 3.0)
    dataref(xp, "wave_terrain", 1)
    frame(pi, data)
    assert wave_line(xp) == "Wave: probing the ground" and dataref(xp, "wave/survey_left") > 0
    for _ in range(200):
        frame(pi, data)
        if dataref(xp, "wave/strips"):
            break
    assert dataref(xp, "wave/strips") == 11 and dataref(xp, "wave/survey_left") == 0
    assert dataref(xp, "wave/surveys") == 1 and dataref(xp, "wave/survey_us_max") > 0.0
    assert dataref(xp, "wave/crest_msl_m") == pytest.approx(3616.0, abs=60.0)
    assert dataref(xp, "wave/ref_msl_m") == pytest.approx(1116.0, abs=60.0)
    pi.next_lean = 0.0
    frame(pi, data)
    assert dataref(xp, "wave/kind") == 1 and "trapped wave" in wave_line(xp)
    assert "Wave over the terrain: Wave:" in capsys.readouterr().out
    pi.XPluginReceiveMessage(None, xp.MSG_AIRPORT_LOADED, 0)
    assert dataref(xp, "wave/strips") == 0
    dataref(xp, "wave_terrain", 0)
    frame(pi, data)
    assert "across the crest" in wave_line(xp) and dataref(xp, "wave/strips") == 0

def test_markers_are_off_by_default(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "markers_enabled") == 0
    pi.injector.is_wet = pi.injector.heights = None  # the field's use of the terrain is not the markers'
    for _ in range(3):
        markers_tick(pi, data)
    assert not xp.instances and not xp.objects
    assert xp.calls == {"worldToLocal": 0, "loadObject": 0}
    assert dataref(xp, "markers/count") == 0 and dataref(xp, "markers/probe_distance_m") == -1.0


def test_markers_create_two_instances_per_thermal_at_the_right_heights(plugin):
    pi, xp, data = plugin
    narrow_sky(pi)
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    count = dataref(xp, "markers/count")
    assert 0 < count <= 20
    assert len(xp.instances) == 2 * count and dataref(xp, "markers/created") == count
    rings = [v for v in xp.instances.values() if "ring_" in xp.objects[v[0]]]
    columns = [v for v in xp.instances.values() if "column_" in xp.objects[v[0]]]
    assert len(rings) == len(columns) == count
    for value in xp.instances.values():
        position = value[1]
        assert position is not None and position[3:] == (0.0, 0.0, 0.0)
    # Rings at the glider's height, columns' tops at the top of the lift over its ground.
    assert {v[1][1] for v in rings} == {1916.0 - 1000.0}
    # At 14:00 local the day is not quite at its depth (daily cycle): each top is its thermal's.
    for item in pi.markers.shown.values():
        top = 1916.0 - 800.0 + item.thermal.zi(2000.0) / 1.1
        assert xp.instances[item.column][1][1] == pytest.approx(top - 1000.0)
    # Both instances of a thermal share x and z, and they are the thermal's.
    th = next(iter(pi.markers.shown))
    x, y, z = xp.worldToLocal(th.lat, th.lon, 1916.0)
    assert sum(v[1][0] == x and v[1][2] == z for v in xp.instances.values()) == 2
    # The probe compares the nearest one, in both coordinate systems.
    near = min(pi.markers.shown, key=lambda t: t.e ** 2 + t.n ** 2)
    x, y, z = xp.worldToLocal(near.lat, near.lon, 1916.0)
    assert dataref(xp, "markers/probe_local_distance_m") == pytest.approx((x * x + z * z) ** 0.5)
    assert dataref(xp, "markers/probe_distance_m") == pytest.approx((near.e ** 2 + near.n ** 2) ** 0.5)
    assert dataref(xp, "markers/probe_dy_m") == 0.0
    # Objects are shared, and exist under the assets folder.
    assert len(xp.objects) == 36
    assert all(p.endswith(".obj") and "xp_gliding/assets/markers/" in p for p in xp.objects.values())


def test_rings_follow_the_glider_and_selection_runs_less_often(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    before = set(xp.instances)
    data["sim/flightmodel/position/elevation"] += 3.0
    data["sim/flightmodel/position/y_agl"] += 3.0
    markers_tick(pi, data)
    assert set(xp.instances) == before and xp.calls["loadObject"] > 0
    rings = [v for v in xp.instances.values() if "ring_" in xp.objects[v[0]]]
    assert {v[1][1] for v in rings} == {1919.0 - 1000.0}
    assert dataref(xp, "markers/update_us") > 0.0


def test_markers_go_when_switched_off_and_with_the_thermals(plugin):
    pi, xp, data = plugin
    handler, attr = xp.handlers["xp_gliding/markers/toggle"]
    handler("xp_gliding/markers/toggle", xp.CommandBegin, attr)
    assert dataref(xp, "markers_enabled") == 1
    markers_tick(pi, data)
    assert xp.instances
    handler("xp_gliding/markers/toggle", xp.CommandBegin, attr)
    frame(pi, data)
    assert not xp.instances
    assert dataref(xp, "markers/destroyed") == dataref(xp, "markers/created") > 0
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    assert xp.instances
    dataref(xp, "thermals_enabled", 0)
    frame(pi, data)
    assert not xp.instances
    dataref(xp, "thermals_enabled", 1)
    markers_tick(pi, data)
    assert xp.instances
    dataref(xp, "enabled", 0)
    frame(pi, data)
    assert not xp.instances


def test_markers_stay_put_while_paused_and_go_when_switched_off_there(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    before = dict(xp.instances)
    calls = xp.calls["worldToLocal"]
    data["sim/time/paused"] = 1
    markers_tick(pi, data)
    assert xp.instances == before and xp.calls["worldToLocal"] == calls
    dataref(xp, "markers_enabled", 0)
    frame(pi, data)
    assert not xp.instances


def test_markers_change_with_the_sky(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    first = set(pi.markers.shown)
    pi.markers._next_select = 0.0
    dataref(xp, "seed", 2)  # another sky: every thermal is new
    pi.next_slow = 0.0
    markers_tick(pi, data)
    assert first.isdisjoint(pi.markers.shown)
    count = dataref(xp, "markers/count")
    assert dataref(xp, "markers/destroyed") == len(first)
    assert len(xp.instances) == 2 * count
    # Far away: nothing of the old place stays marked past its keep range.
    pi.markers._next_select = 0.0
    data["sim/flightmodel/position/latitude"] += 0.1
    pi.next_slow = 0.0
    markers_tick(pi, data)
    assert all(m.marker.distance_m <= 3300.0 for m in pi.markers.shown.values())
    assert len(xp.instances) == 2 * dataref(xp, "markers/count")


def test_a_marker_object_that_cannot_load_turns_them_off_without_an_error(plugin, capsys):
    pi, xp, data = plugin
    xp.bad_object = "ring_"
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    assert not xp.instances and not xp.objects
    assert capsys.readouterr().out.count("could not load the marker object") == 1
    assert dataref(xp, "active") == 1  # the thermals go on
    calls = xp.calls["loadObject"]
    markers_tick(pi, data)
    assert xp.calls["loadObject"] == calls  # tried once, not every update


def test_another_ring_size_draws_the_same_markers_with_its_own_rings(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    shown = set(pi.markers.shown)
    rings = lambda: {p.rsplit("/", 1)[1] for p in xp.objects.values() if "ring_" in p}  # noqa: E731
    assert shown and len(rings()) == 32 and not any("_h" in name for name in rings())
    choose(xp, "Marker ring size", "Small: 2 m")
    assert pi.settings.marker_ring == "small"
    markers_tick(pi, data)
    assert set(pi.markers.shown) == shown and len(xp.instances) == 2 * len(shown)
    assert sum(name.endswith("_h2.obj") for name in rings()) == 32
    used = {xp.objects[obj].rsplit("/", 1)[1] for obj, *_ in xp.instances.values()}
    assert all(name.startswith("column_") or name.endswith("_h2.obj") for name in used)
    loads = xp.calls["loadObject"]
    choose(xp, "Marker ring size", "Large: 6 m high")  # already loaded: nothing asked for
    markers_tick(pi, data)
    assert xp.calls["loadObject"] == loads and len(xp.instances) == 2 * len(shown)
    pi.settings.update({"marker_ring": "tiny"})  # not a size: left out
    assert pi.settings.marker_ring == "large"


def test_markers_wait_for_every_object_in_the_background(plugin):
    pi, xp, data = plugin
    xp.deliveries = []
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    assert not xp.instances and len(xp.deliveries) == 36  # asked for, none here yet
    markers_tick(pi, data)
    assert len(xp.deliveries) == 36  # not asked for twice
    for delivery in xp.deliveries[:35]:
        delivery()
    markers_tick(pi, data)
    assert not xp.instances
    xp.deliveries[35]()
    markers_tick(pi, data)
    assert xp.instances


def test_an_object_delivered_after_the_plugin_is_disabled_is_not_kept(plugin):
    pi, xp, data = plugin
    xp.deliveries = []
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    pi.XPluginDisable()
    for delivery in xp.deliveries:
        delivery()
    assert not xp.objects
    pi.XPluginEnable()


def test_an_error_clears_the_markers(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    del data["sim/flightmodel/position/y_agl"]
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert not xp.instances


def test_hud_reads_the_energy_and_only_when_wanted(plugin):
    pi, xp, data = plugin
    hud = pi.hud
    hud._load_drawing = lambda: setattr(hud, "window", "window")
    xp.setWindowIsVisible = lambda window, visible: None
    xp.destroyWindow = lambda window: None
    pi.settings.hud_enabled = False
    hud.tick()
    assert hud.window is None
    pi.settings.hud_enabled = True
    data["acf_path"] = "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"
    pi.load_aircraft()
    assert hud.vario.has_netto
    for i in range(30):
        data["sim/time/total_running_time_sec"] += 0.1
        data["sim/flightmodel/position/elevation"] -= 0.1
        hud.tick()
    assert dataref(xp, "hud/te_ms") == pytest.approx(-1.0, abs=0.01)
    assert dataref(xp, "hud/netto_ms") > dataref(xp, "hud/te_ms")
    assert hud._te_text == "-1.0"
    assert hud._top_text.startswith("TOP ")
    assert hud.window == "window"
    # Enabled unticked hides it too: it is the plugin's whole effect.
    shown = []
    xp.setWindowIsVisible = lambda window, visible: shown.append(visible)
    pi.settings.enabled = False
    hud.tick()
    assert shown == [0]
    # Said to X-Plane once, not at every tick: said ten times a second, X-Plane's own windows
    # lost their clicks (the aerotow's notice could not be closed).
    for _ in range(5):
        hud.tick()
    assert shown == [0]
    pi.settings.enabled = True
    for _ in range(5):
        hud.tick()
    assert shown == [0, 1]


def test_the_hud_gives_the_climb_since_circling_began_and_greys_it_after(plugin):
    pi, xp, data = plugin
    hud = pi.hud
    hud._load_drawing = lambda: setattr(hud, "window", "window")
    xp.setWindowIsVisible = lambda window, visible: None
    xp.destroyWindow = lambda window: None
    pi.settings.hud_enabled = True

    def fly(seconds, climb_ms, bank_deg, turn_dps):
        for _ in range(round(seconds / 0.1)):
            data["sim/time/total_running_time_sec"] += 0.1
            data["sim/flightmodel/position/elevation"] += climb_ms * 0.1
            data["sim/flightmodel/position/phi"] = bank_deg
            data["sim/flightmodel/position/psi"] = (data["sim/flightmodel/position/psi"] + turn_dps * 0.1) % 360.0
            hud.tick()

    fly(10.0, -1.0, 0.0, 0.0)
    assert hud._thermal_text == "THM --"
    fly(60.0, 2.0, 35.0, 18.0)
    assert hud._thermal_text == "THM +2.0" and hud._thermal_color == (1.0, 1.0, 1.0)
    assert dataref(xp, "hud/thermal_ms") == pytest.approx(2.0, abs=0.05)
    fly(30.0, -1.0, 0.0, 0.0)
    assert hud._thermal_text == "THM +2.0" and hud._thermal_color != (1.0, 1.0, 1.0)
    pi.settings.hud_units = "aviation"
    fly(0.1, -1.0, 0.0, 0.0)
    assert hud._thermal_text == "THM +3.9"  # knots
    hud.reset_instruments()  # a jump the plugin saw
    fly(1.0, -1.0, 0.0, 0.0)
    assert hud._thermal_text == "THM --"
    fly(60.0, 2.0, 35.0, 18.0)
    data["sim/flightmodel/position/elevation"] += 3000.0  # one the vario saw itself, while circling
    fly(15.0, 2.0, 35.0, 18.0)
    assert hud.thermal.seconds < 15.0 and hud.thermal.average_ms == pytest.approx(2.0, abs=0.05)


def test_a_failing_draw_stops_the_hud_and_nothing_else(plugin):
    pi, xp, data = plugin
    hud = pi.hud
    hud.window = "window"
    xp.getWindowGeometry = lambda window: 1 / 0
    xp.setWindowIsVisible = lambda window, visible: data.__setitem__("visible", visible)
    xp.destroyWindow = lambda window: None
    hud.on_draw("window", None)
    assert hud.failed
    hud.on_draw("window", None)  # must not raise, must not log again
    hud.tick()
    assert data["visible"] == 0
    frame(pi, data)
    assert dataref(xp, "active") == 1


class FakeDrawer:
    """Stands for PanelDrawer or GLDrawer: the fake `xp` has no drawing."""

    def __init__(self, panel, fail_draw=False, fail_start=False):
        if fail_start:
            raise RuntimeError("no Panel Graphics today")
        self.panel, self.name, self.fail_draw, self.released, self.draws = panel, str(panel), fail_draw, 0, 0

    def draw(self, hud, left, bottom):
        if self.fail_draw:
            raise RuntimeError("Panel Graphics broke")
        self.draws += 1

    def release(self):
        self.released += 1


def hud_drawing(pi, xp, data, monkeypatch, available=True, fail_draw=False, fail_start=False):
    """The HUD of a glider in flight, with fake drawers; the windows made, by content type."""
    hud = pi.hud
    module = sys.modules[type(hud).__module__]
    monkeypatch.setattr(module, "panel_graphics_available", lambda: available)
    monkeypatch.setattr(module, "PanelDrawer", lambda: FakeDrawer(True, fail_draw, fail_start))
    monkeypatch.setattr(module, "GLDrawer", lambda: FakeDrawer(False))
    xp.WindowContentTypePanelGraphics = "panel"
    windows = []
    xp.getScreenBoundsGlobal = lambda: (0, 1440, 2560, 0)
    xp.createWindowEx = lambda *args, **kw: windows.append(kw.get("contentType", "gl")) or len(windows)
    xp.getWindowGeometry = lambda window: (20, 600, 190, 300)
    xp.setWindowIsVisible = lambda window, visible: None
    xp.destroyWindow = lambda window: windows.append(f"destroyed {window}")
    hud.set_aircraft("ASK21.acf", True)
    pi.settings.hud_enabled = True
    return hud, windows


def test_the_hud_draws_with_panel_graphics_where_it_can(plugin, monkeypatch):
    pi, xp, data = plugin
    hud, windows = hud_drawing(pi, xp, data, monkeypatch)
    hud.tick()
    hud.on_draw(1, None)
    assert windows == ["panel"] and hud.drawer.panel and hud.drawer.draws == 1
    assert dataref(xp, "hud/panel_graphics") == 1


def test_the_hud_draws_with_opengl_without_panel_graphics(plugin, monkeypatch):
    pi, xp, data = plugin
    hud, windows = hud_drawing(pi, xp, data, monkeypatch, available=False)
    hud.tick()
    hud.on_draw(1, None)
    assert windows == ["gl"] and not hud.drawer.panel and hud.drawer.draws == 1
    assert dataref(xp, "hud/panel_graphics") == 0


def test_panel_graphics_failing_to_start_leaves_the_hud_in_opengl(plugin, monkeypatch):
    pi, xp, data = plugin
    hud, windows = hud_drawing(pi, xp, data, monkeypatch, fail_start=True)
    hud.tick()
    assert windows == ["gl"] and not hud.drawer.panel and not hud.failed


def test_panel_graphics_failing_while_drawing_falls_back_to_opengl(plugin, monkeypatch):
    pi, xp, data = plugin
    hud, windows = hud_drawing(pi, xp, data, monkeypatch, fail_draw=True)
    hud.tick()
    panel = hud.drawer
    hud.on_draw(1, None)  # fails: the window stays until the next tick, which is not in a draw
    assert windows == ["panel"] and not hud.failed
    hud.on_draw(1, None)  # nothing more is drawn or logged meanwhile
    hud.tick()
    assert windows == ["panel", "destroyed 1", "gl"] and panel.released == 1
    hud.on_draw(2, None)
    assert not hud.drawer.panel and hud.drawer.draws == 1 and not hud.failed
    hud.tick()  # and it stays in OpenGL
    assert windows == ["panel", "destroyed 1", "gl"]


def test_the_dataref_moves_the_hud_between_panel_graphics_and_opengl(plugin, monkeypatch):
    pi, xp, data = plugin
    hud, windows = hud_drawing(pi, xp, data, monkeypatch)
    hud.tick()
    dataref(xp, "hud/panel_graphics", 0)
    hud.on_draw(1, None)  # not drawn: its window goes at the next tick
    hud.tick()
    assert windows == ["panel", "destroyed 1", "gl"] and dataref(xp, "hud/panel_graphics") == 0
    dataref(xp, "hud/panel_graphics", 1)
    hud.tick()
    assert windows[3:] == ["destroyed 3", "panel"] and dataref(xp, "hud/panel_graphics") == 1


def test_a_setting_written_through_its_dataref_is_kept_within_the_menus_limits(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "zi_m", -500.0) == 1000.0
    assert dataref(xp, "zi_m", 2500.0) == 2500.0
    assert dataref(xp, "wstar_ms", 40.0) == 6.0
    assert dataref(xp, "wstar_ms", float("nan")) == 6.0  # not a number: left as it was
    assert dataref(xp, "thermals_enabled", 0) == 0 and pi.settings.thermals_enabled is False
    assert dataref(xp, "thermals_enabled", 7) == 1 and pi.settings.thermals_enabled is True
    dataref(xp, "debug/uniform_ms", 30.0)  # not a setting: as it comes
    assert pi.injector.uniform_ms == 30.0


def test_a_setting_written_through_its_dataref_does_what_its_command_does(plugin, monkeypatch):
    pi, xp, data = plugin
    scheduled = []
    xp.scheduleFlightLoop = lambda loop, interval, relative: scheduled.append(interval)
    frame(pi, data)
    y_agl = data.pop("sim/flightmodel/position/y_agl")
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0 and pi.failed
    data["sim/flightmodel/position/y_agl"] = y_agl
    dataref(xp, "enabled", 0)
    dataref(xp, "enabled", 1)  # as unticking and ticking Enabled: the flight loop starts again
    assert not pi.failed and scheduled == [-1] and enabled_label(xp) == "Enabled"
    resets = []
    monkeypatch.setattr(type(pi.injector.weather), "reset", lambda self, now: resets.append(now))
    dataref(xp, "weather_base_enabled", 1)  # the weather is read afresh, as from the menu
    assert len(resets) == 1 and pi.next_slow == 0.0
    dataref(xp, "weather_base_enabled", 1)  # the same value again: nothing starts over
    assert len(resets) == 1
    dataref(xp, "weather_base_enabled", 0)
    assert len(resets) == 2


def test_panel_graphics_polygons_are_wound_clockwise(plugin):
    pi, xp, data = plugin
    module = sys.modules[type(pi.hud).__module__]
    ccw = [(0, 0), (10, 0), (10, 10)]
    assert module.clockwise(ccw) == ccw[::-1]
    assert module.clockwise(ccw[::-1]) == ccw[::-1]
    for _, points in module.mark_triangles(pi.hud):
        assert module.clockwise(points) in (points, points[::-1])


# --- cumulus ---------------------------------------------------------------------------

def clouds_tick(pi, data):
    """Run the frames of a cloud update: one loading tiles, one planning."""
    frame(pi, data)  # the slow path, if due
    pi.next_slow = float("inf")
    for _ in range(2):
        pi.next_clouds = 0.0
        frame(pi, data)
        pi.next_clouds = 0.0
        pi.clouds._next_plan = 0.0
        frame(pi, data)
        pi.clouds._next_plan = float("inf")
    pi.next_slow = 0.0


def first_clouds(pi, data):
    """Until the first clouds: those within the tiles loaded all around (CloudCatalog.loaded_within_m)."""
    for _ in range(200):
        clouds_tick(pi, data)
        if pi.clouds.drawn:
            return
    raise AssertionError("no cloud")


def near_cloud(xp):
    handler, refcon = xp.handlers["xp_gliding/airstart/near_cloud"]
    handler("xp_gliding/airstart/near_cloud", xp.CommandBegin, refcon)


def test_put_me_near_a_cloud(plugin, monkeypatch):
    pi, xp, data = plugin
    placed, spoken = [], []

    def place(*args):  # X-Plane sends its new flight's message from inside the call
        placed.append(args)
        pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)

    xp.placeUserAtLocation = place
    xp.speakString = spoken.append
    near_cloud(xp)  # before any cloud: said, not done
    assert not placed and spoken and "forming" in spoken[-1]
    first_clouds(pi, data)
    fill_sky(pi, data)
    drift, frame, s = pi.injector.drift, pi.injector.frame, pi.state
    t = s.sky_t_s
    nearest, _ = pick_cloud(pi.clouds.catalog.thermals(), *frame.to_enu(*drift.to_air(s.lat, s.lon)), t,
                            pi.clouds.planner.params)
    weather_resets = []
    monkeypatch.setattr(type(pi.injector.weather), "reset", lambda self, now: weather_resets.append(now))
    resets = pi.clouds.heights.resets
    near_cloud(xp)
    assert nearest is not None and len(placed) == 1, spoken
    lat, lon, msl_m, heading, speed = placed[0]
    # 1.5 km from that cloud's thermal, heading for it, between the ground and the cloud's base.
    e, n = frame.to_enu(*drift.to_air(lat, lon))
    assert math.hypot(nearest.e - e, nearest.n - n) == pytest.approx(1500.0, abs=1.0)
    bearing = math.degrees(math.atan2(nearest.e - e, nearest.n - n)) % 360.0
    assert heading == pytest.approx(bearing, abs=0.1)
    assert 1116.0 + 300.0 <= msl_m < pi.clouds.heights.base_m(nearest, t, drift)
    assert speed > 20.0
    # X-Plane takes the move as a new flight; the sky stays, its clouds and its weather.
    data["sim/flightmodel/position/latitude"], data["sim/flightmodel/position/longitude"] = lat, lon
    clouds_tick(pi, data)
    assert pi.clouds.heights.resets == resets and weather_resets == []
    assert pi.clouds.drawn
    # Not with Thermals unticked.
    pi.settings.thermals_enabled = False
    near_cloud(xp)
    assert len(placed) == 1 and "no thermals" in spoken[-1]


def fill_sky(pi, data):
    """Until every tile has loaded and no new cloud is waiting."""
    for _ in range(2000):
        clouds_tick(pi, data)
        if pi.clouds.catalog is not None and pi.clouds.catalog.started \
                and not pi.clouds.catalog.missing and not pi.clouds.more:
            return
    raise AssertionError("the sky did not fill")


def visits(pi, xp, data, seconds=60.0, step=2.0):
    """What the instance was told in this long, by place and in order: with frames enough at each
    `step` for every visit due. The fake's frame is always 0.016 s, whatever the clock does."""
    pi.next_slow = pi.next_clouds = float("inf")
    xp.told = []
    for _ in range(int(seconds / step)):
        data["sim/time/zulu_time_sec"] += step
        frame(pi, data, settle=False)
        while pi.clouds.feeder.waiting(pi.state.sky_t_s) or pi.clouds.traveller.lit is not None:
            frame(pi, data, settle=False)
    told, xp.told = [(p, v) for p, v in xp.told if len(v) > 2], None
    pi.next_slow = pi.next_clouds = 0.0
    found = {}
    for position, values in told:
        found.setdefault(position[:3], []).append((position, values))
    return found, told


def fed_now(pi):
    """The clouds that are given particles: not those fading, nor resting after a fast fill."""
    return {th for th, item in pi.clouds.feeder.fed.items() if item.rate > 0.0}


def where(xp, pi, th):
    """Where a cloud should be, in the fake's local coordinates."""
    return xp.worldToLocal(*pi.injector.drift.to_ground(th.lat, th.lon), pi.clouds.drawn[th][0])


def test_clouds_are_on_by_default_and_fill_the_sky_over_many_updates(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "clouds_enabled") == 1
    first_clouds(pi, data)
    assert 0 < len(pi.clouds.drawn) <= 2 * pi.clouds.planner.params.max_new
    assert dataref(xp, "clouds/tiles_missing") > 0
    fill_sky(pi, data)
    count = dataref(xp, "clouds/count")
    assert count > 40 and count == len(pi.clouds.drawn) == dataref(xp, "clouds/created")
    assert len(xp.instances) == 1  # one feeds them all
    assert all("cloud-objects/standard/sky.obj" in p for p in xp.objects.values())
    assert set(xp.instances) == xp.shifted
    assert dataref(xp, "clouds/nearest_m") >= 0.0
    heights = pi.clouds.heights
    lowest = min(heights.level_of(th) for th in pi.clouds.drawn)
    assert dataref(xp, "clouds/nearest_base_m") >= lowest > 0.0 and dataref(xp, "clouds/level_m") > 0.0
    assert SCALE_RANGE[0] <= dataref(xp, "clouds/nearest_scale") <= SCALE_RANGE[1]


def test_each_cloud_is_fed_in_its_ring_with_its_scale_at_the_base_of_the_clouds(plugin):
    from xp_gliding.engine.cloud_order import RINGS
    from xp_gliding.engine.clouds import SCALE_RANGE, cloud_scale
    pi, xp, data = plugin
    narrow_sky(pi)
    fill_sky(pi, data)
    wanted = tuple(f"xp_gliding/clouds/rate_{k}" for k in range(RINGS)) + ("xp_gliding/clouds/scale",)
    assert [v[3] for v in xp.instances.values()] == [wanted]
    for name in wanted:
        assert name in xp.accessors
    found, told = visits(pi, xp, data)
    clouds = pi.clouds
    assert fed_now(pi) and dataref(xp, "clouds/visits") > 0
    for th in fed_now(pi):
        x, y, z = where(xp, pi, th)
        # y in the fake's world_to_local is the height minus 1000; the base is above the ground
        # under the glider: 1916 - 800, plus the top of the lift. Each thermal's own level: a little
        # lower for one born before mid-afternoon (daily cycle).
        assert y == pytest.approx(1916.0 - 800.0 + th.zi(2000.0) / 1.1 - 1000.0)
        fed = [values for _, values in found[(x, y, z)] if any(values[:-1])]
        assert fed and all(sum(v > 0.0 for v in values[:-1]) == 1 for values in fed)
        assert all(values[clouds.rings[th]] > 0.0 for values in fed)
        assert SCALE_RANGE[0] <= cloud_scale(th) <= SCALE_RANGE[1]
        # Its size, times the share its age gives it: growing from its core, or shrinking back.
        assert fed[-1][-1] == pytest.approx(cloud_scale(th) * clouds.planner.size_of(th))


def test_a_ring_is_never_fed_at_two_places_in_two_frames_running(plugin):
    """X-Plane would lay its particles on the way between the two."""
    pi, xp, data = plugin
    fill_sky(pi, data)
    _, told = visits(pi, xp, data)
    lit = [(position[:3], [k for k, v in enumerate(values[:-1]) if v]) for position, values in told]
    changes = 0
    for (place, rings), (place2, rings2) in zip(lit, lit[1:]):
        assert len(rings) <= 1
        changes += place != place2 and bool(rings and rings2)
        assert place == place2 or not rings or rings != rings2
    assert changes  # but two rings are, which saves a frame


def test_a_visit_gives_what_is_owed_whatever_the_frames_last(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    visits(pi, xp, data)
    traveller = pi.clouds.traveller
    pi.next_slow = pi.next_clouds = float("inf")
    period = "sim/operation/misc/frame_rate_period"
    # Steady at 60 fps, slow, sped up, and with one long frame before the one that counts.
    for first, second, counts in ((1 / 60, 1 / 60, 1 / 60), (0.05, 0.05, 0.05), (0.27, 0.27, 0.27), (0.4, 0.02, 0.02),
                                  (0.02, 0.4, 0.02), (0.0, float("nan"), 1 / 60)):
        while traveller._left is None:
            data["sim/time/zulu_time_sec"] += 0.5
            data[period] = first
            frame(pi, data, settle=False)
        k = traveller._left
        data[period] = second
        frame(pi, data, settle=False)
        values = xp.instances[traveller.instance][2]
        assert k > 0.0 and values[traveller.lit] * counts == pytest.approx(k)


def test_nothing_is_told_to_x_plane_with_no_cloud_due(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    visits(pi, xp, data)
    pi.next_slow = pi.next_clouds = float("inf")
    xp.told = []
    while dataref(xp, "clouds/count") and pi.clouds.feeder.waiting(pi.state.sky_t_s):
        frame(pi, data, settle=False)  # the clock still: what was due is done, and then no more calls
    for _ in range(3):
        frame(pi, data, settle=False)
    told = len(xp.told)
    for _ in range(50):
        frame(pi, data, settle=False)
    assert len(xp.told) == told and not any(xp.instances[pi.clouds.traveller.instance][2][:-1])


def test_clouds_keep_a_level_over_low_ground_and_clear_a_hill(plugin):
    pi, xp, data = plugin
    narrow_sky(pi)
    lon0 = data["sim/flightmodel/position/longitude"]
    level = 1916.0 - 800.0 + 2000.0 / 1.1
    # A hill well above the level, beginning 0.05 deg east of the glider.
    xp.ground = lambda lat, lon: 4000.0 if lon > lon0 + 0.05 else 1116.0
    fill_sky(pi, data)
    assert dataref(xp, "clouds/level_m") == pytest.approx(level)
    bases = {th: entry[0] for th, entry in pi.clouds.drawn.items()}
    own = pi.clouds.heights.level_of  # each thermal's level, for the depth it was born with
    west = [(b, own(th)) for th, b in bases.items() if th.lon < lon0 + 0.04]
    east = [b for th, b in bases.items() if th.lon > lon0 + 0.06]
    assert west and all(b == pytest.approx(mine) for b, mine in west)
    assert all(level - 200.0 < mine <= level for _, mine in west)
    assert east and all(b == pytest.approx(4300.0) for b in east)
    assert dataref(xp, "clouds/raised") == sum(b > own(th) + 1.0 for th, b in bases.items()) >= len(east)
    assert dataref(xp, "clouds/base_max_m") == pytest.approx(4300.0)
    assert dataref(xp, "clouds/base_us") > 0.0
    # What was asked for is where it is fed.
    found, _ = visits(pi, xp, data)
    assert fed_now(pi) and all(where(xp, pi, th) in found for th in fed_now(pi))


def test_a_cloud_is_high_enough_for_the_hill_it_will_drift_into(plugin):
    pi, xp, data = plugin
    narrow_sky(pi)
    lon0 = data["sim/flightmodel/position/longitude"]
    level = 1916.0 - 800.0 + 2000.0 / 1.1
    start, end = lon0 + 0.10, lon0 + 0.15
    xp.ground = lambda lat, lon: 4000.0 if start < lon < end else 1116.0
    data["sim/weather/aircraft/wind_now_x_msc"] = 10.0  # toward the east
    fill_sky(pi, data)
    upwind = {th: e[0] for th, e in pi.clouds.drawn.items() if th.lon < start - 0.01}
    # Downwind: formed past the hill. One already past it now that formed before it drifted over
    # the hill keeps the height that cleared it: one height for its whole life.
    params, drift = pi.clouds.planner.params, pi.injector.drift
    formed_at = {th: drift.to_ground_at(th.lat, th.lon, feeding_window(th, params)[0])[1]
                 for th in pi.clouds.drawn}
    downwind = {th: e[0] for th, e in pi.clouds.drawn.items() if formed_at[th] > end + 0.01}
    assert any(b == pytest.approx(4300.0) for b in upwind.values())
    own = pi.clouds.heights.level_of  # each thermal's level, for the depth it was born with
    assert any(b == pytest.approx(own(th)) for th, b in upwind.items())
    assert downwind and all(b == pytest.approx(own(th)) for th, b in downwind.items())
    assert all(level - 200.0 < own(th) <= level for th in downwind)


def test_with_no_ground_loaded_a_cloud_stays_at_the_level(plugin):
    pi, xp, data = plugin
    narrow_sky(pi)
    xp.ground = lambda lat, lon: None
    fill_sky(pi, data)
    level = 1916.0 - 800.0 + 2000.0 / 1.1
    own = pi.clouds.heights.level_of
    assert all(e[0] == pytest.approx(own(th)) for th, e in pi.clouds.drawn.items())
    assert all(level - 200.0 < own(th) <= level for th in pi.clouds.drawn)
    assert dataref(xp, "clouds/ground_misses") >= 5 * dataref(xp, "clouds/created") > 0
    assert dataref(xp, "clouds/raised") == 0


def test_the_level_stays_for_a_sky_and_is_new_with_the_next(plugin):
    pi, xp, data = plugin
    clouds_tick(pi, data)
    level = dataref(xp, "clouds/level_m")
    # The glider over ground 300 m higher: the sky that is already there keeps its level.
    data["sim/flightmodel/position/y_agl"] -= 300.0
    fill_sky(pi, data)
    assert dataref(xp, "clouds/level_m") == level
    own = pi.clouds.heights.level_of  # each at its own thermal's depth, from the sky's level
    assert all(e[0] == pytest.approx(own(th)) for th, e in pi.clouds.drawn.items())
    pi.injector.reset_field()
    clouds_tick(pi, data)
    assert dataref(xp, "clouds/level_m") == pytest.approx(level + 300.0)


def test_a_tool_can_change_the_sky_without_saving_it(plugin):
    pi, xp, data = plugin
    with open(pi.config_path, encoding="utf-8") as f:
        before = f.read()
    pi.injector.sky_index = 2
    assert dataref(xp, "sky_index") == 2
    pi.injector.sky_index = 99
    assert dataref(xp, "sky_index") == 2  # no such sky
    with open(pi.config_path, encoding="utf-8") as f:
        assert f.read() == before


def test_no_thermal_or_cloud_is_born_over_water(plugin):
    pi, xp, data = plugin
    xp.wet = lambda lat, lon: lon > -103.0  # the sea, east of the glider
    fill_sky(pi, data)
    field = pi.injector.field
    assert dataref(xp, "water/rejected") > 0 and dataref(xp, "water/checked") > dataref(xp, "water/rejected")
    thermals = list(field.thermals())
    clouds = list(pi.clouds.catalog.thermals())
    assert thermals and clouds
    assert all(th.lon <= -103.0 for th in thermals)
    assert all(th.lon <= -103.0 for th in clouds)


def test_water_needs_ground_to_be_water(plugin):
    pi, xp, data = plugin
    xp.ground = lambda lat, lon: None  # the terrain's flag means nothing where nothing is loaded
    xp.wet = lambda lat, lon: True
    fill_sky(pi, data)
    assert dataref(xp, "water/rejected") == 0 and dataref(xp, "water/checked") > 0


def test_the_probe_is_made_once_and_goes_with_the_plugin(plugin):
    pi, xp, data = plugin
    assert not xp.probes  # nothing asked of the terrain before a flight needs it
    fill_sky(pi, data)
    assert len(xp.probes) == 1
    pi.clouds.shutdown()
    assert not xp.probes


def test_a_filled_cloud_settles_to_its_steady_rate(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    params = pi.clouds.planner.params
    assert any(rate > 1.0 for _, rate in pi.clouds.drawn.values())  # filling fast
    data["sim/time/zulu_time_sec"] += params.ttl_s / params.prewarm + 1.0
    fill_sky(pi, data)
    data["sim/time/zulu_time_sec"] += 1.0
    clouds_tick(pi, data)
    near = [(rate, th) for th, (_, rate) in pi.clouds.drawn.items()]
    assert dataref(xp, "clouds/rate_changes") > 0
    assert all(rate <= 1.0 + 1e-9 or pi.clouds.planner.shown[th].fast_until
               > data["sim/time/zulu_time_sec"] for rate, th in near)


def test_the_clouds_stand_once_all_are_known_and_filled(plugin):
    """What an adventure's start in the air waits for, hurrying the tiles meanwhile."""
    pi, xp, data = plugin
    first_clouds(pi, data)
    assert not pi.clouds.stands()
    clouds_tick(pi, data)
    assert pi.clouds.hurry  # at the next frame again
    fill_sky(pi, data)
    assert not pi.clouds.stands()  # known, and still filling
    data["sim/time/zulu_time_sec"] += pi.clouds.planner.params.mean_ttl_s / pi.clouds.planner.params.prewarm + 1.0
    clouds_tick(pi, data)
    assert pi.clouds.stands() and pi.cumulus_stand()
    clouds_tick(pi, data)
    clouds_tick(pi, data)
    assert not pi.clouds.hurry
    pi.clouds.clear()
    assert not pi.clouds.stands()  # another flight's sky
    pi.settings.blue_day = True
    assert pi.cumulus_stand()


def settled_sky(pi, data):
    """A full sky, every cloud past its fast fill and its rest: in steps, or it is a new sky."""
    fill_sky(pi, data)
    for _ in range(5):
        data["sim/time/zulu_time_sec"] += 60.0
        clouds_tick(pi, data)
    shown = pi.clouds.planner.shown
    steady = [rate == shown[th].level for th, (_, rate) in pi.clouds.drawn.items()]
    assert sum(steady) > 0.9 * len(steady)  # but the clouds of new thermals


def test_clouds_grow_from_their_core_and_shrink_back_to_it(plugin):
    """As they age, the clouds are told new sizes, the share their age gives them, and only them:
    the steps are a cloud's own."""
    pi, xp, data = plugin
    fill_sky(pi, data)
    from xp_gliding.engine.clouds import cloud_scale
    planner = pi.clouds.planner
    for _ in range(4):
        data["sim/time/zulu_time_sec"] += 30.0
        clouds_tick(pi, data)
    assert dataref(xp, "clouds/resized") > 0
    found, _ = visits(pi, xp, data)
    sizes = []
    for th in fed_now(pi):  # fading clouds are fed no more: their size no longer matters
        size = planner.size_of(th)
        assert found[where(xp, pi, th)][-1][1][-1] == pytest.approx(cloud_scale(th) * size)
        sizes.append(size)
    assert min(sizes) < 1.0 and max(sizes) == 1.0
    assert 0.0 < dataref(xp, "clouds/nearest_size") <= 1.0


def order_tick(pi, data):
    """The frame of a cloud update that takes clouds to the ring they are in now."""
    pi.next_slow = float("inf")
    pi.next_clouds = 0.0
    pi.clouds._next_plan = float("inf")
    pi.clouds._next_order = 0.0
    frame(pi, data)
    pi.next_slow = 0.0


def distances(pi, data):
    clouds = pi.clouds
    e, n = clouds.frame.to_enu(data["sim/flightmodel/position/latitude"],
                               data["sim/flightmodel/position/longitude"])
    return {th: math.hypot(th.e - e, th.n - n) for th in clouds.drawn}


def test_a_cloud_the_glider_moves_into_another_ring_is_fed_there(plugin):
    from xp_gliding.engine.cloud_order import RINGS, refills, ring_of
    pi, xp, data = plugin
    # The hour these were written for: its sky has a cloud in every ring.
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 72000.0, 46800.0
    settled_sky(pi, data)
    clouds = pi.clouds
    assert len(clouds.drawn) > 100
    before = dict(clouds.rings)
    assert len(set(before.values())) >= RINGS - 1
    for _ in range(3):  # 3 km east, a slow update at each step: not a jump
        data["sim/flightmodel/position/longitude"] += 1000.0 / (111320.0 * math.cos(math.radians(32.6875)))
        clouds_tick(pi, data)
    rates = {th: rate for th, (_, rate) in clouds.drawn.items()}
    order_tick(pi, data)
    r = distances(pi, data)
    fading = {th for th, item in clouds.planner.shown.items() if item.stopped_at is not None}
    moved = [th for th in clouds.drawn if th in before and clouds.rings[th] != before[th]]
    assert moved and dataref(xp, "clouds/handed_over") == len(moved) and not fading & set(moved)
    assert dataref(xp, "clouds/order_us") > 0.0
    assert all(clouds.rings[th] == ring_of(r[th]) for th in moved)
    # Coming nearer past some of the edges, it is filled fast; the rest go on at the cloud's rate.
    nearer = [th for th in moved if refills(before[th], clouds.rings[th])]
    assert nearer and dataref(xp, "clouds/refilled") == len(nearer) < len(moved)
    prewarm = clouds.planner.params.prewarm
    # As the planner has it: fast for most, not for a cloud too young to need it.
    assert all(clouds.drawn[th][1] == clouds.planner.shown[th].rate == clouds.feeder.fed[th].rate for th in nearer)
    assert sum(clouds.drawn[th][1] == prewarm for th in nearer) > len(nearer) / 2
    assert all(clouds.drawn[th][1] == rates[th] for th in moved if th not in nearer)
    order_tick(pi, data)
    assert dataref(xp, "clouds/handed_over") == len(moved)  # each in its ring now
    visits(pi, xp, data, seconds=2.0)  # the visit under way as it moved
    found, _ = visits(pi, xp, data)
    for th in set(moved) & fed_now(pi):
        assert all(values[clouds.rings[th]] > 0.0 for _, values in found[where(xp, pi, th)] if any(values[:-1]))


def test_a_fading_cloud_is_fed_no_more(plugin):
    pi, xp, data = plugin
    settled_sky(pi, data)
    fading = [th for th, item in pi.clouds.planner.shown.items() if item.stopped_at is not None]
    assert fading and not set(fading) & set(pi.clouds.feeder.fed)
    assert set(pi.clouds.feeder.fed) == set(pi.clouds.drawn) - set(fading)


def test_everything_goes_with_the_clouds(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    visits(pi, xp, data, seconds=5.0)
    pi.clouds.clear()
    assert not xp.instances and not pi.clouds.drawn and not pi.clouds.rings and not len(pi.clouds.feeder)
    assert not pi.clouds.holding
    frame(pi, data, settle=False)
    first_clouds(pi, data)
    assert len(xp.instances) == 1


def test_clouds_go_when_switched_off_and_with_the_thermals(plugin):
    pi, xp, data = plugin
    handler, attr = xp.handlers["xp_gliding/clouds/toggle"]
    clouds_tick(pi, data)
    assert xp.instances
    handler("xp_gliding/clouds/toggle", xp.CommandBegin, attr)
    assert dataref(xp, "clouds_enabled") == 0
    frame(pi, data)
    assert not xp.instances and dataref(xp, "clouds/count") == 0
    handler("xp_gliding/clouds/toggle", xp.CommandBegin, attr)
    clouds_tick(pi, data)
    assert xp.instances
    dataref(xp, "thermals_enabled", 0)
    frame(pi, data)
    assert not xp.instances


def test_nothing_is_fed_while_paused(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    while pi.clouds.traveller._left is None:  # in the middle of a visit
        data["sim/time/zulu_time_sec"] += 0.5
        frame(pi, data)
    calls = xp.calls["worldToLocal"]
    data["sim/time/paused"] = 1
    clouds_tick(pi, data)
    before = xp.instances[pi.clouds.traveller.instance][:3]
    assert not any(before[2][:-1])
    clouds_tick(pi, data)
    assert xp.instances[pi.clouds.traveller.instance][:3] == before
    assert xp.calls["worldToLocal"] == calls


def test_clouds_start_over_with_a_new_flight_and_when_the_clock_jumps(plugin):
    pi, xp, data = plugin
    first_clouds(pi, data)
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    assert not xp.instances
    first_clouds(pi, data)
    created = dataref(xp, "clouds/created")
    old = set(xp.instances)
    data["sim/time/zulu_time_sec"] += 3600.0
    clouds_tick(pi, data)
    assert not old & set(xp.instances)
    first_clouds(pi, data)
    assert not old & set(xp.instances) and dataref(xp, "clouds/created") > created


def test_an_error_takes_the_clouds_away_with_the_rest(plugin, capsys):
    pi, xp, data = plugin
    clouds_tick(pi, data)
    assert xp.instances
    del data["sim/flightmodel/position/y_agl"]
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert not xp.instances


def test_a_cloud_object_still_loading_when_switched_off_is_not_left_behind(plugin):
    pi, xp, data = plugin
    xp.deliveries = []
    clouds_tick(pi, data)
    assert len(xp.deliveries) == 1 and not xp.instances
    clouds_tick(pi, data)
    assert len(xp.deliveries) == 1  # asked for once
    pi.XPluginDisable()
    xp.deliveries.pop()()
    assert not xp.objects
    pi.XPluginEnable()
    xp.deliveries = None
    clouds_tick(pi, data)
    assert xp.instances


def test_no_sun_no_thermals_and_no_clouds(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    assert dataref(xp, "thermals_alive") > 0 and dataref(xp, "sun/share") == 1.0
    assert dataref(xp, "sun/elevation_deg") > 30.0
    # 03:00 at Hobbs: a jump in time, so a new sky, and nothing in it.
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 36000.0, 10800.0
    pi.next_slow = 0.0
    frame(pi, data)
    assert dataref(xp, "sun/elevation_deg") < -20.0 and dataref(xp, "sun/share") == 0.0
    assert dataref(xp, "thermals_alive") == 0 and dataref(xp, "lift_ms") == 0.0
    for _ in range(20):
        clouds_tick(pi, data)
    assert not pi.clouds.drawn
    # With the sun not read, as in 0.1: thermals at any hour.
    dataref(xp, "sun_enabled", 0)
    pi.next_slow = 0.0
    frame(pi, data)
    assert dataref(xp, "thermals_alive") > 0 and dataref(xp, "sun/share") == 1.0


def test_the_sky_does_not_change_at_zulu_midnight(plugin):
    pi, xp, data = plugin
    pi.settings.sun_enabled = False  # zulu midnight is at sunset in Hobbs, and the sun is not tested here
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 86390.0, 61190.0
    first_clouds(pi, data)
    before = set(pi.clouds.drawn)
    assert before
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 10.0, 61210.0
    clouds_tick(pi, data)
    assert before <= set(pi.clouds.drawn)
    assert pi.state.sky_t_s == 86410.0


def test_a_cloud_object_that_will_not_load_leaves_the_flight_alone(plugin, capsys):
    pi, xp, data = plugin
    xp.loadObjectAsync = lambda path, loaded, ref=None: loaded(None, ref)
    clouds_tick(pi, data)
    clouds_tick(pi, data)
    assert not xp.instances and pi.clouds.failed
    assert "could not load the cloud object" in capsys.readouterr().out
    assert dataref(xp, "active") == 1


# --- the wind ---------------------------------------------------------------------

def test_in_calm_air_a_cloud_is_fed_in_one_place(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    found, _ = visits(pi, xp, data)
    places = {where(xp, pi, th) for th in pi.clouds.drawn}
    assert {where(xp, pi, th) for th in fed_now(pi)} <= set(found) - {(0.0, 0.0, 0.0)} <= places


def test_in_wind_a_cloud_is_fed_where_the_wind_has_taken_it(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    visits(pi, xp, data, seconds=30.0)
    before = {th: where(xp, pi, th) for th in pi.clouds.drawn}
    data["sim/weather/aircraft/wind_now_x_msc"] = 10.0
    frame(pi, data)  # the clock starts for the wind
    for _ in range(5):
        data["sim/time/zulu_time_sec"] += 1.0
        frame(pi, data)
    assert dataref(xp, "wind/e_ms") == 10.0 and dataref(xp, "wind/dlon_deg") > 0.0
    xp.told = []
    while not xp.told or not any(xp.told[-1][1][:-1]):  # the next visit
        data["sim/time/zulu_time_sec"] += 1.0
        frame(pi, data, settle=False)
    x, y, z = xp.told[-1][0][:3]
    assert (x, y, z) in {where(xp, pi, th) for th in pi.clouds.drawn} - set(before.values())
    assert any(abs(z - z0) < 1e-6 and y == y0 and x - x0 > 40.0 for x0, y0, z0 in before.values())


def test_a_new_flight_puts_the_sky_back(plugin):
    pi, xp, data = plugin
    data["sim/weather/aircraft/wind_now_x_msc"] = 10.0
    frame(pi, data)
    data["sim/time/zulu_time_sec"] += 1.0
    frame(pi, data)
    assert dataref(xp, "wind/dlon_deg") > 0.0
    pi.XPluginReceiveMessage("x", xp.MSG_PLANE_LOADED, 0)
    assert dataref(xp, "wind/dlon_deg") == 0.0


@pytest.mark.parametrize("message", ["MSG_AIRPORT_LOADED", "MSG_PLANE_LOADED"])
def test_a_flight_begun_again_finds_the_same_sky(plugin, message):
    """The same place, day, hour and wind, with the same glider (only MSG_AIRPORT_LOADED comes) or loaded
    again: every thermal and cloud over the same ground, wherever the last flight's wind took them."""
    pi, xp, data = plugin
    blow(data, 10.0 / 0.514444)
    data["sim/weather/aircraft/wind_now_x_msc"] = 10.0
    start = data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"]

    def flown():
        fly_on(pi, data, 60, 2)
        ground = pi.injector.drift.to_ground
        return ({(th.birth, *ground(th.lat, th.lon)) for th in pi.injector.field.thermals()},
                dataref(xp, "wind/dlon_deg"))
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    first, carried = flown()
    fly_on(pi, data, 120, 2)  # more wind behind the first flight than the second starts with
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = start
    pi.XPluginReceiveMessage(0, getattr(xp, message), 0)
    assert dataref(xp, "wind/dlon_deg") == 0.0
    again, carried_again = flown()
    assert carried > 0.0 and carried_again == carried
    assert len(first) > 5 and again == first


def test_the_wind_can_be_switched_off(plugin):
    pi, xp, data = plugin
    handler, attr = xp.handlers["xp_gliding/wind/toggle"]
    data["sim/weather/aircraft/wind_now_x_msc"] = 10.0
    handler("xp_gliding/wind/toggle", xp.CommandBegin, attr)
    assert dataref(xp, "wind_enabled") == 0
    frame(pi, data)
    data["sim/time/zulu_time_sec"] += 1.0
    frame(pi, data)
    assert dataref(xp, "wind/dlon_deg") == 0.0


def test_markers_are_drawn_where_the_wind_took_their_thermals(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    th = next(iter(pi.markers.shown))
    before = xp.instances[pi.markers.shown[th].ring][1]
    data["sim/weather/aircraft/wind_now_x_msc"] = 10.0
    frame(pi, data)
    data["sim/time/zulu_time_sec"] += 1.0
    markers_tick(pi, data)
    assert th in pi.markers.shown
    assert xp.instances[pi.markers.shown[th].ring][1] != before


# --- the lean ---------------------------------------------------------------------

def test_thermals_do_not_lean_unless_asked(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "lean_enabled") == 0
    data["sim/weather/aircraft/wind_now_x_msc"] = 7.7
    frame(pi, data)
    assert dataref(xp, "lean/e_m") == 0.0 and dataref(xp, "lean/n_m") == 0.0


def test_the_lean_comes_from_the_layers_of_wind_and_is_published(plugin):
    pi, xp, data = plugin
    dataref(xp, "lean_enabled", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    # 15 kt toward the east, w* 3, base at Allen's top of 2000 m, the glider well below it.
    assert dataref(xp, "lean/e_m") < -100.0
    assert dataref(xp, "lean/n_m") == pytest.approx(0.0, abs=1.0)


def test_switching_the_lean_off_takes_it_away_and_the_menu_shows_it(plugin):
    pi, xp, data = plugin
    dataref(xp, "lean_enabled", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    assert dataref(xp, "lean/e_m") != 0.0
    handler, attr = xp.handlers["xp_gliding/lean/toggle"]
    handler("xp_gliding/lean/toggle", xp.CommandBegin, attr)
    assert not pi.settings.lean_enabled
    frame(pi, data)
    assert dataref(xp, "lean/e_m") == 0.0


def test_the_ring_is_at_the_lift_and_the_column_leans_from_the_cloud_through_it(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    markers_tick(pi, data)
    th = next(iter(pi.markers.shown))
    ring0 = xp.instances[pi.markers.shown[th].ring][1]
    column0 = xp.instances[pi.markers.shown[th].column][1]
    assert column0[3:] == (0.0, 0.0, 0.0)  # upright with no lean

    dataref(xp, "lean_enabled", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    lean_e = dataref(xp, "lean/e_m")
    assert lean_e < -100.0
    markers_tick(pi, data)
    th = next(iter(pi.markers.shown))
    item = pi.markers.shown[th]
    ring = xp.instances[item.ring][1]
    column = xp.instances[item.column][1]
    top_dy = column[1] - ring[1]
    assert ring[0] - column[0] == pytest.approx(lean_e, abs=1e-3)  # local x is east
    assert ring[2] == pytest.approx(column[2], abs=1.0)
    assert column[3] == pytest.approx(math.degrees(math.atan2(-lean_e, top_dy)), abs=0.1)
    assert column[4] == pytest.approx(270.0, abs=1.0)  # the bottom swings upwind, to the west


def calm(data):
    data["sim/weather/aircraft/wind_speed_kts"] = [0.0] * 13


def test_a_new_flight_in_calm_air_does_not_keep_the_last_flights_lean(plugin):
    # Seen in X-Plane 12.4.3, 2026-11-14: a new flight in the air with the wind cut still had
    # leaning columns; the lean eased toward the new wind over a minute, and not at all paused.
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    dataref(xp, "lean_enabled", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    markers_tick(pi, data)
    assert dataref(xp, "lean/e_m") < -100.0
    calm(data)
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert not pi.markers.shown  # not the last flight's, even paused
    data["sim/time/paused"] = 1
    frame(pi, data)
    assert not pi.markers.shown
    data["sim/time/paused"] = 0
    frame(pi, data)
    assert dataref(xp, "lean/e_m") == 0.0 and dataref(xp, "lean/n_m") == 0.0
    markers_tick(pi, data)
    item = next(iter(pi.markers.shown.values()))
    assert xp.instances[item.column][1][3:] == (0.0, 0.0, 0.0)  # upright


def test_a_jump_on_the_map_takes_the_new_places_lean_at_once(plugin):
    pi, xp, data = plugin
    dataref(xp, "lean_enabled", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    assert dataref(xp, "lean/e_m") < -100.0
    calm(data)
    data["sim/flightmodel/position/latitude"] += 0.2  # 22 km: the map
    pi.next_slow = 0.0
    frame(pi, data)  # the jump is seen
    frame(pi, data)  # and the new wind read
    assert dataref(xp, "lean/e_m") == 0.0


# --- which wind carries the sky ---------------------------------------------------

def shear_layers(data):
    """9 kt below 1000 m MSL, then more with height: 15 kt from 3000 m up, all from the west."""
    data["sim/weather/aircraft/wind_altitude_msl_m"] = [1000.0, 3000.0] + [-1.0] * 11
    data["sim/weather/aircraft/wind_speed_kts"] = [9.0, 15.0] + [-1.0] * 11
    data["sim/weather/aircraft/wind_direction_degt"] = [270.0, 270.0] + [0.0] * 11


def test_by_default_the_wind_at_the_glider_carries_the_sky_whatever_the_layers(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "wind_at_clouds") == 0
    shear_layers(data)
    data["sim/weather/aircraft/wind_now_x_msc"] = 5.0
    data["sim/weather/aircraft/wind_now_z_msc"] = -2.0  # toward the north
    frame(pi, data)
    assert dataref(xp, "wind/e_ms") == 5.0 and dataref(xp, "wind/n_ms") == 2.0


def test_the_wind_at_the_clouds_comes_from_the_layers_at_their_level(plugin):
    pi, xp, data = plugin
    narrow_sky(pi)
    shear_layers(data)
    data["sim/weather/aircraft/wind_now_x_msc"] = 1.0  # at the glider: it must not matter
    dataref(xp, "wind_at_clouds", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    # With no clouds yet, where they would be: 1116 m of ground and Allen's top of a 2000 m zi.
    expected = 9.0 + (1116.0 + 2000.0 / 1.1 - 1000.0) / 2000.0 * 6.0
    frame(pi, data)
    assert dataref(xp, "wind/e_ms") == pytest.approx(expected * 0.514444, abs=1e-3)
    assert dataref(xp, "wind/n_ms") == pytest.approx(0.0, abs=1e-6)
    # With clouds, at their level, wherever the glider is.
    # At the clouds' level of the moment (daily cycle): the sky's, lowered by the depth it lacks.
    heights = pi.injector.heights
    heights.level_m = 2000.0
    pi.next_lean = 0.0
    data["sim/flightmodel/position/elevation"] += 500.0
    frame(pi, data)
    frame(pi, data)
    level = heights.level_at(pi.injector.depth_share)
    assert 1800.0 < level < 2000.0
    expected = 9.0 + (level - 1000.0) / 2000.0 * 6.0
    assert dataref(xp, "wind/e_ms") == pytest.approx(expected * 0.514444, abs=1e-3)


def test_the_height_of_a_cloud_reads_the_wind_that_carries_the_sky(plugin):
    pi, xp, data = plugin
    shear_layers(data)
    data["sim/weather/aircraft/wind_now_x_msc"] = 0.0  # calm at the glider
    dataref(xp, "wind_at_clouds", 1)
    pi.next_lean = 0.0
    lon0 = data["sim/flightmodel/position/longitude"]
    # A hill to the east: only a cloud that drifts will be raised for it, and only under
    # the wind at the clouds, since the glider's is calm.
    start, end = lon0 + 0.10, lon0 + 0.15
    xp.ground = lambda lat, lon: 4000.0 if start < lon < end else 1116.0
    fill_sky(pi, data)
    upwind = [e[0] for th, e in pi.clouds.drawn.items() if th.lon < start - 0.01]
    assert any(b == pytest.approx(4300.0) for b in upwind)


def test_with_no_shear_the_offset_is_the_same_with_the_setting_on_or_off(plugin):
    pi, xp, data = plugin
    wind = 15.0 * 0.514444  # the layers of the fixture: 15 kt from 270 at every height
    data["sim/weather/aircraft/wind_now_x_msc"] = wind
    pi.next_lean = 0.0
    frame(pi, data)
    off = (dataref(xp, "wind/e_ms"), dataref(xp, "wind/n_ms"))
    dataref(xp, "wind_at_clouds", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    frame(pi, data)
    on = (dataref(xp, "wind/e_ms"), dataref(xp, "wind/n_ms"))
    assert on == pytest.approx(off, abs=1e-4)


def test_no_layers_in_use_leaves_the_wind_at_the_glider(plugin):
    pi, xp, data = plugin
    data["sim/weather/aircraft/wind_speed_kts"] = [-1.0] * 13
    data["sim/weather/aircraft/wind_now_x_msc"] = 3.0
    dataref(xp, "wind_at_clouds", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    frame(pi, data)
    assert dataref(xp, "wind/e_ms") == 3.0


def test_the_setting_has_a_switch_in_the_menu_saved_and_taken_back_at_once(plugin):
    pi, xp, data = plugin
    shear_layers(data)
    data["sim/weather/aircraft/wind_now_x_msc"] = 1.0
    handler, attr = xp.handlers["xp_gliding/wind/clouds/toggle"]
    handler("xp_gliding/wind/clouds/toggle", xp.CommandBegin, attr)
    assert pi.settings.wind_at_clouds
    assert saved(pi)["wind_at_clouds"] is True
    assert "Sky moves with the wind at the clouds" in checked(xp, "Thermals")
    pi.next_lean = 0.0
    frame(pi, data)
    frame(pi, data)
    assert dataref(xp, "wind/e_ms") != 1.0
    handler("xp_gliding/wind/clouds/toggle", xp.CommandBegin, attr)
    frame(pi, data)
    frame(pi, data)
    assert dataref(xp, "wind/e_ms") == 1.0


def test_a_new_aircraft_forgets_the_wind_at_the_clouds(plugin):
    pi, xp, data = plugin
    dataref(xp, "wind_at_clouds", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    assert pi.injector.sky_wind is not None
    pi.load_aircraft()
    assert pi.injector.sky_wind is None


# --- the settings menu ------------------------------------------------------------

def choose(xp, title, label):
    menu = xp.menus[title]
    refcon = next(refcon for name, refcon in menu["items"] if name == label)
    menu["handler"](title, refcon)


def checked(xp, title):
    menu = xp.menus[title]
    return [menu["items"][k][0] for k in sorted(menu["checked"])]


def greyed(xp, title, label):
    menu = xp.menus[title]
    return [name for name, _ in menu["items"]].index(label) in menu["disabled"]


def saved(pi):
    with open(pi.config_path, encoding="utf-8") as f:
        return json.load(f)


def test_the_menu_shows_the_current_choices(plugin):
    pi, xp, data = plugin
    assert checked(xp, "Sky") == ["Wide thermals under the clouds (x2)"]
    assert checked(xp, "Strength of the day (w*)") == ["3 m/s"]
    assert checked(xp, "Depth of the thermal layer (zi)") == ["2000 m"]
    assert checked(xp, "Seed of the sky") == ["1"]
    assert checked(xp, "Wing feel") == ["Noticeable (x2)"]


# The menu as the pilot guide lists it (docs/pilot-guide.md, "The menu"): each menu's items in
# order ("-" a separator), each switch's label, menu, command and setting, and each set of
# choices' labels and values.
MENU_TREE = {
    "XP-Gliding": ["Enabled", "Oxygen for the pilot", "Training markers", "Look at the clouds from above",
                   "Put me near a cloud", "Soaring Adventures...", "-",
                   "Kind of flight", "Day", "Thermals", "Mountain wave", "Clouds", "Instruments", "Aerotow", "Winch", "-",
                   "Treat this aircraft as a glider", "Read X-Plane's weather (X-Plane's sky, first step)", "-",
                   "X-Plane's weather: not read yet", " "],  # X-Plane's sky: its last reading; then the status line
    "Thermals": ["Thermals", "Sky", "Strength of the day (w*)", "Depth of the thermal layer (zi)", "Seed of the sky",
                 "Daily cycle", "Good and bad areas", "Thermals follow the wind", "Streets in wind",
                 "Sunny slopes, blue days only", "Wing feel",
                 "Marker ring size", "-",
                 "Sharper thermal edges", "Thermals lean with the wind",
                 "Sky moves with the wind at the clouds",
                 "Cloud base from X-Plane's weather"],
    "Mountain wave": ["None", "Weak: 1 m/s", "2 m/s", "3 m/s", "4 m/s", "Strong: 6 m/s", "-",
                      "Wave from X-Plane's weather", "Wave over any terrain", "Lenticular cloud", "-",
                      "Wave: none chosen"],
    "Clouds": ["Cumulus clouds", "Cloud style"],
    "Instruments": ["Soaring HUD", "Flight Computer", "Glide Computer", "None", "-", "Units", "Speed unit", "MacCready",
                    "X-Plane's audio vario"],
    "Aerotow": ["Tow route", "Tow release height", "Tug's wake on the glider", "Our tow rope"],
    "Winch": ["Our winch driver", "Winch cable length", "Cable break practice"],
}
MENU_SWITCHES = (
    ("Enabled", "XP-Gliding", "xp_gliding/toggle", "enabled"),
    ("Training markers", "XP-Gliding", "xp_gliding/markers/toggle", "markers_enabled"),
    ("Thermals", "Thermals", "xp_gliding/thermals/toggle", "thermals_enabled"),
    ("Wave from X-Plane's weather", "Mountain wave", "xp_gliding/wave/weather/toggle", "wave_weather"),
    ("Lenticular cloud", "Mountain wave", "xp_gliding/wave/lens/toggle", "wave_lens"),
    ("Wave over any terrain", "Mountain wave", "xp_gliding/wave/terrain/toggle", "wave_terrain"),
    ("Oxygen for the pilot", "XP-Gliding", "xp_gliding/oxygen/toggle", "oxygen_enabled"),
    ("Daily cycle", "Thermals", "xp_gliding/day/cycle/toggle", "sun_enabled"),
    ("Good and bad areas", "Thermals", "xp_gliding/day/areas/toggle", "areas_enabled"),
    ("Thermals follow the wind", "Thermals", "xp_gliding/wind/toggle", "wind_enabled"),
    ("Streets in wind", "Thermals", "xp_gliding/streets/toggle", "streets_enabled"),
    ("Sunny slopes, blue days only", "Thermals", "xp_gliding/slopes/toggle", "slopes_enabled"),
    ("Sharper thermal edges", "Thermals", "xp_gliding/edge/toggle", "edge_enabled"),
    ("Thermals lean with the wind", "Thermals", "xp_gliding/lean/toggle", "lean_enabled"),
    ("Sky moves with the wind at the clouds", "Thermals", "xp_gliding/wind/clouds/toggle",
     "wind_at_clouds"),
    ("Cloud base from X-Plane's weather", "Thermals", "xp_gliding/day/weather/toggle",
     "weather_base_enabled"),
    ("Cumulus clouds", "Clouds", "xp_gliding/clouds/toggle", "clouds_enabled"),
    ("Our tow rope", "Aerotow", "xp_gliding/tow/rope/toggle", "tow_rope_enabled"),
    ("Our winch driver", "Winch", "xp_gliding/winch/driver/toggle", "winch_driver_enabled"),
    ("Cable break practice", "Winch", "xp_gliding/winch/break_practice/toggle", "winch_break_practice"),
)
MENU_SUBMENUS = (
    ("Marker ring size", "marker_ring", (("Large: 6 m high", "large"), ("Medium: 4 m", "medium"),
                                         ("Small: 2 m", "small"))),
    ("Wing feel", "roll_gain", (("As physics gives it (x1)", 1.0), ("Noticeable (x2)", 2.0),
                                     ("Marked (x3)", 3.0), ("Strong (x5)", 5.0))),
    ("Sky", "sky", (("Wide thermals under the clouds (x2)", "wide_carriers"),
                    ("Medium thermals under the clouds (x1.5)", "medium_carriers"),
                    ("Narrow thermals, as the paper", "default"))),
    ("Strength of the day (w*)", "wstar_ms", (("2 m/s", 2.0), ("2.5 m/s", 2.5), ("3 m/s", 3.0),
                                              ("3.5 m/s", 3.5), ("4 m/s", 4.0), ("5 m/s", 5.0))),
    ("Depth of the thermal layer (zi)", "zi_m", (("1000 m", 1000.0), ("1500 m", 1500.0), ("2000 m", 2000.0),
                                                 ("2500 m", 2500.0), ("3000 m", 3000.0))),
    ("Seed of the sky", "seed", tuple((str(k), k) for k in range(1, 6))),
    ("Tow route", "tow_route", (("X-Plane's tug pilot", "xplane"), ("Straight out", "straight"),
                                ("Left circuit over the field", "left_circuit"),
                                ("Right circuit over the field", "right_circuit"),
                                ("Out, then left", "out_left"), ("Out, then right", "out_right"),
                                ("Any of these, at random", "random"))),
    ("Tow release height", "tow_release_m", (("300 m (1000 ft)", 300.0), ("400 m (1300 ft)", 400.0),
                                             ("600 m (2000 ft)", 600.0), ("900 m (3000 ft)", 900.0))),
    ("Tug's wake on the glider", "tow_wake_share", (("X-Plane's, in full", 1.0), ("A quarter", 0.25),
                                                    ("None", 0.0))),
    ("Winch cable length", "winch_cable_m", (("X-Plane's own", 0.0), ("800 m", 800.0), ("1000 m", 1000.0),
                                             ("1200 m", 1200.0), ("1500 m", 1500.0))),
    ("Units", "hud_units", (("Metric: m/s, m and km/h", "metric"), ("Aviation: knots, feet and nm", "aviation"))),
    ("Speed unit", "speed_units", (("As the units: km/h or knots", "units"), ("km/h", "kmh"), ("Knots", "kt"))),
    ("MacCready", "maccready_ms", (("0 m/s (0 kt)", 0.0), ("0.5 m/s (1 kt)", 0.5), ("1 m/s (2 kt)", 1.0),
                                   ("1.5 m/s (3 kt)", 1.5), ("2 m/s (4 kt)", 2.0), ("2.5 m/s (5 kt)", 2.5),
                                   ("3 m/s (6 kt)", 3.0), ("4 m/s (8 kt)", 4.0), ("5 m/s (10 kt)", 5.0))),
)


def test_the_menu_is_in_the_order_of_the_pilot_guide(plugin):
    pi, xp, data = plugin
    for title, labels in MENU_TREE.items():
        items = [name for name, _ in xp.menus[title]["items"]]
        assert (items[:-1] if title == "XP-Gliding" else items) == labels, title
    assert xp.menus["XP-Gliding"]["items"][-1][0] == status_line(xp)  # the status line closes it
    # Every set of choices is in one of these menus, two levels deep at most.
    opened = {name for labels in MENU_TREE.values() for name in labels}
    assert set(xp.menus) - set(MENU_TREE) <= opened


def test_every_switch_command_and_setting_is_in_the_menu_once(plugin):
    # The menu shows every switch the plugin has, and nothing twice.
    pi, xp, data = plugin
    assert sorted(attr for _, _, attr, _ in pi.commands) == sorted(attr for _, _, _, attr in MENU_SWITCHES)
    assert sorted(attr for _, _, attr in pi.switch_items) == sorted(attr for _, _, _, attr in MENU_SWITCHES)


def test_every_switch_changes_its_own_setting_and_ticks_its_own_item(plugin):
    # New switches go in the middle of the menu, so a label, its command and its tick must not part.
    pi, xp, data = plugin
    attrs = [attr for _, _, _, attr in MENU_SWITCHES]
    for label, menu, cmd, attr in MENU_SWITCHES:
        assert dict(xp.menus[menu]["items"])[label] == cmd
        before = {a: getattr(pi.settings, a) for a in attrs}
        handler, refcon = xp.handlers[cmd]
        handler(cmd, xp.CommandBegin, refcon)
        assert [a for a in attrs if getattr(pi.settings, a) != before[a]] == [attr]
        assert (label in checked(xp, menu)) == getattr(pi.settings, attr)
        handler(cmd, xp.CommandBegin, refcon)
        assert getattr(pi.settings, attr) == before[attr]
        assert (label in checked(xp, menu)) == before[attr]


def test_the_audio_vario_is_x_planes_own_switch_and_the_tick_follows_the_panel(plugin):
    pi, xp, data = plugin
    label, audio = "X-Plane's audio vario", "sim/cockpit2/switches/total_energy_audio"
    cmd = dict(xp.menus["Instruments"]["items"])[label]
    handler, refcon = xp.handlers[cmd]
    assert label not in checked(xp, "Instruments")
    handler(cmd, xp.CommandBegin, refcon)
    assert data[audio] == 1 and label in checked(xp, "Instruments")
    data[audio] = 0  # the AUDIO switch on the panel
    pi.refresh_menu()
    assert label not in checked(xp, "Instruments")
    handler(cmd, xp.CommandBegin, refcon)
    assert data[audio] == 1
    pi.save()
    assert not any("audio" in key for key in saved(pi))  # X-Plane's setting, not the plugin's


def test_every_choice_sets_the_value_its_label_says_and_ticks_only_itself(plugin):
    pi, xp, data = plugin
    for title, attr, options in MENU_SUBMENUS:
        assert [name for name, _ in xp.menus[title]["items"]] == [label for label, _ in options]
        for label, value in options:
            choose(xp, title, label)
            assert getattr(pi.settings, attr) == value
            assert checked(xp, title) == [label]


# The named days as the pilot guide lists them, and what each sets.
MENU_DAYS = (
    ("Easy: wide, strong thermals", {"sky": "wide_carriers", "wstar_ms": 3.5, "zi_m": 2000.0, "blue_day": False}),
    ("Typical", {"sky": "wide_carriers", "wstar_ms": 3.0, "zi_m": 2000.0, "blue_day": False}),
    ("Demanding: narrower, stronger, higher", {"sky": "medium_carriers", "wstar_ms": 4.0, "zi_m": 2500.0,
                                               "blue_day": False}),
    ("Weak and low", {"sky": "wide_carriers", "wstar_ms": 2.0, "zi_m": 1500.0, "blue_day": False}),
    ("Blue: no clouds to read", {"sky": "wide_carriers", "wstar_ms": 3.0, "zi_m": 2000.0, "blue_day": True}),
)


def test_a_named_day_sets_its_settings_ticks_itself_and_is_saved(plugin):
    pi, xp, data = plugin
    assert [name for name, _ in xp.menus["Day"]["items"]] == [label for label, _ in MENU_DAYS]
    assert checked(xp, "Day") == ["Typical"]  # the defaults are the typical day
    for label, values in MENU_DAYS:
        choose(xp, "Day", label)
        assert {key: getattr(pi.settings, key) for key in values} == values
        assert checked(xp, "Day") == [label]
        assert {key: saved(pi)[key] for key in values} == values
    # One setting changed by hand: no day is ticked, and the single submenus show it.
    choose(xp, "Strength of the day (w*)", "5 m/s")
    assert checked(xp, "Day") == [] and checked(xp, "Strength of the day (w*)") == ["5 m/s"]


def test_a_blue_day_has_the_lift_and_no_clouds(plugin):
    pi, xp, data = plugin
    first_clouds(pi, data)
    choose(xp, "Day", "Blue: no clouds to read")
    for _ in range(5):
        clouds_tick(pi, data)
    assert not pi.clouds.drawn and not pi.clouds.holding
    # Every thermal's lift goes by the level, as a thermal with no cloud does.
    heights = pi.injector.heights
    some = next(th for th in pi.injector.field.thermals() if carries_cloud(th, pi.clouds.planner.params))
    assert heights.base_m(some, pi.state.sky_t_s, pi.injector.drift) == heights.level_of(some)
    assert dataref(xp, "active") == 1 and pi.injector.nearest.alive > 0
    # And back: the clouds return.
    choose(xp, "Day", "Typical")
    first_clouds(pi, data)


def test_every_sky_in_the_menu_exists_and_every_sky_is_in_the_menu(plugin):
    pi, xp, data = plugin
    values = {pi.choices[refcon][1] for _, refcon in xp.menus["Sky"]["items"]}
    assert values == set(importlib.import_module("xp_gliding.engine.field").SKY_NAMES)


def test_a_menu_item_carries_a_plain_number_and_not_an_object_made_for_the_call(plugin):
    # A tuple made in the loop did not come back intact in X-Plane, which stopped the plugin.
    pi, xp, data = plugin
    for title in ("Sky", "Strength of the day (w*)", "Depth of the thermal layer (zi)", "Seed of the sky"):
        assert all(type(refcon) is int for _, refcon in xp.menus[title]["items"])


def test_a_bad_menu_choice_is_logged_and_does_not_stop_the_plugin(plugin, capsys):
    pi, xp, data = plugin
    sky = pi.settings.sky
    pi.on_choice("Sky", 9999)
    pi.on_choice("Sky", ("not", "a place"))
    assert pi.settings.sky == sky
    assert "error in a menu choice" in capsys.readouterr().out
    frame(pi, data)
    assert not pi.failed


def test_an_item_that_opens_a_submenu_chooses_nothing(plugin, capsys):
    # Units opens its own submenu from the Instruments submenu, whose items are choices too.
    pi, xp, data = plugin
    before = pi.settings.as_dict()
    refcon = dict(xp.menus["Instruments"]["items"])["Units"]
    xp.menus["Instruments"]["handler"]("Instruments", refcon)
    assert pi.settings.as_dict() == before
    assert "error in a menu choice" not in capsys.readouterr().out


def test_choosing_a_sky_changes_it_and_saves_it(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    choose(xp, "Sky", "Medium thermals under the clouds (x1.5)")
    assert pi.settings.sky == "medium_carriers"
    assert checked(xp, "Sky") == ["Medium thermals under the clouds (x1.5)"]
    assert saved(pi)["sky"] == "medium_carriers"
    old = pi.injector.field
    frame(pi, data)  # at once, not up to a second later
    assert pi.injector.field is not old
    assert pi.injector.field.config.sky is importlib.import_module("xp_gliding.engine.field").SKIES["medium_carriers"]


def test_choosing_a_new_day_keeps_the_numbers_as_numbers(plugin):
    pi, xp, data = plugin
    choose(xp, "Strength of the day (w*)", "4 m/s")
    choose(xp, "Seed of the sky", "3")
    assert pi.settings.wstar_ms == 4.0 and pi.settings.seed == 3 and isinstance(pi.settings.seed, int)
    assert saved(pi)["wstar_ms"] == 4.0 and saved(pi)["seed"] == 3


def test_a_new_depth_starts_the_clouds_over_at_their_new_base(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    assert pi.clouds.drawn
    choose(xp, "Depth of the thermal layer (zi)", "1500 m")
    assert pi.settings.zi_m == 1500.0
    old, level = pi.injector.field, pi.clouds.level_m
    for _ in range(2000):
        if pi.injector.field is not old:
            break
        assert pi.clouds.drawn and pi.injector.field_zi_m == old.config.zi_m  # the old sky whole until then
        frame(pi, data)
    assert pi.injector.field.config.zi_m == pi.injector.field_zi_m == 1500.0 and not pi.clouds.drawn
    fill_sky(pi, data)
    assert pi.clouds.drawn and pi.clouds.level_m < level


def test_a_switch_is_saved_too(plugin):
    pi, xp, data = plugin
    handler, attr = xp.handlers["xp_gliding/hud/toggle"]
    handler("xp_gliding/hud/toggle", xp.CommandBegin, attr)
    assert saved(pi)["hud_enabled"] is False


def test_a_scripts_settings_are_not_saved_with_the_pilots_choice(plugin):
    """Every save writes the whole file: a choice in the menu saved a script's seed, route and
    height with it, and they were the pilot's from then on (seen in X-Plane, 2026-12-23)."""
    pi, xp, data = plugin
    choose(xp, "Tow release height", "900 m (3000 ft)")
    before = saved(pi)
    dataref(xp, "seed", 7)
    dataref(xp, "tow/route_choice", 1)
    dataref(xp, "tow_release_m", 400.0)
    dataref(xp, "sky_index", 0)
    handler, attr = xp.handlers["xp_gliding/hud/toggle"]
    handler("xp_gliding/hud/toggle", xp.CommandBegin, attr)
    assert pi.settings.seed == 7 and pi.settings.tow_route == "straight" and pi.settings.tow_release_m == 400.0
    assert saved(pi) == {**before, "hud_enabled": not before["hud_enabled"]}
    choose(xp, "Seed of the sky", "3")  # the pilot's own choice, of a setting lent: saved
    assert saved(pi)["seed"] == 3 and saved(pi)["tow_release_m"] == 900.0


def test_a_value_outside_the_menu_checks_nothing_and_stays(plugin):
    pi, xp, data = plugin
    dataref(xp, "zi_m", 1800.0)
    frame(pi, data)
    assert checked(xp, "Depth of the thermal layer (zi)") == []
    assert pi.settings.zi_m == 1800.0


def test_a_config_that_cannot_be_written_only_says_so(plugin, capsys):
    pi, xp, data = plugin
    pi.config_path = str(pi.config_path) + "/not/a/folder/config.json"
    choose(xp, "Seed of the sky", "2")
    assert pi.settings.seed == 2
    assert "could not write" in capsys.readouterr().out


# --- the wind on the HUD ----------------------------------------------------------

@pytest.mark.parametrize("wind_x, wind_z, psi, right, up", [
    (10.0, 0.0, 0.0, 1.0, 0.0),  # blowing toward the east, nose north: to the right
    (10.0, 0.0, 90.0, 0.0, 1.0),  # nose east: a tailwind, up
    (10.0, 0.0, 270.0, 0.0, -1.0),  # nose west: a headwind, down
    (0.0, -10.0, 0.0, 0.0, 1.0),  # toward the north (z is south), nose north: up
    (0.0, 10.0, 90.0, 1.0, 0.0),  # toward the south, nose east: to the right
])
def test_the_wind_arrow_points_where_the_wind_goes_from_the_nose(plugin, wind_x, wind_z, psi, right, up):
    hud = importlib.import_module("xp_gliding.adapter.hud")
    dx, dy = hud.wind_arrow(wind_x, wind_z, psi)
    assert dx == pytest.approx(right * hud.WIND_RADIUS, abs=1e-6)
    assert dy == pytest.approx(up * hud.WIND_RADIUS, abs=1e-6)


def hud_samples(pi, xp, data, count=30):
    hud = pi.hud
    hud._load_drawing = lambda: setattr(hud, "window", "window")
    xp.setWindowIsVisible = lambda window, visible: None
    xp.destroyWindow = lambda window: None
    for _ in range(count):
        data["sim/time/total_running_time_sec"] += 0.1
        hud.tick()


def test_the_hud_gives_the_wind_in_knots_and_says_when_it_is_calm(plugin):
    pi, xp, data = plugin
    hud_samples(pi, xp, data)
    assert pi.hud._wind_text == "WIND calm" and pi.hud._wind_arrow is None
    data["sim/weather/aircraft/wind_now_x_msc"] = 7.72
    hud_samples(pi, xp, data)
    assert pi.hud._wind_text == "WIND 15 kt" and pi.hud._wind_arrow is not None


def test_the_hud_in_aviation_units_gives_knots_and_feet(plugin):
    pi, xp, data = plugin
    hud, hud_module = pi.hud, sys.modules["xp_gliding.adapter.hud"]
    data["acf_path"] = "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"
    pi.load_aircraft()
    pi.hud.set_top(3000.0, None)  # a cloud 1084 m over the glider
    hud_samples(pi, xp, data, count=3)
    assert hud._top_text == "TOP +1084 m" and hud.units.tape == 5
    pi.settings.hud_units = "aviation"
    for _ in range(30):  # sinking at 1 m/s, as in the metric test above
        data["sim/time/total_running_time_sec"] += 0.1
        data["sim/flightmodel/position/elevation"] -= 0.1
        hud.tick()
    te_ms = dataref(xp, "hud/te_ms")  # the dataref stays in m/s
    assert te_ms == pytest.approx(-1.0, abs=0.1)
    assert hud._te_text == f"{te_ms / 0.514444:+.1f}"  # knots
    assert hud._te_text in ("-1.8", "-1.9")
    top_ft = (3000.0 - data["sim/flightmodel/position/elevation"]) / 0.3048
    assert hud._top_text == f"TOP +{round(top_ft / 10) * 10} ft"
    assert hud.units.tape == 10
    # The tape spans 10 kt, about the 5 m/s of the metric one: -1 m/s sits where it did.
    assert hud._te_y == pytest.approx(hud_module.tape_y(te_ms, 5), abs=1.0)
    assert hud_module.tape_y(-20.0, 10) == hud_module.TAPE_BOTTOM  # clamped at its end
    # The wind stays in knots, and an unknown name falls back to metric.
    assert hud._wind_text == "WIND calm"
    pi.settings.hud_units = "imperial"
    hud_samples(pi, xp, data, count=1)
    assert hud._top_text.endswith(" m")


def test_the_maccready_commands_step_it_within_its_limits_and_save_it(plugin):
    pi, xp, data = plugin
    up, down = (cmd for cmd, _ in pi.maccready_cmds)
    assert pi.settings.maccready_ms == 1.0
    for _ in range(3):
        handler, refcon = xp.handlers[up]
        handler(up, xp.CommandBegin, refcon)
    assert pi.settings.maccready_ms == 2.5 and saved(pi)["maccready_ms"] == 2.5
    assert "2.5 m/s (5 kt)" in checked(xp, "MacCready")
    for _ in range(20):
        handler(up, 2, refcon)  # the release (xp.CommandEnd) does nothing
        handler(up, xp.CommandBegin, refcon)
    assert pi.settings.maccready_ms == 7.5
    handler, refcon = xp.handlers[down]
    for _ in range(20):
        handler(down, xp.CommandBegin, refcon)
    assert pi.settings.maccready_ms == 0.0
    # A value off the steps, from config.json, goes to the nearest step and on.
    pi.settings.maccready_ms = 1.3
    handler(down, xp.CommandBegin, refcon)
    assert pi.settings.maccready_ms == 1.0


def test_the_hud_gives_the_maccready_and_the_speed_to_fly_while_cruising(plugin):
    pi, xp, data = plugin
    hud = pi.hud
    data["acf_path"] = "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"
    pi.load_aircraft()
    hud_samples(pi, xp, data)
    target = hud.vario.polar.speed_to_fly(1.0, hud.stf._netto, data["sim/flightmodel/weight/m_total"],
                                          data["sim/flightmodel/position/true_airspeed"]
                                          / (data["sim/flightmodel/position/indicated_airspeed"] * 1.852 / 3.6))
    assert hud._mc_text == "MC 1.0"
    assert hud._stf_text == f"STF {target:.0f}"
    assert dataref(xp, "hud/stf_kmh") == pytest.approx(target)
    pi.settings.hud_units = "aviation"
    pi.settings.maccready_ms = 1.5
    hud_samples(pi, xp, data, count=1)
    assert hud._mc_text == "MC 3"  # 2.9 kt
    assert hud._stf_text == f"STF {hud.stf.kmh / 1.852:.0f}"
    # The speed in km/h with aviation units, as the ASK 21's airspeed indicator reads, and in knots
    # with metric ones; the climb keeps the units'.
    pi.settings.speed_units = "kmh"
    hud_samples(pi, xp, data, count=1)
    assert hud._stf_text == f"STF {hud.stf.kmh:.0f}" and hud._mc_text == "MC 3"
    pi.settings.hud_units, pi.settings.speed_units = "metric", "kt"
    hud_samples(pi, xp, data, count=1)
    assert hud._stf_text == f"STF {hud.stf.kmh / 1.852:.0f}" and hud._mc_text == "MC 1.5"
    # Without a polar there is no speed to fly, as there is no netto.
    data["acf_path"] = "Aircraft/Some/Other.acf"
    pi.load_aircraft()
    hud_samples(pi, xp, data, count=3)
    assert hud._stf_text == "STF --" and dataref(xp, "hud/stf_command") == 0


def test_the_speed_to_fly_arrows_point_down_to_fly_faster(plugin):
    hud = sys.modules["xp_gliding.adapter.hud"]
    assert hud.stf_arrows(0) == []
    (_, faster), = hud.stf_arrows(1)
    tip, left, right = faster
    assert tip[1] < left[1] == right[1]  # tip down: push
    slower = hud.stf_arrows(-2)
    assert len(slower) == 2 and all(p[0][1] > p[1][1] for _, p in slower)


def test_feet_on_the_hud_are_rounded_to_ten_and_never_minus_zero(plugin):
    hud_module = sys.modules["xp_gliding.adapter.hud"]
    feet = hud_module.UNITS["aviation"]
    assert feet.height_text(1000.0) == "+3280 ft"
    assert feet.height_text(-1.0) == "+0 ft"
    assert feet.height_text(-2.0) == "-10 ft"
    assert hud_module.UNITS["metric"].height_text(-0.4) == "+0 m"


# --- the lift ends with its cloud -----------------------------------------------------------------


def hill_east(xp, data, height=3000.0):
    """A long hill beginning 0.05 deg east of the glider, whose ground is 1116 m."""
    edge = data["sim/flightmodel/position/longitude"] + 0.05
    xp.ground = lambda lat, lon: height if lon > edge else 1116.0
    return edge


def test_each_thermal_gets_the_floor_that_puts_its_cloud_at_the_skys_share_of_zi(plugin):
    pi, xp, data = plugin
    edge = hill_east(xp, data)
    frame(pi, data)
    heights, field = pi.injector.heights, pi.injector.field
    zi, base_zzi = pi.settings.zi_m, field.config.sky.cloud_base_zzi
    level = 1116.0 + base_zzi * zi
    assert heights.level_m == pytest.approx(level)
    params = pi.clouds.planner.params
    raised = 0
    for th in field.thermals():
        assert th.floor_m is not None
        if carries_cloud(th, params) and th.lon > edge + 0.01:
            assert th.floor_m == pytest.approx(3300.0 - base_zzi * th.zi(zi))
            raised += 1
        elif not carries_cloud(th, params):
            assert th.floor_m == pytest.approx(1116.0)
    assert raised
    assert dataref(xp, "nearest/floor_m") >= 1116.0 - 1e-6


def test_the_lift_at_a_drawn_cloud_ends_by_the_height_that_cloud_was_drawn_at(plugin):
    pi, xp, data = plugin
    edge = hill_east(xp, data)
    fill_sky(pi, data)
    zi = pi.settings.zi_m
    base_zzi = pi.injector.field.config.sky.cloud_base_zzi
    by_key = {(th.lat, th.lon, th.birth): th for th in pi.injector.field.thermals()}
    both = [(c, by_key[(c.lat, c.lon, c.birth)]) for c in pi.clouds.drawn
            if (c.lat, c.lon, c.birth) in by_key]
    assert both and any(c.lon > edge + 0.01 for c, _ in both)
    for cloud, th in both:
        assert th.floor_m == pytest.approx(pi.clouds.drawn[cloud][0] - base_zzi * th.zi(zi))


def test_on_flat_ground_the_force_is_what_it_was_with_no_floors(plugin):
    pi, xp, data = plugin
    pi.injector.slow_update(pi.io.read_state(pi.state))
    th, _ = pi.injector.field.nearest(0.0, 0.0, pi.state.sky_t_s, 5000.0)
    data["sim/flightmodel/position/latitude"], data["sim/flightmodel/position/longitude"] = th.lat, th.lon
    frame(pi, data)
    with_floors = dataref(xp, "lift_centre_ms")
    assert dataref(xp, "nearest/floor_m") == pytest.approx(1116.0, abs=0.01)
    pi.injector.heights = None
    frame(pi, data)
    assert dataref(xp, "lift_centre_ms") == pytest.approx(with_floors, abs=1e-6)


def glider_over_raised_thermal(pi, xp, data):
    """Over a thermal with a raised cloud, on the hill: (thermal, ground there)."""
    hill_east(xp, data)
    data["sim/weather/aircraft/wind_now_x_msc"] = 0.0
    frame(pi, data)
    params = pi.clouds.planner.params
    t = pi.state.sky_t_s
    th = next(th for th in pi.injector.field.alive(t)
              if carries_cloud(th, params) and th.floor_m > 1117.0 and th.envelope(t)[0] == 1.0)
    data["sim/flightmodel/position/latitude"], data["sim/flightmodel/position/longitude"] = th.lat, th.lon
    return th, 3000.0


def test_over_a_hill_a_climb_ends_at_its_cloud_and_not_above_the_ground_under_it(plugin):
    pi, xp, data = plugin
    th, ground = glider_over_raised_thermal(pi, xp, data)
    zi = pi.settings.zi_m
    above = th.floor_m + zi / 1.1 + 50.0  # over the top of the lift
    data["sim/flightmodel/position/elevation"], data["sim/flightmodel/position/y_agl"] = above, above - ground
    frame(pi, data)
    assert dataref(xp, "lift_centre_ms") < 0.0
    # Under it, close over this hill, it climbs.
    low = ground + 50.0
    data["sim/flightmodel/position/elevation"], data["sim/flightmodel/position/y_agl"] = low, low - ground
    frame(pi, data)
    assert dataref(xp, "lift_centre_ms") > 0.3


def test_a_jump_is_a_new_sky_with_a_new_level_and_new_floors(plugin):
    pi, xp, data = plugin
    clouds_tick(pi, data)
    heights = pi.injector.heights
    level, resets = heights.level_m, heights.resets
    assert level == pytest.approx(1116.0 + pi.injector.field.config.sky.cloud_base_zzi * pi.settings.zi_m)
    # A small step changes nothing, whatever the ground does.
    data["sim/flightmodel/position/longitude"] += 0.01
    data["sim/flightmodel/position/y_agl"] -= 300.0
    frame(pi, data)
    pi.next_slow = 0.0
    frame(pi, data)
    assert heights.level_m == level and heights.resets == resets
    # Moved on the map, over other ground, same aircraft: no message from X-Plane says so.
    old = set(xp.instances)
    assert old
    data["sim/flightmodel/position/longitude"] += 0.2
    pi.next_slow = 0.0
    frame(pi, data)
    assert heights.resets == resets + 1
    assert heights.level_m == pytest.approx(level + 300.0)
    assert all(th.floor_m == pytest.approx(1416.0) for th in pi.injector.field.thermals()
               if not carries_cloud(th, pi.clouds.planner.params))
    # The clouds go with it, or they would stand at the old level over the new lift.
    clouds_tick(pi, data)
    assert not old & set(xp.instances)


def test_the_clock_jumping_is_a_new_sky_too(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    heights = pi.injector.heights
    resets = heights.resets
    pi.next_slow = 0.0
    frame(pi, data)
    assert heights.resets == resets
    data["sim/time/zulu_time_sec"] += 3600.0
    pi.next_slow = 0.0
    frame(pi, data)
    assert heights.resets == resets + 1


def test_a_new_zi_is_a_new_sky_even_written_by_a_tool(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    field = pi.injector.field
    base_zzi = field.config.sky.cloud_base_zzi
    dataref(xp, "zi_m", 1500.0)
    pi.next_slow = 0.0
    frame(pi, data)
    assert pi.injector.field is not field
    assert pi.injector.heights.level_m == pytest.approx(1116.0 + base_zzi * 1500.0)


def test_the_top_on_the_hud_is_the_distance_up_to_the_clouds(plugin):
    pi, xp, data = plugin
    zi, agl = pi.settings.zi_m, data["sim/flightmodel/position/y_agl"]
    pi.next_slow = 0.0
    frame(pi, data)
    base_zzi = pi.injector.field.config.sky.cloud_base_zzi
    # With no cloud drawn, the level.
    assert pi.clouds.status.nearest_base_m == -1.0
    hud_samples(pi, xp, data, count=3)
    zi_now = pi.injector.zi_now_m  # the clouds' level of the moment (daily cycle)
    assert zi_now < zi
    assert pi.hud._top_text == f"TOP {1116.0 + base_zzi * zi_now - 1916.0:+.0f} m"
    # With one, how far its base is from the glider: the ground under the glider does not count.
    pi.clouds.status.nearest_base_m = 3000.0
    pi.next_slow = 0.0
    frame(pi, data)
    hud_samples(pi, xp, data, count=3)
    assert pi.hud._top_text == "TOP +1084 m"
    data["sim/flightmodel/position/y_agl"] = agl - 500.0  # climbing into a hill's cloud, over the hill
    hud_samples(pi, xp, data, count=3)
    assert pi.hud._top_text == "TOP +1084 m"
    data["sim/flightmodel/position/elevation"] += 1.0
    hud_samples(pi, xp, data, count=3)
    assert pi.hud._top_text == "TOP +1083 m"


def test_the_top_on_the_hud_with_nothing_known_is_the_forecast(plugin):
    pi, xp, data = plugin
    pi.hud.set_top(-1.0, None)
    hud_samples(pi, xp, data, count=3)
    assert pi.hud.top_msl_m is None
    base_zzi = sky_named(pi.settings.sky).cloud_base_zzi
    assert pi.hud._top_text == f"TOP {pi.settings.zi_m * base_zzi - 800.0:+.0f} m"


def test_each_column_stands_at_its_own_thermals_cloud(plugin):
    pi, xp, data = plugin
    hill_east(xp, data)
    dataref(xp, "markers_enabled", 1)
    data["sim/flightmodel/position/longitude"] += 0.05
    frame(pi, data)
    # Some of the markers raised, some not, to see the difference.
    markers_tick(pi, data)
    assert pi.markers.shown
    zi = pi.settings.zi_m
    base_zzi = pi.injector.field.config.sky.cloud_base_zzi
    floors = [1116.0, 1500.0]
    for k, th in enumerate(pi.markers.shown):
        th.floor_m = floors[k % 2]
    markers_tick(pi, data)
    msl = data["sim/flightmodel/position/elevation"]
    tops = set()
    for item in pi.markers.shown.values():
        ring = xp.instances[item.ring][1]
        column = xp.instances[item.column][1]
        assert column[1] - ring[1] == pytest.approx(item.thermal.floor_m + base_zzi * item.thermal.zi(zi) - msl)
        tops.add(round(column[1] - base_zzi * item.thermal.zi(zi), 3))  # less its own depth
    assert len(tops) == 2


def test_each_column_leans_by_its_own_height(plugin):
    pi, xp, data = plugin
    dataref(xp, "markers_enabled", 1)
    dataref(xp, "lean_enabled", 1)
    pi.next_lean = 0.0
    frame(pi, data)
    markers_tick(pi, data)
    assert len(pi.markers.shown) >= 2
    a, b = list(pi.markers.shown)[:2]
    a.floor_m, b.floor_m = 1116.0, 1300.0
    markers_tick(pi, data)
    lean = math.hypot(dataref(xp, "lean/e_m"), dataref(xp, "lean/n_m"))
    assert lean > 0.0
    for th in (a, b):
        item = pi.markers.shown[th]
        ring, column = xp.instances[item.ring][1], xp.instances[item.column][1]
        assert column[3] == pytest.approx(math.degrees(math.atan2(lean, column[1] - ring[1])), abs=0.01)
    assert xp.instances[pi.markers.shown[a].column][1][3] != xp.instances[pi.markers.shown[b].column][1][3]


def test_the_floors_read_the_ground_only_when_a_thermal_loads(plugin):
    pi, xp, data = plugin
    reads = []
    hill = xp.ground
    xp.ground = lambda lat, lon: reads.append(1) or hill(lat, lon)
    pi.clouds.heights.ground_m = pi.clouds.sky.ground_m
    frame(pi, data)
    assert reads
    while pi.injector.loading_ahead:  # the streets' margin
        frame(pi, data)
    pi.next_slow = 0.0
    frame(pi, data)  # and its floors
    count = len(reads)
    pi.next_clouds = pi.next_markers = float("inf")
    for _ in range(3):
        frame(pi, data)
    assert len(reads) == count


# --- the cloud base from X-Plane's weather ---

WEATHER_SWITCH = "xp_gliding/day/weather/toggle"


def weather_day(data, temp=12.0, dew=2.0):
    """X-Plane's layers, the same at every height: a base 125 m per degree of spread over any ground."""
    data["sim/weather/region/temperature_altitude_msl_m"] = [k * 1000.0 for k in range(13)]
    data["sim/weather/aircraft/temperatures_aloft_deg_c"] = [temp] * 13
    data["sim/weather/aircraft/dewpoint_deg_c"] = [dew] * 13


def switch(xp, cmd):
    handler, refcon = xp.handlers[cmd]
    handler(cmd, xp.CommandBegin, refcon)


def zi_item(xp):
    labels = [name for name, _ in xp.menus["Thermals"]["items"]]
    return labels.index("Depth of the thermal layer (zi)")


def test_the_weather_sets_the_cloud_base_once_turned_on(plugin):
    pi, xp, data = plugin
    weather_day(data)
    frame(pi, data)
    assert dataref(xp, "day/zi_m") == 2000.0 and dataref(xp, "day/weather_base_m") == -1.0
    assert zi_item(xp) not in xp.menus["Thermals"]["disabled"]
    switch(xp, WEATHER_SWITCH)
    assert zi_item(xp) in xp.menus["Thermals"]["disabled"]
    frame(pi, data)
    zi = 1250.0 / sky_named(pi.settings.sky).cloud_base_zzi
    assert dataref(xp, "day/weather_base_m") == pytest.approx(1250.0)
    assert dataref(xp, "day/zi_m") == pytest.approx(zi)
    assert pi.injector.field.config is not None and pi.injector._field_key[4] == pytest.approx(zi)
    assert pi.injector.heights.level_m == pytest.approx(1116.0 + 1250.0)
    assert pi.hud.zi_m == pytest.approx(pi.injector.zi_now_m) and pi.injector.zi_now_m < zi
    # The menu's zi is kept for when the weather is turned off, and both are saved.
    assert pi.settings.zi_m == 2000.0
    assert saved(pi)["zi_m"] == 2000.0 and saved(pi)["weather_base_enabled"] is True


def test_a_base_from_the_weather_starts_the_clouds_over(plugin):
    pi, xp, data = plugin
    weather_day(data)
    fill_sky(pi, data)
    assert pi.clouds.drawn
    switch(xp, WEATHER_SWITCH)
    frame(pi, data)
    assert not pi.clouds.drawn
    fill_sky(pi, data)
    own = pi.clouds.heights.level_of
    assert pi.clouds.heights.level_m == pytest.approx(1116.0 + 1250.0)
    assert all(base >= own(th) for th, (base, _) in pi.clouds.drawn.items())
    assert any(base == pytest.approx(own(th)) for th, (base, _) in pi.clouds.drawn.items())


def test_the_weather_is_read_once_more_later_and_then_kept(plugin):
    pi, xp, data = plugin
    weather_day(data)
    switch(xp, WEATHER_SWITCH)
    frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 1
    weather_day(data, dew=0.0)  # real weather arrives: 1500 m
    pi.next_slow = 0.0
    frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 1  # not due yet
    pi.injector.weather.next_s = 0.0
    pi.next_slow = 0.0
    frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 2
    assert dataref(xp, "day/weather_base_m") == pytest.approx(1500.0)
    assert pi.injector.heights.level_m == pytest.approx(1116.0 + 1500.0)
    weather_day(data, dew=-4.0)  # the weather changes in flight: kept
    pi.injector.weather.next_s = 0.0
    pi.next_slow = 0.0
    frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 2
    assert dataref(xp, "day/weather_base_m") == pytest.approx(1500.0)


def test_weather_with_no_data_keeps_the_menus_zi_until_it_arrives(plugin):
    pi, xp, data = plugin
    weather_day(data, dew=-100.0)
    switch(xp, WEATHER_SWITCH)
    frame(pi, data)
    assert dataref(xp, "day/weather_base_m") == -1.0 and dataref(xp, "day/zi_m") == 2000.0
    for _ in range(2):  # still nothing: it goes on asking
        pi.injector.weather.next_s = 0.0
        pi.next_slow = 0.0
        frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 3 and dataref(xp, "day/zi_m") == 2000.0
    weather_day(data)
    pi.injector.weather.next_s = 0.0
    pi.next_slow = 0.0
    frame(pi, data)
    assert dataref(xp, "day/weather_base_m") == pytest.approx(1250.0)


def test_turning_the_weather_off_goes_back_to_the_menus_zi(plugin):
    pi, xp, data = plugin
    weather_day(data)
    switch(xp, WEATHER_SWITCH)
    frame(pi, data)
    switch(xp, WEATHER_SWITCH)
    assert zi_item(xp) not in xp.menus["Thermals"]["disabled"]
    frame(pi, data)
    assert dataref(xp, "day/zi_m") == 2000.0
    assert pi.injector.heights.level_m == pytest.approx(1116.0 + sky_named(pi.settings.sky).cloud_base_zzi * 2000.0)


def test_a_new_flight_reads_the_weather_again(plugin):
    pi, xp, data = plugin
    weather_day(data)
    switch(xp, WEATHER_SWITCH)
    frame(pi, data)
    weather_day(data, dew=0.0)
    pi.XPluginReceiveMessage(None, xp.MSG_PLANE_LOADED, 0)
    pi.next_slow = 0.0  # within a second
    frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 1
    assert dataref(xp, "day/weather_base_m") == pytest.approx(1500.0)


def test_a_new_flight_with_the_same_aircraft_reads_the_weather_again(plugin):
    # X-Plane sends MSG_AIRPORT_LOADED for it, and no MSG_PLANE_LOADED.
    pi, xp, data = plugin
    weather_day(data)
    switch(xp, WEATHER_SWITCH)
    frame(pi, data)
    weather_day(data, dew=-4.0)
    pi.XPluginReceiveMessage(None, xp.MSG_AIRPORT_LOADED, 0)
    frame(pi, data)
    assert dataref(xp, "day/weather_reads") == 1
    assert dataref(xp, "day/weather_base_m") == pytest.approx(2000.0)


def test_the_daily_cycle_sets_the_wstar_in_use(plugin):
    # 14:00 local at Hobbs on 2 November is about 14:23 solar: near the day's peak.
    pi, xp, data = plugin
    pi.settings.wstar_ms = 3.0
    fill_sky(pi, data)
    assert dataref(xp, "day/strength_share") == pytest.approx(pi.injector.day_share)
    assert 0.9 < pi.injector.day_share <= 1.0
    assert dataref(xp, "day/wstar_ms") == pytest.approx(3.0 * pi.injector.day_share)
    # 09:00 local, about 09:23 solar: a weaker morning.
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 57600.0, 32400.0
    clouds_tick(pi, data)
    assert 0.5 < pi.injector.day_share < 0.8
    # Off: the menu's w* all day.
    handler, refcon = xp.handlers["xp_gliding/day/cycle/toggle"]
    handler("xp_gliding/day/cycle/toggle", xp.CommandBegin, refcon)
    assert not pi.settings.sun_enabled
    clouds_tick(pi, data)
    assert pi.injector.day_share == 1.0
    assert dataref(xp, "day/wstar_ms") == pytest.approx(3.0)


def test_a_thermal_born_in_the_blue_morning_goes_by_the_level(plugin):
    # 10:00 local at Hobbs: zi has not grown to the cloud base yet, so no thermal has a cloud.
    pi, xp, data = plugin
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 61200.0, 36000.0
    fill_sky(pi, data)
    heights = pi.injector.heights
    assert heights.blue is not None
    born_early = [th for th in pi.injector.field.thermals() if heights.blue(th)]
    assert born_early
    assert not pi.clouds.drawn
    for th in born_early[:5]:
        # Its own level: the sky's lowered by the depth the day lacked at its birth.
        assert heights.base_m(th, pi.state.sky_t_s, pi.injector.drift) == heights.level_of(th) < heights.level_m


def test_a_morning_thermal_is_as_deep_as_the_day_at_its_birth(plugin):
    # 10:00 local at Hobbs (about 10:24 solar): the day is under half its afternoon's depth.
    pi, xp, data = plugin
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 61200.0, 36000.0
    frame(pi, data)
    injector = pi.injector
    assert injector.field.config.depth_cycle
    share = dataref(xp, "day/depth_share")
    assert 0.3 < share < 0.7
    assert dataref(xp, "day/zi_m") == 2000.0
    assert dataref(xp, "day/zi_now_m") == pytest.approx(2000.0 * share)
    assert 0.0 < dataref(xp, "nearest/depth") < 0.7
    assert all(th.depth < 0.7 for th in injector.field.alive(pi.state.sky_t_s))
    assert f"zi {injector.zi_now_m:.0f} m, 2000 m by mid-afternoon" in status_line(xp)
    # Each thermal's floor puts its own top over the ground: none is raised in the blue.
    for th in injector.field.thermals():
        assert th.floor_m == pytest.approx(1116.0)
    hud_samples(pi, xp, data, count=3)
    base_zzi = injector.field.config.sky.cloud_base_zzi
    assert pi.hud._top_text == f"TOP {1116.0 + base_zzi * injector.zi_now_m - 1916.0:+.0f} m"


def test_with_the_daily_cycle_off_every_thermal_is_as_deep_as_the_day(plugin):
    pi, xp, data = plugin
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 61200.0, 36000.0
    pi.on_toggle("xp_gliding/day/cycle/toggle", xp.CommandBegin, "sun_enabled")
    assert not pi.settings.sun_enabled
    frame(pi, data)
    assert not pi.injector.field.config.depth_cycle
    assert dataref(xp, "day/depth_share") == 1.0 and dataref(xp, "day/zi_now_m") == 2000.0
    assert all(th.depth == 1.0 for th in pi.injector.field.thermals())
    assert status_line(xp).endswith("zi 2000 m")


def test_the_sharper_edges_kick_on_a_change_of_lift_and_do_no_work(plugin):
    pi, xp, data = plugin
    frame(pi, data)
    assert not pi.settings.edge_enabled  # off by default since 1.1, on from 0.9.1
    assert dataref(xp, "kick_n") == 0.0  # no change of lift yet
    handler, refcon = xp.handlers["xp_gliding/edge/toggle"]
    handler("xp_gliding/edge/toggle", xp.CommandBegin, refcon)
    assert pi.settings.edge_enabled
    frame(pi, data)
    dataref(xp, "debug/uniform_ms", 2.0)  # into 2 m/s of lift at once
    frame(pi, data)
    kick = dataref(xp, "kick_n")
    assert kick > 1000.0  # most of 0.5 rho V S CLa w: the frames are milliseconds apart
    # Perpendicular to the flight path: with no angle of attack, all of it is up.
    data["sim/flightmodel/position/alpha"] = 0.0
    frame(pi, data)
    assert math.isfinite(dataref(xp, "kick_n"))
    # After a pause the kick starts over instead of jumping.
    pi.injector._kick_t -= 1.0
    frame(pi, data)
    assert dataref(xp, "kick_n") == 0.0
    # The field carries the ring and the sink between thermals while it is on.
    pi.next_slow = 0.0
    frame(pi, data)
    assert pi.injector.field.ring > 0.0 and pi.injector.field.sink_gain > 1.0
    handler("xp_gliding/edge/toggle", xp.CommandBegin, refcon)
    pi.next_slow = 0.0
    frame(pi, data)
    assert pi.injector.field.ring == 0.0 and pi.injector.field.sink_gain == 1.0 and dataref(xp, "kick_n") == 0.0


# --- less lift under X-Plane's clouds, none in rain (engine/shade.py) ---

def slow_frame(pi, data, seconds=0.0):
    data["sim/time/zulu_time_sec"] += seconds
    data["sim/time/local_time_sec"] += seconds
    pi.next_slow = 0.0
    frame(pi, data)


def test_an_overcast_weakens_the_thermals_over_minutes_and_rain_stops_them(plugin):
    pi, xp, data = plugin
    pi.settings.sun_enabled = False  # the menu's w* all day, to compare
    pi.settings.wstar_ms = 3.0
    slow_frame(pi, data)
    assert dataref(xp, "day/shade_share") == 1.0 and dataref(xp, "day/wstar_ms") == pytest.approx(3.0)
    data["sim/weather/aircraft/cloud_type"] = [1.0, 0.0, 0.0]  # a closed stratus deck
    data["sim/weather/aircraft/cloud_coverage_percent"] = [1.0, 0.0, 0.0]
    slow_frame(pi, data, 60.0)
    assert dataref(xp, "day/sky_cover") == pytest.approx(1.0)
    assert dataref(xp, "day/shade_target") == pytest.approx(0.464, abs=0.005)
    assert 0.464 < dataref(xp, "day/shade_share") < 1.0  # the ground takes its time
    for _ in range(20):
        slow_frame(pi, data, 60.0)
    assert dataref(xp, "day/wstar_ms") == pytest.approx(3.0 * 0.464, abs=0.02)
    data["sim/weather/region/rain_percent"] = 0.3
    for _ in range(20):
        slow_frame(pi, data, 60.0)
    assert dataref(xp, "day/rain") == pytest.approx(0.3) and dataref(xp, "day/wstar_ms") < 0.01


def test_a_new_place_takes_its_weather_at_once(plugin):
    pi, xp, data = plugin
    slow_frame(pi, data)
    data["sim/weather/aircraft/cloud_type"] = [1.0, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_coverage_percent"] = [1.0, 0.0, 0.0]
    data["sim/flightmodel/position/latitude"] += 0.2  # 22 km: the map
    slow_frame(pi, data)
    assert dataref(xp, "day/shade_share") == pytest.approx(0.464, abs=0.005)



def test_under_a_closed_deck_fewer_and_smaller_clouds_and_none_in_rain(plugin):
    pi, xp, data = plugin
    pi.settings.sun_enabled = False
    spoken = []
    xp.speakString = spoken.append
    fill_sky(pi, data)
    clear = len(pi.clouds.drawn)
    assert pi.clouds.share == 1.0 and clear > 40

    def fed():
        return [th for th, item in pi.clouds.planner.shown.items() if item.stopped_at is None]

    def drawn_scales():
        found, _ = visits(pi, xp, data)
        return [found[where(xp, pi, th)][-1][1][-1] for th in fed_now(pi)]

    data["sim/weather/aircraft/cloud_type"] = [1.0, 0.0, 0.0]  # a closed stratus deck
    data["sim/weather/aircraft/cloud_coverage_percent"] = [1.0, 0.0, 0.0]
    for _ in range(15):
        slow_frame(pi, data, 60.0)
        clouds_tick(pi, data)
    share = pi.clouds.share
    assert share == pytest.approx(dataref(xp, "day/shade_share"), abs=0.02) and 0.46 < share < 0.5
    # Fewer, always the same ones, and drawn smaller.
    assert fed() and all(shade_keeps(th, share) for th in fed())
    assert 0.25 * clear < len(fed()) < 0.7 * clear
    assert max(drawn_scales()) <= SCALE_RANGE[1] * (share + 0.05)  # resized in steps as it falls
    # Rain: the cumulus fade, and none is offered to fly to.
    data["sim/weather/region/rain_percent"] = 0.3
    for _ in range(25):
        slow_frame(pi, data, 60.0)
        clouds_tick(pi, data)
    assert not fed() and not pi.clouds.drawn
    near_cloud(xp)
    assert "raining" in spoken[-1]
    # A clear sky again: the clouds return at their full size.
    data["sim/weather/region/rain_percent"] = 0.0
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.0, 0.0, 0.0]
    data["sim/flightmodel/position/latitude"] += 0.2  # a new place: its weather at once
    slow_frame(pi, data)
    first_clouds(pi, data)
    assert pi.clouds.share == 1.0 and min(drawn_scales()) >= SCALE_RANGE[0]


def test_a_day_chosen_under_the_weathers_base_says_its_height_is_not_used(plugin):
    pi, xp, data = plugin
    spoken = []
    xp.speakString = spoken.append
    choose(xp, "Day", "Weak and low")
    assert not spoken
    handler, refcon = xp.handlers["xp_gliding/day/weather/toggle"]
    handler("xp_gliding/day/weather/toggle", xp.CommandBegin, refcon)
    choose(xp, "Day", "Demanding: narrower, stronger, higher")
    assert len(spoken) == 1 and "weather" in spoken[0] and "height is not used" in spoken[0]
    assert pi.settings.zi_m == 2500.0  # still set, for when the weather's base is off

# --- good and bad areas (engine/areas.py) ---

def test_good_and_bad_areas_are_off_by_default_and_the_menu_switches_them(plugin):
    pi, xp, data = plugin
    slow_frame(pi, data)
    assert not pi.settings.areas_enabled and dataref(xp, "areas_enabled") == 0  # off by default since 2026-11-15
    assert pi.injector.field.config.areas is None
    handler, refcon = xp.handlers["xp_gliding/day/areas/toggle"]
    handler("xp_gliding/day/areas/toggle", xp.CommandBegin, refcon)
    slow_frame(pi, data)
    assert pi.settings.areas_enabled and dataref(xp, "areas_enabled") == 1
    areas = pi.injector.field.config.areas
    assert areas is not None
    lat, lon = pi.injector.drift.to_air(data["sim/flightmodel/position/latitude"],
                                        data["sim/flightmodel/position/longitude"])
    q = areas.quality(lat, lon)
    assert dataref(xp, "day/area_quality") == pytest.approx(q)
    assert (dataref(xp, "day/area_density"), dataref(xp, "day/area_strength")) == pytest.approx(area_factors(q))
    handler("xp_gliding/day/areas/toggle", xp.CommandBegin, refcon)
    slow_frame(pi, data)
    assert not pi.settings.areas_enabled and pi.injector.field.config.areas is None
    assert (dataref(xp, "day/area_quality"), dataref(xp, "day/area_density"),
            dataref(xp, "day/area_strength")) == (0.0, 1.0, 1.0)


# --- thermal streets (engine/streets.py) ---

SPEEDS, DIRECTIONS = "sim/weather/aircraft/wind_speed_kts", "sim/weather/aircraft/wind_direction_degt"


def blow(data, kt, from_deg=270.0):
    data[SPEEDS], data[DIRECTIONS] = [kt] * 13, [from_deg] * 13


def fly_on(pi, data, seconds, step=1.0):
    """Frames `step` s of the sim apart, its slow updates and its readings of the wind on time."""
    for _ in range(int(seconds / step)):
        pi.next_lean = 0.0
        slow_frame(pi, data, step)
        for _ in range(400):  # the frames between: what is being loaded, loaded
            if not (pi.injector.building or pi.injector.loading_ahead):
                break
            frame(pi, data)


def places(pi):
    return {(th.lat, th.lon, th.birth) for th in pi.injector.field.thermals()}


def test_what_the_pilot_sees_goes_before_the_tiles_loaded_ahead(plugin):
    """One thing a frame: with streets there is more often something to load."""
    pi, xp, data = plugin
    pi.settings.markers_enabled = True
    blow(data, 20.0)
    frame(pi, data)
    assert pi.injector.loading_ahead
    pi.next_markers, pi.next_slow, pi.next_clouds = 0.0, float("inf"), float("inf")
    frame(pi, data, settle=False)
    assert pi.markers.shown and pi.injector.loading_ahead


def test_with_streets_the_clouds_near_the_glider_do_not_wait_for_the_margin(plugin):
    """Flown 2026-12-22: the first cloud came 25 s into a flight with streets, 3 s without."""
    pi, xp, data = plugin
    blow(data, 20.0)
    frame(pi, data)
    pi.next_slow = pi.next_lean = float("inf")
    pi.next_clouds = 0.0
    frames = 0
    frame(pi, data, settle=False)
    while pi.clouds.hurry:
        assert pi.next_clouds <= time.monotonic()  # the next frame, not a quarter of a second later
        frame(pi, data, settle=False)
        frames += 1
        assert frames < 150
    catalog = pi.clouds.catalog
    where = data["sim/flightmodel/position/latitude"], data["sim/flightmodel/position/longitude"]
    assert catalog.missing and catalog.loaded_within_m(*where) > 0.9 * catalog._margin_m() > 2000.0
    assert pi.next_clouds > time.monotonic()  # the far ones at the usual pace


def test_streets_are_on_by_default_and_the_menu_switches_them(plugin):
    pi, xp, data = plugin
    assert pi.settings.streets_enabled and dataref(xp, "streets_enabled") == 1
    pi.settings.streets_enabled = False
    blow(data, 20.0)
    slow_frame(pi, data)
    assert pi.injector.field.config.streets is None
    calm = places(pi)
    handler, refcon = xp.handlers["xp_gliding/streets/toggle"]
    handler("xp_gliding/streets/toggle", xp.CommandBegin, refcon)
    fly_on(pi, data, 3)
    assert dataref(xp, "streets_enabled") == 1
    assert dataref(xp, "streets/strength") == pytest.approx(1.0)
    assert dataref(xp, "streets/axis_deg") == 90.0
    assert dataref(xp, "streets/spacing_m") == pytest.approx(2.8 * pi.injector.zi_m)
    assert len(pi.injector.field.streets.plans) == 1  # at once, for every thermal
    assert len(places(pi) & calm) < 0.4 * len(calm)
    handler("xp_gliding/streets/toggle", xp.CommandBegin, refcon)
    fly_on(pi, data, 3)
    assert pi.injector.field.config.streets is None and places(pi) == calm
    assert dataref(xp, "streets/strength") == dataref(xp, "streets/here") == 0.0


def test_streets_ticked_in_a_light_wind_change_nothing(plugin):
    pi, xp, data = plugin
    blow(data, 7.0)
    slow_frame(pi, data)
    plain = places(pi)
    dataref(xp, "streets_enabled", 1)
    fly_on(pi, data, 3)
    assert pi.injector.field.streets is not None and not pi.injector.field.streets.active
    assert places(pi) == plain


def test_a_wind_that_arrives_late_makes_the_sky_again_and_later_ones_do_not(plugin):
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 0.0)
    fly_on(pi, data, 5)
    assert dataref(xp, "streets/strength") == 0.0
    first = pi.injector.field
    blow(data, 20.0)  # X-Plane's weather, some seconds after the flight
    fly_on(pi, data, 5)
    assert pi.injector.field is not first
    assert dataref(xp, "streets/strength") == pytest.approx(1.0)
    assert len(pi.injector.field.streets.plans) == 1

    fly_on(pi, data, 60)
    settled = pi.injector.field
    t = pi.injector._last_place[0]
    alive = {th for th in settled.alive(t)}
    assert alive
    blow(data, 20.0, 0.0)  # now a change of wind: for the thermals to come
    fly_on(pi, data, 10)
    assert pi.injector.field is settled
    plans = settled.streets.plans
    assert [p.axis_deg for p in plans] == [90.0, 0.0] and plans[1].t_from > t + 100.0
    assert dataref(xp, "streets/axis_deg") == 90.0  # still, for those born now
    now = pi.injector._last_place[0]
    assert {th for th in alive if th.death > now} <= set(settled.thermals())
    assert not settled.building
    fly_on(pi, data, 180)
    assert dataref(xp, "streets/axis_deg") == 0.0


@pytest.mark.parametrize("late", [False, True])
def test_a_flight_begun_again_at_the_same_place_has_its_own_streets(plugin, late):
    """No jump: X-Plane's message tells of it. Its wind may arrive some seconds later."""
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    fly_on(pi, data, 90)
    if not late:
        blow(data, 20.0, 0.0)
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    fly_on(pi, data, 5)
    if late:
        blow(data, 20.0, 0.0)
        fly_on(pi, data, 5)
    plans = pi.injector.field.streets.plans
    assert [p.axis_deg for p in plans] == [0.0] and dataref(xp, "streets/axis_deg") == 0.0


def test_a_small_change_in_the_first_minute_keeps_the_sky_and_its_clouds(plugin):
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 15.0)
    fly_on(pi, data, 5)
    field = pi.injector.field
    blow(data, 18.0)
    fly_on(pi, data, 5)
    assert pi.injector.field is field and len(field.streets.plans) == 2


def test_a_new_sky_in_flight_asks_for_the_ground_a_little_a_frame(plugin):
    """Five probes a thermal, all in the frame the sky came into use: a hitch of 72 ms in X-Plane."""
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 0.0)
    fly_on(pi, data, 3)
    injector = pi.injector
    asked, give = [0], injector.heights.floor_m
    injector.heights.floor_m = lambda *args: (asked.__setitem__(0, asked[0] + 1), give(*args))[1]
    first = injector.field
    blow(data, 20.0)
    pi.next_lean = pi.next_slow = 0.0
    for _ in range(1000):
        if injector.field is not first:
            break
        data["sim/time/zulu_time_sec"] += 0.016
        data["sim/time/local_time_sec"] += 0.016
        frame(pi, data, settle=False)
    assert injector.field is not first
    e, n = injector.frame.to_enu(*injector.drift.to_air(data["sim/flightmodel/position/latitude"],
                                                        data["sim/flightmodel/position/longitude"]))
    thermals = list(injector.field.thermals())
    near = [th for th in thermals if math.hypot(th.e - e, th.n - n) < 3000.0]
    assert near and all(th.floor_m is not None for th in near)
    assert asked[0] < 0.3 * len(thermals) and any(th.floor_m is None for th in thermals)
    before = asked[0]
    frame(pi, data, settle=False)
    assert before < asked[0]
    for _ in range(400):
        frame(pi, data, settle=False)
    assert all(th.floor_m is not None for th in injector.field.thermals())


def test_a_new_flight_takes_its_own_wind_at_once(plugin):
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    fly_on(pi, data, 70)
    blow(data, 20.0, 180.0)
    data["sim/flightmodel/position/latitude"] += 1.0  # the map
    slow_frame(pi, data, 1.0)
    streets = pi.injector.field.streets
    assert len(streets.plans) == 1 and streets.plans[0].axis_deg == 0.0


def test_two_flights_from_near_places_have_the_same_lines(plugin):
    """One day, one wind, two starts 45 km apart and hours apart, the second after a flight whose
    wind turned: the same lines, and the same thermals over the same ground."""
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    LAT_, LON_ = "sim/flightmodel/position/latitude", "sim/flightmodel/position/longitude"
    clock = ("sim/time/zulu_time_sec", "sim/time/local_time_sec")
    start = [data[LAT_], data[LON_]] + [data[c] for c in clock]
    blow(data, 20.0)
    slow_frame(pi, data)
    first = pi.injector.field
    fly_on(pi, data, 70)
    blow(data, 20.0, 0.0)
    fly_on(pi, data, 200)
    assert len(first.streets.plans) >= 1 and first.streets.plans[-1].axis_deg == 0.0

    def fly_from(dlat, later_s):
        blow(data, 20.0)
        data[LAT_], data[LON_] = start[0] + dlat, start[1]
        for name, t in zip(clock, start[2:]):
            data[name] = t + later_s
        # As with an aircraft loaded. A new flight in the same one keeps the sky's offset, and with
        # it the lines are that far from here: an open question of every sky, not of the streets.
        pi.injector.drift.reset()
        slow_frame(pi, data)
        while pi.injector.loading_ahead:
            frame(pi, data)
        field = pi.injector.field
        lines = [field.streets.at(start[0] + 0.004 * k, start[1], start[2]) for k in range(100)]
        return field.streets, lines, {(th.lat, th.lon, th.birth) for th in field.thermals()
                                      if abs(th.lat - start[0] - 0.05) < 0.03 and abs(th.lon - start[1]) < 0.03}

    near, near_lines, near_thermals = fly_from(0.0, 0.0)
    assert near is not first.streets and len(near.plans) == 1
    there, lines, thermals = fly_from(0.1, 0.0)
    assert there.same_as(near) and lines == near_lines
    assert near_thermals and thermals == near_thermals
    later, lines, _ = fly_from(0.4, 3600.0)
    assert later.same_as(near) and lines == near_lines


@pytest.mark.parametrize("off", ["wind_enabled", "hotspots", "xpsky"])
def test_no_streets_without_the_wind_nor_in_the_other_kinds_of_flight(plugin, off):
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    assert pi.injector.streets_on
    if off == "wind_enabled":
        pi.settings.wind_enabled = False
        fly_on(pi, data, 2)
        assert pi.injector.field.streets is None
    elif off == "hotspots":
        pi.injector.hotspots = object()
    else:
        pi.injector.plan = object()
    assert not pi.injector.streets_on


def test_streets_with_no_layer_of_wind_in_use_are_none(plugin):
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, -1.0)
    fly_on(pi, data, 3)
    assert dataref(xp, "active") == 1 and dataref(xp, "streets/strength") == 0.0


def test_streets_go_when_every_layer_of_wind_does(plugin):
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    fly_on(pi, data, 120, 5)
    blow(data, -1.0)
    fly_on(pi, data, 25, 5)
    assert len(pi.injector.field.streets.plans) == 1
    fly_on(pi, data, 200, 5)
    assert dataref(xp, "streets/strength") == 0.0


def test_a_gap_in_the_layers_of_wind_leaves_the_streets_alone(plugin):
    """Several of them too: the time without wind is counted anew in each."""
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    fly_on(pi, data, 120, 5)
    field, plans = pi.injector.field, list(pi.injector.field.streets.plans)
    for _ in range(4):
        blow(data, -1.0)
        fly_on(pi, data, 20, 5)
        blow(data, 20.0)
        fly_on(pi, data, 10, 5)
    fly_on(pi, data, 200, 5)
    assert pi.injector.field is field and field.streets.plans == plans
    assert dataref(xp, "streets/strength") == 1.0


def test_wind_seen_by_the_slow_update_alone_ends_a_gap_too(plugin):
    """With no layer in use the slow update reads the wind every second, between two of the readings
    every five: wind only it saw did not count, and the next gap went on with the last one's time."""
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    fly_on(pi, data, 120, 5)
    plans = list(pi.injector.field.streets.plans)

    def reading(kt, seconds, every_five):
        blow(data, kt)
        pi.next_lean = 0.0 if every_five else float("inf")
        slow_frame(pi, data, seconds)
    reading(-1.0, 5.0, True)
    reading(20.0, 23.0, False)
    assert pi.injector.wind_msl is not None
    reading(-1.0, 2.0, True)
    reading(-1.0, 5.0, True)
    assert pi.injector.field.streets.plans == plans  # 5 s of this gap, 30 since the first began
    for _ in range(5):
        reading(-1.0, 5.0, True)
    assert [p.strength for p in pi.injector.field.streets.plans] == [1.0, 0.0]


def test_the_clouds_follow_a_change_of_wind_with_their_thermals(plugin):
    """The clouds drawn stay when the streets change, and are all thermals of the field's."""
    pi, xp, data = plugin
    pi.settings.streets_enabled = True
    blow(data, 20.0)
    fly_on(pi, data, 70)
    clouds = pi.clouds
    for _ in range(3000):
        clouds_tick(pi, data)
        if clouds.drawn and not clouds.catalog.missing:
            break
    catalog = clouds.catalog
    drawn = set(clouds.drawn)
    assert drawn
    blow(data, 20.0, 0.0)
    fly_on(pi, data, 10)
    for _ in range(3000):
        clouds_tick(pi, data)
        if not catalog.missing and not catalog._stale:
            break
    assert clouds.catalog is catalog and drawn <= set(catalog.thermals())
    field = {(th.lat, th.lon, th.birth) for th in pi.injector.field.thermals()}
    near = [th for th in catalog.thermals() if math.hypot(th.e, th.n) < 6000.0]
    assert near and all((th.lat, th.lon, th.birth) in field for th in near)


# --- cloud styles --------------------------------------------------------------------------

STANDARD = os.path.join(os.path.dirname(os.path.dirname(__file__)), "xp_gliding", "assets", "clouds", "standard")


@pytest.fixture
def styled(tmp_path, monkeypatch):
    """The plugin with two styles of the pilot's: soft, a copy of the standard one, and broken,
    which X-Plane will not load."""
    own = tmp_path / OWN_STYLES
    for key, lines in (("soft", ["name: Soft cumulus", "author: Ana Pérez"]), ("broken", ["name: Broken"])):
        shutil.copytree(STANDARD, own / key)
        (own / key / "style.txt").write_text("".join(line + chr(10) for line in lines), encoding="utf-8")
    yield from run_plugin(tmp_path, monkeypatch)


def drawn_from(xp):
    """The folders of the cloud objects loaded, as X-Plane was given them."""
    return {path.rsplit("/", 1)[0] for path in xp.objects.values()}


def test_standard_is_drawn_and_ticked_by_default_and_the_folder_for_the_pilot_is_made(plugin):
    pi, xp, data = plugin
    assert [name for name, _ in xp.menus["Cloud style"]["items"]] == ["Standard", "Cotton (soft edges)", "Cauliflower (crisp, bright lobes)",
                                                                  "Popcorn (round white puffs)", "Billow (rendered heaps)",
                                                                  "Billow light (lighter, softer edges)",
                                                                  "VR Smooth (round puffs, steady in VR)",
                                                                  "VR Ragged (uneven edges, steady in VR)",
                                                                  "VR Grain (faint texture, steady in VR)"]
    assert checked(xp, "Cloud style") == ["Standard"]  # the default: Billow light from 1.1.1 to 2.4
    first_clouds(pi, data)
    assert all(p.endswith("cloud-objects/standard") for p in drawn_from(xp))
    assert os.path.isdir(os.path.join(xp.getSystemPath(), OWN_STYLES))


def test_a_pilots_style_is_listed_drawn_ticked_and_saved_and_back(styled):
    pi, xp, data = styled
    assert [name for name, _ in xp.menus["Cloud style"]["items"]] == [
        "Standard", "Cotton (soft edges)", "Cauliflower (crisp, bright lobes)", "Popcorn (round white puffs)",
        "Billow (rendered heaps)", "Billow light (lighter, softer edges)",
        "VR Smooth (round puffs, steady in VR)", "VR Ragged (uneven edges, steady in VR)",
        "VR Grain (faint texture, steady in VR)", "Broken",
        "Soft cumulus, by Ana Perez"]
    first_clouds(pi, data)
    standard = {instance for instance in xp.instances}
    choose(xp, "Cloud style", "Soft cumulus, by Ana Perez")
    assert not xp.instances and not xp.objects  # the old clouds and their object went at once
    assert saved(pi)["cloud_style"] == "soft"
    first_clouds(pi, data)
    assert drawn_from(xp) == {"Output/xp-gliding/cloud-objects/soft"}
    assert checked(xp, "Cloud style") == ["Soft cumulus, by Ana Perez"]
    assert not standard & set(xp.instances)
    choose(xp, "Cloud style", "Standard")
    first_clouds(pi, data)
    assert all(p.endswith("cloud-objects/standard") for p in drawn_from(xp))
    assert checked(xp, "Cloud style") == ["Standard"] and saved(pi)["cloud_style"] == "standard"


def test_a_style_that_does_not_load_gives_the_standard_one_and_the_choice_stays(styled, capsys):
    pi, xp, data = styled
    xp.bad_object = "cloud-objects/broken"
    choose(xp, "Cloud style", "Broken")
    first_clouds(pi, data)
    assert all(p.endswith("cloud-objects/standard") for p in drawn_from(xp))
    assert "the standard style instead" in capsys.readouterr().out
    pi.refresh_menu()
    assert checked(xp, "Cloud style") == ["Standard"]  # what is drawn
    assert saved(pi)["cloud_style"] == "broken"  # what was chosen, for when it is mended
    assert not pi.clouds.failed


def test_a_style_whose_clouds_do_not_follow_the_rate_gives_the_standard_one(styled, capsys):
    pi, xp, data = styled
    path = os.path.join(next(style.folder for style in pi.styles if style.key == "soft"), "cumulus.pss")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace("xp_gliding/clouds/rate", "sim/time/paused"))
    choose(xp, "Cloud style", "Soft cumulus, by Ana Perez")
    first_clouds(pi, data)
    assert all(p.endswith("cloud-objects/standard") for p in drawn_from(xp))
    out = capsys.readouterr().out
    assert "does not read xp_gliding/clouds/rate; the standard style instead" in out


def test_a_style_chosen_while_another_loads_is_the_one_drawn(styled):
    pi, xp, data = styled
    xp.deliveries = []
    clouds_tick(pi, data)
    assert len(xp.deliveries) == 1  # the standard object, on its way
    choose(xp, "Cloud style", "Soft cumulus, by Ana Perez")
    xp.deliveries.pop()()
    assert not xp.objects  # it came after the change: unloaded at once
    clouds_tick(pi, data)
    xp.deliveries.pop()()
    xp.deliveries = None
    first_clouds(pi, data)
    assert drawn_from(xp) == {"Output/xp-gliding/cloud-objects/soft"}


def test_a_chosen_style_that_is_gone_draws_the_standard_one_and_is_kept(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "Output" / "xp-gliding"
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(json.dumps({"cloud_style": "gone"}), encoding="utf-8")
    run = run_plugin(tmp_path, monkeypatch)
    pi, xp, data = next(run)
    assert "cloud style 'gone' not found; drawing standard" in capsys.readouterr().out
    first_clouds(pi, data)
    assert all(p.endswith("cloud-objects/standard") for p in drawn_from(xp))
    assert pi.settings.cloud_style == "gone" and checked(xp, "Cloud style") == ["Standard"]
    next(run, None)


def test_the_next_style_command_goes_round_the_styles_and_saves(styled):
    pi, xp, data = styled
    handler, refcon = xp.handlers["xp_gliding/clouds/style/next"]
    seen = []
    for _ in range(11):  # from Standard, the default, round to it again
        handler("xp_gliding/clouds/style/next", xp.CommandBegin, refcon)
        seen.append(checked(xp, "Cloud style")[0])
        assert saved(pi)["cloud_style"] == pi.settings.cloud_style
    assert seen == ["Cotton (soft edges)", "Cauliflower (crisp, bright lobes)", "Popcorn (round white puffs)",
                    "Billow (rendered heaps)", "Billow light (lighter, softer edges)",
                    "VR Smooth (round puffs, steady in VR)", "VR Ragged (uneven edges, steady in VR)",
                    "VR Grain (faint texture, steady in VR)", "Broken", "Soft cumulus, by Ana Perez", "Standard"]


def test_the_next_style_after_one_that_failed_is_the_one_after_it(styled):
    # Seen in X-Plane 12.4.3 (2026-11-13): counted from the style drawn, the standard one, the
    # command chose the broken style again and never got past it.
    pi, xp, data = styled
    xp.bad_object = "cloud-objects/broken"
    handler, refcon = xp.handlers["xp_gliding/clouds/style/next"]
    choose(xp, "Cloud style", "Broken")
    first_clouds(pi, data)
    assert pi.settings.cloud_style == "broken" and checked(xp, "Cloud style") == ["Standard"]
    handler("xp_gliding/clouds/style/next", xp.CommandBegin, refcon)
    first_clouds(pi, data)
    assert pi.settings.cloud_style == "soft"
    assert drawn_from(xp) == {"Output/xp-gliding/cloud-objects/soft"}


# --- the example task (nav/cup.py add_examples) ---

def test_a_first_start_puts_the_example_task_in_the_tasks_folder(capsys, plugin):
    pi, xp, data = plugin
    assert os.listdir(pi.tasks_folder) == ["santiago-short-triangle.cup"]
    assert "example tasks put in" in capsys.readouterr().out


def test_a_tasks_folder_with_the_pilots_own_file_gets_no_example(tmp_path, monkeypatch, capsys):
    folder = tmp_path / "Output" / "xp-gliding" / "tasks"
    folder.mkdir(parents=True)
    (folder / "mine.cup").write_text("", encoding="utf-8")
    run = run_plugin(tmp_path, monkeypatch)
    pi, xp, data = next(run)
    assert os.listdir(pi.tasks_folder) == ["mine.cup"]
    assert "example tasks" not in capsys.readouterr().out
    next(run, None)


# --- the hotspot flight (engine/hotspots.py) ---

HOBBS_HOTSPOTS = ("latitude degree WGS84,longitude degree WGS84,altitude in meters AMSL,thermal probability\n"
                  "32.70,-103.20,1116,100\n32.66,-103.25,1116,90\n32.72,-103.26,1116,80\nbroken line\n")


@pytest.fixture
def with_hotspots(tmp_path, monkeypatch):
    """The plugin with a hotspot file around Hobbs in its folder."""
    folder = tmp_path / "Output" / "xp-gliding" / "hotspots"
    folder.mkdir(parents=True)
    (folder / "hobbs.csv").write_text(HOBBS_HOTSPOTS, encoding="utf-8")
    yield from run_plugin(tmp_path, monkeypatch)


def test_a_normal_flight_by_default_and_the_menu_lists_the_hotspot_files(with_hotspots):
    pi, xp, data = with_hotspots
    slow_frame(pi, data)
    assert [name for name, _ in xp.menus["Kind of flight"]["items"]] == ["Normal flight"] + XPSKY_ITEMS + ["hobbs.csv"]
    assert checked(xp, "Kind of flight") == ["Normal flight"]
    assert pi.settings.hotspots == "" and pi.injector.field.hotspots is None
    assert status_line(xp).startswith("Active:")


def test_a_hotspot_flight_has_only_the_files_thermals_and_is_saved(with_hotspots):
    pi, xp, data = with_hotspots
    pi.settings.areas_enabled = True  # which a hotspot flight leaves out
    choose(xp, "Kind of flight", "hobbs.csv")
    slow_frame(pi, data)
    field = pi.injector.field
    assert pi.settings.hotspots == "hobbs.csv" and saved(pi)["hotspots"] == "hobbs.csv"
    assert checked(xp, "Kind of flight") == ["hobbs.csv"]
    assert field.hotspots is not None and len(field.hotspots) == 3 and field.hotspots.skipped == 2
    assert field.config.areas is None
    thermals = list(field.thermals())
    assert 0 < len(thermals) < 30
    spots = [(s.lat, s.lon) for s in field.hotspots.hotspots]
    for th in thermals:  # within 250 m of a hotspot, and the sky has not drifted yet
        e, n = LocalFrame(th.lat, th.lon).to_enu(*min(spots, key=lambda s: abs(s[0] - th.lat) + abs(s[1] - th.lon)))
        assert math.hypot(e, n) < 260.0
    assert status_line(xp).startswith("Hotspot flight")
    # The clouds too: their catalog reaches farther than the field, from the same hotspots only
    # (on 2026-11-15 it drew the random sky's clouds over a hotspot flight).
    for _ in range(100):
        clouds_tick(pi, data)
    catalog = list(pi.clouds.catalog.thermals())
    assert catalog and pi.clouds.catalog.missing == 0
    for th in catalog:
        e, n = LocalFrame(th.lat, th.lon).to_enu(*min(spots, key=lambda s: abs(s[0] - th.lat) + abs(s[1] - th.lon)))
        assert math.hypot(e, n) < 260.0
    choose(xp, "Kind of flight", "Normal flight")
    slow_frame(pi, data)
    assert pi.injector.field.hotspots is None and pi.injector.field.loaded_count() > 100
    assert saved(pi)["hotspots"] == ""


def test_a_hotspot_file_that_is_gone_gives_a_normal_flight_and_says_so(with_hotspots):
    pi, xp, data = with_hotspots
    os.remove(os.path.join(pi.hotspots_folder, "hobbs.csv"))
    choose(xp, "Kind of flight", "hobbs.csv")
    slow_frame(pi, data)
    assert pi.injector.field.hotspots is None and pi.injector.field.loaded_count() > 100
    assert status_line(xp) == "Normal flight: hotspot file hobbs.csv not found"


def test_the_tow_rope_draws_over_an_aerotow_and_gives_the_line_back(plugin):
    pi, xp, data = plugin
    # A glider 800 m up on the tow: the line from its nose to the tug 55 m ahead, east.
    data.update({
        "sim/flightmodel/misc/line_aircraft_xyz": [2.6, 916.0, 0.0],
        "sim/flightmodel/misc/line_payload_xyz": [57.6, 916.0, 0.0],
        "sim/flightmodel2/misc/tow_in_progress": 1,
        "sim/graphics/misc/kill_tow_lines": 0,
        "sim/multiplayer/position/plane1_x": 61.9, "sim/multiplayer/position/plane1_y": 916.0,
        "sim/multiplayer/position/plane1_z": 0.0, "sim/multiplayer/position/plane1_psi": 90.0,
        "sim/multiplayer/position/plane1_the": 0.0, "sim/multiplayer/position/plane1_phi": 0.0,
    })
    for _ in range(3):
        assert pi.tow_prepare(1 / 60, 0.0, 0, None) == -1  # before the flight model
        assert pi.tow_flight_loop(1 / 60, 0.0, 0, None) == -1  # after it
    assert dataref(xp, "tow/state") == 1
    ropes = [inst for inst in xp.instances.values() if "rope" in xp.objects[inst[0]]]
    assert len(ropes) == 30 and all(inst[1] is not None for inst in ropes)
    # Each segment drawn at its length: the drawn rope as long as its ends, 55 m apart, in 30.
    assert all(inst[3] == ("xp_gliding/tow/half_m",) for inst in ropes)
    assert all(inst[2][0] == pytest.approx(55.0 / 60, rel=0.03) for inst in ropes)
    assert data["sim/graphics/misc/kill_tow_lines"] == 1
    # A replay takes ours away and gives X-Plane's line back.
    data["sim/time/is_in_replay"] = 1
    pi.tow_flight_loop(1 / 60, 0.0, 0, None)
    assert dataref(xp, "tow/state") == 0 and data["sim/graphics/misc/kill_tow_lines"] == 0
    data["sim/time/is_in_replay"] = 0
    for _ in range(2):
        pi.tow_prepare(1 / 60, 0.0, 0, None)
        pi.tow_flight_loop(1 / 60, 0.0, 0, None)
    assert dataref(xp, "tow/state") == 1 and data["sim/graphics/misc/kill_tow_lines"] == 1
    # So does a new flight, until the rope is seen again.
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert dataref(xp, "tow/state") == 0 and data["sim/graphics/misc/kill_tow_lines"] == 0
    for _ in range(2):
        pi.tow_prepare(1 / 60, 0.0, 0, None)
        pi.tow_flight_loop(1 / 60, 0.0, 0, None)
    handler, refcon = xp.handlers["xp_gliding/tow/rope/toggle"]
    handler("xp_gliding/tow/rope/toggle", xp.CommandBegin, refcon)
    pi.tow_flight_loop(1 / 60, 0.0, 0, None)
    assert dataref(xp, "tow/state") == 0
    assert not any("rope" in xp.objects[inst[0]] for inst in xp.instances.values())
    assert data["sim/graphics/misc/kill_tow_lines"] == 0
    assert not pi.tow_failed


def read_sky(xp):
    handler, refcon = xp.handlers["xp_gliding/xpsky/read"]
    handler("xp_gliding/xpsky/read", xp.CommandBegin, refcon)


def sky_lines(xp):
    items = [name for name, _ in xp.menus["XP-Gliding"]["items"]]
    return items[-3:-1]  # above the status line, the last


def test_reading_xplanes_weather_says_it_back_and_checks_it(plugin):
    """X-Plane's sky, first step: the pilot's weather read on command, said in the menu's two last
    lines and published, with the thermal rate the guard saved before holding it at 0."""
    pi, xp, data = plugin
    spoken = []
    xp.speakString = spoken.append
    data["sim/weather/region/temperature_altitude_msl_m"] = [k * 1000.0 for k in range(13)]
    data["sim/weather/aircraft/temperatures_aloft_deg_c"] = [20.0 - 6.5 * k for k in range(13)]
    data["sim/weather/aircraft/dewpoint_deg_c"] = [5.0 - 2.0 * k for k in range(13)]
    data["sim/weather/aircraft/cloud_type"] = [2.0, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.4, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_base_msl_m"] = [2500.0, 4876.8, 7315.2]
    data["sim/weather/aircraft/cloud_tops_msl_m"] = [3500.0, 6096.0, 8534.4]
    frame(pi, data)  # active: the guard saves 0.62 m/s and holds X-Plane's rate at 0
    assert data["sim/weather/region/thermal_rate_ms"] == 0.0
    assert sky_lines(xp)[0] == "X-Plane's weather: not read yet"
    pi.settings.xpsky_level = 2  # the check of X-Plane's sky; a normal flight's is tested below
    read_sky(xp)
    assert dataref(xp, "xpsky/reads") == 1
    assert dataref(xp, "xpsky/base_agl_m") == pytest.approx(2500.0 - 1116.0)
    assert dataref(xp, "xpsky/cover") == pytest.approx(0.4)
    assert dataref(xp, "xpsky/thermal_rate_ms") == pytest.approx(0.62)
    assert dataref(xp, "xpsky/issues") == 0
    text, check = sky_lines(xp)
    # Short in the menu (an X-Plane menu item does not wrap), whole in the log.
    assert text == "Cumulus 40%, base 1384 m AGL; wind 15 kt from 270; rate 122 ft/min"
    assert pi.xpsky.text.startswith("Cumulus 40%, base 8202 ft MSL (1384 m above the ground)")
    assert "wind 15 kt from 270 at the base" in pi.xpsky.text and "thermal rate 122 ft/min" in pi.xpsky.text
    assert check == "Fits X-Plane's sky as it starts" and spoken[-1] == "XP-Gliding: weather read, it fits"
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.8, 0.0, 0.0]
    data["sim/weather/region/rain_percent"] = 0.3
    read_sky(xp)
    assert dataref(xp, "xpsky/issues") == 2
    check = sky_lines(xp)[1]
    assert check == "To change: rain 30%: set none (thermals stop above 5%) ..." and len(check) <= 80
    assert pi.xpsky.check.startswith("To change: rain 30%: set none (thermals stop above 5%); cumulus cover 80%")
    assert sky_lines(xp)[0] == "Cumulus 80%, base 1384 m AGL; wind 15 kt from 270; rate 122 ft/min; rain 30%"
    assert "2 things to change" in spoken[-1]


def test_reading_xplanes_weather_in_a_normal_flight_checks_it_for_a_normal_flight(plugin):
    """In a normal flight the plugin draws its own clouds, so the reading does not ask for the
    cumulus layer X-Plane's sky needs: a pilot set one on reading that (forum, 2026-12-13)."""
    pi, xp, data = plugin
    spoken = []
    xp.speakString = spoken.append
    assert not pi.settings.xpsky_level
    data["sim/weather/region/temperature_altitude_msl_m"] = [k * 1000.0 for k in range(13)]
    data["sim/weather/aircraft/temperatures_aloft_deg_c"] = [20.0 - 6.5 * k for k in range(13)]
    data["sim/weather/aircraft/dewpoint_deg_c"] = [5.0 - 2.0 * k for k in range(13)]
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.0, 0.0, 0.0]
    frame(pi, data)
    read_sky(xp)
    assert sky_lines(xp)[1] == "Fits a normal flight"
    assert spoken[-1] == "XP-Gliding: weather read, it fits a normal flight"
    assert dataref(xp, "xpsky/issues") == 1  # X-Plane's sky's own count, as published
    data["sim/weather/aircraft/cloud_type"] = [2.0, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.4, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_base_msl_m"] = [2500.0, 4876.8, 7315.2]
    data["sim/weather/aircraft/cloud_tops_msl_m"] = [3500.0, 6096.0, 8534.4]
    read_sky(xp)
    check = sky_lines(xp)[1]
    assert check == "For a normal flight: leave out X-Plane's cumulus (they mark no thermal) ..."
    assert len(check) <= 80
    assert pi.xpsky.check.endswith("; or fly it in X-Plane's sky, which it fits")
    assert spoken[-1] == "XP-Gliding: weather read, 1 thing to change, see the menu"


def test_the_view_from_above_follows_the_glider_over_the_clouds_and_comes_back(plugin):
    pi, xp, data = plugin
    handler, refcon = xp.handlers["xp_gliding/view/from_above"]
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.3, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_base_msl_m"] = [2500.0, 4876.8, 7315.2]
    data["sim/weather/aircraft/cloud_tops_msl_m"] = [3500.0, 6096.0, 8534.4]
    handler("xp_gliding/view/from_above", xp.CommandBegin, refcon)
    assert xp.camera is not None and "Look at the clouds from above" in checked(xp, "XP-Gliding")
    position = [0.0] * 7
    assert xp.camera(position, 0, None) == 1
    assert position[1] == pytest.approx(3500.0 + 20000.0 - 1000.0)  # the fake puts local y at MSL - 1000
    assert position[3:] == [-90.0, 90.0, 0.0, 1.0]  # straight down, the nose up
    assert xp.camera(position, 1, None) == 0  # the pilot chose another view
    pi.refresh_menu()
    assert "Look at the clouds from above" not in checked(xp, "XP-Gliding")
    handler("xp_gliding/view/from_above", xp.CommandBegin, refcon)  # on again, then off
    handler("xp_gliding/view/from_above", xp.CommandBegin, refcon)
    assert xp.camera is None and not pi.sky_view.on


def air(data):
    """X-Plane's 13 air layers, which reading the weather needs."""
    data["sim/weather/region/temperature_altitude_msl_m"] = [k * 1000.0 for k in range(13)]
    data["sim/weather/aircraft/temperatures_aloft_deg_c"] = [20.0 - 6.5 * k for k in range(13)]
    data["sim/weather/aircraft/dewpoint_deg_c"] = [5.0 - 2.0 * k for k in range(13)]


def test_a_new_flight_keeps_the_pilots_rate_unless_the_weather_changed(plugin):
    """Audit of 2026-11-29: a new airport with the same weather lost the rate to the guard's 0;
    a new weather with a rate of 0 must still bring 0."""
    pi, xp, data = plugin
    air(data)
    frame(pi, data)
    assert data["sim/weather/region/thermal_rate_ms"] == 0.0
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)  # another airport, same weather
    frame(pi, data)
    read_sky(xp)
    assert dataref(xp, "xpsky/thermal_rate_ms") == pytest.approx(0.62)
    data["sim/weather/region/cloud_coverage_percent"] = [0.4, 0.0, 0.0]  # a new weather, rate 0
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    read_sky(xp)
    assert dataref(xp, "xpsky/thermal_rate_ms") == 0.0
    dataref(xp, "thermals_enabled", 0)
    frame(pi, data)
    assert data["sim/weather/region/thermal_rate_ms"] == 0.0  # 0.62 not written back


def test_a_rate_set_a_moment_ago_is_read_and_not_overwritten(plugin):
    pi, xp, data = plugin
    air(data)
    frame(pi, data)
    data["sim/weather/region/thermal_rate_ms"] = 0.8  # set in the weather window just now
    read_sky(xp)
    assert dataref(xp, "xpsky/thermal_rate_ms") == pytest.approx(0.8)
    assert data["sim/weather/region/thermal_rate_ms"] == 0.0
    data["sim/weather/region/thermal_rate_ms"] = 1.1
    dataref(xp, "thermals_enabled", 0)
    frame(pi, data)
    assert data["sim/weather/region/thermal_rate_ms"] == pytest.approx(1.1)


def test_only_the_message_of_the_plugins_own_move_keeps_the_sky(plugin):
    pi, xp, data = plugin
    winds = []
    pi.new_wind = lambda: winds.append(1)
    pi.placed_at, pi.placing = plugin_time(), True  # as put_near_cloud leaves it
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert winds == []  # the move's own message: the sky stays
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert winds == [1]  # a real new flight a moment later is one


def plugin_time():
    import time
    return time.monotonic()


def view(xp):
    handler, refcon = xp.handlers["xp_gliding/view/from_above"]
    handler("xp_gliding/view/from_above", xp.CommandBegin, refcon)


def test_the_view_from_above_needs_an_aircraft_and_stays_out_of_vr_and_replay(plugin):
    pi, xp, data = plugin
    spoken = []
    xp.speakString = spoken.append
    pi.acf = ""  # the main menu: no aircraft
    view(xp)
    assert xp.camera is None and "no aircraft loaded" in spoken[-1]
    pi.acf = "ASK21.acf"
    data["sim/graphics/VR/enabled"] = 1
    view(xp)
    assert xp.camera is None and "not in VR" in spoken[-1]
    data["sim/graphics/VR/enabled"] = 0
    data["sim/time/is_in_replay"] = 1
    view(xp)
    assert xp.camera is None and "not in replay" in spoken[-1]
    data["sim/time/is_in_replay"] = 0
    view(xp)
    assert xp.camera is not None and xp.commands_run == ["sim/view/free_camera"]
    position = [0.0] * 7
    data["sim/time/is_in_replay"] = 1
    assert xp.camera(position, 0, None) == 0 and not pi.sky_view.on  # replay began
    data["sim/time/is_in_replay"] = 0
    view(xp)
    data["sim/graphics/VR/enabled"] = 1
    assert xp.camera(position, 0, None) == 0 and not pi.sky_view.on  # VR began


@pytest.mark.parametrize("message", ["MSG_AIRPORT_LOADED", "MSG_PLANE_LOADED", "MSG_PLANE_UNLOADED",
                                     "MSG_ENTERED_VR"])
def test_the_view_from_above_is_given_back_when_its_flight_is_gone(plugin, message):
    pi, xp, data = plugin
    view(xp)
    assert pi.sky_view.on
    pi.XPluginReceiveMessage(0, getattr(xp, message), 0)
    assert not pi.sky_view.on and xp.camera is None


def test_the_view_from_above_follows_the_plugins_own_move_and_new_tops(plugin):
    pi, xp, data = plugin
    view(xp)
    pi.placed_at, pi.placing = plugin_time(), True
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert pi.sky_view.on  # the glider moved near a cloud: the view stays
    data["sim/weather/aircraft/cloud_coverage_percent"] = [0.3, 0.0, 0.0]
    data["sim/weather/aircraft/cloud_base_msl_m"] = [2500.0, 4876.8, 7315.2]
    data["sim/weather/aircraft/cloud_tops_msl_m"] = [3500.0, 6096.0, 8534.4]
    position = [0.0] * 7
    assert xp.camera(position, 0, None) == 1
    assert pi.sky_view.alt_m == pytest.approx(3500.0 + 20000.0)  # its height looked up again
    view(xp)  # off by the pilot: back in the cockpit
    assert xp.camera is None and xp.commands_run[-1] == "sim/view/3d_cockpit_cmnd_look"


def fake_windows(xp):
    """Panel Graphics windows in the fake X-Plane: {id: (geometry, kwargs, draw)}."""
    windows = {}
    xp.WindowContentTypePanelGraphics = "panel"
    xp.makeColor = lambda r, g, b, a: (r, g, b, a)
    xp.getScreenBoundsGlobal = lambda: (0, 1440, 2560, 0)

    def create(left, top, right, bottom, visible, draw, **kw):
        windows[len(windows) + 1] = ((left, top, right, bottom), kw, draw)
        return len(windows)

    xp.createWindowEx = create
    xp.destroyWindow = windows.pop
    xp.getWindowGeometry = lambda wid: windows[wid][0]
    return windows


def test_the_view_from_above_marks_the_glider_at_the_middle_of_the_screen(plugin):
    """Juan Luis, 2026-11-30: the glider is lost in the picture from 20 km up."""
    pi, xp, data = plugin
    windows = fake_windows(xp)
    drawn = []
    xp.transformPush = xp.transformPop = lambda: None
    xp.transformTranslate = lambda x, y: None
    xp.polygon = lambda color, points: drawn.append((color, points))
    view(xp)
    assert len(windows) == 1
    (left, top, right, bottom), kw, draw = next(iter(windows.values()))
    assert ((left + right) / 2, (top + bottom) / 2) == (1280, 720)  # the middle, where the glider is
    assert kw["contentType"] == "panel" and kw["layer"] == xp.WindowLayerFlightOverlay
    draw(1, None)
    assert not pi.sky_view.mark.failed and len(drawn) == 8  # four shapes, rim then fill
    view(xp)  # off by the pilot: the mark goes with the view
    assert windows == {}
    view(xp)
    position = [0.0] * 7
    xp.camera(position, 1, None)  # the pilot chose another view
    assert len(windows) == 1  # the camera callback leaves the window alone
    drawn.clear()
    draw(1, None)
    assert drawn == []  # not drawn over that view, though the menu is not refreshed while paused
    pi.refresh_menu()  # within a second
    assert windows == {}


def overview_frame(pi, data):
    """A frame where the thermals on the view from above are due (the slow path's and the
    markers' held back, as `markers_tick` does)."""
    frame(pi, data)
    pi.next_slow = pi.next_clouds = pi.next_markers = float("inf")
    pi.next_overview = 0.0
    frame(pi, data)
    pi.next_slow = pi.next_markers = 0.0


def test_with_markers_on_the_view_from_above_shows_the_thermals_under_it(plugin):
    """Juan Luis, 2026-12-02, flying X-Plane's sky: the thermals on the view from above, to see
    at a look whether they sit under the clouds."""
    pi, xp, data = plugin
    narrow_sky(pi)
    windows = fake_windows(xp)
    data["sim/graphics/view/field_of_view_deg"] = 60.0
    calls = []
    xp.CursorDefault = "cursor"
    xp.transformPush = lambda: calls.append(("push",))
    xp.transformPop = lambda: calls.append(("pop",))
    xp.transformTranslate = lambda x, y: calls.append(("translate", x, y))
    xp.transformRotate = lambda x, y, angle: calls.append(("rotate", x, y, angle))
    xp.transformScale = lambda kx, ky: calls.append(("scale", kx, ky))
    xp.polygon = lambda color, points: calls.append(("polygon", color, points))
    xp.lineLoopWithWidth = lambda color, width, points: calls.append(("loop", color, width, points))
    xp.linesWithWidth = lambda color, width, points: calls.append(("lines", color, width, points))
    xp.bringWindowToFront = lambda wid: calls.append(("front", wid))
    drawings = []
    xp.beginRetainedDrawing = lambda: calls.append(("begin",))
    xp.endRetainedDrawing = lambda: drawings.append(len(drawings) + 1) or drawings[-1]
    xp.drawRetained = lambda d: calls.append(("draw", d))
    xp.destroyRetainedDrawing = lambda d: calls.append(("destroy", d))

    view(xp)
    overview_frame(pi, data)
    assert len(windows) == 1, "markers off: the glider's mark only"
    assert dataref(xp, "view/thermals_shown") == 0

    dataref(xp, "markers_enabled", 1)
    overview_frame(pi, data)
    assert len(windows) == 2 and dataref(xp, "view/thermals_shown") == 1
    count = dataref(xp, "view/thermals_count")
    assert 20 < count <= 400  # the whole field's range, not the markers' 20 within 3 km
    wid, ((left, top, right, bottom), kw, draw) = max(windows.items())
    assert (left, top, right, bottom) == (0, 1440, 2560, 0)  # the whole screen
    assert kw["layer"] == xp.WindowLayerFlightOverlay and kw["contentType"] == "panel"
    # Every click goes through to X-Plane.
    assert kw["click"](wid, 5, 5, 1, None) == 0 and kw["rightClick"](wid, 5, 5, 1, None) == 0
    assert kw["wheel"](wid, 5, 5, 0, 1, None) == 0 and kw["cursor"](wid, 5, 5, None) == "cursor"
    assert ("front", 1) in calls  # the glider's mark stays over its thermals

    calls.clear()
    draw(wid, None)
    assert not pi.sky_view.overview.failed
    shapes = [c for c in calls if c[0] in ("polygon", "loop")]
    rings = [c for c in shapes if c[0] == "loop" and c[2] == 2.0]
    discs = [c for c in shapes if c[0] == "polygon"]
    assert len(rings) + len(discs) // 2 == count  # a ring, or a disc on its rim
    psi = data["sim/flightmodel/position/psi"]
    # The camera is 20 km over the tops; the plane of the thermals under it.
    scale = dataref(xp, "view/thermals_px_per_km") / 1000.0
    depth = pi.sky_view.alt_m - pi.sky_view.overview.marks[2]
    assert scale == pytest.approx(1280.0 / math.tan(math.radians(30.0)) / depth)
    translate = next(c for c in calls if c[0] == "translate")
    assert translate[1:] == pytest.approx((1280.0, 720.0))  # the glider has not moved from the anchor
    assert ("rotate", 0.0, 0.0, psi) in calls and calls[-2:] == [("draw", 1), ("pop",)]

    calls.clear()
    draw(wid, None)  # nothing changed: the same drawing, not recorded again
    assert ("begin",) not in calls and ("draw", 1) in calls

    data["sim/flightmodel/position/latitude"] += 1000.0 / 111320.0  # 1 km north
    calls.clear()
    draw(wid, None)
    x, y = next(c for c in calls if c[0] == "translate")[1:]
    ex, ey = 1280.0 + scale * 1000.0 * math.sin(math.radians(psi)), 720.0 - scale * 1000.0 * math.cos(math.radians(psi))
    assert (x, y) == pytest.approx((ex, ey), abs=0.5)  # the anchor is now 1 km south of the glider

    dataref(xp, "markers_enabled", 0)
    overview_frame(pi, data)
    assert len(windows) == 1 and dataref(xp, "view/thermals_shown") == 0  # the mark stays
    dataref(xp, "markers_enabled", 1)
    overview_frame(pi, data)
    assert len(windows) == 2
    view(xp)  # the view off: both go
    assert windows == {}


def test_the_glider_mark_points_its_nose_up_inside_its_window(plugin):
    from xp_gliding.adapter.xpio import MARK_SIZE, glider_shapes  # needs the fake `xp`

    shapes = glider_shapes(2.0)
    points = [p for shape in shapes for p in shape]
    assert all(0 <= x <= MARK_SIZE and 0 <= y <= MARK_SIZE for x, y in points)
    nose = max(points, key=lambda p: p[1])
    assert nose[0] == pytest.approx(MARK_SIZE / 2)  # the highest point is the nose, on the axis


# --- X-Plane's sky, stage 2: the third kind of flight ---------------------------------------------

def cumulus_weather(data, base_msl=2500.0, cover=0.4, where="aircraft"):
    """A cumulus layer in X-Plane's weather at the aircraft, or in the pilot's setting ("region")."""
    if where == "aircraft":
        air(data)
        unused = [0.0, 0.0], [4876.8, 7315.2], [6096.0, 8534.4]
    else:  # X-Plane 12.4.4 keeps cumulus in the setting's layers not in use (seen 2026-12-03)
        unused = [2.0, 2.0], [6096.0, 9144.0], [6595.872, 9643.872]
    data[f"sim/weather/{where}/cloud_type"] = [2.0] + unused[0]
    data[f"sim/weather/{where}/cloud_coverage_percent"] = [cover, 0.0, 0.0]
    data[f"sim/weather/{where}/cloud_base_msl_m"] = [base_msl] + unused[1]
    data[f"sim/weather/{where}/cloud_tops_msl_m"] = [base_msl + 1000.0] + unused[2]


def test_xplanes_sky_reads_the_weather_and_lays_the_sky_out_in_it(plugin):
    pi, xp, data = plugin
    cumulus_weather(data)
    choose(xp, "Kind of flight", "X-Plane's sky, medium difficulty")
    assert pi.settings.xpsky_level == 2 and saved(pi)["xpsky_level"] == 2
    assert checked(xp, "Kind of flight") == ["X-Plane's sky, medium difficulty"]
    slow_frame(pi, data)
    inj = pi.injector
    assert inj.plan is not None and inj.plan.level == "medium"
    assert inj.weather.base_m == pytest.approx(2500.0 - 1116.0)  # X-Plane's cumulus base, not Espy's
    assert inj.field.config.sky.carrier_stretch == 2.0  # medium's width, not its profile's 1.5
    assert inj.field.config.zi_m == pytest.approx((2500.0 - 1116.0) / 0.75)
    assert inj.field.config.areas is not None  # medium: good and bad areas
    assert pi.settings.sky == "wide_carriers" and not pi.settings.areas_enabled  # the pilot's, kept
    # The pilot's rate (0.62 m/s, the guard's) gives the strength: clamped to the flyable least.
    assert inj.plan.wstar_for(inj.zi_m) == pytest.approx(1.5)
    assert status_line(xp).startswith("X-Plane's sky, medium")
    # The cores said are those a pilot meets, measured on the field: weaker than the plan's 1.4,
    # which had no sink around it and every thermal mature.
    assert pi.xpsky.core_ms is not None and 0.0 < pi.xpsky.core_ms < 1.4
    assert sky_lines(xp)[1] == f"Medium: thermals up to the base, cores near {pi.xpsky.core_ms:.1f} m/s"
    assert inj.field is not None and pi.xpsky.plan.startswith(
        "X-Plane's sky, medium: thermals up to the base, 1384 m above the ground")
    # None of our clouds.
    for _ in range(20):
        clouds_tick(pi, data)
    assert not any("cumulus" in xp.objects.get(inst[0], "") for inst in xp.instances.values())
    assert not pi.clouds.holding and pi.clouds.catalog is None
    for menu, title in (("XP-Gliding", "Day"), ("Thermals", "Sky"), ("Thermals", "Strength of the day (w*)"),
                        ("Thermals", "Depth of the thermal layer (zi)")):
        assert greyed(xp, menu, title)  # X-Plane's sky sets them
    choose(xp, "Kind of flight", "Normal flight")
    slow_frame(pi, data)
    assert pi.injector.plan is None and pi.injector.field.config.sky is sky_named("wide_carriers")
    assert not greyed(xp, "XP-Gliding", "Day") and not greyed(xp, "Thermals", "Sky")


def test_xplanes_sky_on_a_blue_day_takes_espys_base_and_without_a_rate_the_level(plugin):
    pi, xp, data = plugin
    air(data)
    data["sim/weather/region/thermal_rate_ms"] = 0.0
    dataref(xp, "xpsky_level", 1)  # low, as the test pilot sets it
    slow_frame(pi, data)
    inj = pi.injector
    assert inj.plan.level == "low" and inj.plan.base_msl_m is None
    assert inj.weather.base_m is not None and inj.field.config.sky.carrier_stretch == 2.5
    assert inj.plan.wstar_for(inj.zi_m) > 3.0  # low, chosen with no rate


def test_xplanes_sky_in_the_morning_keeps_the_depth_and_cycles_the_strength(plugin):
    # 10:00 local at Hobbs, when our own sky is under half its afternoon's depth: X-Plane draws
    # its cumulus at their base, so the thermals reach it; only the strength is the morning's.
    pi, xp, data = plugin
    data["sim/time/zulu_time_sec"], data["sim/time/local_time_sec"] = 61200.0, 36000.0
    cumulus_weather(data)
    dataref(xp, "xpsky_level", 2)
    slow_frame(pi, data)
    inj = pi.injector
    zi = (2500.0 - 1116.0) / 0.75
    assert inj.plan is not None and not inj.field.config.depth_cycle
    assert dataref(xp, "day/depth_share") == 1.0
    assert inj.zi_now_m == pytest.approx(zi) and dataref(xp, "day/zi_now_m") == pytest.approx(zi)
    assert all(th.depth == 1.0 for th in inj.field.thermals())
    assert 0.0 < inj.day_share < 0.9  # the morning's strength
    assert status_line(xp).endswith(f"zi {zi:.0f} m")
    hud_samples(pi, xp, data, count=3)
    assert pi.hud.zi_m == pytest.approx(zi)
    # Back to a normal flight, the same morning: its depth is the morning's again.
    dataref(xp, "xpsky_level", 0)
    slow_frame(pi, data)
    assert inj.plan is None and inj.field.config.depth_cycle and inj.depth_share < 0.7


def test_a_cumulus_base_lower_than_the_engine_flies_is_said(plugin):
    pi, xp, data = plugin
    cumulus_weather(data, base_msl=1116.0 + 600.0)
    dataref(xp, "xpsky_level", 2)
    slow_frame(pi, data)
    assert pi.injector.weather.base_m == pytest.approx(1000.0)
    assert "X-Plane's base 600 m: the thermals fly 1000-3500 m above the ground only" in pi.xpsky.plan
    assert sky_lines(xp)[1].startswith("Medium: thermals up to 1000 m (base 600 m), cores near ")


def test_a_second_reading_a_few_metres_off_the_base_kept_is_not_news(plugin):
    # Seen in Namibia, 2026-12-02: base kept 1185 m, read again 1183 m (the ground under the glider
    # 2 m higher), and the menu said the thermals were held to 1000-3500 m.
    pi, xp, data = plugin
    cumulus_weather(data)
    dataref(xp, "xpsky_level", 2)
    slow_frame(pi, data)
    data["sim/flightmodel/position/y_agl"] -= 2.0
    pi.injector.weather.next_s = 0.0  # the second reading due
    slow_frame(pi, data)
    assert pi.injector.weather.reads == 2
    assert "X-Plane's base" not in pi.xpsky.plan
    line = sky_lines(xp)[1]
    assert line.startswith("Medium: thermals up to the base, cores near ") and len(line) <= 80


def test_xplanes_sky_does_not_put_the_glider_near_a_cloud_of_ours(plugin):
    pi, xp, data = plugin
    cumulus_weather(data)
    dataref(xp, "xpsky_level", 3)
    slow_frame(pi, data)
    assert "X-Plane's" in pi.put_near_cloud()


def test_config_with_both_kinds_flies_xplanes_sky(with_hotspots):
    pi, xp, data = with_hotspots
    cumulus_weather(data)
    pi.settings.update({"hotspots": "hobbs.csv", "xpsky_level": 1})
    pi.use_hotspots()
    slow_frame(pi, data)
    assert pi.injector.hotspots is None and pi.injector.plan is not None
    assert checked(xp, "Kind of flight") == ["X-Plane's sky, low difficulty"]


# --- X-Plane's sky, stage 4: X-Plane's cloud map (RADR) in the plugin, with a fake socket ---------

STOP_RADR = b"RADR\x000\x00"


class RadrSocket:
    """A non-blocking UDP socket that hands out queued datagrams from X-Plane."""

    def __init__(self, packets=()):
        self.queue = list(packets)
        self.sent = []
        self.closed = False

    def setblocking(self, flag):
        pass

    def setsockopt(self, *args):
        pass

    def bind(self, addr):
        pass

    def sendto(self, data, addr):
        self.sent.append(data)

    def recvfrom(self, n):
        if not self.queue or (self.sent and self.sent[-1] == STOP_RADR):
            raise BlockingIOError()
        data = self.queue.pop(0)
        self.queue.append(data)  # X-Plane walks the lattice over and over while asked
        return data, ("127.0.0.1", 49001)  # from its port's neighbour, as X-Plane 12.4.4 does

    def close(self):
        self.closed = True


def radr_points(share_at=lambda i, j: 0.5 if abs(i) <= 1 and abs(j) <= 1 else 0.0,
                lat0=32.6875, lon0=-103.217, n=54):
    """RADR's lattice around the aircraft, 1856 m both ways: (lon, lat, share) of each point."""
    dlon = (1.0 / 60.0) / math.cos(math.radians(lat0))
    return [(lon0 + j * dlon, lat0 + i / 60.0, share_at(i, j)) for i in range(-n, n + 1) for j in range(-n, n + 1)]


def radr_packets(points):
    return [b"RADR\x00" + b"".join(struct.pack("<6f", lon, lat, 2750.0, 3250.0, share, 0.0)
                                   for lon, lat, share in points[k:k + 100])
            for k in range(0, len(points), 100)]


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def cloud_map(plugin, monkeypatch):
    """The plugin in X-Plane's sky, medium, under a cumulus layer; X-Plane's RADR a fake socket
    (`sockets`, one per sweep, made from `points`), its cloud at a point `cloud` (or None), and
    the plugin's clock `clock`."""
    pi, xp, data = plugin
    env = types.SimpleNamespace(pi=pi, xp=xp, data=data, sockets=[], points=radr_points(), cloud=0.5,
                                asked=[], clock=Clock())
    mod = sys.modules["xp_gliding.adapter.plugin"]
    monkeypatch.setattr(mod, "time", types.SimpleNamespace(monotonic=env.clock, perf_counter=time.perf_counter))

    def make_socket():
        sock = RadrSocket(radr_packets(env.points))
        env.sockets.append(sock)
        return sock

    def weather_at(lat, lon, alt):
        env.asked.append((lat, lon, alt))
        return None if env.cloud is None else types.SimpleNamespace(precip_rate_alt=env.cloud)

    pi.radar._sock_factory = make_socket
    xp.getWeatherAtLocation = weather_at
    cumulus_weather(data)
    cumulus_weather(data, where="region")  # the pilot's setting, reached
    choose(xp, "Kind of flight", "X-Plane's sky, medium difficulty")
    return env


def tick(env, seconds=0.25, slow=False, settle=True):
    env.clock.t += seconds
    env.data["sim/time/zulu_time_sec"] += seconds
    env.data["sim/time/local_time_sec"] += seconds
    if slow:
        env.pi.next_slow = 0.0
    frame(env.pi, env.data, settle)


def until(env, done, limit=400, **kw):
    for _ in range(limit):
        if done():
            return True
        tick(env, **kw)
    return done()


def map_in_use(env):
    """From the first reading of the weather to the map in use and its sky loaded."""
    tick(env, slow=True)  # the reading asks for a sweep
    assert env.sockets and env.sockets[0].sent[0] == b"RADR\x00100\x00"
    assert until(env, lambda: env.pi.injector.spots is not None)
    tick(env, slow=True)  # its sky
    return env.pi.injector.spots


def test_a_sweep_gives_a_map_whose_thermals_are_placed_a_few_a_frame_before_it_is_used(cloud_map):
    env = cloud_map
    pi = env.pi
    tick(env, slow=True)
    sock = env.sockets[0]
    assert until(env, lambda: pi.pending_map is not None or pi.injector.spots is not None)
    assert sock.closed and sock.sent[-1] == STOP_RADR  # read, then X-Plane told to stop
    assert pi.xpsky.map_sweeps == 1 and pi.xpsky.map_us > 0.0
    assert 0.9 * len(env.points) < pi.xpsky.map_points < len(env.points)  # the box's, kept as they came
    pending = pi.pending_map
    assert pending is not None and pending.queued > 0 and pi.injector.spots is None
    per_frame = []
    while pi.pending_map is not None:
        before = len(env.asked)
        tick(env)
        per_frame.append(len(env.asked) - before)
    assert max(per_frame) <= sys.modules["xp_gliding.adapter.plugin"].PROBES_PER_FRAME + 5  # whole births of six points
    assert len(per_frame) > 2
    spots = pi.injector.spots
    assert spots is pending and spots.cells == 9 and pi.xpsky.spots == len(spots)
    tick(env, slow=True)
    field = pi.injector.field
    assert field.spots is spots
    assert any(key[0] == SPOT_KEY for key in field._tiles)
    assert spots.calls_loading == 0  # every place asked ahead: loading asked X-Plane nothing
    assert pi.status.frame_us_max > 0.0 and pi.status.slow_us_max > 0.0
    assert not pi.failed


def test_a_sweeps_map_is_made_a_part_a_frame(cloud_map, monkeypatch):
    """Audit (2026-12-01, finding 6): a map made from its sweep in one frame took 15-30 ms."""
    env = cloud_map
    pi = env.pi
    monkeypatch.setattr(sys.modules["xp_gliding.adapter.plugin"], "MAP_BUILD_BUDGET_S", 0.0)
    tick(env, slow=True)
    assert until(env, lambda: pi.map_build is not None)
    assert pi.xpsky.map_sweeps == 1 and pi.pending_map is None and not pi.radar.busy
    frames = 0
    while pi.map_build is not None:
        assert pi.pending_map is None and pi.injector.spots is None
        tick(env)
        frames += 1
    assert frames == math.ceil(pi.xpsky.map_points / sys.modules["xp_gliding.engine.cloudmap"].BUILD_POINTS)
    assert pi.pending_map is not None and pi.pending_map.cells == 9 and pi.xpsky.map_us > 0.0
    pi.forget_cloud_map()  # a new flight: a map being made is dropped too
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: pi.map_build is not None)
    pi.forget_cloud_map()
    assert pi.map_build is None and pi.pending_map is None
    assert not pi.failed


def test_a_point_not_a_number_in_a_sweep_leaves_the_flight_loop_running(cloud_map):
    """Audit (2026-12-01): a NaN latitude stopped the flight loop with RADR still sending."""
    env = cloud_map
    env.points = [(-103.217, math.nan, 0.5)] + env.points
    spots = map_in_use(env)
    assert not env.pi.failed and spots.cells == 9
    assert env.pi.radar.dropped >= 1  # each time X-Plane sends it again


def test_an_error_in_the_flight_loop_during_a_sweep_stops_x_plane_sending(cloud_map, monkeypatch):
    env = cloud_map
    pi = env.pi
    tick(env, slow=True)
    sock = env.sockets[0]
    tick(env)
    assert pi.radar.busy

    def broken(s, out):
        raise RuntimeError("anything")

    monkeypatch.setattr(pi.injector, "step", broken)
    env.clock.t += 0.25
    assert pi.flight_loop(0.016, 0.016, 0, None) == 0
    assert pi.failed and not pi.radar.busy
    assert sock.closed and sock.sent[-1] == STOP_RADR


@pytest.mark.parametrize("message", ["MSG_AIRPORT_LOADED", "MSG_PLANE_LOADED"])
def test_a_new_flight_stops_the_sweep_and_forgets_the_map(cloud_map, message):
    env = cloud_map
    pi, xp = env.pi, env.xp
    map_in_use(env)
    pi.XPluginReceiveMessage(0, getattr(xp, message), 0)
    assert pi.injector.spots is None and pi.pending_map is None and pi.xpsky.spots == 0
    # And one under way.
    tick(env, slow=True)
    sock = env.sockets[-1]
    assert pi.radar.busy
    pi.XPluginReceiveMessage(0, getattr(xp, message), 0)
    assert not pi.radar.busy and sock.closed and sock.sent[-1] == STOP_RADR


def test_the_plugins_own_move_near_a_cloud_keeps_the_map(cloud_map):
    env = cloud_map
    pi, xp = env.pi, env.xp
    spots = map_in_use(env)
    pi.placing, pi.placed_at = True, env.clock.t
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert pi.injector.spots is spots


def test_enabled_unticked_stops_the_sweep_at_once_and_ticked_asks_again(cloud_map):
    env = cloud_map
    pi, xp = env.pi, env.xp
    tick(env, slow=True)
    sock = env.sockets[0]
    assert pi.radar.busy
    dataref(xp, "enabled", 0)
    assert not pi.radar.busy and sock.closed and sock.sent[-1] == STOP_RADR
    for _ in range(5):
        tick(env, slow=True)
    assert len(env.sockets) == 1  # nothing asked while off
    dataref(xp, "enabled", 1)
    tick(env, slow=True)
    assert len(env.sockets) == 2 and pi.radar.busy


def test_with_thermals_unticked_x_planes_clouds_are_not_read(cloud_map):
    """Astra's review of 2.9: in X-Plane's sky with Thermals unticked and the wave on, the first
    reading of the weather swept RADR, made a map and asked X-Plane's cloud at 750 points, all to
    place thermals nobody flew. Now none of it while unticked; ticked, the reading's sweep follows."""
    env = cloud_map
    pi, xp = env.pi, env.xp
    dataref(xp, "thermals_enabled", 0)
    dataref(xp, "wave_ms", 3.0)
    for _ in range(8):
        tick(env, slow=True)
    for _ in range(40):
        tick(env)
    assert env.sockets == [] and env.asked == [] and not pi.radar.busy
    assert pi.injector.spots is None and pi.pending_map is None and pi.map_build is None
    dataref(xp, "thermals_enabled", 1)
    tick(env, slow=True)
    assert len(env.sockets) == 1 and pi.radar.busy
    assert until(env, lambda: pi.injector.spots is not None)
    assert env.asked  # its thermals placed


def test_thermals_unticked_in_a_sweep_stop_it_and_ticked_again_ask_again(cloud_map):
    env = cloud_map
    pi, xp = env.pi, env.xp
    tick(env, slow=True)
    sock = env.sockets[0]
    assert pi.radar.busy
    dataref(xp, "thermals_enabled", 0)
    assert not pi.radar.busy and sock.closed and sock.sent[-1] == STOP_RADR
    asked = len(env.asked)
    for _ in range(5):
        tick(env, slow=True)
    assert len(env.sockets) == 1 and len(env.asked) == asked
    dataref(xp, "thermals_enabled", 1)
    tick(env, slow=True)
    assert len(env.sockets) == 2 and pi.radar.busy
    assert until(env, lambda: pi.injector.spots is not None)


def test_thermals_unticked_with_a_map_in_use_ask_nothing_until_ticked(cloud_map):
    """The map in use stays (its clouds are where they were); nothing more asked of it while off."""
    env = cloud_map
    pi, xp = env.pi, env.xp
    spots = map_in_use(env)
    dataref(xp, "thermals_enabled", 0)
    asked, sweeps = len(env.asked), len(env.sockets)
    env.clock.t += 3600.0  # long past any sweep again in wind
    for _ in range(10):
        tick(env, slow=True)
    assert len(env.asked) == asked and len(env.sockets) == sweeps and pi.injector.spots is spots
    dataref(xp, "thermals_enabled", 1)
    tick(env, slow=True)
    assert not pi.failed


def test_thermals_unticked_ask_nothing_at_the_next_slot_and_ticked_ask_a_few_a_frame(cloud_map):
    """An outside review of 2.9.1: with a map in use and Thermals unticked, the field still loaded the
    next half-hour slot ahead, the map's thermals with it, and asked X-Plane's cloud at 360 places
    two minutes before it (1110 asked against 750). Steps of 60 s move both clocks without a jump.
    Held now; ticked again, the places come a few a frame first, then the map's thermals load,
    asking nothing; the field the wave needs is there all along."""
    from xp_gliding.adapter.plugin import PROBES_PER_FRAME
    from xp_gliding.engine.cloudmap import TRIES
    env = cloud_map
    pi, xp = env.pi, env.xp
    spots = map_in_use(env)
    assert pi.spot_test(pi.injector.field) is not None
    dataref(xp, "wave_ms", 3.0)
    dataref(xp, "thermals_enabled", 0)
    asked = len(env.asked)
    for _ in range(28):
        tick(env, seconds=60, settle=False)
        assert pi.injector.field is not None and pi.status.active == 1
    for _ in range(60):
        tick(env, seconds=1 / 60, settle=False)
    assert pi.injector.spots is spots and not pi.failed
    assert len(env.asked) == asked and spots.calls_loading == 0
    assert pi.spot_test(pi.injector.field) is None  # none of the map's thermals loaded
    dataref(xp, "thermals_enabled", 1)
    per_frame = []
    for _ in range(600):
        before = len(env.asked)
        tick(env, seconds=1 / 60, settle=False)
        per_frame.append(len(env.asked) - before)
        assert pi.injector.field is not None and pi.status.active == 1
        if pi.spot_test(pi.injector.field) is not None:
            break
    assert pi.spot_test(pi.injector.field) is not None  # the map's thermals are back
    for _ in range(240):  # on past the half hour, with its slot's places asked as it comes
        before = len(env.asked)
        tick(env, seconds=1.0, settle=False)
        per_frame.append(len(env.asked) - before)
    assert sum(per_frame) > 0 and max(per_frame) < PROBES_PER_FRAME + TRIES  # a few a frame
    assert spots.calls_loading == 0  # all asked first: loading them asked nothing
    assert pi.spot_test(pi.injector.field) is not None and not pi.failed


def test_thermals_unticked_ask_nothing_flying_on_into_new_ground(cloud_map):
    """The same, 12 km north in 40 minutes (wave flying is slow over the ground): past a half hour and
    onto ground whose thermals were never loaded, still in the map's reach, nothing asked of X-Plane
    and no sweep (2.9.1 asked at 360 places); ticked, no error."""
    env = cloud_map
    pi, xp, data = env.pi, env.xp, env.data
    spots = map_in_use(env)
    dataref(xp, "thermals_enabled", 0)
    asked, sweeps = len(env.asked), len(env.sockets)
    for _ in range(40):
        data["sim/flightmodel/position/latitude"] += 60.0 * 5.0 / 111320.0
        tick(env, seconds=60, settle=False)
    assert not pi.injector.jumped and pi.injector.spots is spots
    assert len(env.asked) == asked and len(env.sockets) == sweeps and not pi.failed
    assert pi.injector.field is not None
    dataref(xp, "thermals_enabled", 1)
    for _ in range(120):
        tick(env, seconds=1 / 60, settle=False)
    assert not pi.failed and spots.calls_loading == 0


def test_a_new_sky_with_thermals_unticked_holds_the_maps_thermals_too(cloud_map):
    """A sky that changes while Thermals is unticked (another seed) loads its field over frames: its
    map thermals held as well, so building it asks nothing."""
    env = cloud_map
    pi, xp = env.pi, env.xp
    spots = map_in_use(env)
    dataref(xp, "thermals_enabled", 0)
    tick(env, slow=True)
    asked, builds = len(env.asked), pi.injector.builds
    pi.settings.seed += 1
    tick(env, slow=True)  # the new sky's field queued
    for _ in range(600):
        tick(env, seconds=1 / 60, settle=False)
    assert pi.injector.builds > builds and not pi.injector.building
    assert pi.injector.field.spots is spots and pi.injector.field.spots_held
    assert len(env.asked) == asked and not pi.failed


def test_disabling_the_plugin_stops_x_plane_sending_first(cloud_map):
    env = cloud_map
    pi, xp = env.pi, env.xp
    tick(env, slow=True)
    sock = env.sockets[0]
    schedule = xp.scheduleFlightLoop

    def broken(*args):
        raise RuntimeError("SDK")

    xp.scheduleFlightLoop = broken
    with pytest.raises(RuntimeError):
        pi.XPluginDisable()
    assert sock.closed and sock.sent[-1] == STOP_RADR
    xp.scheduleFlightLoop = schedule


def test_a_sweep_that_covers_too_little_is_no_map_and_another_is_asked_later(cloud_map, capsys):
    """Audit: a truncated datagram became a map of one point that left out the field's carriers."""
    env = cloud_map
    pi = env.pi
    env.points = radr_points(n=20)  # 1681 points: enough to end, a seventh of the box
    tick(env, slow=True)
    assert until(env, lambda: not pi.radar.busy)
    assert pi.pending_map is None and pi.injector.spots is None and pi.xpsky.map_sweeps == 0
    assert pi.next_sweep_s == pytest.approx(env.clock.t + sys.modules["xp_gliding.adapter.plugin"].SWEEP_RETRY_S, abs=1.0)
    assert "too little" in capsys.readouterr().out
    # The next, whole, gives the map; one that fails after it keeps it.
    env.points = radr_points()
    env.clock.t = pi.next_sweep_s
    spots = map_in_use(env)
    assert spots is not None
    env.points = radr_points(n=20)
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: not pi.radar.busy)
    assert pi.injector.spots is spots and pi.next_sweep_s is not None


def test_the_same_clouds_again_keep_the_sky(cloud_map):
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: not pi.radar.busy)
    assert pi.injector.spots is spots and pi.pending_map is None and pi.xpsky.map_sweeps == 2


def test_other_clouds_take_over_the_places_found_for_the_spots_kept(cloud_map):
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    places = dict(spots._resolved)
    env.points = radr_points(lambda i, j: 0.5 if abs(i) <= 1 and abs(j) <= 3 else 0.0)  # wider
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: pi.injector.spots is not spots)
    new = pi.injector.spots
    assert new.cells == 21
    # The births both maps place are placed the same; the new one's from the moment it came in use
    # only: before, they are the old map's (Gemini's audit, 2026-12-03).
    common = places.keys() & new._resolved.keys()
    assert common and all(new._resolved[key] == places[key] for key in common)


def test_a_later_map_asks_only_for_the_births_from_when_it_is_made(cloud_map):
    """Gemini's audit, 2026-12-03: a map after the first asked X-Plane where the births of its slot
    before now were, and dropped them as it came in use: in wind half the places it asked first."""
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    env.points = radr_points(lambda i, j: 0.5 if abs(i) <= 1 and abs(j) <= 3 else 0.0)
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: pi.pending_map is not None, settle=False)
    pending = pi.pending_map
    assert pending.t_from is not None and pending.queued
    c = pi.injector.field.config
    for key, config, index, chunk, k in pending._queue:
        births = {n: birth for n, birth, _ in pending.cycle_of(config, index, chunk)}
        assert births[k] >= pending.t_from
    pi.stop_radar()


def test_a_new_maps_sky_loads_a_little_a_frame_while_the_old_one_flies_on(cloud_map):
    """Audit (2026-12-01, finding 6): a new map's field, loaded in one frame, was a hitch of 0.1 s."""
    env = cloud_map
    pi = env.pi
    inj = pi.injector
    spots = map_in_use(env)
    old = inj.field
    assert old.spots is spots and inj.builds == 1  # the first map's sky came over frames too
    env.points = radr_points(lambda i, j: 0.5 if abs(i) <= 1 and abs(j) <= 3 else 0.0)  # wider
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: inj.spots is not spots, settle=False)
    new = inj.spots
    tick(env, slow=True, settle=False)  # its sky begins to load
    assert inj.field is old and inj.building and inj.pending.spots is new
    frames = 0
    while inj.field is old:
        tick(env, settle=False)
        frames += 1
        assert pi.status.active == 1 and dataref(env.xp, "active") == 1  # lift all along
    assert frames > 3 and inj.field.spots is new and inj.pending is None and inj.builds == 2
    assert dataref(env.xp, "field_builds") == 2
    assert inj.frame is inj.field.frame
    for _ in range(100):
        tick(env, settle=False)
    assert all(th.floor_m is not None for th in inj.field.thermals())  # those near as it came in use
    assert not pi.failed


def test_a_new_sweep_is_asked_for_near_the_maps_edge(cloud_map):
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    count = len(env.sockets)
    state = types.SimpleNamespace(lat=pi.state.lat + 0.3, lon=pi.state.lon)  # 33 km: inside
    pi.want_sweep(state, env.clock.t)
    assert len(env.sockets) == count
    state.lat = pi.state.lat + 0.5  # 56 km
    pi.want_sweep(state, env.clock.t)
    assert len(env.sockets) == count + 1 and pi.radar.busy
    pi.stop_radar()


def test_x_planes_weather_unavailable_places_a_thermal_as_without_it(cloud_map):
    """Audit: None from the SDK became -1 and left every spot without thermals."""
    env = cloud_map
    env.cloud = None
    spots = map_in_use(env)
    field = env.pi.injector.field
    assert spots.calls > 0
    assert any(ts for key, ts in field._tiles.items() if key[0] == SPOT_KEY)


def test_x_planes_receive_port_comes_from_the_settings():
    from xp_gliding.adapter.config import Settings
    s = Settings()
    assert s.xplane_udp_port == 49000
    s.update({"xplane_udp_port": 49005})
    assert s.xplane_udp_port == 49005
    s.update({"xplane_udp_port": 700000})
    assert s.xplane_udp_port == 65535


def test_no_cloud_in_the_box_is_a_map_too_and_again_keeps_the_sky(cloud_map):
    """X-Plane draws none near: the field's carriers stay out there, and a second such map is the same."""
    env = cloud_map
    pi = env.pi
    env.points = radr_points(lambda i, j: 0.0)
    spots = map_in_use(env)
    assert len(spots) == 0 and pi.injector.field.spots is spots
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: not pi.radar.busy)
    assert pi.injector.spots is spots and pi.pending_map is None


def test_in_wind_the_map_drifts_with_x_planes_clouds_and_is_read_again_every_few_minutes(cloud_map):
    """15 kt from the west at every height: X-Plane's clouds drift east at 1.75 times it (E8)."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    plugin_mod = sys.modules["xp_gliding.adapter.plugin"]
    e, n = pi.cloud_wind
    assert e == pytest.approx(1.75 * 15.0 * 0.514444, rel=1e-3) and n == pytest.approx(0.0, abs=1e-9)
    la, lo = pi.state.lat, pi.state.lon
    lat0, lon0 = spots.drift.to_ground(la, lo)
    for _ in range(40):
        tick(env, seconds=0.5)
    lat1, lon1 = spots.drift.to_ground(la, lo)
    east_m = (lon1 - lon0) * 111320.0 * math.cos(math.radians(la))
    assert east_m == pytest.approx(e * 20.0, rel=0.05) and abs(lat1 - lat0) < 1e-6
    count = len(env.sockets)
    env.clock.t += plugin_mod.SWEEP_IN_WIND_S
    tick(env, slow=True)
    assert len(env.sockets) == count + 1  # read again: the clouds have moved and changed
    pi.stop_radar()


def test_in_wind_a_new_map_hands_the_thermals_alive_over(cloud_map):
    env = cloud_map
    pi = env.pi
    first = map_in_use(env)
    field = pi.injector.field
    t = pi.state.sky_t_s
    alive = {id(th): th for key, ts in field._tiles.items() if key[0] == SPOT_KEY for th in ts
             if th.birth <= t < th.death}
    assert alive
    env.clock.t += sys.modules["xp_gliding.adapter.plugin"].SWEEP_IN_WIND_S
    env.points = radr_points(lambda i, j: 0.5 if abs(i) <= 1 and abs(j - 2) <= 1 else 0.0)  # two cells east
    tick(env, slow=True)
    assert until(env, lambda: pi.injector.spots is not first)
    later = pi.injector.spots
    assert later.t_from is not None
    assert until(env, lambda: pi.injector.field is not field, slow=True)
    now = pi.state.sky_t_s
    kept = {id(th) for th in pi.injector.field._tiles.get(INHERIT_KEY, ())}
    assert kept and kept == {i for i, th in alive.items() if th.death > now and th.birth < later.t_from}


# Gemini's second audit of X-Plane's sky (2026-12-02).

def test_a_sweep_settles_only_once_it_holds_the_share_of_its_box_a_map_needs(cloud_map):
    env = cloud_map
    pi = env.pi
    mod = sys.modules["xp_gliding.adapter.plugin"]
    tick(env, slow=True)
    assert pi.radar.busy
    assert pi.radar._want == math.ceil(mod.CLOUD_MAP_COVER_MIN * mod.box_points(pi.sweep_box))
    assert 9000 < pi.radar._want < 9500  # about 0.8 of 11 600 points
    pi.stop_radar()


def test_asked_ahead_in_a_slots_second_half_keeps_the_slot_before(cloud_map):
    """A time's keys are its slot's and the one before's: asked only half a slot ahead, the second
    half of a slot lost the slot before, whose thermals still live, and loading them asked X-Plane."""
    from xp_gliding.engine.field import hotspot_keys
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    inj = pi.injector
    c = inj.field.config
    slot = math.floor(pi.state.sky_t_s / c.slot_s)
    for part in (0.25, 0.75):
        state = types.SimpleNamespace(lat=pi.state.lat, lon=pi.state.lon, sky_t_s=(slot + part) * c.slot_s)
        pi.ahead_keys = set()
        pi.ask_ahead(state)
        lat, lon = inj.drift.to_air(state.lat, state.lon)
        now = hotspot_keys(spots, c, c.range_m, state.sky_t_s, lat, lon, inj.drift.to_ground_at, SPOT_KEY)
        assert now and now <= pi.ahead_keys
        assert any(key[2] == slot - 1 for key in pi.ahead_keys)


@pytest.mark.parametrize("jump", ["map", "clock"])
def test_a_jump_forgets_the_cloud_map_before_loading_anything_of_it(cloud_map, jump):
    """The old map's thermals were loaded, and X-Plane asked where they are, at the new place or
    time, in the slow update just before it was forgotten."""
    env = cloud_map
    pi, data = env.pi, env.data
    map_in_use(env)
    assert pi.injector.field.spots is not None
    count = len(env.sockets)
    if jump == "map":
        data["sim/flightmodel/position/longitude"] += 0.08  # 7.5 km: its clouds within reach
    else:
        data["sim/time/zulu_time_sec"] += 3 * 3600.0
    asked = len(env.asked)
    tick(env, slow=True)
    assert len(env.asked) == asked  # nothing asked of the old map
    assert pi.injector.spots is None and pi.injector.field.spots is None
    tick(env, slow=True)  # its weather read again, and its clouds
    assert len(env.sockets) == count + 1 and pi.radar.busy
    assert not pi.failed
    pi.stop_radar()


def test_a_thin_cumulus_layer_is_asked_inside_it(plugin):
    mod = sys.modules["xp_gliding.adapter.plugin"]

    def layer(base, top):
        return types.SimpleNamespace(base_m=base, top_m=top)

    assert mod.probe_height_m(layer(2500.0, 3500.0)) == 2500.0 + mod.CLOUD_PROBE_ABOVE_BASE_M
    assert mod.probe_height_m(layer(2500.0, 2560.0)) == 2530.0  # halfway up, under its top


def test_a_thin_layers_map_is_probed_inside_it(cloud_map):
    env = cloud_map
    env.data["sim/weather/aircraft/cloud_tops_msl_m"] = [2560.0, 6096.0, 8534.4]
    spots = map_in_use(env)
    assert spots.probe_m == pytest.approx(2530.0)
    assert all(alt == pytest.approx(2530.0) for _, _, alt in env.asked)


def pilot_sets_cumulus(env, base_msl):
    """The pilot moves the cumulus layer's base in X-Plane's weather: the region's setting, and
    the weather at the aircraft that follows it."""
    cumulus_weather(env.data, base_msl=base_msl, where="region")
    cumulus_weather(env.data, base_msl=base_msl)


def weather_looked_at(env, times=1):
    """Past `weather_changed`'s next look at the pilot's weather, `times` over."""
    period = sys.modules["xp_gliding.adapter.plugin"].WEATHER_KEY_PERIOD_S
    for _ in range(times):
        tick(env, seconds=period + 0.5, slow=True)


def test_a_weather_changed_in_flight_is_read_again_and_makes_a_new_sky(cloud_map, capsys):
    """Juan Luis, 2026-12-02: the pilot changing X-Plane's weather in flight gets a sky for it,
    as a new flight does, not the old weather's thermals until he starts one."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    weather = pi.injector.weather
    assert weather.reads == 1 and weather.base_m == pytest.approx(2500.0 - 1116.0)
    sweeps = len(env.sockets)
    capsys.readouterr()
    pilot_sets_cumulus(env, 3000.0)
    weather_looked_at(env)
    assert "the pilot changed X-Plane's weather (source 2 to 2); read again once it reaches the aircraft" in capsys.readouterr().out
    assert pi.injector.spots is spots  # never at the look that sees the change
    weather_looked_at(env)
    assert "X-Plane's weather reached the aircraft after 6 s; read again, a new sky" in capsys.readouterr().out
    assert pi.injector.spots is None and pi.pending_map is None  # the old weather's clouds forgotten
    tick(env)  # read at the next frame
    assert weather.reads == 1 and weather.base_m == pytest.approx(3000.0 - 1116.0)
    assert "(reading 1)" in capsys.readouterr().out
    assert len(env.sockets) == sweeps + 1  # its clouds asked of X-Plane
    assert until(env, lambda: pi.injector.spots is not None)
    tick(env, slow=True)
    assert pi.injector.spots is not spots and pi.injector.field.spots is pi.injector.spots
    assert pi.injector.field.config.zi_m == pytest.approx((3000.0 - 1116.0) / 0.75)
    assert not pi.failed


def test_the_same_weather_keeps_the_sky_and_its_two_readings(cloud_map, capsys):
    """Looked at every few seconds, the weather unchanged changes nothing; nor does the guard's
    write of 0 to the pilot's thermal rate, which is not part of what is compared."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    assert env.data["sim/weather/region/thermal_rate_ms"] == 0.0  # the guard's, under our thermals
    sweeps = len(env.sockets)
    weather_looked_at(env, times=4)
    assert "the pilot changed" not in capsys.readouterr().out
    assert pi.injector.spots is spots and pi.injector.weather.reads == 1
    assert len(env.sockets) == sweeps


def test_real_weather_changing_by_itself_is_not_the_pilots_change(cloud_map, capsys):
    """X-Plane's own real-weather updates, the source real before and after, are followed, not
    acted on: the base stays as its two readings left it."""
    env = cloud_map
    pi = env.pi
    env.data["sim/weather/region/weather_source"] = 1
    spots = map_in_use(env)
    pilot_sets_cumulus(env, 3000.0)
    weather_looked_at(env, times=2)
    assert "the pilot changed" not in capsys.readouterr().out
    assert pi.injector.spots is spots and pi.injector.weather.reads == 1
    assert pi.sky_key[1] == pi.io.weather_key()[1]  # followed: switching it off now compares with this


def real_blue_sky_read_twice(env):
    """X-Plane's sky on real weather with no cumulus at the aircraft, past its two readings."""
    pi, data = env.pi, env.data
    data["sim/weather/region/weather_source"] = 1
    for where in ("aircraft", "region"):
        cumulus_weather(data, cover=0.0, where=where)
    tick(env, slow=True)
    assert until(env, lambda: pi.injector.weather.reads >= 2, seconds=5.5, slow=True)
    assert pi.injector.plan.day.blue and not env.sockets


def test_cumulus_that_comes_with_real_weather_after_its_readings_makes_a_new_sky(cloud_map, capsys):
    """Real weather's own updates are not acted on, so a blue sky stayed blue all flight under the
    cumulus that came later, and X-Plane's clouds were never asked for (ChatGPT's review,
    2026-12-05). Once every look has seen the layer for `CUMULUS_TURN_S`, the weather is read again."""
    env = cloud_map
    pi = env.pi
    real_blue_sky_read_twice(env)
    hold = sys.modules["xp_gliding.adapter.plugin"].CUMULUS_TURN_S
    for where in ("aircraft", "region"):
        cumulus_weather(env.data, where=where)
    capsys.readouterr()
    weather_looked_at(env, times=int(hold // 5.5))
    assert pi.injector.plan.day.blue and not env.sockets  # not yet
    weather_looked_at(env, times=2)
    assert "a cumulus layer came to the aircraft" in capsys.readouterr().out
    tick(env)  # read at the next frame
    assert not pi.injector.plan.day.blue and pi.injector.weather.reads == 1
    assert len(env.sockets) == 1 and pi.radar.busy  # X-Plane's clouds asked for
    pi.stop_radar()


def test_bad_looks_at_the_cloud_layers_start_the_cumulus_wait_again(cloud_map, capsys):
    """A look whose layers have a problem tells nothing: the wait starts again after it, not from
    the look before. Past `CUMULUS_TURN_S` of bad looks, the first good one made a new sky at once
    (ChatGPT's review, 2026-12-05)."""
    env = cloud_map
    pi = env.pi
    real_blue_sky_read_twice(env)
    hold = sys.modules["xp_gliding.adapter.plugin"].CUMULUS_TURN_S
    for where in ("aircraft", "region"):
        cumulus_weather(env.data, where=where)
    weather_looked_at(env)  # the wait starts
    env.data["sim/weather/aircraft/cloud_coverage_percent"] = [float("nan"), 0.0, 0.0]
    weather_looked_at(env, times=int(hold // 5.5) + 2)
    cumulus_weather(env.data)
    capsys.readouterr()
    weather_looked_at(env)
    assert "a cumulus layer" not in capsys.readouterr().out
    assert pi.injector.plan.day.blue and not env.sockets
    weather_looked_at(env, times=int(hold // 5.5) + 1)
    assert "a cumulus layer came to the aircraft" in capsys.readouterr().out


def test_a_cumulus_cover_that_wavers_makes_no_new_sky(cloud_map, capsys):
    env = cloud_map
    pi = env.pi
    real_blue_sky_read_twice(env)
    for k in range(12):
        cumulus_weather(env.data, cover=0.4 if k % 4 else 0.0)  # gone at one look in four
        weather_looked_at(env)
    assert "a cumulus layer" not in capsys.readouterr().out
    assert pi.injector.plan.day.blue and pi.injector.weather.reads == 2


def test_cumulus_that_leaves_with_real_weather_makes_a_blue_sky(cloud_map, capsys):
    env = cloud_map
    pi = env.pi
    env.data["sim/weather/region/weather_source"] = 1
    map_in_use(env)
    assert until(env, lambda: pi.injector.weather.reads >= 2, seconds=5.5, slow=True)
    pi.stop_radar()
    for where in ("aircraft", "region"):
        cumulus_weather(env.data, cover=0.0, where=where)
    hold = sys.modules["xp_gliding.adapter.plugin"].CUMULUS_TURN_S
    weather_looked_at(env, times=int(hold // 5.5) + 2)
    assert "a cumulus layer left the aircraft" in capsys.readouterr().out
    assert pi.injector.spots is None
    tick(env)
    assert pi.injector.plan.day.blue and pi.injector.field.spots is None


@pytest.mark.parametrize("before, after", [(1, 2), (2, 1), (0, 2)])
def test_switching_real_weather_on_or_off_or_another_source_is_the_pilots_change(cloud_map, capsys,
                                                                                  before, after):
    env = cloud_map
    pi = env.pi
    env.data["sim/weather/region/weather_source"] = before
    map_in_use(env)
    env.data["sim/weather/region/weather_source"] = after
    weather_looked_at(env, times=2)
    assert "the pilot changed X-Plane's weather" in capsys.readouterr().out
    assert pi.injector.spots is None
    tick(env)
    assert pi.injector.weather.reads == 1 and pi.radar.busy
    pi.stop_radar()


def test_a_weather_change_waits_for_the_next_look(cloud_map):
    """Not per frame: the pilot's weather is looked at every `WEATHER_KEY_PERIOD_S`."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    weather_looked_at(env)  # a look just done
    pilot_sets_cumulus(env, 3000.0)
    tick(env, seconds=1.0, slow=True)
    assert pi.injector.spots is spots and pi.sky_change is None
    weather_looked_at(env, times=2)
    assert pi.injector.spots is None


def test_a_changed_weather_is_read_once_x_plane_has_moved_it_to_the_aircraft(cloud_map, capsys):
    """X-Plane 12.4.4 moves the weather at the aircraft to the pilot's new setting over about a
    minute (measured 2026-12-02): a reading at once took the old weather's clouds."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    cumulus_weather(env.data, base_msl=3000.0, where="region")
    for base in (2600.0, 2700.0, 2800.0, 2900.0):  # 100 m a look on the way
        cumulus_weather(env.data, base_msl=base)
        weather_looked_at(env)
        assert pi.injector.spots is spots
    cumulus_weather(env.data, base_msl=2995.0)  # within 10 m of the setting
    weather_looked_at(env)
    assert "reached the aircraft after 22 s" in capsys.readouterr().out
    tick(env)
    assert pi.injector.weather.base_m == pytest.approx(2995.0 - 1116.0)  # the new weather's
    pi.stop_radar()


def test_a_changed_weather_still_old_at_the_aircraft_waits_though_it_holds_still(cloud_map, capsys):
    """ChatGPT's review, 2026-12-03: X-Plane may start moving its weather to the pilot's new setting
    only at its next weather update; two looks at the old clouds, alike, were taken as the new
    weather held, and the sky was read again on the old one."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    cumulus_weather(env.data, base_msl=3000.0, where="region")
    weather_looked_at(env, times=6)  # half a minute with the old clouds at the aircraft, still
    assert pi.sky_change is not None and pi.injector.spots is spots
    assert "read again, a new sky" not in capsys.readouterr().out
    cumulus_weather(env.data, base_msl=3000.0)  # X-Plane moves it to the aircraft
    weather_looked_at(env)
    assert "reached the aircraft after 33 s" in capsys.readouterr().out
    tick(env)
    assert pi.injector.weather.base_m == pytest.approx(3000.0 - 1116.0)
    pi.stop_radar()


def test_a_second_change_waits_from_its_own_start_and_only_the_last_is_read(cloud_map, capsys):
    """ChatGPT's review, 2026-12-03: a second change before the first reached the aircraft kept the
    first one's start and clouds."""
    env = cloud_map
    pi = env.pi
    mod = sys.modules["xp_gliding.adapter.plugin"]
    spots = map_in_use(env)
    cumulus_weather(env.data, base_msl=3000.0, where="region")
    weather_looked_at(env)
    first = pi.sky_change
    weather_looked_at(env, times=10)  # 55 s
    cumulus_weather(env.data, base_msl=3200.0, where="region")
    weather_looked_at(env)
    assert "the pilot changed X-Plane's weather again" in capsys.readouterr().out
    assert pi.sky_change > first
    cumulus_weather(env.data, base_msl=3000.0)  # the first change at the aircraft: not the last
    period = mod.WEATHER_KEY_PERIOD_S + 0.5
    while env.clock.t + period < first + mod.WEATHER_SETTLE_MAX_S + period:
        weather_looked_at(env)
    assert pi.injector.spots is spots and pi.sky_change is not None  # two minutes from the first
    cumulus_weather(env.data, base_msl=3200.0)
    weather_looked_at(env)
    assert "reached the aircraft" in capsys.readouterr().out
    tick(env)
    assert pi.injector.weather.base_m == pytest.approx(3200.0 - 1116.0)
    pi.stop_radar()


def test_a_weather_still_moving_at_the_aircraft_is_read_after_two_minutes(cloud_map, capsys):
    env = cloud_map
    pi = env.pi
    mod = sys.modules["xp_gliding.adapter.plugin"]
    map_in_use(env)
    cumulus_weather(env.data, base_msl=3000.0, where="region")
    base = 2500.0
    looks = 0
    while pi.injector.spots is not None and looks < 40:
        base += 10.0  # never within 10 m of 3000 m in two minutes
        cumulus_weather(env.data, base_msl=base)
        weather_looked_at(env)
        looks += 1
    # The weather's second reading, 90 s after the first, came in the middle and left it waiting.
    assert pi.xpsky.reads == 2 and pi.injector.spots is None
    assert "not yet at the aircraft" in capsys.readouterr().out
    period = mod.WEATHER_KEY_PERIOD_S + 0.5
    assert (looks - 1) * period >= mod.WEATHER_SETTLE_MAX_S > (looks - 2) * period


def test_the_frame_a_map_is_made_asks_x_plane_nothing(cloud_map, monkeypatch):
    """Making a map's last part and its queue, then asking, in one frame, added the two."""
    env = cloud_map
    pi = env.pi
    monkeypatch.setattr(sys.modules["xp_gliding.adapter.plugin"], "MAP_BUILD_BUDGET_S", 0.0)
    tick(env, slow=True)
    assert until(env, lambda: pi.map_build is not None)
    while pi.map_build is not None:
        asked = len(env.asked)
        tick(env)
    assert pi.pending_map is not None and pi.pending_map.queued > 0
    assert len(env.asked) == asked  # the frame it was made
    tick(env)
    assert len(env.asked) > asked  # and from the next on


def test_the_weather_read_with_the_ground_not_a_number_says_so(plugin):
    pi, xp, data = plugin
    cumulus_weather(data)
    frame(pi, data)
    data["sim/flightmodel/position/y_agl"] = math.nan
    read_sky(xp)
    assert dataref(xp, "xpsky/base_agl_m") == -1.0 and dataref(xp, "xpsky/issues") == 1
    text, check = sky_lines(xp)
    assert "nan" not in text and "ground not read" in text and "could not read ground" in check
    assert not pi.failed


def test_a_menu_line_too_long_is_cut_at_a_part_that_fits(plugin):
    # An X-Plane menu item does not wrap: a long one spilled over the status line (2026-12-02).
    menu_text = importlib.import_module("xp_gliding.adapter.plugin").menu_text
    assert menu_text("short; enough") == "short; enough"
    cut = menu_text("; ".join(f"part {k} of a long line" for k in range(10)))
    assert len(cut) <= 80 and cut.endswith("of a long line ...") and "; " in cut
    words = menu_text("word " * 40)
    assert len(words) <= 80 and words.endswith("word ...")


# ChatGPT's audit of X-Plane's sky (2026-12-03).

def test_a_weather_changed_just_before_the_second_reading_is_not_lost(cloud_map, capsys):
    """The second reading, 90 s after the first, took the pilot's new setting as the weather read
    while X-Plane still had the old one at the aircraft: the change was never acted on, and the
    sky stayed at the old base."""
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    weather = pi.injector.weather
    cumulus_weather(env.data, base_msl=3000.0, where="region")  # at the aircraft still 2500
    env.clock.t = weather.next_s
    pi.next_sky_key = env.clock.t + 1.0  # the second reading comes before the next look
    tick(env, slow=True)
    assert weather.with_data == 2 and weather.base_m == pytest.approx(2500.0 - 1116.0)
    capsys.readouterr()
    weather_looked_at(env)
    assert "the pilot changed X-Plane's weather" in capsys.readouterr().out
    cumulus_weather(env.data, base_msl=3000.0)  # X-Plane moves it to the aircraft
    weather_looked_at(env, times=2)
    assert "read again, a new sky" in capsys.readouterr().out
    tick(env)
    assert weather.base_m == pytest.approx(3000.0 - 1116.0)
    pi.stop_radar()


def test_a_thermal_rate_set_in_flight_is_flown_at_once_without_a_new_sky(cloud_map, capsys):
    """Only the rate changed: nothing else in X-Plane's weather, so no new sky; the plan kept the
    rate of its reading."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    inj = pi.injector
    assert inj.plan.rate_ms == pytest.approx(0.62)
    wstar = inj.wstar_ms
    sweeps = len(env.sockets)
    env.data["sim/weather/region/thermal_rate_ms"] = 2.032  # 400 ft/min in the weather window
    weather_looked_at(env, times=2)
    assert inj.plan.rate_ms == pytest.approx(2.032) and inj.plan.day.thermal_rate_ms == pytest.approx(2.032)
    assert env.data["sim/weather/region/thermal_rate_ms"] == 0.0  # held at 0 under ours
    assert dataref(env.xp, "xpsky/thermal_rate_ms") == pytest.approx(2.032)
    assert inj.wstar_ms > wstar and "400 ft/min" in sky_lines(env.xp)[0]
    out = capsys.readouterr().out  # once: a second read had nothing in it (Gemini's audit, 2026-12-03)
    assert "the pilot's thermal rate is now 2.03 m/s" in out
    assert "the pilot changed" not in out
    assert inj.spots is spots and len(env.sockets) == sweeps  # the same sky


@pytest.mark.parametrize("brings, when", [(0.0, None), (1.5, "with"), (1.5, "later")])
def test_a_new_weather_in_flight_brings_its_own_rate_or_keeps_the_pilots(cloud_map, brings, when):
    """A weather edited in flight in the window brings the rate typed there; X-Plane writes it as
    the pilot puts it in ("with", maybe before the change is seen) or a while after ("later").
    With none (0, the guard's own that the window shows and gives back) the pilot's rate stays:
    changing only the wind lost 400 ft/min (Juan Luis's flight, 2026-12-06). Before, a 0 was taken
    as the new weather's, once the guard's fingerprint was kept from following the change too
    early (Gemini's audit, 2026-12-03)."""
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    assert pi.injector.plan.rate_ms == pytest.approx(0.62)
    cumulus_weather(env.data, base_msl=3000.0, where="region")
    if when == "with":
        env.data["sim/weather/region/thermal_rate_ms"] = brings
        tick(env, seconds=pi.guard.period_s + 0.5)  # the guard and the weather's look see it
    else:
        weather_looked_at(env)
    # Seen, not yet acted on: the clouds at the aircraft have not moved. The test once let it settle
    # here on the old clouds, before they moved (Gemini's audit, 2026-12-03).
    assert pi.sky_change is not None and pi.sky_key is not None and pi.injector.spots is not None
    if when == "later":
        env.data["sim/weather/region/thermal_rate_ms"] = brings
    cumulus_weather(env.data, base_msl=3000.0)  # X-Plane moves its weather to the aircraft
    weather_looked_at(env)  # there
    tick(env)  # read: a new sky
    assert pi.sky_change is None and pi.injector.weather.base_m == pytest.approx(3000.0 - 1116.0)
    want = brings or 0.62
    assert pi.injector.plan.rate_ms == pytest.approx(want)
    assert dataref(env.xp, "xpsky/thermal_rate_ms") == pytest.approx(want)
    pi.stop_radar()


@pytest.mark.parametrize("before, after, same", [(2, 2, True), (2, 0, True), (0, 3, True), (1, 1, True),
                                                 (2, 1, False), (1, 0, False)])
def test_the_weather_windows_edits_are_one_source_real_weather_another(cloud_map, before, after, same):
    """A preset chosen in the weather window shows the guard's 0 as an edit of the pilot's weather
    does, so both keep the pilot's rate; real weather turned on or off brings its own."""
    module = sys.modules["xp_gliding.adapter.plugin"]
    assert module.same_weather_source((before, ()), (after, ())) is same
    assert not module.same_weather_source(None, (after, ()))


def settled_to_a_new_weather(env, base_msl):
    """The pilot's change of the cumulus base seen, X-Plane's weather moved to the aircraft, held,
    and read: a new sky."""
    pilot_sets_cumulus(env, base_msl)
    weather_looked_at(env, times=3)
    tick(env)
    assert env.pi.sky_change is None and env.pi.injector.weather.base_m == pytest.approx(base_msl - 1116.0)


def test_real_weather_that_moved_then_a_weather_with_no_rate_brings_none(cloud_map):
    """Gemini's audit, 2026-12-03: real weather updated itself, then the pilot chose his own weather
    with no thermal rate; real weather's 0.62 m/s stayed, the strength held at it."""
    env = cloud_map
    pi = env.pi
    env.data["sim/weather/region/weather_source"] = 1
    map_in_use(env)
    assert pi.injector.plan.rate_ms == pytest.approx(0.62)
    env.data["sim/weather/region/sealevel_pressure_pas"] = 101500.0  # X-Plane's update of it
    weather_looked_at(env, times=2)
    assert pi.sky_change is None and pi.injector.plan.rate_ms == pytest.approx(0.62)
    env.data["sim/weather/region/weather_source"] = 0  # the pilot's own, rate 0
    settled_to_a_new_weather(env, 3000.0)
    assert pi.injector.plan.rate_ms is None
    assert dataref(env.xp, "xpsky/thermal_rate_ms") == 0.0


@pytest.mark.parametrize("how", ["level", "enabled"])
def test_a_weather_change_cut_short_still_brings_its_own_rate(cloud_map, how):
    """Gemini's audit, 2026-12-03: a level chosen, or Enabled unticked and ticked, while X-Plane
    moved the pilot's new weather to the aircraft left the old weather's rate on the new one.
    Real weather turned on here: an edit in the window keeps the pilot's rate since 2026-12-06."""
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    cumulus_weather(env.data, base_msl=3000.0, where="region")  # no rate with it
    env.data["sim/weather/region/weather_source"] = 1
    weather_looked_at(env)
    assert pi.sky_change is not None
    if how == "level":
        choose(env.xp, "Kind of flight", "X-Plane's sky, low difficulty")
    else:
        pi.settings.enabled = False
        tick(env)
        assert env.data["sim/weather/region/thermal_rate_ms"] == 0.0  # not the old weather's 0.62
        pi.settings.enabled = True
    cumulus_weather(env.data, base_msl=3000.0)
    tick(env, slow=True)
    if how == "level":
        assert pi.sky_change is None  # read again, the change no longer followed
    module = sys.modules["xp_gliding.adapter.plugin"]
    assert until(env, lambda: pi.injector.plan is not None and pi.injector.plan.rate_ms is None,
                 limit=40, seconds=module.WEATHER_KEY_PERIOD_S, slow=True)


def test_a_weather_changed_in_a_normal_flight_brings_its_own_rate_to_x_planes_sky(cloud_map):
    """Gemini's audit, 2026-12-03: a weather with no rate set in a normal flight, then X-Plane's sky
    chosen: the last weather's 2.032 m/s flew on."""
    env = cloud_map
    pi = env.pi
    choose(env.xp, "Kind of flight", "Normal flight")
    env.data["sim/weather/region/thermal_rate_ms"] = 2.032
    tick(env, seconds=pi.guard.period_s + 0.5, slow=True)
    assert pi.guard.saved == pytest.approx(2.032)
    pilot_sets_cumulus(env, 3000.0)  # real weather turned on, rate 0
    env.data["sim/weather/region/weather_source"] = 1
    tick(env, seconds=pi.guard.period_s + 0.5, slow=True)
    choose(env.xp, "Kind of flight", "X-Plane's sky, medium difficulty")
    tick(env, slow=True)
    module = sys.modules["xp_gliding.adapter.plugin"]
    assert until(env, lambda: pi.injector.plan is not None and pi.injector.plan.rate_ms is None,
                 limit=40, seconds=module.WEATHER_KEY_PERIOD_S, slow=True)
    assert pi.guard.saved == 0.0


@pytest.mark.parametrize("second, want", [((3200.0, 0.0), 1.5), ((None, 3.0), 3.0)])
def test_a_second_change_before_the_first_settles_brings_its_own_rate(cloud_map, second, want):
    """Gemini's audit, 2026-12-03: going back to the first weather with a new 3.0 m/s lost it.
    A second edit in the window with the 0 it shows keeps the 1.5 m/s the first brought (since
    2026-12-06: the window gives back the guard's own 0)."""
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    cumulus_weather(env.data, base_msl=3000.0, where="region")
    env.data["sim/weather/region/thermal_rate_ms"] = 1.5
    weather_looked_at(env)
    assert pi.sky_change is not None and pi.guard.saved == pytest.approx(1.5)
    base, rate = second
    cumulus_weather(env.data, base_msl=base or 2500.0, where="region")  # another, or back
    env.data["sim/weather/region/thermal_rate_ms"] = rate
    cumulus_weather(env.data, base_msl=base or 2500.0)
    weather_looked_at(env, times=3)
    tick(env)
    assert pi.sky_change is None
    assert pi.injector.plan.rate_ms == (None if want is None else pytest.approx(want))


def test_no_sweep_while_a_map_is_made_and_a_new_sweep_drops_the_one_made(cloud_map, monkeypatch):
    """Gemini's audit, 2026-12-03: 50 km from the map in use a sweep was asked at every slow update
    while the last sweep's map was being made, which a sweep stops: at 10 fps no map ever came. And
    a sweep that failed let a map made from the sweep before go on, its frame no longer drifting."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: pi.map_build is not None, settle=False)
    building = pi.map_build
    far = types.SimpleNamespace(lat=spots.box[0] + 56000.0 / 111320.0, lon=spots.box[1])
    sweeps = len(env.sockets)
    pi.want_sweep(far, env.clock.t + 1.0)
    assert len(env.sockets) == sweeps and pi.map_build is building and not pi.radar.busy
    pi.start_sweep(pi.state, env.clock.t)
    assert pi.map_build is None
    pi.stop_radar()


def test_another_kind_of_flight_takes_x_planes_sky_out_of_the_menu_lines(cloud_map):
    """Gemini's audit, 2026-12-03: a normal flight chosen kept the medium plan and its cells of cloud
    in the menu's line."""
    env = cloud_map
    map_in_use(env)
    assert "cells of cloud" in sky_lines(env.xp)[1]
    choose(env.xp, "Kind of flight", "Normal flight")
    tick(env, slow=True)
    assert "cells of cloud" not in sky_lines(env.xp)[1] and "Medium" not in sky_lines(env.xp)[1]


def test_a_setting_that_stays_not_a_number_is_not_a_change_every_look(cloud_map, capsys):
    """NaN equals nothing: a region wind that stayed NaN made every look a change of weather, and
    a new sky every two minutes."""
    env = cloud_map
    pi = env.pi
    env.data["sim/weather/region/wind_speed_msc"] = [7.7, math.nan] + [7.7] * 11
    env.data["sim/weather/aircraft/cloud_tops_msl_m"] = [3500.0, math.nan, 8534.4]
    spots = map_in_use(env)
    weather_looked_at(env, times=4)
    assert "the pilot changed" not in capsys.readouterr().out
    assert pi.injector.spots is spots
    # A real change is still one, and a cloud reading that stays NaN still holds still.
    pilot_sets_cumulus(env, 3000.0)
    env.data["sim/weather/aircraft/cloud_tops_msl_m"] = [4000.0, math.nan, 8534.4]
    weather_looked_at(env, times=2)
    assert "reached the aircraft after 6 s" in capsys.readouterr().out
    pi.stop_radar()


def test_in_wind_the_same_cells_from_a_map_that_drifted_are_a_new_map(cloud_map):
    """The map in use had drifted 1.1 km since its sweep; a new sweep with the same cells was
    taken as the same clouds and the drifted map kept, away from X-Plane's clouds."""
    env = cloud_map
    pi = env.pi
    spots = map_in_use(env)
    spots.drift.dlat_deg += 1100.0 / 111320.0  # carried 1.1 km north since its sweep
    pi.start_sweep(pi.state, env.clock.t)
    assert until(env, lambda: pi.injector.spots is not spots)
    assert pi.injector.spots.cells == spots.cells


def test_the_view_from_above_draws_the_thermals_at_x_planes_cloud_base_over_any_ground(cloud_map, monkeypatch):
    """The plane of the marks rose with the ground under the glider (1116 m to 1900 m: 784 m
    higher), while X-Plane's clouds stay at their base: the marks moved against the clouds."""
    env = cloud_map
    pi = env.pi
    map_in_use(env)
    planes, drawn = [], []
    overview = pi.sky_view.overview
    monkeypatch.setattr(type(overview), "set_marks", lambda self, marks, anchor, plane_m, range_m, bands=():
                        (planes.append(plane_m), drawn.append(len(marks))))
    monkeypatch.setattr(type(overview), "show", lambda self: None)
    s = pi.state
    for ground in (1116.0, 1900.0, 2100.0, 400.0):
        state = types.SimpleNamespace(lat=s.lat, lon=s.lon, sky_t_s=s.sky_t_s, agl_m=600.0, msl_m=ground + 600.0)
        pi.update_overview(state, True, False, 0.0)
    assert planes == [pytest.approx(2500.0)] * 4
    # And the same thermals over any ground: read over the glider's, none was drawn over 1900 m and
    # 2100 m, the thermals read above their cloud base (Gemini's audit, 2026-12-03).
    assert drawn[0] > 0 and drawn == [drawn[0]] * 4


# ChatGPT's review of 6ba0e5a (2026-12-03).

def past_second_reading(env):
    """The weather's second reading, 90 s after the first, done and its sweep over: from here
    on a sweep is one no reading asked for."""
    pi = env.pi
    env.clock.t = pi.injector.weather.next_s
    tick(env, slow=True)
    assert pi.injector.weather.with_data == 2
    assert until(env, lambda: not pi.radar.busy and pi.map_build is None and pi.pending_map is None)

def test_a_sweep_after_real_weather_raised_its_layer_asks_in_it(cloud_map, capsys):
    """Real weather updating itself moves X-Plane's cumulus layer; the sky's base stays as its
    readings left it, on purpose, but a sweep asked at that base found no cloud under a layer that
    had risen past it: 2500 to 3100 m, asked at 2600 m."""
    env = cloud_map
    pi = env.pi
    mod = sys.modules["xp_gliding.adapter.plugin"]
    env.data["sim/weather/region/weather_source"] = 1
    map_in_use(env)
    past_second_reading(env)
    spots = pi.injector.spots
    assert spots.probe_m == pytest.approx(2600.0)
    cumulus_weather(env.data, base_msl=3100.0, where="region")  # X-Plane's own update
    cumulus_weather(env.data, base_msl=3100.0)
    weather_looked_at(env, times=2)
    assert pi.sky_change is None and pi.injector.plan.base_msl_m == pytest.approx(2500.0)  # kept
    asked = len(env.asked)
    env.clock.t += mod.SWEEP_IN_WIND_S
    tick(env, slow=True)  # a sweep in wind
    assert until(env, lambda: pi.injector.spots is not spots)
    assert pi.injector.spots.probe_m == pytest.approx(3200.0)
    assert len(env.asked) > asked and all(alt == pytest.approx(3200.0) for _, _, alt in env.asked[asked:])
    assert pi.injector.plan.base_msl_m == pytest.approx(2500.0)  # the thermals' top stays


def test_no_cloud_from_a_sweep_no_reading_asked_keeps_the_map_in_use(cloud_map, capsys):
    """An empty map puts no thermal under it: from a sweep in wind or near the map's edge, the map
    in use stays and another sweep is asked later; a reading's empty map is taken."""
    env = cloud_map
    pi = env.pi
    mod = sys.modules["xp_gliding.adapter.plugin"]
    map_in_use(env)
    past_second_reading(env)
    spots = pi.injector.spots
    assert len(spots)
    env.points = radr_points(lambda i, j: 0.0)
    env.clock.t += mod.SWEEP_IN_WIND_S
    tick(env, slow=True)
    assert until(env, lambda: not pi.radar.busy and pi.map_build is None)
    assert pi.injector.spots is spots and pi.pending_map is None
    assert pi.next_sweep_s == pytest.approx(env.clock.t + mod.SWEEP_RETRY_S, abs=1.0)
    assert "no cloud at 2600 m MSL where the map in use has" in capsys.readouterr().out
    pi.start_sweep(pi.state, env.clock.t, reading=True)  # as a reading of the weather asks
    assert until(env, lambda: pi.injector.spots is not spots)
    assert len(pi.injector.spots) == 0


def launch_frame(pi):
    assert pi.launch_flight_loop(1 / 60, 0.0, 0, None) == -1


# The simulated seconds of each frame round a hitch of 0.16 s, as measured in X-Plane 12.4.4 (2026-12-30); a flight
# loop was given the wall's: 1/60, 0.1614 and then 1/60 again.
HITCH_STEPS = (0.0167, 0.0503, 0.0503, 0.0503, 0.0260, 0.0167)
HITCH_WALL = (0.0167, 0.1614, 0.0170, 0.0165, 0.0170, 0.0163)


def test_the_launches_step_on_simulated_time(plugin, monkeypatch):
    """X-Plane calls a flight loop with the wall's seconds; the tug, the winch and the rope move in
    simulated ones, as the glider does: at 2x the tug flew at half its speed (2026-12-09), and at a
    hitch it ran ahead of the glider and then fell behind it (2026-12-30)."""
    pi, xp, data = plugin
    step = "sim/operation/misc/frame_rate_period"
    tug, wake, rope = [], [], []
    monkeypatch.setattr(pi.tug, "update", lambda dt, *a, **k: tug.append(dt))
    monkeypatch.setattr(pi.wake, "update", lambda dt, *a, **k: wake.append(dt))
    monkeypatch.setattr(pi.tow, "update", lambda dt, *a, **k: rope.append(dt))
    monkeypatch.setattr(pi, "launches_ours", lambda: True)
    for wall, sim in tuple(zip(HITCH_WALL, HITCH_STEPS)) + ((1 / 60, 2 / 60), (0.5114, 0.0503), (1 / 60, 1 / 60)):
        data[step] = sim
        assert pi.launch_flight_loop(wall, 0.0, 0, None) == -1
        assert pi.tow_flight_loop(wall, 0.0, 0, None) == -1
        assert tug[-1] == wake[-1] == rope[-1] == sim
    # Without a number from X-Plane, the wall's.
    data[step] = math.nan
    assert pi.sim_dt(1 / 60) == 1 / 60


def test_the_winch_cable_is_ours_only_while_chosen(plugin):
    """X-Plane's own cable is left alone, and put back when ours is no longer chosen, the plugin is
    turned off or disabled (both audits of 2.6)."""
    pi, xp, data = plugin
    length = "sim/world/winch/winch_initial_length"
    assert data[length] == 1425.0
    data[length] = 1300.0  # set in X-Plane
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert data[length] == 1300.0  # X-Plane's own: not written over
    choose(xp, "Winch cable length", "1000 m")
    assert data[length] == 1000.0
    choose(xp, "Winch cable length", "X-Plane's own")
    assert data[length] == 1300.0
    dataref(xp, "winch_cable_m", 1500.0)  # from a script: at once
    assert data[length] == 1500.0
    dataref(xp, "enabled", 0)
    assert data[length] == 1300.0
    dataref(xp, "enabled", 1)
    assert data[length] == 1500.0
    pi.XPluginDisable()
    assert data[length] == 1300.0


def test_a_cable_too_short_to_be_seen_is_not_used(plugin):
    pi, xp, data = plugin
    dataref(xp, "winch_cable_m", 150.0)
    assert data["sim/world/winch/winch_initial_length"] == 1425.0


def test_the_winch_cable_is_xplanes_for_an_aircraft_we_leave_alone_or_after_an_error(plugin):
    """Ours stayed written with a powered aircraft loaded, or after the launches stopped on an error
    (ChatGPT's audit of 2.6.1)."""
    pi, xp, data = plugin
    length = "sim/world/winch/winch_initial_length"
    choose(xp, "Winch cable length", "1000 m")
    assert pi.eligible and data[length] == 1000.0
    native, pi.native_glider = pi.native_glider, False
    pi.settings.gliders_only = True
    pi.update_eligibility()
    assert not pi.eligible and data[length] == 1425.0
    pi.native_glider = native
    pi.update_eligibility()
    assert pi.eligible and data[length] == 1000.0
    pi.launch_stopped("a test")
    assert data[length] == 1425.0
    pi.XPluginDisable()
    pi.XPluginEnable()
    assert data[length] == 1000.0


def test_a_cable_too_short_is_said_once(plugin, capsys):
    pi, xp, data = plugin
    dataref(xp, "winch_cable_m", 150.0)
    dataref(xp, "winch_cable_m", 160.0)
    assert capsys.readouterr().out.count("too short to be seen as a winch launch") == 1


def test_without_the_winchs_datarefs_the_tug_still_flies(plugin, monkeypatch):
    """A winch dataref missing left the tug and the wake to X-Plane too, and the cable's length was
    tried and failed in the log at each flight (Gemini's audit of 2.6.1)."""
    pi, xp, data = plugin
    from xp_gliding.adapter import xpio
    find = xp.findDataRef
    monkeypatch.setattr(xp, "findDataRef", lambda name: None if name == "sim/world/winch/winch_max_bhp" else find(name))
    io = xpio.LaunchIO()
    assert io.missing == [] and io.winch_missing == ["sim/world/winch/winch_max_bhp"]
    pi.launch_io.winch_missing = io.winch_missing
    pi.native_cable_m = None
    choose(xp, "Winch cable length", "1000 m")
    assert data["sim/world/winch/winch_initial_length"] == 1425.0  # not tried
    data.update({
        "sim/flightmodel/position/y_agl": 0.5,
        "sim/flightmodel/position/local_y": 916.0,
        "sim/flightmodel/misc/line_aircraft_xyz": [0.0, 916.0, -3.0],
        "sim/flightmodel/misc/line_payload_xyz": [0.0, 916.5, -57.0],
        "sim/multiplayer/position/plane1_x": 0.0, "sim/multiplayer/position/plane1_y": 916.5,
        "sim/multiplayer/position/plane1_z": -60.0,
    })
    launch_frame(pi)
    assert pi.tug.pilot is not None and not pi.launch_failed


def test_written_thermals_carry_their_key(cloud_map):
    env = cloud_map
    pi, xp = env.pi, env.xp
    map_in_use(env)
    handler, refcon = xp.handlers["xp_gliding/debug/write_thermals"]
    handler("xp_gliding/debug/write_thermals", xp.CommandBegin, refcon)
    with open(os.path.join(pi.output_folder, "thermals.json"), encoding="utf-8") as f:
        sky = json.load(f)
    keys = [tuple(th["key"]) for th in sky["thermals"]]
    assert keys and len(set(keys)) == len(keys) and all(th["cloud"] in (True, False) for th in sky["thermals"])
    assert {tuple(thermal_key(th)) for th in pi.injector.field.spot_thermals()} & set(keys)
    pi.stop_radar()


def test_a_route_from_a_script_shows_in_the_menu_at_once(plugin):
    pi, xp, data = plugin
    from xp_gliding.adapter.tug import ROUTE_CHOICES
    dataref(xp, "tow/route_choice", ROUTE_CHOICES.index("left_circuit"))
    assert checked(xp, "Tow route") == ["Left circuit over the field"]


def test_a_ring_size_from_a_script_shows_in_the_menu_at_once(plugin):
    pi, xp, data = plugin
    assert dataref(xp, "markers/ring_choice") == 0
    dataref(xp, "markers/ring_choice", 2)
    assert pi.settings.marker_ring == "small" and checked(xp, "Marker ring size") == ["Small: 2 m"]
    dataref(xp, "markers/ring_choice", 7)  # not a size: ignored
    assert pi.settings.marker_ring == "small"


def test_the_tug_winch_and_wake_go_back_each_on_its_own(plugin):
    pi, xp, data = plugin
    back = []

    def fails(why):
        raise RuntimeError("the tug would not go back")

    pi.tug.give_back = fails
    pi.winch.stop = lambda why: back.append("winch")
    pi.wake.restore = lambda why: back.append("wake")
    pi.end_launches("a test")
    assert back == ["winch", "wake"]


def test_nothing_of_the_launches_runs_for_a_powered_aircraft(plugin):
    pi, xp, data = plugin
    # An aerotow set up, as X-Plane puts it.
    data.update({
        "sim/flightmodel/position/y_agl": 0.5,
        "sim/flightmodel/position/local_y": 916.0,
        "sim/flightmodel/misc/line_aircraft_xyz": [0.0, 916.0, -3.0],
        "sim/flightmodel/misc/line_payload_xyz": [0.0, 916.5, -57.0],
        "sim/multiplayer/position/plane1_x": 0.0, "sim/multiplayer/position/plane1_y": 916.5,
        "sim/multiplayer/position/plane1_z": -60.0,
    })
    pi.eligible = False
    launch_frame(pi)
    assert pi.tug.pilot is None
    pi.eligible = True
    launch_frame(pi)
    assert pi.tug.pilot is not None and data["sim/operation/override/override_planepath"][1] == 1
    pi.eligible = False  # another aircraft
    launch_frame(pi)
    assert pi.tug.pilot is None and data["sim/operation/override/override_planepath"][1] == 0


# --- sunny slopes ---------------------------------------------------------------------------------


def hills(xp, data):
    """Crests north to south, 3 km apart, their faces 18 degrees steep, with the morning's sun on the
    ones that look east."""
    def ground(lat, lon):
        x = (lon + 103.0) * 90000.0 / 3000.0 % 2.0
        return 1100.0 + 1000.0 * min(x, 2.0 - x)
    xp.ground = ground
    data["sim/time/zulu_time_sec"] = 16.5 * 3600.0  # 9:30 there
    data["sim/time/local_time_sec"] = 9.5 * 3600.0


def slope_places(pi):
    from xp_gliding.engine.field import SLOPE_KEY
    return {(th.lat, th.lon, th.birth, th.death) for key, thermals in pi.injector.field._tiles.items()
            if key[0] == SLOPE_KEY for th in thermals}


def test_sunny_slopes_are_off_and_need_a_blue_day_the_sun_and_no_areas(plugin):
    pi, xp, data = plugin
    hills(xp, data)
    slow_frame(pi, data)
    assert dataref(xp, "slopes_enabled") == dataref(xp, "slopes/active") == 0
    plain = pi.injector.field
    assert plain.slopes is None and not pi.injector.ground.wanted
    dataref(xp, "slopes_enabled", 1)
    fly_on(pi, data, 2)
    assert dataref(xp, "slopes/active") == 0 and pi.injector.field is plain  # a day with clouds
    pi.settings.blue_day = True
    fly_on(pi, data, 2)
    assert dataref(xp, "slopes/active") == 1 and dataref(xp, "slopes/alive") > 5
    assert slope_places(pi)
    pi.settings.areas_enabled = True
    fly_on(pi, data, 2)
    assert dataref(xp, "slopes/active") == dataref(xp, "slopes/alive") == 0
    pi.settings.areas_enabled = False
    pi.settings.sun_enabled = False
    fly_on(pi, data, 2)
    assert dataref(xp, "slopes/active") == 0
    pi.settings.sun_enabled, pi.settings.slopes_enabled = True, False
    fly_on(pi, data, 2)
    assert not slope_places(pi) and pi.injector.field.slopes is None


def test_a_flight_begins_with_all_its_ground_read_and_no_thermal_goes_later(plugin):
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    frame(pi, data, settle=False)  # the first of the flight
    field, t = pi.injector.field, pi.injector._last_place[0]
    assert slope_places(pi) and field.slopes_waiting(t) == 0 and dataref(xp, "slopes/ground_left") == 0
    before = {(th.lat, th.lon, th.birth) for th in field.alive(t) if th.death > t + 30.0}
    fly_on(pi, data, 20)
    assert before <= places(pi)
    for th in field.thermals():
        assert th.floor_m is not None or th.birth > t


def test_ticked_in_flight_the_ground_is_read_a_little_a_frame_and_then_the_sky_changes_whole(plugin):
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = True
    fly_on(pi, data, 5)
    first, asked, give = pi.injector.field, [0], pi.injector.ground_at
    pi.injector.ground_at = lambda lat, lon: (asked.__setitem__(0, asked[0] + 1), give(lat, lon))[1]
    pi.settings.slopes_enabled = True
    pi.next_slow = 0.0
    most = frames = 0
    while pi.injector.field is first:
        asked[0] = 0
        frame(pi, data, settle=False)
        most, frames = max(most, asked[0]), frames + 1
        if frames % 60 == 0:
            pi.next_slow = 0.0
        assert frames < 1000
    assert frames > 20 and 0 < most < 40 + 36
    assert slope_places(pi) and pi.injector.field.slopes_waiting(pi.injector._last_place[0]) == 0


def test_ticked_off_and_on_again_in_wind_they_are_where_they_were(plugin):
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    blow(data, 6.0)
    data["sim/weather/aircraft/wind_now_x_msc"] = 3.0
    fly_on(pi, data, 400, step=4.0)
    data["sim/weather/aircraft/wind_now_x_msc"] = 1.0
    fly_on(pi, data, 100, step=4.0)
    kept = slope_places(pi)
    pi.settings.slopes_enabled = False
    fly_on(pi, data, 2)
    assert not slope_places(pi)
    pi.settings.slopes_enabled = True
    fly_on(pi, data, 2)
    t = pi.injector._last_place[0]
    assert {th for th in kept if th[3] > t} == {th for th in slope_places(pi) if th[2] < t - 4.0}


def test_ground_that_never_answers_is_flat_and_told_in_the_log(plugin, capsys, monkeypatch):
    from xp_gliding.engine import slopes
    monkeypatch.setattr(slopes, "RETRY_S", 0.0)
    monkeypatch.setattr(slopes, "GIVE_UP_S", 0.05)
    pi, xp, data = plugin
    hills(xp, data)
    ground = xp.ground
    xp.ground = lambda lat, lon: None if lon > -103.2 else ground(lat, lon)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    frame(pi, data)
    assert dataref(xp, "slopes/ground_left") > 0
    time.sleep(0.06)
    for _ in range(200):
        frame(pi, data)
    slow_frame(pi, data)
    assert dataref(xp, "slopes/ground_left") == 0 and dataref(xp, "slopes/ground_missed") > 0
    assert "points of the ground here did not answer, taken as flat" in capsys.readouterr().out


def test_one_point_that_does_not_answer_once_does_not_hold_the_next_sky(plugin, monkeypatch):
    """What waits for a frame after the ground's reading: the next sky, the markers, loading ahead."""
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    probe, asked = pi.injector.ground_at, []

    def silent_once(lat, lon):
        asked.append((lat, lon))
        return (None, False) if len(asked) == 6 else probe(lat, lon)
    pi.injector.ground_at = silent_once
    slow_frame(pi, data)
    slow_frame(pi, data, 2.0)
    assert asked.count(asked[5]) == 2  # a neighbour asked for it again
    clock = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: clock + 3.0)
    assert not pi.injector.ground_due(time.monotonic())
    pi.settings.seed += 1
    slow_frame(pi, data)
    slow_frame(pi, data)
    assert pi.injector.pending is None and pi.injector.field.config.seed == pi.settings.seed


@pytest.mark.parametrize("message", ["MSG_AIRPORT_LOADED", "MSG_PLANE_LOADED"])
@pytest.mark.parametrize("before, after", [(0.0, 3.0), (3.0, 3.0), (3.0, 0.0)])
def test_a_flight_begun_again_has_the_slopes_of_its_own_wind(plugin, message, before, after):
    """At the same place and hour, with the same glider or another: as if no flight had gone before."""
    from xp_gliding.engine.geo import LocalFrame
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True

    def wind(ms):
        blow(data, ms / 0.514444)
        data["sim/weather/aircraft/wind_now_x_msc"] = ms

    def over_the_ground():
        return {(key, th.birth, th.death): pi.injector.drift.to_ground(th.lat, th.lon)
                for key, (_, _, th) in pi.injector.field._sources_up.items() if th}
    wind(before)
    fly_on(pi, data, 600, 5)
    wind(after)
    pi.XPluginReceiveMessage(0, getattr(xp, message), 0)
    fly_on(pi, data, 20, 2)
    got = over_the_ground()
    pi.injector.reset_field()
    pi.injector.track.restart()
    slow_frame(pi, data)
    alone = over_the_ground()
    assert len(got) > 5 and got.keys() == alone.keys()
    assert all(LocalFrame(*got[k]).distance_to_origin(*alone[k]) < 1.0 for k in got)


def test_a_jump_makes_the_slopes_sky_again_at_the_new_place(plugin):
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    fly_on(pi, data, 5)
    first = pi.injector.field
    data["sim/flightmodel/position/latitude"] += 1.0
    slow_frame(pi, data, 1.0)
    assert pi.injector.field is not first and slope_places(pi)
    assert pi.injector.field.slopes_waiting(pi.injector._last_place[0]) == 0


def test_no_slopes_thermal_is_born_over_water(plugin):
    pi, xp, data = plugin
    hills(xp, data)
    xp.wet = lambda lat, lon: lon > -103.2
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    frame(pi, data)
    born = slope_places(pi)
    assert born and all(pi.injector.track.to_ground(*th[:2], th[2])[1] <= -103.2 + 1e-9 for th in born)


def test_a_wind_that_comes_after_the_first_frame_gives_the_same_slopes_as_one_already_there(plugin):
    """X-Plane's first flight begins in no wind: its thermals were not those of the second."""
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    data["sim/weather/aircraft/wind_now_x_msc"] = 0.0
    slow_frame(pi, data)
    data["sim/weather/aircraft/wind_now_x_msc"] = 2.0
    fly_on(pi, data, 10)
    late, t = slope_places(pi), pi.injector._last_place[0]
    pi.injector.field = pi.injector._field_key = None  # as if it had blown from the beginning
    pi.injector.track.restart()
    slow_frame(pi, data)
    born = {th[2] for th in late if th[2] < t}
    assert len(born) > 5 and born == {th[2] for th in slope_places(pi) if th[2] < t and th[3] > t}
    data["sim/weather/aircraft/wind_now_x_msc"] = 6.0  # and later a change of wind is for those to come
    fly_on(pi, data, 40)
    made = pi.injector._slopes_made
    data["sim/weather/aircraft/wind_now_x_msc"] = 9.0
    fly_on(pi, data, 5)
    assert pi.injector._slopes_made == made


# --- Neon's audit of 2.12.1, 2026-12-23 ----------------------------------------------------------

def test_the_lens_is_fed_by_the_skys_clock_not_the_walls(plugin, monkeypatch):
    """Paused, the wall's clock used its filling up; sped up, it was fed five times too much and then
    rested for longer than its particles live."""
    from xp_gliding.adapter.lenticular import FILL_RATE, FILL_S, REST_S
    pi, xp, data = plugin
    lens_flight(pi, xp, data)

    def rates(seconds):
        data["sim/time/zulu_time_sec"] += seconds
        pi.next_lens = 0.0
        frame(pi, data)
        return {lens.rate for lens in pi.lens.lenses}
    clock = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: clock + 60.0)  # a minute's pause
    assert rates(0.0) == {FILL_RATE}
    assert rates(FILL_S + 0.5) == {0.0}
    assert rates(REST_S) == {1.0}
    assert len(pi.lens.lenses) == 3 and rates(-30.0) == {1.0}  # the clock moved back: they stand, fed


def test_a_jump_on_the_map_takes_its_wind_before_its_sky_and_once(plugin):
    """The new place's wind was read, its sky made and then both told of a new flight again."""
    pi, xp, data = plugin
    blow(data, 20.0)
    fly_on(pi, data, 90)
    data["sim/flightmodel/position/latitude"] += 1.0
    blow(data, 20.0, 0.0)
    pi.next_lean = float("inf")
    slow_frame(pi, data, 1.0)
    assert pi.injector.jumped and pi.next_lean == 0.0
    assert pi.injector.wind_msl is not None and not pi.injector._new_flight
    assert [p.axis_deg for p in pi.injector.field.streets.plans] == [0.0]


def test_a_jump_on_the_map_drops_the_ground_being_probed_for_the_wave_where_it_was(plugin):
    pi, xp, data = plugin
    data["sim/weather/aircraft/wind_speed_kts"] = [30.0] * 13
    data["sim/weather/aircraft/wind_direction_degt"] = [250.0] * 13
    pi.settings.wave_terrain, pi.settings.wave_ms = True, 3.0
    frame(pi, data)
    first = pi.wave_survey
    assert first is not None and not first.done
    data["sim/flightmodel/position/latitude"] += 1.0
    slow_frame(pi, data, 1.0)
    pi.next_lean = 0.0
    frame(pi, data)
    here = pi.wave_survey.plan if pi.wave_survey is not None else pi.injector.terrain_wave.plan
    assert here.lat == pytest.approx(data["sim/flightmodel/position/latitude"], abs=1e-6)


@pytest.mark.parametrize("step", [-60.0, 90.0])
def test_the_clock_moved_a_little_keeps_the_slopes_sky_and_the_airs_past(plugin, step):
    pi, xp, data = plugin
    hills(xp, data)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    data["sim/weather/aircraft/wind_now_x_msc"] = 6.0
    blow(data, 6.0 / 0.514444)
    fly_on(pi, data, 600, 2)
    field, notes = pi.injector.field, len(pi.injector.track._t)
    slow_frame(pi, data, step)
    t = pi.injector._last_place[0]
    assert pi.injector.field is field and len(pi.injector.track._t) > 0.8 * notes
    assert all(th.birth <= t for _, _, th in field._sources_up.values() if th is not None)


@pytest.mark.parametrize("message", ["MSG_AIRPORT_LOADED", "MSG_PLANE_LOADED"])
def test_a_flight_begun_again_asks_again_for_the_ground_that_did_not_answer(plugin, monkeypatch, message):
    from xp_gliding.engine import slopes
    monkeypatch.setattr(slopes, "GIVE_UP_S", 0.0)
    pi, xp, data = plugin
    hills(xp, data)
    ground = xp.ground
    xp.ground = lambda lat, lon: None if lon > -103.2 else ground(lat, lon)
    pi.settings.blue_day = pi.settings.slopes_enabled = True
    fly_on(pi, data, 2)
    assert dataref(xp, "slopes/ground_missed") > 0
    xp.ground = ground
    pi.XPluginReceiveMessage(0, getattr(xp, message), 0)
    fly_on(pi, data, 2)
    assert dataref(xp, "slopes/ground_missed") == 0 and slope_places(pi)


# --- adventures (adapter/adventure.py, adapter/briefing.py) ------------------------------------

BISHOP_ACF = "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"


def add_flights(pi, xp, data, tmp_path):
    """An X-Plane that starts flights, with the ASK 21 installed."""
    acf = tmp_path.joinpath(*BISHOP_ACF.split("/"))
    acf.parent.mkdir(parents=True)
    acf.write_text("")
    data.update({
        "sim/flightmodel/position/" + name: 0.0 for name in ("local_vx", "local_vy", "local_vz", "P", "Q", "R")})
    data.update({"sim/flightmodel/position/q": [1.0, 0.0, 0.0, 0.0], "sim/aircraft/weight/acf_m_empty": 360.6,
                 "sim/cockpit2/controls/elevator_trim": 0.0, "sim/flightmodel2/misc/has_crashed": 0, "sim/flightmodel/weight/m_jettison": 0.0,
                 "sim/flightmodel/controls/parkbrake": 1.0, "sim/joystick/joystick_axis_assignments": [0] * 20})
    xp.flights = []

    def init_flight(init):
        xp.flights.append(init)
        if "runway_start" in init:  # Tobalaba, the glider on the runway behind the tug
            start = {"latitude": -33.4610, "longitude": -70.5475, "elevation_in_meters": 650.0}
            data.update({"sim/flightmodel/failures/onground_any": 1, "sim/flightmodel/position/groundspeed": 0.0})
        else:
            start = init["lle_air_start"]
        data.update({
            "acf_path": str(acf), "sim/flightmodel/position/latitude": start["latitude"],
            "sim/flightmodel/position/longitude": start["longitude"],
            "sim/flightmodel/position/elevation": start["elevation_in_meters"],
            "sim/time/local_date_days": init["local_time"]["day_of_year"],
            "sim/time/local_time_sec": 3600.0 * init["local_time"]["time_in_24_hours"],
            "sim/flightmodel/weight/m_total": 541.0, "sim/flightmodel/position/indicated_airspeed": 0.0,
            "sim/weather/aircraft/wind_now_x_msc": 14.5026, "sim/weather/aircraft/wind_now_z_msc": -5.2785})
        if "runway_start" in init:
            data.update({"sim/weather/aircraft/wind_now_x_msc": 2.9005, "sim/weather/aircraft/wind_now_z_msc": -1.0557})
            data.update({"sim/multiplayer/position/plane1_" + c: data["sim/flightmodel/position/local_" + c] + d
                         for c, d in (("x", 0.0), ("y", 0.0), ("z", -56.0))})
        pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)

    xp.initFlight = init_flight

    def get_vector_i(ref, values, offset, count):
        if values is None:
            return len(data[ref])
        values.extend(data[ref][offset:offset + count])
        return count

    def set_vector_f(ref, values, offset, count):
        data[ref][offset:offset + count] = values[:count]

    xp.getDatavi, xp.setDatavf = get_vector_i, set_vector_f


def only_two_adventures(pi, monkeypatch):
    """Bishop's and Santiago's alone, in that order, whatever others come with the plugin."""
    names = pi.find_adventures.__func__.__globals__
    find = names["find_adventures"]
    two = ("bishop-first-wave", "santiago-first-triangle")
    monkeypatch.setitem(names, "find_adventures", lambda folder: [
        f for f in sorted(find(folder)) if folder != names["ADVENTURES"] or f.endswith(two)])
    pi.find_adventures()


@pytest.fixture
def bishop(plugin, tmp_path, monkeypatch):
    """The plugin in an X-Plane that starts flights, and what the plain window needs of it."""
    pi, xp, data = plugin
    only_two_adventures(pi, monkeypatch)
    add_flights(pi, xp, data, tmp_path)
    xp.Font_Proportional, xp.MouseDown = "font", "down"
    xp.WindowDecorationRoundRectangle = xp.WindowLayerFloatingWindows = "x"
    xp.measureString = lambda font, text: 6.0 * len(text)
    xp.getScreenBoundsGlobal = lambda: (0, 1080, 1920, 0)
    xp.wins, xp.drawn = {}, []

    def create_window(left, top, right, bottom, visible=0, **kw):
        xp.wins["w"] = {"rect": (left, top, right, bottom), "visible": visible, **kw}
        return "w"

    xp.createWindowEx = create_window
    xp.destroyWindow = lambda w: xp.wins.pop(w)
    xp.setWindowTitle = lambda w, title: None
    xp.getWindowIsVisible = lambda w: xp.wins[w]["visible"]
    xp.setWindowIsVisible = lambda w, on: xp.wins[w].__setitem__("visible", on)
    xp.getWindowGeometry = lambda w: xp.wins[w]["rect"]
    xp.setWindowGeometry = lambda w, *rect: xp.wins[w].__setitem__("rect", rect)
    xp.drawTranslucentDarkBox = lambda *rect: None
    xp.drawString = lambda colour, x, y, text, wrap, font: xp.drawn.append(text)
    return pi, xp, data


def drawn(xp):
    xp.drawn.clear()
    xp.wins["w"]["draw"]("w", None)
    return " ".join(xp.drawn)


def press(pi, xp, label):
    drawn(xp)
    x0, y0, x1, y1 = next(b[2:] for b in pi.briefing._buttons if b[0] == label)
    left, top, _, _ = xp.wins["w"]["rect"]
    assert xp.wins["w"]["click"]("w", left + (x0 + x1) // 2, top - (y0 + y1) // 2, xp.MouseDown, None) == 1


def command(xp, name):
    handler, refcon = xp.handlers["xp_gliding/adventures/" + name]
    handler(name, xp.CommandBegin, refcon)


def run_adventure(pi, xp, data, monkeypatch, until=3, frames=400):
    """Frames, a sixtieth apart, until the adventure's stage; the airspeed comes up after a while."""
    clock = {"now": time.monotonic()}
    monkeypatch.setattr(time, "monotonic", lambda: clock["now"])
    pi.adventure_start.wave_stands = pi.adventure_start.cloud_stands = lambda: True
    for k in range(frames):
        clock["now"] += 1.0 / 60.0
        if k == 100:
            data["sim/flightmodel/position/indicated_airspeed"] = 85.0 / 1.852
        again = pi.adventure_flight_loop(0, 0, 0, None)
        if xp.commands_run and xp.commands_run[-1].endswith("pause_on"):
            data["sim/time/paused"] = 1
        if dataref(xp, "adventures/stage") == until:
            return again
    raise AssertionError(f"stage {dataref(xp, 'adventures/stage')}: {pi.adventure_start.checks}")


def test_an_adventure_from_the_card_to_the_pilots_hands(bishop, monkeypatch, tmp_path):
    pi, xp, data = bishop
    config = tmp_path / "Output" / "xp-gliding" / "config.json"
    his = {"wave_ms": pi.settings.wave_ms, "thermals_enabled": True, "seed": pi.settings.seed}
    command(xp, "toggle")
    text = drawn(xp)
    assert "Bishop: First Wave" in text and "The flight you are in will end" in text
    assert not xp.flights and pi.settings.wave_ms == his["wave_ms"]  # looking at the card changes nothing
    press(pi, xp, "Fly Adventure")
    assert not xp.flights and "Loading the flight" in drawn(xp)  # only asked: never loaded from a click
    assert run_adventure(pi, xp, data, monkeypatch) == -1
    assert len(xp.flights) == 1 and xp.commands_run[-1] == "sim/operation/pause_on"
    assert pi.settings.wave_ms == 3.0 and not pi.settings.thermals_enabled and pi.settings.seed == 7
    assert data["sim/cockpit2/controls/elevator_trim"] == 0.7
    vx, vz = data["sim/flightmodel/position/local_vx"], data["sim/flightmodel/position/local_vz"]
    tas = math.hypot(vx - 14.5026, vz + 5.2785)
    assert tas == pytest.approx(85.0 / 3.6 * math.sqrt(1.225 / data["sim/weather/rho"]), rel=1e-6)
    # A setting saved meanwhile leaves the adventure's out of the file.
    pi.save()
    saved = json.loads(config.read_text(encoding="utf-8"))
    assert {key: saved[key] for key in his} == his
    press(pi, xp, "Take over")
    assert xp.commands_run[-1] == "sim/operation/pause_off" and dataref(xp, "adventures/stage") == 4
    assert not xp.wins["w"]["visible"]
    # Another flight of the pilot's: the settings are the pilot's again.
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert dataref(xp, "adventures/stage") == 0
    assert {key: getattr(pi.settings, key) for key in his} == his and not pi.settings.lent


def test_an_adventure_flown_again_and_the_trim_left_to_its_axis(bishop, monkeypatch):
    pi, xp, data = bishop
    seed = pi.settings.seed
    data["sim/joystick/joystick_axis_assignments"][5] = 17
    command(xp, "fly")
    run_adventure(pi, xp, data, monkeypatch)
    assert data["sim/cockpit2/controls/elevator_trim"] == 0.0
    data["sim/time/paused"] = 0  # with X-Plane's own key
    assert pi.adventure_flight_loop(0, 0, 0, None) == 0 and dataref(xp, "adventures/stage") == 4
    command(xp, "toggle")
    if not pi.briefing.visible:
        command(xp, "toggle")
    xp.commands_run.clear()
    press(pi, xp, "Fly again")
    run_adventure(pi, xp, data, monkeypatch)
    assert len(xp.flights) == 2 and xp.flights[0] == xp.flights[1] and dataref(xp, "adventures/flights") == 2
    pi.XPluginReceiveMessage(0, xp.MSG_PLANE_LOADED, 0)
    assert pi.settings.seed == seed and not pi.settings.lent


def test_an_adventure_without_its_glider_never_touches_the_flight(bishop, tmp_path):
    pi, xp, data = bishop
    tmp_path.joinpath(*BISHOP_ACF.split("/")).unlink()
    command(xp, "fly")
    assert "is not installed" in drawn(xp) and [b[0] for b in pi.briefing._buttons] == ["Close", "Next adventure"]
    assert dataref(xp, "adventures/stage") == 0 and not xp.flights and not pi.settings.lent
    press(pi, xp, "Close")
    assert not xp.wins["w"]["visible"]


def test_an_adventure_x_plane_refuses_gives_the_settings_back(bishop, monkeypatch):
    pi, xp, data = bishop
    wave = pi.settings.wave_ms

    def refuse(init):
        raise RuntimeError("no such place")

    xp.initFlight = refuse
    command(xp, "fly")
    run_adventure(pi, xp, data, monkeypatch, until=5)
    assert "no such place" in drawn(xp) and pi.settings.wave_ms == wave and not pi.settings.lent


@pytest.fixture
def santiago(bishop, tmp_path):
    """The card on Santiago, whose tug is installed, and the pilot with a task of his own chosen."""
    pi, xp, data = bishop
    tug = tmp_path.joinpath(*"Aircraft/Laminar Research/Piper PA-18 Super Cub/PA-18-150.acf".split("/"))
    tug.parent.mkdir(parents=True)
    tug.write_text("")
    pi.settings.update({"computer_task": "santiago-short-triangle.cup#0", "tow_route": "straight"})
    command(xp, "toggle")
    press(pi, xp, "Next adventure")
    assert dataref(xp, "adventures/chosen") == 1
    return pi, xp, data


def fly_to(pi, xp, data, lat, lon, seconds=30.0, **more):
    data["sim/time/total_running_time_sec"] += seconds
    data.update({"sim/flightmodel/position/latitude": lat, "sim/flightmodel/position/longitude": lon})
    data.update({"sim/" + key.replace("__", "/"): value for key, value in more.items()})
    # The place, then the computer's look and the try's, twice each: the first after a release opens the start
    for _ in range(2):
        for _ in range(2):
            data["sim/time/total_running_time_sec"] += 0.1
            pi.computer.tick(time.monotonic())
        assert pi.adventure_flight_loop(0, 0, 0, None) == 0.25


def test_fly_again_in_the_plain_window_after_looking_at_another(santiago, monkeypatch):
    pi, xp, data = santiago
    press(pi, xp, "Fly Adventure")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    fly_to(pi, xp, data, -33.4600, -70.5470, flightmodel__failures__onground_any=0, flightmodel2__misc__tow_in_progress=1)
    fly_to(pi, xp, data, -33.4600, -70.5470, flightmodel2__misc__tow_in_progress=0)
    command(xp, "next")
    assert "Bishop: First Wave" in drawn(xp)
    press(pi, xp, "Close")
    for _ in range(3):
        fly_to(pi, xp, data, -33.4547, -70.5469, 2.0, flightmodel__failures__onground_any=1,
               flightmodel__position__groundspeed=0.0)
    assert "Landed at Tobalaba" in drawn(xp)
    press(pi, xp, "Fly again")
    assert pi.adventure_start.adventure.name == "Santiago: First Triangle"


def test_santiago_from_the_card_to_home(santiago, monkeypatch, tmp_path):
    pi, xp, data = santiago
    text = drawn(xp)
    assert "Santiago: First Triangle" in text and "tow from runway 01 to 600 m" in text and "29.5 km: Tobalaba" in text
    press(pi, xp, "Fly Adventure")
    assert run_adventure(pi, xp, data, monkeypatch, until=4) == 0.25
    assert not data["sim/time/paused"] and pi.settings.tow_route == "left_circuit" and not pi.settings.computer_enabled
    assert "Release the wheel brake" in drawn(xp)
    pi.save()
    saved = json.loads((tmp_path / "Output" / "xp-gliding" / "config.json").read_text(encoding="utf-8"))
    assert (saved["tow_route"], saved["computer_enabled"], saved["computer_task"]) == (
        "straight", False, "santiago-short-triangle.cup#0")
    # No browser window here, so no computer is shown: its task is followed all the same.
    ground, tow = "flightmodel__failures__onground_any", "flightmodel2__misc__tow_in_progress"
    assert xp.wins["w"]["visible"]
    fly_to(pi, xp, data, -33.4600, -70.5470, **{ground: 0, tow: 1})
    assert not xp.wins["w"]["visible"]  # the pilot has to see the tug
    fly_to(pi, xp, data, -33.4400, -70.5530)  # over the line with the tug: no start
    assert dataref(xp, "computer/nav_index") in (-1, 0) and "On the tow" in drawn(xp)
    fly_to(pi, xp, data, -33.4600, -70.5470, **{tow: 0})
    command(xp, "toggle")  # looked at on the way
    assert "not crossed yet" in drawn(xp)
    press(pi, xp, "Close")
    fly_to(pi, xp, data, -33.4500, -70.5490, 45.0)
    assert pi.computer.progress.started and pi.attempt.lines[0].startswith("0 of 3 points")
    for lat, lon in ((-33.3650, -70.5770), (-33.3551, -70.5800), (-33.4200, -70.6250), (-33.4256, -70.6336),
                     (-33.4500, -70.5600), (-33.4547, -70.5469)):
        fly_to(pi, xp, data, lat, lon, 300.0)
    assert pi.attempt.completed and not xp.wins["w"]["visible"]  # not in the pilot's way in the air
    for _ in range(3):
        fly_to(pi, xp, data, -33.4547, -70.5469, 2.0, **{ground: 1})
    text = drawn(xp)
    assert xp.wins["w"]["visible"] and "Completed: 29.5 km" in text and "Landed at Tobalaba" in text
    assert "Fly again" in [b[0] for b in pi.briefing._buttons]
    # Another flight of the pilot's: all of his is back, and the card still tells the try.
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert not pi.settings.lent and pi.settings.tow_route == "straight" and not pi.settings.computer_enabled
    assert pi.computer.lent_task is None and not pi.computer.start_closed and pi.adventure_flight_loop(0, 0, 0, None) == 0
    pi.show_adventure()
    assert "Your last try: Completed" in drawn(xp)


def test_the_pilots_task_is_not_touched_by_an_adventures(santiago, monkeypatch):
    pi, xp, data = santiago
    pi.computer.available = True
    pi.computer._load_saved_task()
    his = pi.computer.task
    pi.computer.available = False
    press(pi, xp, "Fly Adventure")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    assert pi.computer.task is pi.computer.lent_task is not his
    pi.computer._actions.append({"cmd": "clear_task"})
    pi.computer.tick(time.monotonic())
    assert pi.computer.task is None and pi.settings.computer_task == "santiago-short-triangle.cup#0"
    pi.computer.available = True
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert pi.computer.task.key == his.key and pi.computer.lent_task is None
    # One the pilot loads in the adventure is theirs, and stays after it.
    pi.computer.available = False
    command(xp, "fly")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    pi.computer._actions.append({"cmd": "load_task", "file": "santiago-short-triangle.cup", "index": 0, "key": his.key})
    pi.computer.tick(time.monotonic())
    loaded = pi.computer.task
    assert loaded is not pi.computer.lent_task and pi.computer.lent_progress() is None
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert pi.computer.task is loaded and pi.computer.lent_task is None


def test_bishop_after_santiago_leaves_no_task_of_it(santiago, monkeypatch):
    pi, xp, data = santiago
    press(pi, xp, "Fly Adventure")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    press(pi, xp, "Next adventure")
    text = drawn(xp)
    assert "Bishop: First Wave" in text and "The flight you are in will end" in text  # its card, not this flight's
    press(pi, xp, "Fly Adventure")
    run_adventure(pi, xp, data, monkeypatch)
    assert pi.computer.lent_task is None and pi.settings.tow_route == "straight" and not pi.settings.computer_enabled


def test_an_instrument_chosen_in_an_adventure_is_the_pilots(santiago, monkeypatch):
    pi, xp, data = santiago
    press(pi, xp, "Fly Adventure")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    from xp_gliding.adapter.config import choose_instrument
    choose_instrument(pi.settings, "computer")
    assert pi.settings.as_dict()["computer_enabled"] and not pi.settings.as_dict()["hud_enabled"]


def test_after_a_step_of_the_wind_the_hud_keeps_the_thermal_and_the_ones_before(plugin):
    """X-Plane gives its wind in steps: each took the average of the last thermals and the one being
    climbed (Gemini's audit before 3.0). A glider moved elsewhere still starts over."""
    pi, xp, data = plugin
    hud, pos = pi.hud, "sim/flightmodel/position/"
    data["acf_path"] = "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"
    pi.load_aircraft()
    hud_samples(pi, xp, data, count=1)

    def fly(seconds, climb_ms, turn_dps):
        for _ in range(round(seconds * 10)):
            data[pos + "elevation"] += 0.1 * climb_ms
            data[pos + "psi"] = (data[pos + "psi"] + 0.1 * turn_dps) % 360.0
            data[pos + "phi"] = 35.0 if turn_dps else 0.0
            hud_samples(pi, xp, data, count=1)

    fly(60.0, 2.0, 18.0)
    fly(30.0, -0.9, 0.0)
    thermal = hud.thermal
    assert thermal.recent_n == 1
    recent = thermal.recent_ms
    fly(40.0, 2.0, 18.0)
    average, jumps = thermal.average_ms, hud.vario.jumps
    assert thermal.valid and average == pytest.approx(2.0, abs=0.3)
    data["sim/weather/aircraft/wind_now_x_msc"] += 5.0
    fly(5.0, 2.0, 18.0)
    assert hud.vario.jumps == jumps and thermal.recent_n == 1 and thermal.recent_ms == pytest.approx(recent)
    assert thermal.valid and thermal.average_ms == pytest.approx(average, abs=0.3)
    data[pos + "elevation"] += 800.0
    hud_samples(pi, xp, data, count=1)
    assert hud.vario.jumps == jumps + 1 and thermal.recent_n == 0


def test_a_cloud_is_filled_by_the_skys_clock_with_the_time_sped_up(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    clouds = pi.clouds
    clouds._next_plan = float("inf")  # ours: not for a long while
    due = clouds.planner.next_change
    assert math.isfinite(due)
    now = pi.state
    clouds.update(pi.injector.field, pi.injector.frame, now, now.msl_m, pi.sky_zi_m, 0.0, pi.injector.drift)
    assert clouds._next_plan == float("inf")
    now.sky_t_s = due + 0.1
    clouds.update(pi.injector.field, pi.injector.frame, now, now.msl_m, pi.sky_zi_m, 0.0, pi.injector.drift)
    assert clouds._next_plan != float("inf") and clouds.planner.next_change > due


def test_with_no_instance_the_clouds_go_off_and_the_plugin_goes_on(plugin, capsys):
    pi, xp, data = plugin
    xp.createInstance = lambda obj, refs: None
    for _ in range(50):
        clouds_tick(pi, data)
    assert pi.clouds.failed and not pi.failed and not pi.clouds.drawn
    assert capsys.readouterr().out.count("gave no instance for the clouds") == 1


def test_a_frame_without_numbers_feeds_no_cloud(plugin):
    pi, xp, data = plugin
    fill_sky(pi, data)
    rested = []
    pi.clouds.rest, pi.lens.rest = (lambda: rested.append("clouds")), (lambda: rested.append("lens"))
    data["sim/flightmodel/position/latitude"] = math.nan
    frame(pi, data)
    assert rested == ["clouds", "lens"]
