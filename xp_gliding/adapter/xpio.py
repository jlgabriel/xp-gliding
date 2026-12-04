"""X-Plane datarefs and objects of the adapter. With `plugin` and `hud`, the only modules with `xp`.

Every dataref is looked up once, when the plugin starts. Per frame the adapter
makes 17 reads of the aircraft state and the wind and reads and writes the four force
datarefs; nothing else crosses into the SDK in the per-frame path.

Forces: DataRefs.txt says to *add* to the `*_plug_acf` datarefs, and X-Plane
clears them every frame (measured 2026-11-03: a plugin that adds to the current
value applies its force exactly once per frame). So the adapter reads each
one and adds its own force once per frame from its before-flight-model loop,
which keeps any other plugin's force written earlier in the same frame.
"""

import os

import xp

from ..engine.field import sky_time
from .tow import LineReading

STATE = (
    ("lat", "sim/flightmodel/position/latitude", "d"),
    ("lon", "sim/flightmodel/position/longitude", "d"),
    ("agl_m", "sim/flightmodel/position/y_agl", "f"),
    ("msl_m", "sim/flightmodel/position/elevation", "d"),
    ("psi_deg", "sim/flightmodel/position/psi", "f"),
    ("phi_deg", "sim/flightmodel/position/phi", "f"),
    ("alpha_deg", "sim/flightmodel/position/alpha", "f"),
    ("beta_deg", "sim/flightmodel/position/beta", "f"),
    ("r_rad", "sim/flightmodel/position/Rrad", "f"),
    ("tas_ms", "sim/flightmodel/position/true_airspeed", "f"),
    ("mass_kg", "sim/flightmodel/weight/m_total", "f"),
    ("rho", "sim/weather/rho", "f"),
    ("t_zulu_s", "sim/time/zulu_time_sec", "f"),
    ("t_local_s", "sim/time/local_time_sec", "f"),
    ("day", "sim/time/local_date_days", "i"),
    ("wind_x_ms", "sim/weather/aircraft/wind_now_x_msc", "f"),
    ("wind_z_ms", "sim/weather/aircraft/wind_now_z_msc", "f"),
)

WIND_LAYERS = 13  # sim/weather/aircraft/wind_*: float[13]
CLOUD_LAYERS = 3  # sim/weather/aircraft/cloud_*: float[3]
AIR_LAYERS = 13  # temperatures and dew points aloft, at region/temperature_altitude_msl_m: float[13]


class XPlaneIO:
    def __init__(self):
        get = {"f": xp.getDataf, "d": xp.getDatad, "i": xp.getDatai}
        self._state = tuple((attr, get[kind], xp.findDataRef(name)) for attr, name, kind in STATE)
        self._paused = xp.findDataRef("sim/time/paused")
        self._replay = xp.findDataRef("sim/time/is_in_replay")
        self._faxil = xp.findDataRef("sim/flightmodel/forces/faxil_plug_acf")
        self._fside = xp.findDataRef("sim/flightmodel/forces/fside_plug_acf")
        self._fnrml = xp.findDataRef("sim/flightmodel/forces/fnrml_plug_acf")
        self._roll = xp.findDataRef("sim/flightmodel/forces/L_plug_acf")
        self._native = xp.findDataRef("sim/weather/region/thermal_rate_ms")
        self._engines = xp.findDataRef("sim/aircraft/engine/acf_num_engines")
        # The "Glider" category ticked in Plane Maker: how a motor glider says it is one.
        self._is_glider = xp.findDataRef("sim/aircraft2/metadata/is_glider")
        self._local = tuple(xp.findDataRef("sim/flightmodel/position/local_" + c) for c in "xyz")
        self._wind_alt = xp.findDataRef("sim/weather/aircraft/wind_altitude_msl_m")
        self._wind_speed = xp.findDataRef("sim/weather/aircraft/wind_speed_kts")
        self._wind_from = xp.findDataRef("sim/weather/aircraft/wind_direction_degt")
        self._air_alt = xp.findDataRef("sim/weather/region/temperature_altitude_msl_m")
        self._air_temp = xp.findDataRef("sim/weather/aircraft/temperatures_aloft_deg_c")
        self._air_dew = xp.findDataRef("sim/weather/aircraft/dewpoint_deg_c")
        self._cloud_type = xp.findDataRef("sim/weather/aircraft/cloud_type")
        self._cloud_cover = xp.findDataRef("sim/weather/aircraft/cloud_coverage_percent")
        self._rain = xp.findDataRef("sim/weather/region/rain_percent")
        # X-Plane's own audio vario, on total energy, so it hears our lift (flown 2026-11-07): the
        # AUDIO switch on the ASK 21's panel. Gliders without one get it from the menu.
        self._te_audio = xp.findDataRef("sim/cockpit2/switches/total_energy_audio")

    def frozen(self):
        """True while paused or in replay: no force is applied then."""
        return bool(xp.getDatai(self._paused) or xp.getDatai(self._replay))

    def read_state(self, s):
        for attr, get, ref in self._state:
            setattr(s, attr, get(ref))
        s.sky_t_s = sky_time(s.t_zulu_s, s.t_local_s)
        return s

    def apply(self, out):
        getf, setf = xp.getDataf, xp.setDataf
        setf(self._faxil, getf(self._faxil) + out.faxil_n)
        setf(self._fside, getf(self._fside) + out.fside_n)
        setf(self._fnrml, getf(self._fnrml) + out.fnrml_n)
        setf(self._roll, getf(self._roll) + out.roll_nm)

    def read_native_thermals(self):
        return xp.getDataf(self._native)

    def write_native_thermals(self, value):
        xp.setDataf(self._native, value)

    def local_position(self):
        """Aircraft (x, y, z) in X-Plane's local coordinates. Only the slow path needs it."""
        return tuple(xp.getDatad(ref) for ref in self._local)

    def wind_layers(self):
        """Altitudes MSL (m), speeds (kt) and where the wind comes from (deg). Not per frame."""
        layers = [], [], []
        for ref, values in zip((self._wind_alt, self._wind_speed, self._wind_from), layers):
            xp.getDatavf(ref, values, 0, WIND_LAYERS)
        return layers

    def air_layers(self):
        """Heights MSL (m), temperatures and dew points (C) of X-Plane's layers; -100 is no data.
        Only when a sky begins and once more later (`core.WeatherBase`)."""
        layers = [], [], []
        for ref, values in zip((self._air_alt, self._air_temp, self._air_dew), layers):
            xp.getDatavf(ref, values, 0, AIR_LAYERS)
        return layers

    def sky_layers(self):
        """X-Plane's cloud layers at the aircraft and its rain: (types 0-3, coverages 0-1, rain
        0-1), for less lift under them (`engine/shade.py`). Once a slow update."""
        kinds, covers = [], []
        xp.getDatavf(self._cloud_type, kinds, 0, CLOUD_LAYERS)
        xp.getDatavf(self._cloud_cover, covers, 0, CLOUD_LAYERS)
        return kinds, covers, xp.getDataf(self._rain)

    def te_audio(self):
        """X-Plane's audio vario: True on, False off, None where X-Plane has no such dataref."""
        return None if self._te_audio is None else bool(xp.getDatai(self._te_audio))

    def set_te_audio(self, on):
        if self._te_audio is not None:
            xp.setDatai(self._te_audio, 1 if on else 0)

    def engine_count(self):
        return xp.getDatai(self._engines)

    def is_glider(self):
        """True if the aircraft's author filed it as a glider. False where X-Plane has no such dataref."""
        return self._is_glider is not None and bool(xp.getDatai(self._is_glider))

    @staticmethod
    def user_aircraft_path():
        _, path = xp.getNthAircraftModel(0)
        return path

    @staticmethod
    def place_user(lat, lon, msl_m, heading_deg, speed_ms):
        """Put the user's aircraft in level flight here (XPLMPlaceUserAtLocation, X-Plane 12)."""
        xp.placeUserAtLocation(lat, lon, msl_m, heading_deg, speed_ms)


class TowIO:
    """The SDK calls behind our tow rope (`tow.py`). Per frame: `in_replay`, `paused` and
    `read_line`, 22 reads, and the kill switch written while our rope is drawn; five terrain
    probes once a second."""

    def __init__(self):
        ref = xp.findDataRef
        self._paused = ref("sim/time/paused")
        self._replay = ref("sim/time/is_in_replay")
        self._aircraft = ref("sim/flightmodel/misc/line_aircraft_xyz")
        self._payload = ref("sim/flightmodel/misc/line_payload_xyz")
        self._towing = ref("sim/flightmodel2/misc/tow_in_progress")
        self._kill = ref("sim/graphics/misc/kill_tow_lines")
        self._glider = tuple(ref("sim/flightmodel/position/local_" + c) for c in "xyz")
        self._agl = ref("sim/flightmodel/position/y_agl")
        self._lat = ref("sim/flightmodel/position/latitude")
        self._lon = ref("sim/flightmodel/position/longitude")
        self._wind_x = ref("sim/weather/aircraft/wind_now_x_msc")
        self._wind_z = ref("sim/weather/aircraft/wind_now_z_msc")
        self._rho = ref("sim/weather/rho")
        self._tug = tuple(ref("sim/multiplayer/position/plane1_" + c) for c in "xyz")
        self._tug_att = tuple(ref("sim/multiplayer/position/plane1_" + c)
                              for c in ("psi", "the", "phi"))
        self._line = LineReading()
        self._probe = None

    def paused(self):
        return bool(xp.getDatai(self._paused))

    def in_replay(self):
        return bool(xp.getDatai(self._replay))

    def prepare(self):
        """Before the flight model: the terrain probe is made there, not where it is used."""
        if self._probe is None:
            self._probe = xp.createProbe(xp.ProbeY)

    def read_line(self):
        r = self._line
        getd, getf = xp.getDatad, xp.getDataf
        del r.aircraft[:], r.payload[:]
        xp.getDatavf(self._aircraft, r.aircraft, 0, 3)
        xp.getDatavf(self._payload, r.payload, 0, 3)
        r.towing = bool(xp.getDatai(self._towing))
        for i in range(3):
            r.glider[i] = getd(self._glider[i])
            r.tug[i] = getd(self._tug[i])
        r.agl_m = getf(self._agl)
        r.lat, r.lon = getd(self._lat), getd(self._lon)
        r.wind_x, r.wind_z = getf(self._wind_x), getf(self._wind_z)
        r.rho = getf(self._rho)
        r.tug_psi, r.tug_theta, r.tug_phi = (getf(ref) for ref in self._tug_att)
        return r

    def hide_native_line(self, hide):
        xp.setDatai(self._kill, 1 if hide else 0)

    def ground_y(self, x, y, z):
        """The terrain's height (local y) under a local point, None where there is none or no
        probe was made yet (`prepare`). A few a second at most: a probe costs more than a read."""
        if self._probe is None:
            return None
        info = xp.probeTerrainXYZ(self._probe, x, y, z)
        return info.locationY if info.result == xp.ProbeHitTerrain else None

    def release(self):
        if self._probe is not None:
            xp.destroyProbe(self._probe)
            self._probe = None


class SkyObjects:
    """The SDK calls behind the markers and the clouds (`markers.py`, `clouds.py`): never
    per frame. folder: under `xp_gliding/assets/`."""

    def __init__(self, folder="markers"):
        assets = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                              "assets", folder)
        # XPLMLoadObject wants a path relative to X-Plane's folder, which Windows cannot give
        # across drives (a development link to the package on another drive, say).
        try:
            self.folder = os.path.relpath(assets, xp.getSystemPath()).replace(os.sep, "/")
        except ValueError:
            raise RuntimeError(f"xp_gliding's assets ({assets}) are on another drive than X-Plane "
                               f"({xp.getSystemPath()}): install the plugin inside X-Plane's folder") from None
        self._probe = None

    def ground_m(self, lat, lon):
        """The ground's height at a place, m MSL; None where no ground is loaded, which begins
        at about 125 km from the glider (seen 2026-11-06). Far from the local origin one probe
        lands a little beside the place: within about 20 m of height at 40 km, in the Andes."""
        info = self._probed(lat, lon)
        if info.result != xp.ProbeHitTerrain:
            return None
        return xp.localToWorld(info.locationX, info.locationY, info.locationZ)[2]

    def is_wet(self, lat, lon):
        """Is this place on water, a pond or a river as much as the sea? Not where no ground is
        loaded."""
        info = self._probed(lat, lon)
        return info.result == xp.ProbeHitTerrain and bool(info.is_wet)

    def _probed(self, lat, lon):
        if self._probe is None:
            self._probe = xp.createProbe(xp.ProbeY)
        return xp.probeTerrainXYZ(self._probe, *xp.worldToLocal(lat, lon, 0.0))

    def release_probe(self):
        if self._probe is not None:
            xp.destroyProbe(self._probe)
            self._probe = None

    def load_async(self, name, loaded):
        """Load in the background; later, on the main thread, loaded(reference or None, name)."""
        xp.loadObjectAsync(f"{self.folder}/{name}.obj", loaded, name)

    @staticmethod
    def load_file_async(path, loaded):
        """The object at this full path, as load_async: loaded(reference or None, path). A path
        X-Plane cannot reach, on another drive, gets None at once."""
        try:
            relative = os.path.relpath(path, xp.getSystemPath()).replace(os.sep, "/")
        except ValueError:
            loaded(None, path)
            return
        xp.loadObjectAsync(relative, loaded, path)

    @staticmethod
    def unload(obj):
        xp.unloadObject(obj)

    @staticmethod
    def create(obj, datarefs=None):
        return xp.createInstance(obj, datarefs)

    @staticmethod
    def destroy(instance):
        xp.destroyInstance(instance)

    @staticmethod
    def world_to_local(lat, lon, msl_m):
        return xp.worldToLocal(lat, lon, msl_m)

    @staticmethod
    def set_position(instance, x, y, z, data=None, pitch=0.0, heading=0.0):
        xp.instanceSetPosition(instance, (x, y, z, pitch, heading, 0.0), data)

    @staticmethod
    def auto_shift(instance):
        xp.instanceSetAutoShift(instance)


class LaunchReading:
    """One frame of what our tug pilot and winch driver read (`tug.py`, `winch.py`), reused.
    Positions are X-Plane's local (x, y, z), lists of three."""

    __slots__ = ("paused", "replay", "aircraft", "payload", "force", "towing", "glider", "agl_m",
                 "ias_kmh", "wind_x", "wind_z", "rho", "brake", "tug", "tug_psi", "tug_theta", "tug_phi")

    def __init__(self):
        self.paused = self.replay = self.towing = False
        self.aircraft, self.payload, self.force = [], [], []
        self.glider, self.tug = [0.0] * 3, [0.0] * 3
        self.agl_m = self.ias_kmh = self.wind_x = self.wind_z = self.brake = 0.0
        self.rho = 1.2
        self.tug_psi = self.tug_theta = self.tug_phi = 0.0


class LaunchIO:
    """The SDK calls behind our tug pilot and winch driver. Per frame: 25 reads; while our tug
    flies, its pose and velocity written (9 writes); while our driver drives, the winch's speed
    and power (2 writes); a terrain probe under the tug once a second.

    `missing`: the datarefs and commands this X-Plane does not have, which leave the tug, the winch
    and the wake to X-Plane; `winch_missing`: the winch's, which leave only the winch (and its
    cable's length); `wake_missing`: the wake's multiplier missing, which leaves only the wake."""

    def __init__(self):
        missing = []

        def ref(name):
            handle = xp.findDataRef(name)
            if handle is None:
                missing.append(name)
            return handle

        def command(name):
            handle = xp.findCommand(name)
            if handle is None:
                missing.append(name)
            return handle

        self._paused = ref("sim/time/paused")
        self._replay = ref("sim/time/is_in_replay")
        self._aircraft = ref("sim/flightmodel/misc/line_aircraft_xyz")
        self._payload = ref("sim/flightmodel/misc/line_payload_xyz")
        self._force = ref("sim/flightmodel/misc/line_force_xyz")
        self._towing = ref("sim/flightmodel2/misc/tow_in_progress")
        self._glider = tuple(ref("sim/flightmodel/position/local_" + c) for c in "xyz")
        self._agl = ref("sim/flightmodel/position/y_agl")
        self._ias = ref("sim/flightmodel/position/indicated_airspeed")  # knots
        self._wind_x = ref("sim/weather/aircraft/wind_now_x_msc")
        self._wind_z = ref("sim/weather/aircraft/wind_now_z_msc")
        self._rho = ref("sim/weather/rho")
        self._brake = ref("sim/flightmodel/controls/parkbrake")  # 0 off to 1 on; the cockpit2 one is replaced
        self._mass = ref("sim/flightmodel/weight/m_total")
        self._vs = ref("sim/aircraft/view/acf_Vs")  # knots (indicated)
        self._tug = tuple(ref("sim/multiplayer/position/plane1_" + c) for c in "xyz")
        self._tug_att = tuple(ref("sim/multiplayer/position/plane1_" + c) for c in ("psi", "the", "phi"))
        self._tug_v = tuple(ref("sim/multiplayer/position/plane1_v_" + c) for c in "xyz")
        self._override = ref("sim/operation/override/override_planepath")
        self._tow_release = command("sim/flight_controls/glider_tow_release")
        self.missing = missing
        missing = []  # the winch's, apart
        self._winch = tuple(ref("sim/world/winch/" + n) for n in (
            "winch_speed_knots", "winch_max_bhp", "winch_ramp_up_time_sec"))
        self._winch_length = ref("sim/world/winch/winch_initial_length")
        self._winch_release = command("sim/flight_controls/winch_release")
        self.winch_missing = missing
        self._wake = xp.findDataRef("sim/flightmodel/forces/wake_turbulence_effect")  # 0 to 1, on the pilot's aircraft
        self.wake_missing = self._wake is None
        self._r = LaunchReading()
        self._probe = None

    def prepare(self):
        """Before the flight model, where the probe is made (the SDK's advice)."""
        if self._probe is None:
            self._probe = xp.createProbe(xp.ProbeY)

    def read(self):
        r = self._r
        getd, getf = xp.getDatad, xp.getDataf
        r.paused = bool(xp.getDatai(self._paused))
        r.replay = bool(xp.getDatai(self._replay))
        del r.aircraft[:], r.payload[:], r.force[:]
        xp.getDatavf(self._aircraft, r.aircraft, 0, 3)
        xp.getDatavf(self._payload, r.payload, 0, 3)
        xp.getDatavf(self._force, r.force, 0, 3)
        r.towing = bool(xp.getDatai(self._towing))
        for i in range(3):
            r.glider[i] = getd(self._glider[i])
            r.tug[i] = getd(self._tug[i])
        r.agl_m = getf(self._agl)
        r.ias_kmh = getf(self._ias) * 1.852
        r.wind_x, r.wind_z = getf(self._wind_x), getf(self._wind_z)
        r.rho = getf(self._rho)
        r.brake = getf(self._brake)
        r.tug_psi, r.tug_theta, r.tug_phi = (getf(ref) for ref in self._tug_att)
        return r

    def glider_numbers(self):
        """(mass kg, stall speed km/h): read when a launch starts."""
        return xp.getDataf(self._mass), xp.getDataf(self._vs) * 1.852

    # --- the tug ---------------------------------------------------------------

    @staticmethod
    def ai_planes_taken():
        """Another plugin controls the AI aircraft (`XPLMAcquirePlanes`): X-Plane's tug is not ours
        to fly. Read when a tow is set up, and once a second while the tug is ours. X-Plane itself
        (`XPLM_PLUGIN_XPLANE`, 0, in the SDK's documentation) is not another plugin."""
        _total, _active, controller = xp.countAircraft()
        return controller is not None and controller not in (xp.NO_PLUGIN_ID, xp.PLUGIN_XPLANE)

    def fly_tug(self, own):
        """X-Plane stops moving AI plane 1 (the tug), or moves it again."""
        xp.setDatavi(self._override, [1 if own else 0], 1, 1)

    def place_tug(self, x, y, z, psi, theta, phi, vx, vy, vz):
        for ref, value in zip(self._tug, (x, y, z)):
            xp.setDatad(ref, value)
        for ref, value in zip(self._tug_att, (psi, theta, phi)):
            xp.setDataf(ref, value)
        for ref, value in zip(self._tug_v, (vx, vy, vz)):
            xp.setDataf(ref, value)

    def release_tow(self):
        xp.commandOnce(self._tow_release)

    def ground_y(self, x, y, z):
        """The terrain's height (local y) under a local point, None where there is none."""
        if self._probe is None:
            return None
        info = xp.probeTerrainXYZ(self._probe, x, y, z)
        return info.locationY if info.result == xp.ProbeHitTerrain else None

    @staticmethod
    def local_of(lat, lon, msl_m=0.0):
        return xp.worldToLocal(lat, lon, msl_m)

    # --- the winch -------------------------------------------------------------

    def winch_settings(self):
        """(speed kt, power bhp, ramp s), to put back after a launch."""
        return tuple(xp.getDataf(ref) for ref in self._winch)

    def set_winch(self, speed_kt, bhp, ramp_s=None):
        xp.setDataf(self._winch[0], speed_kt)
        xp.setDataf(self._winch[1], bhp)
        if ramp_s is not None:
            xp.setDataf(self._winch[2], ramp_s)

    def cable_length(self):
        return xp.getDataf(self._winch_length)

    def set_cable_length(self, metres):
        xp.setDataf(self._winch_length, metres)

    def release_winch(self):
        xp.commandOnce(self._winch_release)

    # --- the tug's wake ----------------------------------------------------------

    def wake_effect(self):
        return xp.getDataf(self._wake)

    def set_wake_effect(self, share):
        xp.setDataf(self._wake, share)

    def release(self):
        if self._probe is not None:
            xp.destroyProbe(self._probe)
            self._probe = None
