"""X-Plane datarefs and objects of the adapter. With `plugin`, `hud`,
`computer` and `briefing`, the only modules with `xp`.

Every dataref is looked up once, when the plugin starts. Per frame the adapter
makes 17 reads of the aircraft state and the wind and reads and writes the four force
datarefs; nothing else crosses into the SDK in the per-frame path.

Forces: DataRefs.txt says to *add* to the `*_plug_acf` datarefs, and X-Plane
clears them every frame (measured 2026-11-03: a plugin that adds to the current
value applies its force exactly once per frame). So the adapter reads each
one and adds its own force once per frame from its before-flight-model loop,
which keeps any other plugin's force written earlier in the same frame.
"""

import math
import os
import time
import traceback

import xp

from ..engine import overview
from ..engine.field import sky_time
from .hud import clockwise, panel_graphics_available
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


def _steady(value):
    """A setting as `XPlaneIO.weather_key` compares it: to two decimals, None if not finite."""
    return round(value, 2) if math.isfinite(value) else None


class XPlaneIO:
    def __init__(self):
        get = {"f": xp.getDataf, "d": xp.getDatad, "i": xp.getDatai}
        self._state = tuple((attr, get[kind], xp.findDataRef(name)) for attr, name, kind in STATE)
        self._paused = xp.findDataRef("sim/time/paused")
        self._replay = xp.findDataRef("sim/time/is_in_replay")
        self._frame_step = xp.findDataRef("sim/operation/misc/frame_rate_period")
        self._faxil = xp.findDataRef("sim/flightmodel/forces/faxil_plug_acf")
        self._fside = xp.findDataRef("sim/flightmodel/forces/fside_plug_acf")
        self._fnrml = xp.findDataRef("sim/flightmodel/forces/fnrml_plug_acf")
        self._roll = xp.findDataRef("sim/flightmodel/forces/L_plug_acf")
        self._native = xp.findDataRef("sim/weather/region/thermal_rate_ms")
        self._immediately = xp.findDataRef("sim/weather/region/update_immediately")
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
        self._cloud_base = xp.findDataRef("sim/weather/aircraft/cloud_base_msl_m")
        self._cloud_tops = xp.findDataRef("sim/weather/aircraft/cloud_tops_msl_m")
        self._msl = xp.findDataRef("sim/flightmodel/position/elevation")
        self._agl = xp.findDataRef("sim/flightmodel/position/y_agl")
        self._rain = xp.findDataRef("sim/weather/region/rain_percent")
        # The pilot's weather settings, for `weather_key`: (dataref, array length, 0 for a float).
        region = "sim/weather/region/"
        self._region = tuple((xp.findDataRef(region + name), count) for name, count in (
            ("cloud_type", CLOUD_LAYERS), ("cloud_coverage_percent", CLOUD_LAYERS),
            ("cloud_base_msl_m", CLOUD_LAYERS), ("cloud_tops_msl_m", CLOUD_LAYERS),
            ("wind_altitude_msl_m", WIND_LAYERS), ("wind_speed_msc", WIND_LAYERS),
            ("wind_direction_degt", WIND_LAYERS), ("sealevel_temperature_c", 0),
            ("sealevel_pressure_pas", 0), ("rain_percent", 0), ("variability_pct", 0)))
        self._region_clouds = tuple(ref for ref, _ in self._region[:4])  # as `cloud_layers`'
        self._source = xp.findDataRef("sim/weather/region/weather_source")
        # X-Plane's own audio vario, on total energy, so it hears our lift (flown 2026-11-07): the
        # AUDIO switch on the ASK 21's panel. Gliders without one get it from the menu.
        self._te_audio = xp.findDataRef("sim/cockpit2/switches/total_energy_audio")

    def frozen(self):
        """True while paused or in replay: no force is applied then."""
        return bool(xp.getDatai(self._paused) or xp.getDatai(self._replay))

    def frame_step(self):
        """The simulated seconds X-Plane moves the flight by in this frame: the same before its flight model
        and after it, with time acceleration in it, 0.05 at most. Not a number without the dataref."""
        return math.nan if self._frame_step is None else xp.getDataf(self._frame_step)

    def read_state(self, s):
        for attr, get, ref in self._state:
            setattr(s, attr, get(ref))
        s.sky_t_s = sky_time(s.t_zulu_s, s.t_local_s, s.lon)
        return s

    def apply(self, out):
        getf, setf = xp.getDataf, xp.setDataf
        setf(self._faxil, getf(self._faxil) + out.faxil_n)
        setf(self._fside, getf(self._fside) + out.fside_n)
        setf(self._fnrml, getf(self._fnrml) + out.fnrml_n)
        setf(self._roll, getf(self._roll) + out.roll_nm)

    def read_native_thermals(self):
        return xp.getDataf(self._native)

    def weather_key(self):
        """A fingerprint of the pilot's weather settings (the region's, not the values at the
        aircraft, which change with the place): what tells `NativeThermalGuard` whether a new
        flight brought a new weather. Every few seconds at most, never per frame. A value not
        finite is None: NaN equals nothing, so one that stayed NaN made every look a change and
        a new sky every two minutes (ChatGPT's audit, 2026-12-03)."""
        values = []
        for ref, count in self._region:
            if count:
                values.extend(_steady(v) for v in self._vector(ref, count))
            elif ref is not None:
                values.append(_steady(xp.getDataf(ref)))
        source = -1 if self._source is None else xp.getDatai(self._source)
        return source, tuple(values)

    @staticmethod
    def _vector(ref, count):
        values = []
        if ref is not None:
            xp.getDatavf(ref, values, 0, count)
        return values

    def write_native_thermals(self, value):
        """X-Plane 12.4.4 keeps a write to its region weather until its next weather update, up to
        a minute later, and reads back the old value meanwhile; then the rate at the aircraft
        eases to the new one over another minute (measured 2026-11-29). With `update_immediately`
        set it takes the value at once, at the region and the aircraft. So the flag is set for
        this one write and put back as it was: nothing else of the pilot's weather changes."""
        if self._immediately is None:
            xp.setDataf(self._native, value)
            return
        was = xp.getDatai(self._immediately)
        xp.setDatai(self._immediately, 1)
        xp.setDataf(self._native, value)
        xp.setDatai(self._immediately, was)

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

    @staticmethod
    def cloud_at(lat, lon, alt_m):
        """X-Plane's cloud at a point: `precip_rate_alt` of its weather there, which Laminar documents
        as precipitation at altitude and which E7 found above 0.02 inside a drawn cloud. None when
        X-Plane has no weather to give there. About 100 µs a call: a few a frame, ahead of need
        (`CloudMap.resolve`)."""
        info = xp.getWeatherAtLocation(lat, lon, alt_m)
        return None if info is None else info.precip_rate_alt

    def sky_layers(self):
        """X-Plane's cloud layers at the aircraft and its rain: (types 0-3, coverages 0-1, rain
        0-1), for less lift under them (`engine/shade.py`). Once a slow update."""
        kinds, covers = [], []
        xp.getDatavf(self._cloud_type, kinds, 0, CLOUD_LAYERS)
        xp.getDatavf(self._cloud_cover, covers, 0, CLOUD_LAYERS)
        return kinds, covers, xp.getDataf(self._rain)

    def cloud_layers(self):
        """X-Plane's three cloud layers at the aircraft: (types 0-3, coverages 0-1, bases m MSL,
        tops m MSL), for X-Plane's sky (`engine/xpsky.py`). Only when asked for."""
        layers = [], [], [], []
        for ref, values in zip((self._cloud_type, self._cloud_cover, self._cloud_base, self._cloud_tops), layers):
            xp.getDatavf(ref, values, 0, CLOUD_LAYERS)
        return layers

    def cloud_layers_set(self):
        """The pilot's three cloud layers, the region's setting, as `cloud_layers`: what those at
        the aircraft move to after a change. Only when asked for."""
        return tuple(self._vector(ref, CLOUD_LAYERS) for ref in self._region_clouds)

    def ground_m(self):
        """The ground under the aircraft, m MSL, whether or not the plugin is active."""
        return xp.getDatad(self._msl) - xp.getDataf(self._agl)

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


# With oxygen on, the pilot's felt altitude is held here at most: 8000 ft kept the screen clear for a
# whole wave flight at 16000 ft in the ASK 21 (2026-12-10), as a mask or cannula would.
OXYGEN_FELT_MAX_FT = 8000.0
FT_PER_M = 1.0 / 0.3048


class Oxygen:
    """Oxygen for the pilot: X-Plane's own oxygen system overridden and the felt altitude held at
    OXYGEN_FELT_MAX_FT at most, so its hypoxia does not black the screen out at wave heights in a
    glider with no bottle. X-Plane keeps a written felt altitude while the override is on (seen
    2026-12-10), so `hold` is called every few seconds, never per frame; it writes the override
    again each time, in case a new aircraft cleared it. `release` gives X-Plane its system back."""

    def __init__(self):
        self._override = xp.findDataRef("sim/operation/override/override_oxygen_system")
        self._felt = xp.findDataRef("sim/cockpit2/oxygen/indicators/pilot_felt_altitude_ft")
        self.held = False

    def hold(self, msl_m):
        if self._override is None or self._felt is None:
            return
        xp.setDatai(self._override, 1)
        xp.setDataf(self._felt, min(msl_m * FT_PER_M, OXYGEN_FELT_MAX_FT))
        self.held = True

    def release(self):
        if self.held:
            xp.setDatai(self._override, 0)
            self.held = False


class SkyView:
    """The view from high above the glider, looking straight down at X-Plane's clouds, the nose up.

    A view for the pilot, nothing more (Juan Luis, 2026-11-29: "un boton de vista de mirar las
    nubes desde el cielo"); the same camera is how X-Plane's sky may find its clouds later.
    X-Plane draws its clouds whole, with their shadows, from 40 km above them (measured
    2026-11-29). The camera stays `ABOVE_TOPS_M` over the highest cloud top at the aircraft, or
    over the aircraft without clouds, looked up again every `REFRESH_S`, and follows the glider
    each frame. Nothing pauses the sim.

    When it is held: only with an aircraft loaded, out of replay and out of VR. It is given back
    when the pilot turns it off or chooses another view, and by the plugin (`hide`) on a new
    flight or aircraft, an aircraft unloaded, entering VR, or the plugin disabled; in replay the
    camera callback gives it back itself. X-Plane is first put in its free camera, an outside
    view, as Laminar asks of a plugin that takes the camera (sound and 2D panels), and back in
    the 3D cockpit when the pilot turns the view off.

    Per frame while held: three reads, `worldToLocal`, and two reads for replay and VR.

    The glider is under the camera, so it is always at the middle of the screen, its nose up:
    a mark is drawn there while the view is held (`GliderMark`; Juan Luis, 2026-11-30, flying
    under X-Plane's sky: "un marcador del avion en esta vista"). The mark goes when the view is
    given back; when the pilot chose another view it is not drawn from then on, paused too, and
    its window goes within a second (`sync_mark`). With the
    training markers on, the thermals under it are drawn too (`ThermalOverview`), put there by the
    plugin.
    """

    ABOVE_TOPS_M = 20000.0
    REFRESH_S = 10.0

    def __init__(self, io, clock, log=print):
        self.io = io
        self.clock = clock
        self.mark = GliderMark(lambda: self.on, log)
        self.overview = ThermalOverview(self, log)
        self._lat = xp.findDataRef("sim/flightmodel/position/latitude")
        self._lon = xp.findDataRef("sim/flightmodel/position/longitude")
        self._psi = xp.findDataRef("sim/flightmodel/position/psi")
        self._replay = xp.findDataRef("sim/time/is_in_replay")
        self._vr = xp.findDataRef("sim/graphics/VR/enabled")
        self._outside = xp.findCommand("sim/view/free_camera")
        self._cockpit = xp.findCommand("sim/view/3d_cockpit_cmnd_look")
        self.alt_m = None  # the camera's height MSL while it is held
        self._next = 0.0

    @property
    def on(self):
        return self.alt_m is not None

    def in_vr(self):
        return self._vr is not None and bool(xp.getDatai(self._vr))

    def show(self, aircraft_loaded):
        """Take the camera. None if taken, else why not, for the pilot."""
        if not aircraft_loaded:
            return "no aircraft loaded"
        if self.in_vr():
            return "not in VR"
        if xp.getDatai(self._replay):
            return "not in replay"
        self.alt_m = self._height()
        self._next = self.clock() + self.REFRESH_S
        if self._outside is not None:
            xp.commandOnce(self._outside)
        xp.controlCamera(xp.ControlCameraUntilViewChanges, self._camera, None)
        self.mark.show()
        return None

    def refresh(self):
        """Look the height up again at the next frame: the glider was moved."""
        self._next = 0.0

    def hide(self, back_to_cockpit=False):
        self.overview.hide()
        self.mark.hide()
        if self.on:
            self.alt_m = None
            xp.dontControlCamera()
            if back_to_cockpit and self._cockpit is not None:
                xp.commandOnce(self._cockpit)

    def sync_mark(self):
        """Once a second: the camera callback cannot touch a window, so a view the pilot left by
        choosing another one loses its mark here."""
        if not self.on:
            self.overview.hide()
            self.mark.hide()

    def _height(self):
        _, covers, _, tops = self.io.cloud_layers()
        top = max((t for c, t in zip(covers, tops) if math.isfinite(c + t) and c >= 0.02), default=None)
        return (top if top is not None else xp.getDatad(self.io._msl)) + self.ABOVE_TOPS_M

    def _camera(self, position, losing, refcon):
        if (losing or position is None or self.alt_m is None or xp.getDatai(self._replay)
                or (self._vr is not None and xp.getDatai(self._vr))):
            self.alt_m = None  # the pilot chose another view, or replay or VR began
            return 0
        now = self.clock()
        if now >= self._next:
            self._next = now + self.REFRESH_S
            self.alt_m = self._height()
        x, y, z = xp.worldToLocal(xp.getDatad(self._lat), xp.getDatad(self._lon), self.alt_m)
        position[0], position[1], position[2] = x, y, z
        position[3], position[4], position[5], position[6] = -90.0, xp.getDataf(self._psi), 0.0, 1.0
        return 1


MARK_SIZE = 72  # the mark's window, square, in screen pixels
MARK_FILL = (1.0, 1.0, 1.0, 1.0)
MARK_EDGE = (0.0, 0.0, 0.0, 0.75)  # dark rim, so the mark reads over white cloud and pale ground


def _box(x0, y0, x1, y1, grow=0.0):
    return [(x0 - grow, y0 - grow), (x1 + grow, y0 - grow), (x1 + grow, y1 + grow), (x0 - grow, y1 + grow)]


def glider_shapes(grow=0.0):
    """A glider seen from above, nose up, centred in the mark's window: wing, fuselage, tail and a
    pointed nose, each a convex polygon in the window's pixels. `grow` widens every edge (the rim)."""
    c = MARK_SIZE / 2.0
    shapes = [
        _box(-31.0, 2.0, 31.0, 8.0, grow),  # wing
        _box(-2.5, -24.0, 2.5, 15.0, grow),  # fuselage
        _box(-10.0, -24.0, 10.0, -19.0, grow),  # tail
        [(-2.5 - grow, 15.0 - grow * 0.5), (2.5 + grow, 15.0 - grow * 0.5), (0.0, 22.0 + grow * 1.5)],  # nose
    ]
    return [[(c + x, c + y) for x, y in shape] for shape in shapes]


class GliderMark:
    """The glider's mark at the middle of the screen, for the view from above (`SkyView`).

    A window of its own in the flight overlay layer, made when the view is taken and destroyed
    when it is given back, drawn like the HUD: Panel Graphics where X-Plane 12.4.4 and XPPython3
    4.8.0 have it, else OpenGL. A failure only loses the mark, said once in the log."""

    def __init__(self, wanted, log=print):
        self.wanted = wanted  # whether the view is still held: asked at each draw
        self.log = log
        self.window = None
        self.panel = False
        self.failed = False
        self._colors = None
        self._GL = None

    @property
    def shown(self):
        return self.window is not None

    def show(self):
        if self.window is not None or self.failed:
            return
        try:
            left, top, right, bottom = xp.getScreenBoundsGlobal()
            x = int((left + right - MARK_SIZE) / 2)
            y = int((top + bottom - MARK_SIZE) / 2)
            extra = {}
            self.panel = panel_graphics_available()
            if self.panel:
                self._colors = (xp.makeColor(*MARK_EDGE), xp.makeColor(*MARK_FILL))
                extra = {"contentType": xp.WindowContentTypePanelGraphics}
            else:
                from OpenGL import GL  # only in the simulator: tests have no OpenGL

                self._GL = GL
            self.window = xp.createWindowEx(x, y + MARK_SIZE, x + MARK_SIZE, y, 1, self.on_draw,
                                            decoration=xp.WindowDecorationNone,
                                            layer=xp.WindowLayerFlightOverlay, **extra)
        except Exception:
            self._fail("making it")

    def hide(self):
        if self.window is not None:
            window, self.window = self.window, None
            try:
                xp.destroyWindow(window)
            except Exception:
                self._fail("removing it")

    def _fail(self, where):
        self.failed = True
        self.log(f"view from above: the glider's mark stopped, error {where}:\n" + traceback.format_exc())

    def on_draw(self, windowID, refCon):
        if self.failed or not self.wanted():
            return
        try:
            left, _, _, bottom = xp.getWindowGeometry(windowID)
            if self.panel:
                edge, fill = self._colors
                xp.transformPush()
                try:
                    xp.transformTranslate(left, bottom)
                    for color, grow in ((edge, 2.0), (fill, 0.0)):
                        for shape in glider_shapes(grow):
                            xp.polygon(color, clockwise(shape))
                finally:
                    xp.transformPop()
            else:
                GL = self._GL
                xp.setGraphicsState(alphaBlending=1)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDisable(GL.GL_CULL_FACE)
                for color, grow in ((MARK_EDGE, 2.0), (MARK_FILL, 0.0)):
                    GL.glColor4f(*color)
                    for shape in glider_shapes(grow):
                        GL.glBegin(GL.GL_POLYGON)
                        for x, y in shape:
                            GL.glVertex2f(left + x, bottom + y)
                        GL.glEnd()
        except Exception:
            self._fail("drawing it")  # never raise from a draw callback: XPPython3 stops calling it


# The thermals on the view from above (`ThermalOverview`), by strength class (`engine.markers`):
# weak, climbing, good, strong. Light blue where the markers have pale, to read over white cloud.
OVERVIEW_COLORS = ((0.55, 0.85, 1.0, 1.0), (1.0, 0.84, 0.08, 1.0), (1.0, 0.49, 0.04, 1.0), (1.0, 0.1, 0.27, 1.0))
OVERVIEW_RIM = (0.0, 0.0, 0.0, 0.8)
OVERVIEW_RANGE = (1.0, 1.0, 1.0, 0.5)  # the field's range: no thermal is loaded beyond it
OVERVIEW_MIN_PX = 5.0  # a core drawn at least this wide (radius): at 20 km up one is a pixel or two
OVERVIEW_BAND_M = 250.0  # a wave band mark's diamond, centre to corner, on the ground (500 looked big: Juan Luis, 2026-12-12)
OVERVIEW_BAND_PX = 6.0  # and at least this on the screen


class ThermalOverview:
    """The thermals under the view from above (`SkyView`), over the whole screen, while the training
    markers are on (`engine/overview.py` says which and where).

    A window of its own in the flight overlay layer, the size of the screen, that lets every click
    through; Panel Graphics only (X-Plane 12.4.4 and XPPython3 4.8.0), else nothing, said once in
    the log. Its marks are recorded into a retained drawing, to scale and north up around the
    place the glider was when they were chosen, again when they change or the camera's height
    does; each frame only moves that drawing to where that place is now and turns it with the
    heading: four reads and a few sums however many thermals. A cloud spot's thermal is a disc,
    one of the field's a ring, both in their strength's colour; the field's range a faint circle.
    The mountain wave's band marks are diamonds in their strength's colour, drawn with the
    thermals or alone (`overview.wave_bands`).

    A failure only loses the thermals on the view, said once in the log."""

    def __init__(self, view, log=print):
        self.view = view  # the SkyView: its camera's height, and the aircraft's datarefs
        self.log = log
        self.window = None
        self.failed = False
        self.marks = None  # what to draw: marks, the anchor's LocalFrame, the plane's height, range, bands
        self._version = 0
        self._drawn = None  # (version, scale) of the retained drawing
        self._drawing = None
        self._colors = None
        self._fov = xp.findDataRef("sim/graphics/view/field_of_view_deg")
        self.scale = 0.0  # px per m on the plane at the last frame (a dataref, for checks)
        self.draw_us = 0.0
        self.record_us = 0.0
        self.choose_us = 0.0  # the plugin's choice of them, the last
        self.count = self.spots = 0  # thermals drawn, and of them a cloud spot's
        self.bands = 0  # the wave's band marks drawn
        self.check = 0  # 1: the first mark also drawn straight, a white cross (dataref, for checks)

    @property
    def shown(self):
        return self.window is not None

    def set_marks(self, marks, anchor, plane_msl_m, range_m, bands=()):
        """New marks, metres from `anchor` (a `geo.LocalFrame` at the glider when chosen), on a
        level plane at plane_msl_m; range_m: the field's, around the anchor (None: no thermals, no
        circle); bands: the wave's band marks (`overview.Band`), metres from the same anchor."""
        self.marks = (marks, anchor, plane_msl_m, range_m, bands)
        self._version += 1
        self.count = len(marks)
        self.spots = sum(1 for m in marks if m.spot)
        self.bands = len(bands)

    def show(self):
        if self.window is not None or self.failed:
            return
        try:
            if not panel_graphics_available():
                self.failed = True
                self.log("view from above: no thermals drawn, they need X-Plane 12.4.4 and XPPython3 4.8.0")
                return
            self._colors = ([xp.makeColor(*c) for c in OVERVIEW_COLORS], xp.makeColor(*OVERVIEW_RIM),
                            xp.makeColor(*OVERVIEW_RANGE))
            left, top, right, bottom = xp.getScreenBoundsGlobal()
            self.window = xp.createWindowEx(left, top, right, bottom, 1, self.on_draw,
                                            click=self._pass, rightClick=self._pass, wheel=self._pass_wheel,
                                            cursor=self._cursor, decoration=xp.WindowDecorationNone,
                                            layer=xp.WindowLayerFlightOverlay,
                                            contentType=xp.WindowContentTypePanelGraphics)
            mark = self.view.mark.window
            if mark is not None:
                xp.bringWindowToFront(mark)  # the glider over its thermals
        except Exception:
            self._fail("making it")

    @property
    def px_per_km(self):
        return 1000.0 * self.scale

    def hide(self):
        self.marks = None
        self._version += 1
        self.count = self.spots = self.bands = 0
        if self.window is not None:
            window, self.window = self.window, None
            try:
                if self._drawing is not None:
                    xp.destroyRetainedDrawing(self._drawing)
                xp.destroyWindow(window)
            except Exception:
                self._fail("removing it")
            finally:
                self._drawing = None
                self._drawn = None

    def _pass(self, windowID, x, y, mouseStatus, refCon):
        return 0

    def _pass_wheel(self, windowID, x, y, wheel, clicks, refCon):
        return 0

    def _cursor(self, windowID, x, y, refCon):
        return xp.CursorDefault

    def _fail(self, where):
        self.failed = True
        self.log(f"view from above: the thermals stopped, error {where}:\n" + traceback.format_exc())

    def _record(self, scale):
        t0 = time.perf_counter()
        if self._drawing is not None:
            xp.destroyRetainedDrawing(self._drawing)
            self._drawing = None
        colors, rim, ring = self._colors
        marks, _, _, range_m, bands = self.marks
        xp.beginRetainedDrawing()
        try:
            if range_m is not None:
                xp.lineLoopWithWidth(ring, 1.5, overview.circle(0.0, 0.0, range_m * scale, 96))
            r = max(OVERVIEW_BAND_PX, OVERVIEW_BAND_M * scale)
            for b in sorted(bands, key=lambda b: b.strength):
                x, y = b.de_m * scale, b.dn_m * scale
                xp.polygon(rim, overview.diamond(x, y, r + 2.0))
                xp.polygon(colors[b.strength], overview.diamond(x, y, r))
            for m in sorted(marks, key=lambda m: (m.spot, m.strength)):  # discs and strong ones on top
                x, y = m.de_m * scale, m.dn_m * scale
                r = max(OVERVIEW_MIN_PX, m.r1_m * scale)
                if m.spot:
                    xp.polygon(rim, overview.circle(x, y, r + 1.5))
                    xp.polygon(colors[m.strength], overview.circle(x, y, r))
                else:
                    points = overview.circle(x, y, r)
                    xp.lineLoopWithWidth(rim, 4.0, points)
                    xp.lineLoopWithWidth(colors[m.strength], 2.0, points)
        finally:
            self._drawing = xp.endRetainedDrawing()
        self.record_us = (time.perf_counter() - t0) * 1e6

    def on_draw(self, windowID, refCon):
        if self.failed or self.marks is None or self.view.alt_m is None:
            return
        try:
            t0 = time.perf_counter()
            marks, anchor, plane_m, _, _ = self.marks
            left, top, right, bottom = xp.getWindowGeometry(windowID)
            v = self.view
            scale = overview.px_per_m(right - left, xp.getDataf(self._fov), v.alt_m - plane_m)
            if scale is None:
                return
            self.scale = scale
            # Recorded again when the marks change, or the scale by more than 1 %.
            if (self._drawing is None or self._drawn[0] != self._version
                    or abs(self._drawn[1] - scale) > 0.01 * scale):
                self._record(scale)
                self._drawn = (self._version, scale)
                scale_drawn = scale
            else:
                scale_drawn = self._drawn[1]
            heading = xp.getDataf(v._psi)
            de, dn = anchor.to_enu(xp.getDatad(v._lat), xp.getDatad(v._lon))  # the glider from the anchor
            x, y = overview.screen_offset(-de, -dn, heading, scale)
            xp.transformPush()
            try:
                xp.transformTranslate(0.5 * (left + right) + x, 0.5 * (top + bottom) + y)
                xp.transformRotate(0.0, 0.0, OVERVIEW_TURN * heading)
                k = scale / scale_drawn
                if k != 1.0:
                    xp.transformScale(k, k)
                xp.drawRetained(self._drawing)
            finally:
                xp.transformPop()
            if self.check and marks:
                m = marks[0]  # where the drawing's turn should have put it
                cx, cy = overview.screen_offset(m.de_m - de, m.dn_m - dn, heading, scale)
                cx += 0.5 * (left + right)
                cy += 0.5 * (top + bottom)
                xp.linesWithWidth(self._colors[2], 2.0, [(cx - 12, cy), (cx + 12, cy), (cx, cy - 12), (cx, cy + 12)])
            self.draw_us += 0.05 * ((time.perf_counter() - t0) * 1e6 - self.draw_us)
        except Exception:
            self._fail("drawing it")  # never raise from a draw callback: XPPython3 stops calling it


# Panel Graphics' turn for a heading: the drawing is north up, and the screen's top is the heading,
# so the world turns the other way. Its sign is Panel Graphics' (checked in X-Plane 12.4.4).
OVERVIEW_TURN = 1.0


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
        self._period = xp.findDataRef("sim/operation/misc/frame_rate_period")

    def frame_s(self):
        """How long this frame is, in the sim's time (s): at twice the sim's speed X-Plane gives
        twice the wall's (seen 2026-12-24). As at 60 a second where it gives none, paused."""
        period = xp.getDataf(self._period)
        return period if 0.0 < period < 10.0 else 1.0 / 60.0

    def ground_m(self, lat, lon):
        """The ground's height at a place, m MSL; None where no ground is loaded, which begins
        at about 125 km from the glider (seen 2026-11-06). Far from the local origin one probe
        lands a little beside the place: within about 20 m of height at 40 km, in the Andes."""
        info = self._probed(lat, lon)
        if info.result != xp.ProbeHitTerrain:
            return None
        return xp.localToWorld(info.locationX, info.locationY, info.locationZ)[2]

    def ground_at(self, lat, lon):
        """(height m MSL or None, on water?), as `ground_m`, with a second probe from the ground the
        first found: right over the place however far it is from the local origin, so that the same
        place has the same height from any."""
        height = self.ground_m(lat, lon)
        if height is None:
            return None, False
        info = xp.probeTerrainXYZ(self._probe, *xp.worldToLocal(lat, lon, height))
        if info.result != xp.ProbeHitTerrain:
            return None, False
        return xp.localToWorld(info.locationX, info.locationY, info.locationZ)[2], bool(info.is_wet)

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


KT_TO_MS = 0.514444
TUG_NEAR_M = 120.0  # the tug, AI plane 1, waits this near the glider: X-Plane's rope is some 56 m
TRIM_AXIS = 17  # what `joystick_axis_assignments` calls an axis with the elevator trim


class FlightReading:
    """What a prepared flight is checked by (`adventure.Start`), in SI units."""

    __slots__ = ("acf", "lat", "lon", "msl_m", "load_kg", "day", "local_s", "wind_e", "wind_n", "ias_ms")


class FlightIO:
    """X-Plane for `adventure.Start`: a flight begun, read, and the glider held in the air."""

    def __init__(self):
        ref = xp.findDataRef
        position = "sim/flightmodel/position/"
        self._place = ref(position + "latitude"), ref(position + "longitude"), ref(position + "elevation")
        self._total, self._empty = ref("sim/flightmodel/weight/m_total"), ref("sim/aircraft/weight/acf_m_empty")
        self._day, self._local = ref("sim/time/local_date_days"), ref("sim/time/local_time_sec")
        self._wind_x, self._wind_z = (ref("sim/weather/aircraft/wind_now_x_msc"),
                                      ref("sim/weather/aircraft/wind_now_z_msc"))
        self._ias, self._rho = ref(position + "indicated_airspeed"), ref("sim/weather/rho")
        self._velocity = tuple(ref(position + "local_v" + c) for c in "xyz")
        self._rates = tuple(ref(position + c) for c in "PQR")
        self._q = ref(position + "q")
        self._paused = ref("sim/time/paused")
        self._wheel_brake = ref("sim/flightmodel/controls/parkbrake")
        self._water = ref("sim/flightmodel/weight/m_jettison")
        self._trim, self._axes = ref("sim/cockpit2/controls/elevator_trim"), ref("sim/joystick/joystick_axis_assignments")
        self._pause = {on: xp.findCommand("sim/operation/pause_" + name) for on, name in ((True, "on"), (False, "off"))}
        self._here = tuple(ref(position + "local_" + c) for c in "xyz")
        self._tug = tuple(ref("sim/multiplayer/position/plane1_" + c) for c in "xyz")
        self._towing = ref("sim/flightmodel2/misc/tow_in_progress")
        self._on_ground, self._speed = ref("sim/flightmodel/failures/onground_any"), ref(position + "groundspeed")
        self._crashed = ref("sim/flightmodel2/misc/has_crashed")
        self._time, self._replay = ref("sim/time/total_running_time_sec"), ref("sim/time/is_in_replay")
        self._reading = FlightReading()

    @staticmethod
    def can_start():
        """Has this X-Plane and XPPython3 the Flight Initialization API (12.4, 4.8.0)?"""
        return hasattr(xp, "initFlight")

    @staticmethod
    def init_flight(init):
        """Load the flight; X-Plane comes back when it is done. Seconds it took; raises if refused,
        and then the flight there was goes on."""
        began = time.perf_counter()
        xp.initFlight(init)
        return time.perf_counter() - began

    def read(self):
        r = self._reading
        r.acf = xp.getNthAircraftModel(0)[1]
        r.lat, r.lon, r.msl_m = (xp.getDatad(ref) for ref in self._place)
        r.load_kg = xp.getDataf(self._total) - xp.getDataf(self._empty)
        r.day, r.local_s = xp.getDatai(self._day), xp.getDataf(self._local)
        r.wind_e, r.wind_n = xp.getDataf(self._wind_x), -xp.getDataf(self._wind_z)
        r.ias_ms = xp.getDataf(self._ias) * KT_TO_MS
        return r

    def tug_there(self):
        """Is X-Plane's tug waiting ahead of the glider?"""
        return math.dist([xp.getDatad(ref) for ref in self._here],
                         [xp.getDatad(ref) for ref in self._tug]) <= TUG_NEAR_M

    def look(self):
        """(time s, latitude, longitude, height m, on the ground, speed over it m/s, on tow, crashed) for
        `attempt.Attempt`; None in a pause or a replay."""
        if xp.getDatai(self._paused) or xp.getDatai(self._replay):
            return None
        return (xp.getDataf(self._time), *(xp.getDatad(ref) for ref in self._place), bool(xp.getDatai(self._on_ground)),
                xp.getDataf(self._speed), bool(xp.getDatai(self._towing)), bool(xp.getDatai(self._crashed)))

    def paused(self):
        return bool(xp.getDatai(self._paused))

    def pause(self, on):
        xp.commandOnce(self._pause[on])

    def hold(self, heading_deg, pitch_deg, ias_ms, sink_ms):
        """This frame in steady flight: wings level, this speed through the air there is, no rates."""
        rho = xp.getDataf(self._rho)
        tas = ias_ms * math.sqrt(1.225 / rho) if 0.2 < rho < 1.6 else ias_ms
        h, p = math.radians(heading_deg), math.radians(pitch_deg)
        x, y, z = self._velocity
        xp.setDataf(x, tas * math.sin(h) + xp.getDataf(self._wind_x))
        xp.setDataf(y, -sink_ms)
        xp.setDataf(z, -tas * math.cos(h) + xp.getDataf(self._wind_z))
        ch, sh, cp, sp = math.cos(0.5 * h), math.sin(0.5 * h), math.cos(0.5 * p), math.sin(0.5 * p)
        xp.setDatavf(self._q, [ch * cp, -sh * sp, ch * sp, sh * cp], 0, 4)
        for ref in self._rates:
            xp.setDataf(ref, 0.0)

    def brake(self):
        """The wheel brake held on, 0 to 1."""
        return xp.getDataf(self._wheel_brake)

    def set_brake(self, ratio):
        xp.setDataf(self._wheel_brake, ratio)

    def set_water(self, kg):
        """The water ballast, written only where it is not so already."""
        if abs(xp.getDataf(self._water) - kg) > 0.5:
            xp.setDataf(self._water, kg)

    def trim(self, ratio):
        """Set the elevator trim, unless one of the pilot's axes has it. True if set."""
        axes = []
        xp.getDatavi(self._axes, axes, 0, xp.getDatavi(self._axes, None, 0, 0))
        if TRIM_AXIS in axes:
            return False
        xp.setDataf(self._trim, ratio)
        return True
