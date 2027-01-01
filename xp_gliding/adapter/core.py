"""Adapter core: from the aircraft's state to the forces X-Plane must apply.

This is the adapter's logic without the SDK, so it can be tested outside the
simulator; `xpio.py` reads the datarefs into an `AircraftState` and writes an
`Injection` back. Nothing here imports `xp`.

Per frame (`Injector.step`): place the sample points (centre, wing tips, tail)
at their real 3D positions, ask the engine for the vertical air velocity at
each (the tail only once a slow update: nothing but the flight logger reads
it), and turn it into
- the energy force F = m g w / V_TAS along the air-relative velocity, with w
  the span average of the wing samples, split into X-Plane's body axes;
- the gust roll moment from the spanwise gradient of w, times the pilot's wing
  feel (`roll_gain`: the real moment is too small to see without the body's
  sense of it), plus the gradient that cancels the energy force's
  climbing-turn artifact, never multiplied (`helix_gradient`:
  the glider climbs relative to the air instead of the air rising, which
  would make it overbank in a thermal).

About once a second (`Injector.slow_update`): load and drop thermal tiles
around the aircraft, move the local origin when the aircraft is far from it,
and find the nearest thermal for the instruments.

The wind is X-Plane's. `Injector.carry` integrates it every frame into the offset between
the ground and the air (`engine/wind.py`), and the field is only ever asked about the
aircraft's position in the air's frame. If the thermals lean (off by default), that position
is also shifted by the lean at the aircraft's height, from X-Plane's layers of wind
(`Injector.lean_update`, in the slow path).

Which wind carries the sky. By default the wind at the aircraft, so in shear it stays with its
thermal at any height. With `wind_at_clouds` (off by default) it is the wind at
the clouds' base, from the same layers (`Injector.sky_wind_update`): the emitters move with it,
and the aircraft moves through the sky at the difference. Particles appear to go on moving at
about the wind at the aircraft, so in shear they fall behind their emitters (flown, read from
screenshots).

The lift ends with its cloud. A cloud has one height MSL, whatever the ground under the glider is
doing, so each thermal is read at a height from a floor of its own (`engine.field.height_in_thermal`).
The floor comes from its cloud's base (`clouds.CloudHeights`), set in the slow path when the thermal
loads. With no `heights`, thermals have no floor and the glider's AGL rules.

The day's depth. `zi` is the pilot's setting, or, with `weather_base_enabled`, the cloud base
X-Plane's weather gives (`engine.day.weather_base_m`) over the sky's `cloud_base_zzi`, so the clouds
are where the weather would put them (`Injector.zi_m`). The field is made for that zi, which sets how
many thermals it holds (`engine.field.thermal_density_per_km2`), and made again when it changes. The weather is read when a sky begins and
once more about 90 s later, for real weather that arrives late, then kept (`WeatherBase`).

A new sky at the same place and time (a new zi, a new cloud map in X-Plane's sky, a setting) is
loaded a little a frame while the field in use flies on, and put in use whole: loaded in one frame,
a field is a hitch of 50 to 100 ms (`Injector.build`). A new flight or a jump loads it at once, as
there is no sky to fly meanwhile.

The daily cycle (`engine/daycycle.py`, unless `sun_enabled` is off): no thermal is born with the sun
low, and the w* in use is the menu's times the share of the day's peak at this hour (`Injector.wstar_ms`)
for the lift, the markers and the lean. X-Plane's cloud layers at the aircraft take a share of it,
and rain all of it, over a few minutes (`engine/shade.py`, always on: a clear sky changes nothing).
Good and bad areas (`engine/areas.py`, setting `areas_enabled`, off by default) vary the number and
strength of the thermals over tens of kilometres, from the seed and the date.
Streets (`engine/streets.py`, setting `streets_enabled`) line the random field's thermals up along
X-Plane's wind when it is firm enough: `Injector.streets_update` reads it from X-Plane's layers every
few seconds. A change of wind is for the thermals yet to be born. In the first `STREETS_SETTLE_S` of
a sky a large one makes the sky again instead: X-Plane's weather can arrive some seconds after the
flight, and the streets would then take half an hour to form. The clouds go and come back with it.
Sunny slopes (`engine/slopes.py`, setting `slopes_enabled`, off by default): on a blue day in
the hills some of the thermals come from the slopes in the sun. Their ground is read all at once when a
flight begins, before there is a sky to fly, and after that a little a frame (`Injector.read_ground`). Where
the air has been is noted every frame (`Injector.track`), whether they are on or not, so that a sky
made later in the flight has each of their thermals where it was born.
A hotspot flight (`Injector.hotspots`, from the setting `hotspots`) has thermals only from a file's
hotspots (`engine/hotspots.py`) in place of the random field, and no areas; they are born over the
ground and placed in the air with the drift (`AirDrift.to_air_at`).
X-Plane's sky (`Injector.plan`, an `engine.xpsky.SkyPlan`, from the setting `xpsky_level`) sets the
sky, the strength, the areas and the edges in place of the settings, and its base is X-Plane's
cumulus layer's (`WeatherBase.read_layer`), or on a blue day the weather's as above. With X-Plane's
cloud map (`Injector.spots`, an `engine.cloudmap.CloudMap` the plugin makes from a RADR sweep), the
random field loses its cloud carriers over the ground the map covers and the map's spots fire
thermals under X-Plane's clouds, none over water.
Each thermal is also as deep as the day was at its birth
(`FieldConfig.depth_cycle`): zi above is the afternoon's, and `Injector.zi_now_m` the moment's; in
X-Plane's sky every thermal is as deep as its weather, since X-Plane's clouds stand at their base
all day. None is born over
water (`Injector.accept_thermal`). A thermal keeps its place in the air,
so what counts is the ground under it at its birth, worked out in the present wind: the field and
the clouds load the same thermal at different times, and in a steady wind must agree about it.
Born over land, it can drift out over the sea.

X-Plane's conventions (DataRefs.txt, XP 12.4.3): `faxil_plug_acf` positive
pushes the aircraft *backward*, `fside_plug_acf` positive pushes it right,
`fnrml_plug_acf` positive pushes it up, `L_plug_acf` positive rolls right.
`sim/flightmodel/position/beta` is positive with the nose right of the flight
path (measured by the test pilot, 2026-11-03), the opposite of the engine's convention.

Debug modes, for measurements: `uniform_ms` replaces the field with the same
w everywhere (checks the climb gain at any speed and bank); `debug_dwdy` replaces
the spanwise gradient for the roll moment (checks the roll sign).
"""

import math
import time

from ..engine import injection as inj
from ..engine.day import BASE_MAX_M, BASE_MIN_M, weather_base_m
from ..engine.areas import factors as area_factors
from ..engine.shade import Shade, sky_cover, strength_share
from ..engine.edge import EdgeTurbulence, bumps
from ..engine.field import (EDGE_RING, EDGE_SINK_GAIN, LOAD_AHEAD_S, SKY_NAMES, SPOT_KEY, FieldConfig,
                            ThermalField, hotspot_keys, sky_index, sky_named)
from ..engine.geo import LocalFrame
from ..engine.slopes import Ground, SunnySlopes, Track
from ..engine.streets import ASPECT, Streets, wanted as streets_wanted
from ..engine.sun import SUN_MIN_DEG, sun_elevation_deg
from ..engine.wave import SIERRA_BISHOP, Handover, Wave
from ..engine.wave_air import temperature_table
from ..engine.wave_terrain import TerrainWave
from ..engine.wind import AirDrift, Lean, layer_wind
from .clouds import JUMP_S

NEAREST_MAX_M = 5000.0
JUMP_M = 5000.0  # moved farther than this between slow updates: a new flight, or the map
KT_TO_MS = 0.514444
WEATHER_REREAD_S = 90.0  # real weather arrives late: read once more this long after the first base
WEATHER_RETRY_S = 10.0  # no data yet: ask again this soon (seen with real weather, 2026-11-09)
WEATHER_READS = 2  # readings with data, then the base is kept
WEATHER_KEEP_M = 100.0  # a later base closer than this to the one in use is not worth a new sky
# No lift of this model comes near this (30 m/s at the strongest core offline, w* 8 in the narrow
# sky): more, or a value that is not a number, is a fault, and no force is better than a wrong one.
MAX_LIFT_MS = 50.0
AIR_SETTLE_S, AIR_FAR_MS = 20.0, 0.5  # X-Plane's wind can come after a flight's first frame: see `_air_settles`
STREETS_SETTLE_S = 60.0  # a wind that changes a lot this soon after a sky begins makes it again
STREETS_LOST_S = 30.0  # X-Plane with no layer of wind in use for this long is calm, and not a gap in its weather
# The floors of a sky's thermals ask X-Plane for the ground five times each: at once for those this
# near the glider, the rest a little a frame, or a new sky in flight was a hitch of 70 ms.
FLOORS_NEAR_M = 3000.0
MAX_KICK_GAP_S = 0.25  # frames further apart than this (a pause, a hitch) start the kick over
# X-Plane's time acceleration, as `SimRate` measures it: over this long a wall clock, within
# SIM_RATE_SNAP of 1 read as 1 (the sky's clock is single precision: 4 ms steps by day), and
# above MAX_SIM_RATE, or not above 0, a clock set by hand rather than a rate.
SIM_RATE_WINDOW_S = 1.0
SIM_RATE_SNAP = 0.03
MAX_SIM_RATE = 32.0


def wind_layers(altitudes_msl_m, speeds_kt, from_deg, ground_m):
    """X-Plane's layers of wind as (heights above ground, east, north), ascending, in m and m/s.

    Its direction is where the wind comes from, and the engine wants where it goes. A layer not
    in use has a speed of -1 and an altitude that means nothing, among the ones in use (seen in
    X-Plane 12.4.3 on 2026-11-05). A layer with a value that is not a number is left out like one
    not in use: carried into the lean or the drift it would stop the plugin or stay in the sky.
    """
    heights, east, north = [], [], []
    layers = [(alt, speed, direction) for alt, speed, direction in zip(altitudes_msl_m, speeds_kt, from_deg)
              if math.isfinite(alt + speed + direction)]
    for alt, speed, direction in sorted(layers):
        if speed < 0.0 or (heights and alt - ground_m <= heights[-1]):
            continue  # the engine interpolates in height: the same height twice has no slope
        a = math.radians(direction)
        heights.append(alt - ground_m)
        east.append(-speed * KT_TO_MS * math.sin(a))
        north.append(-speed * KT_TO_MS * math.cos(a))
    return heights, east, north


class AircraftState:
    """What the adapter reads from X-Plane each frame."""

    __slots__ = ("lat", "lon", "agl_m", "msl_m", "psi_deg", "phi_deg", "alpha_deg", "beta_deg",
                 "r_rad", "tas_ms", "mass_kg", "rho", "t_zulu_s", "t_local_s", "sky_t_s", "day",
                 "wind_x_ms", "wind_z_ms")

    def __init__(self):
        self.lat = self.lon = 0.0
        self.agl_m = self.msl_m = 0.0
        self.psi_deg = self.phi_deg = self.alpha_deg = self.beta_deg = 0.0
        self.r_rad = 0.0  # body yaw rate, positive yawing right
        self.tas_ms = 0.0
        self.mass_kg = 0.0
        self.rho = 1.225
        self.t_zulu_s = self.t_local_s = 0.0
        self.sky_t_s = 0.0  # the engine's t: `field.sky_time`
        self.day = 0
        self.wind_x_ms = self.wind_z_ms = 0.0  # X-Plane's wind at the aircraft, local axes


class Injection:
    """What the adapter applies, and the lift behind it (also published as datarefs)."""

    __slots__ = ("faxil_n", "fside_n", "fnrml_n", "roll_nm", "force_n", "kick_n",
                 "w_centre", "w_left", "w_right", "w_tail", "w_span", "dw_dy", "dw_dy_helix")

    def __init__(self):
        self.clear()

    def clear(self):
        self.faxil_n = self.fside_n = self.fnrml_n = self.roll_nm = self.force_n = self.kick_n = 0.0
        self.w_centre = self.w_left = self.w_right = self.w_tail = self.w_span = 0.0
        self.dw_dy = self.dw_dy_helix = 0.0


class Nearest:
    """Nearest alive thermal, refreshed by slow_update."""

    __slots__ = ("distance_m", "bearing_deg", "core_ms", "floor_m", "depth", "alive", "loaded")

    def __init__(self):
        self.distance_m = -1.0  # -1: none within NEAREST_MAX_M
        self.bearing_deg = 0.0
        self.core_ms = 0.0  # lift at its centre, at the aircraft's height
        self.floor_m = -1.0  # where its height starts, m MSL; -1: no thermal, or no floor
        self.depth = 0.0  # its zi over the afternoon's (daily cycle); 0: no thermal
        self.alive = 0  # thermals alive among those loaded
        self.loaded = 0


def _positive(value):
    return isinstance(value, (int, float)) and math.isfinite(value) and value > 0.0


class NativeThermalGuard:
    """Keeps XP12's native thermal setting at 0 while our thermals are active.

    Our thermals replace the native ones, and the native setting only adds a uniform sink, so it
    must be 0 under our thermals. The value found is saved first: it is the pilot's thermal rate
    (X-Plane's sky reads it, `rate`), and it is written back when our thermals stop.

    Who wrote X-Plane's rate is never known from the dataref alone: a 0 may be the guard's own,
    or X-Plane's or the pilot's. So, at each check (every `period_s`, not every frame, and also
    whenever the rate is asked for or given back, so that a value set a moment ago is never
    reported stale or overwritten), the rate is read with the weather's fingerprint
    (`weather_key`, the pilot's settings):

    - A positive value read while engaged was written by someone else (real weather, a new
      flight, the pilot in the weather window): it is the new one to save, and 0 is written again.
    - A 0 read while engaged is the guard's own, and the saved value stays while the weather is
      the one it was saved under. Real weather changing by itself (`drifts`, given the fingerprints
      before and after) is still that weather: followed, the value kept.
    - Another weather of the same source (`same_source`: the pilot's own weather edited in flight
      in the weather window, a preset chosen there too) keeps the value, and a positive one read
      with it replaces it.
      The window shows X-Plane's rate, which is the guard's own 0, and writes it back with the
      rest when the pilot leaves it: changing only the wind lost 400 ft/min to that 0, and the
      level's stronger default took its place (Juan Luis's flight, 2026-12-06).
    - Another weather of another source (real weather turned on or off), seen by the guard itself
      at a check, brings its own rate, or none: X-Plane may write it a while after the settings,
      so the value stays until a positive one comes, or 0 is saved when the change has settled
      at the aircraft (`weather_settled`, X-Plane's sky), after `settle_s`, or when given back.
      The guard once learnt of such a change only from the plugin, in X-Plane's sky, and lost it
      to a level changed, a jump, a second change before the first settled or real weather that
      had moved before: the old rate stayed on a weather with none (Gemini's audit, 2026-12-03).
    - After a new flight (`renew`), any other fingerprint, real weather's too, is a new weather,
      at once: X-Plane put it with the flight, and a rate it has with it. Without this a flight
      set to 0 after one set to 400 ft/min kept 2.032 m/s (found 2026-11-29); a new flight with
      the same weather (another airport, the plugin putting the glider near a cloud) keeps the
      value (audit, 2026-11-29).
    - Left: the pilot setting 0 by hand in flight, over a rate the guard holds at 0, cannot be
      told from the guard's own 0 that the window shows and gives back, and keeps the old rate;
      a new flight with its weather takes 0.
    """

    def __init__(self, read, write, period_s=5.0, weather_key=None, drifts=None, settle_s=120.0,
                 same_source=None):
        self.read = read
        self.write = write
        self.period_s = period_s
        self.settle_s = settle_s
        self.weather_key = weather_key or (lambda: None)
        self.drifts = drifts or (lambda before, after: False)
        self.same_source = same_source or (lambda before, after: False)
        self.engaged = False
        self.saved = 0.0
        self._next = 0.0
        self._now = 0.0  # the last time given (`want`)
        self._key = None  # the weather's fingerprint at the last check
        self._renewing = False  # a new flight since the last check
        self._waiting = None  # since when another weather's rate is waited for; None: not

    def want(self, active, now):
        self._now = now
        if active and not self.engaged:
            value = self.read()
            self.saved = value if _positive(value) else 0.0
            self._key = self.weather_key()
            self._waiting = None
            self.write(0.0)
            self.engaged = True
            self._renewing = False
            self._next = now + self.period_s
        elif not active and self.engaged:
            self.release()
        elif active and now >= self._next:
            self._next = now + self.period_s
            self._check()

    def rate(self):
        """The pilot's thermal rate now, m/s: the saved one while engaged, after a fresh look."""
        if not self.engaged:
            value = self.read()
            return value if _positive(value) else 0.0
        self._check()
        return self.saved

    def release(self):
        if self.engaged:
            self._check(hold=False)
            self._stop_waiting()  # nothing came with the new weather: X-Plane writes it if it has one
            self.write(self.saved)
            self.engaged = False

    def renew(self):
        """A new flight: X-Plane may have put a new weather with its own rate, maybe 0. Settled
        at the next check, which leaves X-Plane the moment it needs to write it."""
        if self.engaged:
            self._renewing = True

    def weather_settled(self):
        """The pilot's changed weather in place at the aircraft: after a last look, its rate is
        the one saved if a positive one came since the change, else 0."""
        if self.engaged:
            self._check()
            self._stop_waiting()

    @property
    def waiting(self):
        """Is another weather's rate waited for?"""
        return self._waiting is not None

    def _stop_waiting(self):
        if self._waiting is not None:
            self.saved = 0.0
            self._waiting = None

    def _check(self, hold=True):
        key = self.weather_key()
        value = self.read()
        new_flight = False
        if key != self._key:
            if self._renewing:
                new_flight = True
                self._waiting = None
            elif self.same_source(self._key, key):
                self._waiting = None  # the window's edit: its 0 is the guard's own, given back
            elif not self.drifts(self._key, key):
                self._waiting = self._now  # a second change waits from its own start
            self._key = key
        if _positive(value):
            self.saved = value
            self._waiting = None
            if hold:
                self.write(0.0)
        elif new_flight:
            self.saved = 0.0
        elif self._waiting is not None and self._now - self._waiting >= self.settle_s:
            self._stop_waiting()
        self._renewing = False


class SimRate:
    """Simulated seconds per wall second: X-Plane's time acceleration (2x, 4x), or less than 1
    when X-Plane slows its clock at a low frame rate.

    The kick and the edge's bumps step on the wall clock (`time.perf_counter`, fine-grained), and
    their filters and gradients are in simulated seconds, so their frame's dt is the wall's
    times this. Measured from the sky's clock, already read each frame, over a second of wall
    clock: no dataref more, and the sky's single-precision clock (4 ms steps by day) is precise
    enough over a second but not over a frame. A change of acceleration is followed a second
    later; a clock set by hand gives no rate and the last is kept; `restart` after a pause, a
    replay or a hitch, which stop the sky's clock but not the wall's.
    """

    __slots__ = ("rate", "_wall0", "_sim0")

    def __init__(self):
        self.rate = 1.0
        self._wall0 = self._sim0 = None

    def restart(self):
        """Measure afresh from the next frame, keeping the rate in use until then."""
        self._wall0 = self._sim0 = None

    def update(self, wall_s, sim_s):
        """The rate for this frame, from the wall clock and the sky's (both in seconds)."""
        if self._wall0 is None or not math.isfinite(sim_s):
            self._wall0, self._sim0 = wall_s, sim_s
            return self.rate
        span = wall_s - self._wall0
        if span >= SIM_RATE_WINDOW_S:
            rate = (sim_s - self._sim0) / span
            if 0.0 < rate <= MAX_SIM_RATE:
                self.rate = 1.0 if abs(rate - 1.0) <= SIM_RATE_SNAP else rate
            self._wall0, self._sim0 = wall_s, sim_s
        return self.rate


class WeatherBase:
    """The cloud base from X-Plane's weather, read when a sky begins and once more later.

    `reset` starts over: a new flight, or the setting turned on. Then `due` asks for a reading
    now. A reading without data enough is asked again `WEATHER_RETRY_S` later; one with data,
    `WEATHER_REREAD_S` later, and after a second one with data the base is kept. A base is in m
    above the ground under the aircraft at the first reading with data. The second is worked out
    over that same ground, so that it changes with the weather and not with the terrain flown
    over since (seen 2026-11-09 at Santiago: 550 m of rising ground gave 380 m less base).
    """

    __slots__ = ("base_m", "ground_m", "reads", "with_data", "next_s")

    def __init__(self):
        self.reset(0.0)

    def reset(self, now):
        self.base_m = self.ground_m = None
        self.reads = self.with_data = 0
        self.next_s = now

    def due(self, now):
        return now >= self.next_s and self.with_data < WEATHER_READS

    def take(self, base_m, now):
        """A reading (None, or not a number: no data enough). True if the base in use changed."""
        self.reads += 1
        if base_m is None or not math.isfinite(base_m):
            self.next_s = now + WEATHER_RETRY_S
            return False
        self.with_data += 1
        self.next_s = now + WEATHER_REREAD_S
        if self.base_m is not None and abs(base_m - self.base_m) < WEATHER_KEEP_M:
            return False
        self.base_m = base_m
        return True

    def read(self, ground_m, heights_m, temperatures_c, dew_points_c, now):
        """A reading of X-Plane's layers over the ground under the aircraft (m MSL) now."""
        ground_m = ground_m if self.ground_m is None else self.ground_m
        base = (weather_base_m(ground_m, heights_m, temperatures_c, dew_points_c)
                if math.isfinite(ground_m) else None)
        changed = self.take(base, now)
        if self.with_data == 1 and self.ground_m is None:
            self.ground_m = ground_m
        return changed

    def read_layer(self, ground_m, base_msl_m, now):
        """A reading of a cloud layer's base (m MSL; None: no layer to read) over the ground under
        the aircraft, kept, as `read`, within the heights the engine flies and over the ground of
        the first reading. X-Plane's sky reads its cumulus layer so. A height not a number, or
        infinite, gives no base (an infinite one would have been kept as the highest)."""
        ground_m = ground_m if self.ground_m is None else self.ground_m
        usable = base_msl_m is not None and math.isfinite(base_msl_m) and math.isfinite(ground_m)
        base = min(max(base_msl_m - ground_m, BASE_MIN_M), BASE_MAX_M) if usable else None
        changed = self.take(base, now)
        if self.with_data == 1 and self.ground_m is None:
            self.ground_m = ground_m
        return changed

    @property
    def published_m(self):
        """The base for a dataref: -1 for none yet."""
        return -1.0 if self.base_m is None else self.base_m


class Injector:
    def __init__(self, settings, geometry):
        self.settings = settings
        self.bad_frames = 0  # frames left without force: a reading or a result not a number
        self.uniform_ms = 0.0
        self.debug_dwdy = 0.0
        self.samples = None
        self.wave_samples = None  # the same points over the ground, for the wave
        self.clp = self.cla = 0.0
        self.geometry = None
        self.kick = inj.HighPass()  # what changes in the lift, for the kick (sharper edges)
        self._kick_t = None  # time.perf_counter of the kick's last frame
        self.sim_rate = SimRate()  # the kick's simulated seconds per wall second
        self.turbulence = EdgeTurbulence()  # how strong the edge's bumps are where the glider is
        self.turb_ms = 0.0  # their amplitude, last frame: published
        self.set_geometry(geometry)
        self.frame = None
        self.field = None
        self._field_key = None
        # The next sky's field while it loads over several frames, the one in use flying on
        # (`slow_update`, `build`); None when there is none.
        self.pending = None
        self._pending_key = None
        self.builds = 0  # how many fields were loaded that way (published)
        self.drift = AirDrift()
        self.lean = Lean()
        self.lean_e_m = self.lean_n_m = 0.0  # the lean at the aircraft, last frame: published
        self.sky_wind = None  # (east, north) at the clouds' base, if that carries the sky
        # The streets: X-Plane's layers of wind as last read (heights MSL, east, north), when the sky
        # they shape began, and how many times its wind has made it again (part of the field's key).
        self.wind_msl = None
        self._streets_from_t = None
        self._streets_lost_t = None  # since when X-Plane has had no layer in use; None: it has
        self._streets_made = 0
        self._new_flight = False  # X-Plane told of one: its wind may be another, or not here yet
        self.street_strength = self.street_axis_deg = self.street_spacing_m = 0.0  # published
        self.street_wave = self.street_here = 0.0
        # The sunny slopes: the ground read for them, where the air has been, and how many times a new
        # flight or place has made their sky again (part of the field's key).
        self.ground = Ground()
        self.track = Track()
        self._slopes_made = 0
        self._air_from = None  # (when, wind east, wind north) of the flight's first note of the air
        self.ground_at = None  # ground_at(lat, lon): (height, wet), set by the plugin
        self.slopes_alive = 0  # published: their thermals alive in the field
        self.ground_us_max = 0.0  # the slowest frame's reading of their ground
        self.nearest = Nearest()
        self.is_wet = None  # is_wet(lat, lon), set by the plugin: the terrain is not ours to read
        self.heights = None  # clouds.CloudHeights, set by the plugin: the lift ends with its cloud
        # A hotspot flight's hotspots (`engine/hotspots.HotspotSet`), set by the plugin from the
        # setting `hotspots`; None: a normal flight, the random field.
        self.hotspots = None
        # X-Plane's sky (`engine/xpsky.SkyPlan`), set by the plugin from the weather when that kind
        # of flight is chosen: it sets the sky, the depth, the strength, the areas and the edges in
        # place of the settings, which stay as the pilot left them for the other kinds. None: not
        # that kind of flight.
        self.plan = None
        # X-Plane's cloud map in X-Plane's sky (`engine/cloudmap.CloudMap`), set by the plugin from
        # a RADR sweep: its spots' thermals under X-Plane's clouds, and the random field without
        # its cloud carriers. None: no map (not that kind of flight, a blue day, no answer yet).
        self.spots = None
        self._last_place = None  # (t, lat, lon) at the last slow update
        self._floors_left = []  # thermals still without a floor, for `load_ahead`
        self.floors_us = self.floors_us_max = 0.0  # the last time thermals got their floors
        self.water_checked = self.water_rejected = 0  # thermals asked about, and left out
        self.sun_elevation_deg = 0.0  # the engine's sun at the aircraft, to compare with X-Plane's
        self.sun_share = 1.0  # the share of a full day's thermals alive (`ThermalField.sink_share`)
        self.day_share = 1.0  # w* of the moment over the menu's, the day's peak (daily cycle)
        self.depth_share = 1.0  # zi of the moment over the afternoon's (the daily cycle's depth)
        self.shade = Shade()  # less lift under X-Plane's clouds, none in rain
        self.sky_cover = 0.0  # the share of the sun X-Plane's layers stop, at the aircraft
        self.rain = 0.0  # X-Plane's rain_percent
        # The good or bad area at the aircraft (engine/areas.py), in the air's frame: its quality
        # and the thermals' number and strength there, times. 0, 1, 1 with the areas off.
        self.area_quality = 0.0
        self.area_density = self.area_strength = 1.0
        self.weather = WeatherBase()
        self.jumped = False  # the last slow update found a jump: a new flight, the map, the clock
        # The tail's sample feeds only a dataref the flight logger reads (pitch is not modelled),
        # so it is taken once a slow update, not every frame.
        self._tail_due = True
        self.w_tail = 0.0
        # The mountain wave (engine/wave.py) over its one ridge, or over the probed terrain
        # (engine/wave_terrain.py, `wave_terrain`), and at the glider, last frame: its lift at the
        # centre and where the glider is, downwind of the crest (the plan's centre) and along it.
        self.ridge_wave = Wave(SIERRA_BISHOP)
        self.terrain_wave = TerrainWave()
        self.wave = self.ridge_wave
        self._wave_key = None  # what the weather's wave was last worked out from
        self.wave_handover = Handover()  # the waves a change of air has just replaced, eased out
        self.wave_w_ms = self.wave_x_m = self.wave_s_m = 0.0

    def set_geometry(self, geometry):
        self.geometry = geometry
        self.samples = inj.SampleGeometry(geometry.span_m, geometry.tail_arm_m)
        self.wave_samples = inj.SampleGeometry(geometry.span_m, geometry.tail_arm_m)
        self.clp = inj.roll_damping(geometry.aspect_ratio, geometry.taper)
        self.cla = inj.lift_slope(geometry.aspect_ratio)

    @property
    def sky_index(self):
        return sky_index(self.settings.sky)

    @sky_index.setter
    def sky_index(self, index):
        if 0 <= index < len(SKY_NAMES):
            self.settings.lend({"sky": SKY_NAMES[index]})  # a script's: only the dataref writes it

    # --- what X-Plane's sky sets in place of the settings -------------------------

    @property
    def sky_name(self):
        return self.settings.sky if self.plan is None else self.plan.sky

    @property
    def base_from_weather(self):
        return self.plan is not None or self.settings.weather_base_enabled

    @property
    def areas_on(self):
        return self.settings.areas_enabled if self.plan is None else self.plan.areas

    @property
    def streets_on(self):
        """The random field's, in a sky that follows the wind: not X-Plane's sky nor hotspots."""
        st = self.settings
        return st.streets_enabled and st.wind_enabled and self.plan is None and self.hotspots is None

    @property
    def slopes_on(self):
        """The random field's, on a blue day of ours, under the sun and without the areas."""
        st = self.settings
        return (st.slopes_enabled and st.sun_enabled and st.blue_day and not st.areas_enabled
                and self.plan is None and self.hotspots is None and self.ground_at is not None)

    @property
    def edges_on(self):
        return self.settings.edge_enabled if self.plan is None else self.plan.edges

    @property
    def blue(self):
        """No thermal has a cloud of ours: a blue day, or X-Plane's sky, whose clouds are X-Plane's."""
        return self.plan is not None or self.settings.blue_day

    @property
    def zi_m(self):
        """The day's depth in use: from the weather's cloud base if that is on and read, if not the setting."""
        if self.base_from_weather and self.weather.base_m is not None:
            return self.weather.base_m / sky_named(self.sky_name).cloud_base_zzi
        return self.settings.zi_m

    @property
    def field_zi_m(self):
        """The depth the thermals in use were made for. Not yet `zi_m` while another sky is built
        for it: read with the new one, the old sky sank at up to 1 m/s for a moment (Gemini's audit
        before 3.0)."""
        return self.zi_m if self.field is None else self.field.config.zi_m

    @property
    def zi_now_m(self):
        """The depth of the moment at the aircraft: `zi_m`, the afternoon's, with the daily cycle."""
        return self.zi_m * self.depth_share

    @property
    def wstar_ms(self):
        """The w* of the moment: the menu's, the day's peak, times the daily cycle's share and
        what X-Plane's clouds and rain leave of it."""
        peak = self.settings.wstar_ms if self.plan is None else self.plan.wstar_for(self.zi_m)
        return peak * self.day_share * self.shade.share

    def reset_field(self):
        """Forget the loaded thermals (they are regenerated identically on demand)."""
        self.field = None
        self._field_key = None
        self.pending = self._pending_key = None
        self._floors_left = []

    def accept_thermal(self, lat, lon, birth):
        """The field's filter. Called as tiles load, and only for thermals not thinned out."""
        self.water_checked += 1
        if self.is_wet(*self.drift.to_ground_at(lat, lon, birth)):
            self.water_rejected += 1
            return False
        return True

    # --- the wind ---------------------------------------------------------

    def readings_ok(self, s):
        """Every frame, before anything uses them: are this frame's readings all numbers? While
        X-Plane loads an aircraft or a scene one can be NaN or infinite. Such a frame is skipped
        whole and counted: a NaN wind carried into the drift would stay in the sky for good, and
        a NaN place would stop the plugin. One sum: not finite if any of them is not."""
        if math.isfinite(s.lat + s.lon + s.agl_m + s.msl_m + s.psi_deg + s.phi_deg + s.alpha_deg
                         + s.beta_deg + s.r_rad + s.tas_ms + s.mass_kg + s.rho + s.t_zulu_s
                         + s.t_local_s + s.wind_x_ms + s.wind_z_ms):
            return True
        self.bad_frames += 1
        return False

    def carry(self, s):
        """Every frame, first: X-Plane's wind moves the sky as it moves the aircraft."""
        self._carry(s)
        self.track.note(s.sky_t_s, self.drift, s.lat)

    def _carry(self, s):
        if not self.settings.wind_enabled:
            self.drift.hold(s.sky_t_s)
        elif self.settings.wind_at_clouds and self.sky_wind is not None:
            self.drift.advance(self.sky_wind[0], self.sky_wind[1], s.lat, s.sky_t_s)
        else:
            # Local axes: x east, z south (engine/geo.py).
            self.drift.advance(s.wind_x_ms, -s.wind_z_ms, s.lat, s.sky_t_s)

    def sky_wind_update(self, s, altitudes_msl_m, speeds_kt, from_deg, msl_m, level_m=None):
        """Every few seconds, if the wind at the clouds carries the sky: read it from the layers.

        level_m: the clouds' level (m MSL), if they have one yet; if not, where they would have it.
        With no layer in use it stays with the wind at the aircraft.
        """
        heights, east, north = wind_layers(altitudes_msl_m, speeds_kt, from_deg, 0.0)
        if not heights:
            self.sky_wind = None
            return
        if level_m is None:
            level_m = msl_m - s.agl_m + sky_named(self.sky_name).cloud_base_zzi * self.zi_now_m
        self.sky_wind = layer_wind(level_m, heights, east, north)

    def lean_update(self, s, altitudes_msl_m, speeds_kt, from_deg, msl_m):
        """Every few seconds: X-Plane's layers of wind lean the sky, if that is on."""
        st = self.settings
        if not (st.lean_enabled and st.wind_enabled):
            self.lean.reset()
            return
        heights, east, north = wind_layers(altitudes_msl_m, speeds_kt, from_deg, msl_m - s.agl_m)
        if heights:
            self.lean.set_wind(heights, east, north, sky_named(self.sky_name).cloud_base_zzi * self.zi_now_m,
                               self.wstar_ms, s.sky_t_s)

    def _streets_wind(self, s, depth_share):
        """What `Streets.consider` asks of the wind: heights over the sky's ground, east, north and
        the clouds' base there. The sky's ground is its level's, not the hill under the glider.
        depth_share: zi of the moment over the afternoon's."""
        ground = s.msl_m - s.agl_m
        if self.field is not None and self.field.floor_m is not None and not self.jumped:
            ground = self.field.floor_m
        base = sky_named(self.sky_name).cloud_base_zzi * self.zi_m * depth_share
        if self.wind_msl is None:  # not read yet, or no layer in use: calm
            return (0.0,), (0.0,), (0.0,), base
        heights, east, north = self.wind_msl
        return [h - ground for h in heights], east, north, base

    def _air_settles(self, s):
        """Has the wind changed in the flight's first seconds? Then the air's past, taken from the
        first wind, is told again from this one: X-Plane begins its first flight in no wind and gives
        the day's a moment later, and the second flight of a day had other thermals on the slopes."""
        if self._air_from is None:
            return False
        t, wind_e, wind_n = self._air_from
        if not 0.0 <= s.sky_t_s - t < AIR_SETTLE_S:
            self._air_from = None
            return False
        now_e, now_n = self.drift.wind_e_ms, self.drift.wind_n_ms
        if math.hypot(now_e - wind_e, now_n - wind_n) < AIR_FAR_MS:
            return False
        self._air_from = t, now_e, now_n
        self.track.restart()
        self.track.note(s.sky_t_s, self.drift, s.lat)
        return True

    def forget_past(self):
        """A flight begun again, with this glider or another: the air's past was the last one's, and
        ground that did not answer then may answer now."""
        self.track.restart()
        if self.ground.given_up:
            self.ground = Ground()

    def _new_streets(self, s, cycle):
        """The streets of a sky that begins here and now: they do not depend on the flight before,
        so two flights in one wind have the same lines."""
        depth_share = 1.0 if cycle is None else cycle.depth_share(s.lat, s.lon, s.sky_t_s)
        streets = Streets(self.settings.seed, s.day)
        streets.consider(s.sky_t_s, *self._streets_wind(s, depth_share), ASPECT * self.zi_m, s.lat)
        return streets

    def new_wind(self):
        """A new flight, place or time may have another wind: nothing of the last one's is kept. A
        flight begun again at the same place and hour is no jump, so the plugin tells of it."""
        self.lean.reset()
        self.sky_wind = self.wind_msl = self._streets_lost_t = None
        self._new_flight = True

    def read_streets_wind(self, altitudes_msl_m, speeds_kt, from_deg):
        """X-Plane's layers of wind, kept for the next sky and the next `streets_update`."""
        layers = wind_layers(altitudes_msl_m, speeds_kt, from_deg, 0.0)
        self.wind_msl = layers if layers[0] else None
        if self.wind_msl is not None:
            self._streets_lost_t = None  # here, as the slow update reads it too

    def streets_update(self, s):
        """Every few seconds, with the wind just read: do the streets need a new plan? With no layer
        in use they go as in a calm, but only once it has lasted: a plan stays five minutes at least,
        and one reading without wind would take the streets away for as long."""
        streets = None if self.field is None else self.field.streets
        if streets is None or not self.streets_on:
            return
        if self.wind_msl is None:
            if self._streets_lost_t is None or s.sky_t_s < self._streets_lost_t:
                self._streets_lost_t = s.sky_t_s
            if s.sky_t_s - self._streets_lost_t < STREETS_LOST_S:
                return
        wind = self._streets_wind(s, self.depth_share)
        if self._streets_from_t is not None and 0.0 <= s.sky_t_s - self._streets_from_t < STREETS_SETTLE_S:
            if self.pending is None and streets.far_off(*streets_wanted(*wind)):
                self._streets_made += 1  # the next slow update makes the sky again
                return
        streets.consider(s.sky_t_s, *wind, streets.plans[-1].spacing_m, s.lat)

    def _streets_at(self, s, lat, lon):
        """The streets at the aircraft, for the datarefs."""
        streets = self.field.streets
        plan = None if streets is None else streets.plan_at(s.sky_t_s)
        if plan is None:
            self.street_strength = self.street_axis_deg = self.street_spacing_m = 0.0
            self.street_wave = self.street_here = 0.0
            return
        self.street_strength, self.street_axis_deg = plan.strength, plan.axis_deg
        self.street_spacing_m = plan.spacing_m
        self.street_wave, self.street_here = streets.at(lat, lon, s.sky_t_s)
        # A tile holds births from two slots back: the plans before are done with.
        streets.forget_before(s.sky_t_s - 2.0 * self.field.config.slot_s)

    @property
    def wave_kind(self):
        """0 no wave, 1 trapped in bands, 2 going up over the ridge (a dataref's number)."""
        if not self.wave.active:
            return 0
        return 1 if self.wave.kind == "trapped" else 2

    def wave_update(self, altitudes_msl_m, speeds_kt, from_deg, air_layers=None, here=None):
        """Every few seconds, with the wave on: X-Plane's wind at the ridge's crest sets it, and with
        the air from the weather (`wave_weather`) its temperatures and winds aloft (air_layers:
        `XPlaneIO.air_layers`). The weather's wave is worked out again only when they change.

        Over the terrain (`wave_terrain`), the same over the ground probed last, and here (lat, lon,
        the ground's height MSL under the glider) may ask for a new plan to probe: returned, else None."""
        heights, east, north = wind_layers(altitudes_msl_m, speeds_kt, from_deg, 0.0)
        wanted = self.terrain_wave if self.settings.wave_terrain else self.ridge_wave
        if wanted is not self.wave:
            self.clear_wave()
            self.wave = wanted
        if self.settings.wave_ms <= 0.0 or not heights:
            self.clear_wave()
            return None
        # A change of air eases the old wave out (`Handover`); turning it off or losing the winds
        # above ends it at once.
        before, old = wanted.signature(), wanted.snapshot()
        plan = self._set_wave_air(wanted, heights, east, north, air_layers, here)
        if wanted.signature() != before:
            self.wave_handover.push(old)
        return plan

    def _set_wave_air(self, wave, heights, east, north, air_layers, here):
        if wave is self.terrain_wave:
            weather = self.settings.wave_weather and air_layers is not None
            temps = temperature_table(air_layers[0], air_layers[1]) if weather else None
            wave.set_air(temps, heights, east, north, weather)
            return wave.wants_plan(*here, heights, east, north) if here is not None else None
        crest_wind = layer_wind(wave.ridge.crest_msl_m, heights, east, north)
        if self.settings.wave_weather and air_layers is not None:
            temps = temperature_table(air_layers[0], air_layers[1])
            key = (tuple(round(h) for h in heights), tuple(round(v, 1) for v in east + north),
                   None if temps is None else (tuple(round(h) for h in temps[0]),
                                               tuple(round(t, 1) for t in temps[1])))
            if key != self._wave_key:
                self._wave_key = key
                wave.set_weather(temps, heights, east, north)
            else:  # the air as last worked out, but whether it stands from the wind as read
                wave.set_wind(*crest_wind)
            return None
        self._wave_key = None
        wave.set_air_by_hand(*crest_wind)
        return None

    def clear_wave(self):
        """No wave until the next `wave_update`, which works the weather's wave out again: a wave
        cleared with its key kept would stay off when it came back in the same weather (Gemini's
        audit, 2026-12-11)."""
        self.wave.clear()
        self._wave_key = None
        self.wave_handover.clear()

    def advance_wave(self, dt):
        """The wave's handovers (a change of air, a new plan over the terrain), dt seconds on."""
        self.terrain_wave.advance(dt)
        self.wave_handover.advance(dt)

    @property
    def wave_lifts(self):
        """Is there a wave's lift to sample: the wave, or one a change of air is easing out?"""
        return self.wave.contributes or bool(self.wave_handover.levels)

    def _add_wave(self, s, wl, wc, wr):
        """The wave's lift added at the wing's samples, taken over the ground: the wave stands still
        on it while the thermals drift with the air."""
        handover = self.wave_handover
        if not handover.levels:  # nearly always: nothing being eased out
            wave, self.wave_w_ms = self.wave, 0.0
            if wave.contributes and wave.frame is not None:
                l, m, r = self._wave_lift(wave, s, True)
                wl, wc, wr, self.wave_w_ms = wl + l, wc + m, wr + r, m
            return wl, wc, wr
        weights = handover.weights()
        centre = 0.0
        for wave, c in zip([level[0] for level in handover.levels] + [self.wave], weights):
            if c > 0.0 and wave.contributes and wave.frame is not None:
                l, m, r = self._wave_lift(wave, s, wave is self.wave)
                wl, wc, wr, centre = wl + c * l, wc + c * m, wr + c * r, centre + c * m
        self.wave_w_ms = centre
        return wl, wc, wr

    def _wave_lift(self, wave, s, current):
        """One wave's lift at the wing's three samples (left, centre, right)."""
        g, peak = self.wave_samples, self.settings.wave_ms
        e, n = wave.frame.to_enu(s.lat, s.lon)
        g.update(e, n, s.msl_m, s.psi_deg, s.phi_deg)
        agl = s.agl_m - g.cz
        x, along = e * wave.down_e + n * wave.down_n, e * wave.axis_e + n * wave.axis_n
        if current:
            self.wave_x_m, self.wave_s_m = x, along
        return (wave.w_en(g.le, g.ln, g.lz, agl + g.lz, peak), wave.w_at(x, along, s.msl_m, s.agl_m, peak),
                wave.w_en(g.re, g.rn, g.rz, agl + g.rz, peak))

    def sky_position(self, s):
        """Where the aircraft is in the field's sky (m in the local frame), whatever it feels."""
        e, n = self.frame.to_enu(*self.drift.to_air(s.lat, s.lon))
        if self.settings.lean_enabled and self.settings.wind_enabled:
            self.lean_e_m, self.lean_n_m = self.lean.at(s.agl_m)
            return e - self.lean_e_m, n - self.lean_n_m
        self.lean_e_m = self.lean_n_m = 0.0
        return e, n

    # --- about once a second ----------------------------------------------

    def will_jump(self, s):
        """Will the next slow update, with this state, find a jump? Asked before it, changes nothing."""
        last = self._last_place
        return last is not None and (abs(s.sky_t_s - last[0]) > JUMP_S
                                     or LocalFrame(last[1], last[2]).distance_to_origin(s.lat, s.lon) > JUMP_M)

    def _jumped(self, s):
        """Did the clock or the aircraft jump since the last slow update? That is how a new
        flight with the same aircraft, or a move on the map, shows up."""
        jumped = self.will_jump(s)
        self._last_place = (s.sky_t_s, s.lat, s.lon)
        return jumped

    def moved_to(self, lat, lon, sky_t_s):
        """The plugin moved the aircraft here itself (`engine/airstart.py`): the same sky, not a jump."""
        self._last_place = (sky_t_s, lat, lon)

    def _ground(self, s):
        """The ground under the aircraft for the field, m MSL. None: no floors, the old way."""
        return None if self.heights is None else s.msl_m - s.agl_m

    def slow_update(self, s, sky_layers=None):
        """Keep the field loaded around the aircraft. Not for every frame.

        sky_layers: X-Plane's (cloud types, coverages, rain) at the aircraft (`XPlaneIO.sky_layers`),
        or None for a clear sky.
        """
        st = self.settings
        lat, lon = self.drift.to_air(s.lat, s.lon)
        hotspots = self.hotspots
        areas = self.areas_on and hotspots is None  # the areas shape the random field only
        spots = self.spots if self.plan is not None and hotspots is None else None
        # The plan's stretch too: two levels of X-Plane's sky share a profile and differ in their
        # width only, and without a plan the depth follows the daily cycle again (Gemini's and
        # ChatGPT's audits, 2026-12-05: a level changed in flight kept the old width).
        stretch = None if self.plan is None else self.plan.stretch
        new_sky = self.jumped = self._jumped(s)
        streets = None if self.field is None else self.field.streets
        if self.streets_on and (self.field is None or new_sky or self._new_flight):
            self._new_flight = False
            self._streets_from_t = s.sky_t_s
            if streets is not None and not streets.same_as(self._new_streets(s, self.field.cycle)):
                self._streets_made += 1  # a new flight or place: its own streets, not the last one's
        slopes = self.slopes_on
        if new_sky:  # another flight or place: neither the air's past nor ground that did not answer
            self.track.restart()
            self.track.note(s.sky_t_s, self.drift, s.lat)
            self.ground = Ground()
            self._slopes_made += slopes
        if new_sky or self.field is None:
            self._air_from = s.sky_t_s, self.drift.wind_e_ms, self.drift.wind_n_ms
        elif self._air_settles(s):
            self._slopes_made += slopes
        key = (st.seed, s.day, st.range_m, self.sky_name, self.zi_m, st.sun_enabled, self.blue,
               areas, id(hotspots), id(spots), stretch, self.streets_on, self._streets_made,
               slopes, self._slopes_made if slopes else 0)
        self._hold_spots(self.field, s, lat, lon)
        self._hold_spots(self.pending, s, lat, lon)
        if key == self._field_key:
            self.pending = self._pending_key = None  # the sky went back to the one in use
        at_once = self.field is None or new_sky
        if self.field is None or (key != self._field_key and new_sky):
            # A new flight, a jump, or the first sky: at once, there is none to fly meanwhile.
            self.pending = self._pending_key = None
            new_sky = True
            self.field = self._new_field(s, lat, lon, areas, hotspots, spots)
            self.frame = self.field.frame
            self._field_key = key
        elif key != self._field_key and self._built(s, lat, lon, key, areas, hotspots, spots):
            new_sky = True
            self.pending.inherit(self.field, s.sky_t_s)  # an earlier cloud map's thermals go on
            self.field, self.pending = self.pending, None
            self.frame = self.field.frame
            self._field_key, self._pending_key = key, None
        elif self.frame.distance_to_origin(lat, lon) > st.recentre_m:
            self.frame = LocalFrame(lat, lon)
            self.field.set_frame(self.frame)
        changed = self.field.update(s.sky_t_s, lat, lon)
        if slopes:
            if at_once:  # no sky flown yet: all the ground now, or thermals would go once it is known
                self.read_ground(math.inf)
                changed = self.field.update(s.sky_t_s, lat, lon) or changed
            self.slopes_alive = self.field.slopes_alive(s.sky_t_s)
        else:
            self.slopes_alive = 0
        self.field.ring = EDGE_RING if self.edges_on else 0.0
        self.field.sink_gain = EDGE_SINK_GAIN if self.edges_on else 1.0
        if new_sky:
            self.kick.reset()  # a new sky's lift is not air the glider flew into
            self.turbulence.reset()
        if self.jumped:
            self.shade.reset()  # a new place or time: its weather at once
        kinds, covers, self.rain = sky_layers if sky_layers is not None else ((), (), 0.0)
        self.sky_cover = sky_cover(kinds, covers)
        self.shade.step(strength_share(kinds, covers, self.rain), s.sky_t_s)
        self.sun_elevation_deg = sun_elevation_deg(s.lat, s.lon, s.day, s.sky_t_s)
        self.sun_share = self.field.sink_share
        cycle = self.field.cycle
        self.day_share = 1.0 if cycle is None else cycle.strength_share(lat, lon, s.sky_t_s)
        self.depth_share = self.field.depth_share
        areas = self.field.config.areas
        self.area_quality = 0.0 if areas is None else areas.quality(lat, lon)
        self.area_density, self.area_strength = area_factors(self.area_quality)
        if self.heights is not None:
            self._set_floors(s, new_sky, changed, at_once)

        self._streets_at(s, lat, lon)
        near = self.nearest
        e, n = self.sky_position(s)
        th, r = self.field.nearest(e, n, s.sky_t_s, NEAREST_MAX_M)
        if th is None:
            near.distance_m, near.bearing_deg, near.core_ms, near.floor_m, near.depth = -1.0, 0.0, 0.0, -1.0, 0.0
        else:
            near.distance_m = r
            near.bearing_deg = math.degrees(math.atan2(th.e - e, th.n - n)) % 360.0
            near.core_ms = self.field.lift_at(th.e, th.n, s.agl_m, s.sky_t_s,
                                              self.wstar_ms, self.field_zi_m, self._ground(s))
            near.floor_m = -1.0 if th.floor_m is None else th.floor_m
            near.depth = th.depth
        near.alive = len(self.field.alive(s.sky_t_s))
        near.loaded = self.field.loaded_count()
        self._tail_due = True

    def _new_field(self, s, lat, lon, areas, hotspots, spots):
        """A field for the sky of the moment, with its origin at (lat, lon), nothing loaded yet."""
        st = self.settings
        sky = sky_named(self.sky_name)
        if self.plan is not None:
            # The level's width under X-Plane's clouds and between them: a blue thermal at 0.75 was
            # narrower low down than any glider's circle (lift 0 at 75 m from a 1.8 m/s core 400 m
            # above the ground, flown 2026-12-06), so the blue ones are as wide, and fewer.
            sky = sky.with_carrier_stretch(self.plan.stretch).with_blue_stretch(self.plan.stretch)
        if spots is not None:
            sky = sky.without_carriers()  # the clouds are X-Plane's, and its spots carry them
        # In X-Plane's sky the depth is its weather's, whole from the start: X-Plane draws its clouds
        # at their base all day, and a thermal ending far under them would be a lie (Juan Luis,
        # 2026-12-02). The daily cycle still gives the strength and the sun's cutoff.
        config = FieldConfig(seed=st.seed, day=s.day, range_m=st.range_m, zi_m=self.zi_m,
                             sky=sky, sun_min_deg=SUN_MIN_DEG if st.sun_enabled else None,
                             depth_cycle=st.sun_enabled and self.plan is None, areas=areas)
        if self.streets_on:
            config.streets = self._new_streets(s, config.cycle())
        if self.slopes_on:
            config.slopes = SunnySlopes(st.seed, s.day, self.ground, self.track, self.is_wet)
            config.slopes.want_near(s.lat, s.lon, st.range_m, s.sky_t_s)
        field = ThermalField(config, LocalFrame(lat, lon), self.accept_thermal if self.is_wet else None,
                             hotspots=hotspots, air_at=self.drift.to_air_at,
                             ground_at=self.drift.to_ground_at, spots=spots)
        # A sky that changes while the map's thermals are held (Thermals unticked, or their places
        # still being asked after it is ticked) holds them too, until `_hold_spots` lets them go.
        if field.spots is not None:
            old = self.field
            field.hold_spots(not st.thermals_enabled
                             or (old is not None and old.spots is not None and old.spots_held))
        return field

    def _hold_spots(self, field, s, lat, lon):
        """X-Plane's cloud map's thermals, held back while Thermals is unticked: loading them asks
        X-Plane where their clouds are (`CloudMap.generate`), 360 places at the next half-hour slot
        with nothing to fly them (an outside review of 2.9.1). The random field goes on, cheap and
        asking nothing, so the wave keeps its field. Ticked again, the places of the map's thermals
        due now and at the next slot are queued and asked a few a frame (the plugin's
        `resolve_cloud_map`); once all are known the thermals load, asking nothing."""
        if field is None or field.spots is None:
            return
        if not self.settings.thermals_enabled:
            field.hold_spots(True)
            return
        if not field.spots_held:
            return
        spots, c, to_ground = field.spots, field.config, self.drift.to_ground_at
        # Those of the next slot too, which the field loads from LOAD_AHEAD_S before it.
        spots.queue(c, hotspot_keys(spots, c, c.range_m, s.sky_t_s, lat, lon, to_ground, SPOT_KEY)
                    | hotspot_keys(spots, c, c.range_m, s.sky_t_s + LOAD_AHEAD_S, lat, lon, to_ground, SPOT_KEY),
                    s.lat, s.lon)
        if not spots.queued:
            field.hold_spots(False)

    def _hold_now(self):
        """Thermals unticked between two slow updates: the fields' map thermals held at once, so
        that loading ahead or building in the frames before asks nothing."""
        if not self.settings.thermals_enabled:
            for field in (self.field, self.pending):
                if field is not None and field.spots is not None:
                    field.hold_spots(True)

    def _built(self, s, lat, lon, key, areas, hotspots, spots):
        """Another sky at the same place and time (a new cloud map, a new zi, a setting): is its
        field loaded? Until it is, the field in use flies on; `build` loads it a little a frame.
        A sky that changes again while it loads starts over."""
        if key != self._pending_key:
            self.pending = self._new_field(s, lat, lon, areas, hotspots, spots)
            self.pending.queue_build(s.sky_t_s, lat, lon)
            self._pending_key = key
            self.builds += 1
            return False
        if self.pending.building:
            return False
        if self.pending.slopes is not None:
            # Its thermals settled up to now, and none in use before all the ground they need is known.
            self.pending.update(s.sky_t_s, lat, lon)
            return not self.ground.wanted
        return True

    def ground_due(self, now):
        """Is there ground for the sunny slopes to read this frame? now: a wall clock (s)."""
        return self.slopes_on and self.ground.due(now)

    @property
    def ground_left(self):
        """How many tiles of that ground are still to be read (published)."""
        return len(self.ground.wanted)

    def read_ground(self, points):
        """Read about this many points of it (`SkyObjects.ground_at`)."""
        t0 = time.perf_counter()
        self.ground.read(self.ground_at, points, time.monotonic())
        self.ground_us_max = max(self.ground_us_max, (time.perf_counter() - t0) * 1e6)

    @property
    def building(self):
        """Is a field being loaded to take the place of the one in use?"""
        return self.pending is not None and self.pending.building

    def build(self, budget_s):
        """Every frame while `building`, outside the slow update: load the next field's tiles for
        about budget_s (s). True when it is done: the next slow update puts it in use."""
        self._hold_now()
        return self.pending is not None and self.pending.build_some(budget_s)

    @property
    def loading_ahead(self):
        """Has the field in use tiles still to load ahead (`ThermalField.update`), or thermals still
        without their floor?"""
        if self.heights is None:
            self._floors_left = []
        return self.field is not None and (self.field.building or bool(self._floors_left))

    def load_ahead(self, budget_s):
        """Every frame while `loading_ahead`, outside the slow update: some of the tiles, for about
        budget_s (s), or some of the floors. The tiles' thermals get theirs from the next slow
        update on."""
        if self._floors_left:
            t0 = time.perf_counter()
            while self._floors_left and time.perf_counter() - t0 < budget_s:
                self._give_floor(self._floors_left.pop())
            return
        self._hold_now()
        self.field.build_some(budget_s)

    def _give_floor(self, th):
        th.floor_m = self.heights.floor_m(th, self._last_place[0], self.drift,
                                          self.field.config.sky.cloud_base_zzi, self.field_zi_m)

    def _set_floors(self, s, new_sky, changed, at_once):
        """Give each thermal its floor when it loads: all of them now if at_once (a new flight or
        place), if not those near the glider, and `load_ahead` the rest. A new sky has a new level, and every thermal
        gets its floor again. The level stands over the ground the base was measured over: with
        the base from the weather, the ground of its first reading (a second reading is worked out
        over it, and the terrain flown over since must not lift the sky); if not, the ground under
        the aircraft now."""
        heights = self.heights
        zi = self.field_zi_m
        base_zzi = self.field.config.sky.cloud_base_zzi
        if new_sky:
            weather = self.weather
            from_weather = self.base_from_weather and weather.base_m is not None and weather.ground_m is not None
            heights.reset()
            heights.span_m = base_zzi * zi
            heights.level_m = (weather.ground_m if from_weather else s.msl_m - s.agl_m) + heights.span_m
            # The air between thermals reads its height from the same ground (`field.lift_at`).
            self.field.floor_m = heights.level_m - heights.span_m
            cycle = self.field.cycle
            if self.blue:  # no thermal has a cloud of ours: each goes by the level
                heights.blue = lambda th: True
            else:
                heights.blue = (None if cycle is None
                                else lambda th: cycle.blue(th.lat, th.lon, th.birth))
        if new_sky or changed:
            t0 = time.perf_counter()
            self._floors_left = left = []
            e, n = self.frame.to_enu(*self.drift.to_air(s.lat, s.lon))
            for th in self.field.thermals():
                if new_sky:
                    th.floor_m = None
                if th.floor_m is None:
                    if at_once or math.hypot(th.e - e, th.n - n) < FLOORS_NEAR_M:
                        self._give_floor(th)
                    else:
                        left.append(th)
            self.floors_us = (time.perf_counter() - t0) * 1e6
            self.floors_us_max = max(self.floors_us_max, self.floors_us)

    # --- every frame ---------------------------------------------------------

    def _kick(self, s, w, wl, wc, wr):
        """The kick's lift (N) and the gradient (1/s) the edge's bumps add across the span.

        The kick is the lift of a change in w as the wing meets it (engine/injection.py), w with
        the edge's bumps added (engine/edge.py). Neither does work: the climb stays the energy
        force's, from the smooth lift.
        """
        # perf_counter, not monotonic: on Windows Python 3.12's monotonic ticks every 15.6 ms,
        # so at 60 fps a frame's dt read 15.6 or 31.2 ms, and above 64 fps often 0. Turned into
        # simulated seconds, so that 2x or 4x time acceleration does not steepen the edges.
        now = time.perf_counter()
        wall = 0.0 if self._kick_t is None else now - self._kick_t
        self._kick_t = now
        if wall > MAX_KICK_GAP_S:
            self.kick.reset()
            self.turbulence.reset()
            self.sim_rate.restart()
        dt = wall * self.sim_rate.update(now, s.sky_t_s)
        span = self.geometry.span_m
        amp = self.turbulence.step(wc, inj.span_gradient(wl, wr, span), s.tas_ms, dt)
        self.turb_ms = amp
        g, t = self.samples, s.sky_t_s
        if amp > 0.0 and self.uniform_ms == 0.0:
            w += amp * bumps(g.ce, g.cn, t)
            bumps_dwdy = amp * (bumps(g.re, g.rn, t) - bumps(g.le, g.ln, t)) / span
        else:
            bumps_dwdy = 0.0
        area = self.geometry.area_m2
        tau = inj.heave_time_s(s.mass_kg, s.rho, s.tas_ms, area, self.cla)
        return inj.kick_force(s.rho, s.tas_ms, area, self.cla, self.kick.step(w, dt, tau)), bumps_dwdy

    def _no_kick(self):
        self.kick.reset()
        self.turbulence.reset()
        self._kick_t = None
        self.sim_rate.restart()
        self.turb_ms = 0.0
        return 0.0, 0.0

    def step(self, s, out):
        """Fill `out` with the forces for this frame. Call slow_update first, once."""
        st = self.settings
        if s.tas_ms < inj.MIN_TAS_MS or self.field is None:
            out.clear()
            return out
        # While X-Plane loads an aircraft or a scene a reading can be NaN or infinite: no force
        # that frame, rather than NaN handed to X-Plane. One sum: not finite if any of them is not.
        if not math.isfinite(s.mass_kg + s.tas_ms + s.alpha_deg + s.beta_deg + s.rho + s.r_rad):
            self.bad_frames += 1
            out.clear()
            return out
        g = self.samples
        if self.uniform_ms != 0.0:
            wl = wc = wr = wt = self.uniform_ms
        elif st.thermals_enabled:
            e, n = self.sky_position(s)
            g.update(e, n, s.agl_m, s.psi_deg, s.phi_deg)
            f, t, wstar, zi = self.field, s.sky_t_s, self.wstar_ms, self.field_zi_m
            ground = self._ground(s)
            wc = f.lift_at(g.ce, g.cn, g.cz, t, wstar, zi, ground)
            wl = f.lift_at(g.le, g.ln, g.lz, t, wstar, zi, ground)
            wr = f.lift_at(g.re, g.rn, g.rz, t, wstar, zi, ground)
            if self._tail_due:
                self._tail_due = False
                self.w_tail = f.lift_at(g.te, g.tn, g.tz, t, wstar, zi, ground)
            wt = self.w_tail
        else:
            wl = wc = wr = wt = 0.0
        # The thermals' own lift, before the wave's: the wing feel and the sharper edges are the
        # thermals' (both in the Thermals menu); the wave's smooth bands roll the wing as physics
        # gives it (an outside review of 2.9: Wing feel x5 multiplied the wave's roll by five).
        tl, tc, tr = wl, wc, wr
        if st.wave_ms > 0.0 and self.wave_lifts and self.uniform_ms == 0.0:
            wl, wc, wr = self._add_wave(s, wl, wc, wr)
        else:
            self.wave_w_ms = 0.0
        w = inj.span_average(wl, wc, wr)
        force = inj.energy_force(s.mass_kg, w, s.tas_ms)
        # The engine's beta is positive with the velocity right of the nose; X-Plane's
        # is positive with the nose right of the velocity.
        fwd, right, up = inj.path_force_body(force, s.alpha_deg, -s.beta_deg)
        span = self.geometry.span_m
        # The sharper edges: the kick, and the edge's bumps, which also roll the wing.
        # None with Thermals unticked: the samples stay at the last place, and the thermal gone read as an edge, a
        # kick of 1 g and a roll that lasted seconds.
        kick, bumps_dwdy = (self._kick(s, inj.span_average(tl, tc, tr), tl, tc, tr)
                            if self.edges_on and st.thermals_enabled else self._no_kick())
        # The wing feel: the thermal's gradient, bumps and all, times the pilot's gain. Without the
        # body's sense of it, the real roll (about 3 degrees across a thermal's edge) goes unseen.
        # The wave's gradient is added as it is.
        if self.debug_dwdy != 0.0:
            dw_dy = self.debug_dwdy
        else:
            thermal = inj.span_gradient(tl, tr, span)
            dw_dy = st.roll_gain * (thermal + bumps_dwdy) + (inj.span_gradient(wl, wr, span) - thermal)
        helix = inj.helix_gradient(w, s.r_rad, s.tas_ms) if st.helix_enabled else 0.0
        dw_dy += helix
        roll = 0.0
        if st.roll_enabled:
            roll = inj.gust_roll_moment(s.rho, s.tas_ms, self.geometry.area_m2, span,
                                        dw_dy, self.clp)
        kick_fwd, kick_up = inj.lift_force_body(kick, s.alpha_deg)
        faxil, fnrml = -(fwd + kick_fwd), up + kick_up
        # What X-Plane is handed, checked last: finite readings can still overflow (an absurd mass).
        if not (abs(w) <= MAX_LIFT_MS and math.isfinite(faxil + right + fnrml + roll)):
            self.bad_frames += 1
            out.clear()
            return out
        out.faxil_n = faxil
        out.fside_n = right
        out.fnrml_n = fnrml
        out.roll_nm = roll
        out.force_n = force
        out.kick_n = kick
        out.w_centre, out.w_left, out.w_right, out.w_tail = wc, wl, wr, wt
        out.w_span = w
        out.dw_dy = dw_dy
        out.dw_dy_helix = helix
        return out
