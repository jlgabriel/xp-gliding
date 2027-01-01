"""The XPPython3 plugin: flight loop, menu, commands and XP-Gliding's own datarefs.

`PI_xp_gliding.py` (installed next to the `xp_gliding` package in
`Resources/plugins/PythonPlugins/`) only re-exports `PythonInterface` from here.

One flight loop runs every frame, before the flight model. While the plugin is
active (enabled, and the user's aircraft is a glider unless `gliders_only` is
off: filed as a glider, with no engines, or treated as one from the menu, which is how a
motor glider gets in) and the sim is neither paused nor in replay, it reads the aircraft state,
asks the engine for the lift, and adds the forces (see `core` and `xpio`).
About once a second it keeps the thermal field loaded around the aircraft and
re-checks the native thermal setting, and, in frames apart so that they never share
one, updates the cumulus (`clouds`) and the training markers if they are on (`markers`).
The soaring HUD runs apart from all this, with its own flight loop (`hud`), and so does the
Flight Computer (`computer`), the other instrument, which reads the HUD's instruments.

An error in the flight loop stops the plugin's effect: no force, the native thermals back, no
clouds or markers, and the traceback in XPPython3Log.txt. The menu's first item then says so,
and the loop starts again from a clean state with a new flight or aircraft, or when the pilot
unticks and ticks Enabled, up to MAX_RESTARTS times; after that only re-enabling the plugin does.

The Plugins > XP-Gliding menu has the switches below, and submenus to choose the instrument
(the HUD, the Flight Computer, the Glide Computer or none, `config.INSTRUMENTS`), the sky, the day, by name
(`config.DAYS`) or one setting at a time, the tow route and release height and the winch cable,
and the instruments' units (`config.MENU_CHOICES`),
and the clouds' style, from the styles found when the plugin starts (`styles.py`). What is chosen
there is saved to `config.json`. Its last item,
greyed out, says what the plugin is doing and, when there are no thermals, why (`status_line`).

Commands (also in the menu):
  xp_gliding/toggle            plugin effect on / off
  xp_gliding/thermals/toggle   our thermals on / off, the plugin stays loaded (issue #30)
  xp_gliding/edge/toggle       sharper thermal edges: a kick on entry and exit, a sink ring and
                               more sink between thermals (on by default since 0.9.1)
  xp_gliding/wind/toggle       XP12's wind carries the thermals, or they stay where they are
  xp_gliding/lean/toggle       thermals lean with the wind (off by default, a first guess)
  xp_gliding/wind/clouds/toggle  the sky moves with the wind at the clouds, not at the glider
                               (off by default, to compare in shear)
  xp_gliding/markers/toggle    training markers on / off (off by default)
  xp_gliding/clouds/toggle     cumulus on / off
  xp_gliding/hud/toggle        soaring HUD on / off; on turns the computers off
  xp_gliding/computer/toggle   Flight Computer on / off; on turns the others off (the Instrument
                               submenu does all three; X-Plane 12.4.4 and XPPython3 4.8.0 only)
  xp_gliding/glide_computer/toggle  Glide Computer on / off, the same way; the computers' own
                               commands (screens, zoom, target) are listed in `computer.py`
  xp_gliding/day/weather/toggle  zi from the cloud base in X-Plane's weather, not the menu's
                               (off by default; greys out the zi submenu)
  xp_gliding/audio_vario/toggle  X-Plane's own audio vario on / off, for gliders with no switch
                               for it on the panel; X-Plane's setting, not saved by the plugin
  xp_gliding/aircraft/glider/toggle  treat this aircraft as a glider, for a motor glider; saved
                               by its .acf name in `also_gliders`
  xp_gliding/airstart/near_cloud  put the glider in the air near a cloud worth flying to
                               (`engine/airstart.py`)
  xp_gliding/adventures/toggle  the Soaring Adventures window (`adventure_window.py`, and the plain one
                               behind it, `briefing.py`): a prepared flight, in a
                               file, started and started again (`adventure.py`)
  xp_gliding/adventures/fly    start the adventure on its card, or start it again, without the window
  xp_gliding/adventures/next   the next adventure's card
  xp_gliding/adventures/take_over  when it is ready and paused: the pilot has the stick
  xp_gliding/view/from_above   the view from high above the glider, straight down at the clouds,
                               the nose up; again, or any view of X-Plane's, back (`xpio.SkyView`)
  xp_gliding/xpsky/read        read X-Plane's weather and say back what it means for X-Plane's sky,
                               the kind of flight in which X-Plane draws the clouds
                               (`engine/xpsky.py`; the menu's two last lines, the log, a voice)
  xp_gliding/tow/rope/toggle   our tow rope over X-Plane's aerotow, or X-Plane's straight line
                               (on by default; `tow.py`, two flight loops of its own)
  xp_gliding/winch/driver/toggle  our winch driver for X-Plane's winch launch, or X-Plane's
                               winch at its own speed and power (on by default; `winch.py`)
  xp_gliding/winch/break_practice/toggle  a cable break, once, in each winch launch (off by default)
  xp_gliding/debug/write_thermals  the thermals alive within 15 km, where they are over the ground
                               and whether a cloud spot fired them, to
                               Output/xp-gliding/thermals.json: for the test pilot's checks
                               (not in the menu)
  xp_gliding/clouds/style/next  the next cloud style, as the Cloud style submenu would choose
                               it: for a key, to compare styles (not in the menu)
  xp_gliding/maccready/up, down  the MacCready setting 0.5 m/s (about 1 kt) up or down, 0 to 7.5 m/s,
                               for the HUD's speed to fly (the Instrument submenu's MacCready too)

Our tug pilot (`tug.py`, the Tow route submenu, X-Plane's own tug when it says so), the tug's wake
softened on tow (`wake.py`) and our winch driver run in one flight loop of their own, before the flight model, apart from the rest: an
error there gives the tug and the winch back to X-Plane until the plugin is re-enabled.

Datarefs (`xp_gliding/...`, see DATAREFS): settings and debug modes are
writable, so the flight logger and the test pilot can read what the adapter
applied and drive the measurements from outside. A plugin reading the
`*_plug_acf` datarefs after the flight model sees 0 (X-Plane clears them), so
these are the way to observe the force.
"""

import json
import math
import os
import time
import traceback

import xp

from .. import __version__
from .adventure import FLYING, LENT_KEYS, AdventureError, Start, find_adventures, look_for_aircraft, missing, read_adventure
from .adventure_card import poster
from .adventure_window import AdventureWindow
from .attempt import Attempt
from .briefing import Briefing
from .aircraft import DEFAULT_GEOMETRY, read_acf_geometry
from .computer import Computer, browser_available
from .config import (COMPUTERS, DAYS, INSTRUMENTS, LIMITS, MENU_CHOICES, choose_instrument, day_index, instrument_of,
                     instrument_on, load_settings, save_settings)
from .core import AircraftState, Injection, Injector, NativeThermalGuard, wind_layers
from ..engine.airstart import (SPEED_MS, clouds_from, pick_cloud, place_near,
                                start_height_m, thermal_key)
from ..engine.sun import SUN_MIN_DEG
from ..engine.shade import RAIN_OFF
from ..engine.day import BASE_MAX_M, BASE_MIN_M
from ..engine.xpsky import LEVELS as XPSKY_LEVELS, Day, SkyPlan, Weather, cloud_layers, cumulus_layer
from ..engine.cloud_order import RINGS
from ..engine.cloudmap import LEVEL_SPOTS, MapBuild, cloud_drift
from ..engine.wind import AirDrift
from ..engine.wave_terrain import Survey as WaveSurvey
from ..engine.field import INHERIT_KEY, SPOT_KEY, hotspot_keys
from ..engine.geo import LocalFrame, wrap_lon_deg
from ..engine import overview as sky_overview
from .radar import CloudRadar
from .clouds import CumulusClouds
from .lenticular import Lenticular
from .hud import MC_STEP_MS, Hud
from .importer import Importer, downloads
from .markers import RING_HEIGHTS_M, TrainingMarkers
from .tow import TowRope
from .tug import ROUTE_CHOICES, TugControl
from .wake import WakeControl
from .winch import CABLE_MIN_M, WinchControl
from ..engine.hotspots import find_files as hotspot_files_in, load as load_hotspots
from ..nav.cup import add_examples as add_task_examples
from .styles import FALLBACK_STYLE, OBJECT_FILE, OWN_FOLDER, find_styles, style_named
from .xpio import FlightIO, LaunchIO, Oxygen, SkyObjects, SkyView, TowIO, XPlaneIO

SLOW_PERIOD_S = 1.0
LEAN_PERIOD_S = 5.0  # X-Plane's layers of wind are read this often
CLOUDS_PERIOD_S = 0.25  # cloud tiles load in small bites
CORE_PERIOD_S = 30.0  # the core a pilot meets in X-Plane's sky, measured again (`measure_core`)
TAG = "[xp-gliding]"
# X-Plane's cloud at a point is asked this far over the base (E7), at most halfway up a thin layer:
# above its top X-Plane has no cloud to answer with (Gemini's audit, 2026-12-02).
CLOUD_PROBE_ABOVE_BASE_M = 100.0
CLOUD_MAP_KEEP_M = 100000.0  # of a RADR sweep (443 x 560 km) the cells this near the aircraft (a box)
CLOUD_MAP_REFRESH_M = 50000.0  # a new sweep when the aircraft is this far from its map's middle
CLOUD_MAP_COVER_MIN = 0.8  # a map holds at least this share of its box's points, clear ones too
SWEEP_RETRY_S = 60.0  # after a failed sweep, the next this much later, doubled each time
SWEEP_RETRY_MAX_S = 600.0
# In wind X-Plane's clouds drift and change their outlines (half in 2-3 min, E2): a sweep again this
# often while they drift at least this fast. A first guess; RADR costs about a quarter of a core
# for the 12 s a sweep takes (E7).
SWEEP_IN_WIND_S = 300.0
SWEEP_WIND_MIN_MS = 1.0
# A new sky at the same place and time loads this long a frame (s), outside the slow update, while
# the sky in use flies on: about 300 tiles and slots at about 0.25 ms each, some 25 frames.
BUILD_BUDGET_S = 0.003
# And a sweep's cloud map, about 12 000 points at 1-2 us each, a few frames.
MAP_BUILD_BUDGET_S = 0.003
# The ground under the wave over the terrain is probed this many points a frame (`WaveSurvey`): a
# plan's 2211 in about a second at 60 fps, its cost published in wave/survey_us_max.
WAVE_PROBES_PER_FRAME = 40
# The ground under the sunny slopes (engine/slopes.py), as many points a frame, two probes each: a tile
# at least, 36 of them. All at once at the start of a flight, before there is a sky to fly.
SLOPE_POINTS_PER_FRAME = 40
PROBES_PER_FRAME = 12  # X-Plane's cloud asked at most this often a frame ahead (about 1.2 ms)
PROBE_AHEAD_M = 5000.0  # ahead: the thermals this far beyond the field's range, half a slot early
MAX_RESTARTS = 3  # errors in the flight loop after which it is not started again
PLACED_GRACE_S = 15.0  # after putting the glider near a cloud, a new flight's message keeps the sky
# X-Plane's sky: the pilot's weather settings looked at this often, for a change in flight (`weather_changed`).
WEATHER_KEY_PERIOD_S = 5.0
# After a change, read again once X-Plane has moved its weather to it (about a minute), or this late.
WEATHER_SETTLE_MAX_S = 120.0
# A cumulus layer come or gone at the aircraft without the pilot's change (real weather updating
# itself, or flown into) makes a new sky once every look has seen it for this long: not on a cover
# that wavers around the least a layer needs (ChatGPT's review, 2026-12-05).
CUMULUS_TURN_S = 30.0
# The clouds at the aircraft are the pilot's setting within these (`clouds_reached`). X-Plane 12.4.4
# reaches it exactly, about 40 m a look on the way for a base moved 500 m: 50 m read the base 45 m
# short, which no later reading moves (seen 2026-12-03).
CLOUD_REACHED_M = 10.0
CLOUD_REACHED_COVER = 0.01
REAL_WEATHER_SOURCE = 1  # `sim/weather/region/weather_source`: 0 preset, 1 real weather, 2 control pad, 3 plugin
ENABLED_LABEL = "Enabled"
CLOUD_STYLE_TITLE = "Cloud style"
HOTSPOTS_TITLE = "Kind of flight"
INSTRUMENT_TITLE = "Instruments"
THERMALS_TITLE = "Thermals"
WAVE_TITLE = "Mountain wave"
WAVE_NONE_LINE = "Wave: none chosen"
CLOUDS_TITLE = "Clouds"
AEROTOW_TITLE = "Aerotow"
WINCH_TITLE = "Winch"
NORMAL_FLIGHT_LABEL = "Normal flight"
# X-Plane's sky, the third kind of flight (engine/xpsky.py): one item per level, 1-3.
XPSKY_LABELS = tuple(f"X-Plane's sky, {level} difficulty" for level in XPSKY_LEVELS)
READ_SKY_LABEL = "Read X-Plane's weather (X-Plane's sky, first step)"
SKY_VIEW_LABEL = "Look at the clouds from above"
SKY_LINES = ("X-Plane's weather: not read yet", " ")  # the two lines above the status line
# An X-Plane menu item does not wrap: a longer one widens the whole menu and spills over the item
# under it (seen in X-Plane 12.4.4, 2026-12-02). The menu's lines are kept under this; the log
# has them whole.
MENU_TEXT_MAX = 80
PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLOUD_STYLES = os.path.join(PACKAGE_DIR, "assets", "clouds")
# CUP files put in an empty tasks folder, so that the Flight Computer has a task to fly at once.
EXAMPLE_TASKS = os.path.join(PACKAGE_DIR, "assets", "tasks")
# The adventures that come with the plugin: a folder each, with its flight.json (`adventure.py`). The pilot's
# own are in Output/xp-gliding/adventures/, where an update of the plugin leaves them alone.
ADVENTURES = os.path.join(PACKAGE_DIR, "assets", "adventures")
ATTEMPT_PERIOD_S = 0.25  # an adventure's try is looked at this often (`attempt.py`)
ADVENTURES_LABEL = "Soaring Adventures..."
# The pilot's cloud styles, beside the package in PythonPlugins/ (`styles.py`).
OWN_STYLES = os.path.join(os.path.dirname(PACKAGE_DIR), OWN_FOLDER)
AUDIO_LABEL = "X-Plane's audio vario"
# Said when a day is chosen while the cloud base comes from X-Plane's weather, which sets its zi.
DAY_WEATHER_NOTE = ("the cloud base comes from X-Plane's weather, so the day's height is not used; "
                    "untick that to fly it")
FAILED_LABEL = "Enabled: stopped by an error, see XPPython3Log.txt"

# (name under xp_gliding/, holder, attribute, type, writable). holder names an
# attribute of the plugin object; the attribute may be dotted.
DATAREFS = (
    ("enabled", "settings", "enabled", "i", 1),
    ("tow_rope_enabled", "settings", "tow_rope_enabled", "i", 1),
    # A prepared flight (adventure.py): its stage (0 none, 1 asked, 2 held, 3 ready and paused, 4 flying,
    # 5 failed), and those begun since the plugin started.
    ("adventures/stage", "adventure_start", "stage", "i", 0),
    ("adventures/flights", "adventure_start", "flights", "i", 0),
    ("adventures/chosen", "briefing", "chosen", "i", 0),  # the one on the card, its place in the list, from 0
    ("adventures/page", "briefing", "alive", "i", 0),  # 1 with the window's page up and answering; 0 with the plain window
    ("tow/state", "tow", "status.state", "i", 0),  # 0 no rope, 1 on the tow, 2 released
    ("tow/frame_us", "tow", "status.frame_us", "f", 0),
    ("tow/sag_m", "tow", "status.sag_m", "f", 0),
    ("tow/side_m", "tow", "status.side_m", "f", 0),
    ("tow/span_m", "tow", "status.span_m", "f", 0),
    ("tow/half_m", "tow", "status.half_dummy", "f", 0),  # per instance in the rope's object
    # Our tug pilot and winch driver (tug.py, winch.py). The route's place in tug.ROUTE_CHOICES can
    # be written, for the test pilot (not saved).
    ("tow/route_choice", "route_choice", "index", "i", 1),
    ("tow_release_m", "settings", "tow_release_m", "f", 1),
    ("tow_wake_share", "settings", "tow_wake_share", "f", 1),
    ("tug/phase", "tug", "status.phase", "i", 0),  # engine.tug's phase while ours, -1 while X-Plane's
    ("tug/route", "tug", "status.route", "i", 0),  # the route flown, its place in ROUTE_CHOICES
    ("tug/height_m", "tug", "status.height_m", "f", 0),
    ("tug/speed_kmh", "tug", "status.speed_kmh", "f", 0),
    ("winch_driver_enabled", "settings", "winch_driver_enabled", "i", 1),
    ("winch_break_practice", "settings", "winch_break_practice", "i", 1),
    ("winch_cable_m", "settings", "winch_cable_m", "f", 1),
    ("winch/phase", "winch", "status.phase", "i", 0),  # engine.winch's phase while ours, -1 without
    ("winch/bhp", "winch", "status.bhp", "f", 0),
    ("winch/speed_kt", "winch", "status.speed_kt", "f", 0),
    ("winch/force_n", "winch", "status.force_n", "f", 0),
    ("winch/angle_deg", "winch", "status.angle_deg", "f", 0),
    ("thermals_enabled", "settings", "thermals_enabled", "i", 1),
    ("edge_enabled", "settings", "edge_enabled", "i", 1),
    ("wind_enabled", "settings", "wind_enabled", "i", 1),
    ("wind_at_clouds", "settings", "wind_at_clouds", "i", 1),
    ("sun_enabled", "settings", "sun_enabled", "i", 1),
    ("sun/elevation_deg", "injector", "sun_elevation_deg", "f", 0),  # ours, against sun_pitch_degrees
    ("sun/share", "injector", "sun_share", "f", 0),  # of a full day's thermals, alive now
    ("day/wstar_ms", "injector", "wstar_ms", "f", 0),  # in use: the menu's times the daily cycle
    ("day/strength_share", "injector", "day_share", "f", 0),  # the daily cycle's share of the peak
    ("day/depth_share", "injector", "depth_share", "f", 0),  # zi now over the afternoon's, at the glider
    ("day/zi_now_m", "injector", "zi_now_m", "f", 0),  # day/zi_m times day/depth_share
    # Good and bad areas (engine/areas.py): on or off, and at the glider the area's quality and the
    # thermals' number and strength there, times the sky's.
    ("areas_enabled", "settings", "areas_enabled", "i", 1),
    ("day/area_quality", "injector", "area_quality", "f", 0),
    ("day/area_density", "injector", "area_density", "f", 0),
    ("day/area_strength", "injector", "area_strength", "f", 0),
    # Thermal streets (engine/streets.py): on or off, the plan of the thermals born now (0 to 1; from
    # north, 0-180; metres), and at the glider how much of a street it is and its rise (+) or sink.
    ("streets_enabled", "settings", "streets_enabled", "i", 1),
    ("streets/strength", "injector", "street_strength", "f", 0),
    ("streets/axis_deg", "injector", "street_axis_deg", "f", 0),
    ("streets/spacing_m", "injector", "street_spacing_m", "f", 0),
    ("streets/here", "injector", "street_here", "f", 0),
    ("streets/wave", "injector", "street_wave", "f", 0),
    # Sunny slopes (engine/slopes.py): the tick, whether they are in the sky (a blue day), their thermals
    # alive, the ground's tiles still to read, its points that never answered, and the slowest reading.
    ("slopes_enabled", "settings", "slopes_enabled", "i", 1),
    ("slopes/active", "injector", "slopes_on", "i", 0),
    ("slopes/alive", "injector", "slopes_alive", "i", 0),
    ("slopes/ground_left", "injector", "ground_left", "i", 0),
    ("slopes/ground_missed", "injector", "ground.given_up", "i", 0),
    ("slopes/ground_us_max", "injector", "ground_us_max", "f", 1),
    ("wind/e_ms", "injector", "drift.wind_e_ms", "f", 0),  # the wind that carries the sky
    ("wind/n_ms", "injector", "drift.wind_n_ms", "f", 0),
    ("wind/dlat_deg", "injector", "drift.dlat_deg", "f", 0),  # the sky's offset from the ground
    ("wind/dlon_deg", "injector", "drift.dlon_deg", "f", 0),
    ("lean_enabled", "settings", "lean_enabled", "i", 1),
    ("lean/e_m", "injector", "lean_e_m", "f", 0),  # the lift's centre at the glider, from its cloud
    ("lean/n_m", "injector", "lean_n_m", "f", 0),
    ("roll_enabled", "settings", "roll_enabled", "i", 1),
    ("roll_gain", "settings", "roll_gain", "f", 1),  # the wing feel
    ("helix_enabled", "settings", "helix_enabled", "i", 1),
    ("markers_enabled", "settings", "markers_enabled", "i", 1),
    ("markers/ring_choice", "ring_choice", "index", "i", 1),  # 0 large, 1 medium, 2 small
    ("clouds_enabled", "settings", "clouds_enabled", "i", 1),
    ("blue_day", "settings", "blue_day", "i", 1),
    ("clouds/rate", "clouds", "status.rate_dummy", "f", 0),
    ("clouds/scale", "clouds", "status.scale_dummy", "f", 0),
    ("clouds/count", "clouds", "status.count", "i", 0),
    ("clouds/created", "clouds", "status.created", "i", 0),
    ("clouds/destroyed", "clouds", "status.destroyed", "i", 0),
    ("clouds/rate_changes", "clouds", "status.rate_changes", "i", 0),
    ("clouds/resized", "clouds", "status.resized", "i", 0),
    ("clouds/visits", "clouds", "status.visits", "i", 0),
    ("clouds/waiting", "clouds", "status.waiting", "i", 0),
    ("clouds/handed_over", "clouds", "status.handed_over", "i", 0),
    ("clouds/refilled", "clouds", "status.refilled", "i", 0),
    ("clouds/order_us", "clouds", "status.order_us", "f", 0),
    ("clouds/tiles_missing", "clouds", "status.tiles_missing", "i", 0),
    ("clouds/update_us", "clouds", "status.update_us", "f", 0),
    ("clouds/update_us_max", "clouds", "status.update_us_max", "f", 0),
    ("clouds/plan_us", "clouds", "status.plan_us", "f", 0),
    ("clouds/nearest_m", "clouds", "status.nearest_m", "f", 0),
    ("clouds/nearest_base_m", "clouds", "status.nearest_base_m", "f", 0),
    ("clouds/nearest_scale", "clouds", "status.nearest_scale", "f", 0),
    ("clouds/nearest_size", "clouds", "status.nearest_size", "f", 0),
    ("clouds/level_m", "clouds", "status.level_m", "f", 0),
    ("clouds/raised", "clouds", "status.raised", "i", 0),
    ("clouds/base_max_m", "clouds", "status.base_max_m", "f", 0),
    ("clouds/ground_misses", "clouds", "heights.misses", "i", 0),
    ("clouds/base_us", "clouds", "heights.base_us", "f", 0),
    ("clouds/base_us_max", "clouds", "heights.base_us_max", "f", 0),
    ("hud_enabled", "settings", "hud_enabled", "i", 1),
    ("hud/te_ms", "hud", "vario.te_ms", "f", 0),
    ("hud/netto_ms", "hud", "vario.netto_ms", "f", 0),
    ("hud/average_ms", "hud", "vario.average_ms", "f", 0),
    ("hud/thermal_ms", "hud", "thermal.average_ms", "f", 0),  # since circling began (THM)
    ("maccready_ms", "settings", "maccready_ms", "f", 1),
    ("hud/stf_kmh", "hud", "stf.kmh", "f", 0),  # the speed to fly (IAS); 0 while not given
    ("hud/stf_command", "hud", "stf.command", "i", 0),  # +1, +2 faster, -1, -2 slower, 0 on it
    ("hud/aid_valid", "hud", "aid.valid", "i", 0),
    ("hud/aid_core_az_deg", "hud", "aid.core_az_deg", "f", 0),
    ("hud/aid_amp_ms", "hud", "aid.amp_ms", "f", 0),
    ("hud/sample_us", "hud", "sample_us", "f", 0),
    ("hud/draw_us", "hud", "draw_us", "f", 0),
    ("hud/panel_graphics", "hud", "panel_graphics", "i", 1),  # 1: Panel Graphics; write 0 for OpenGL
    # The Flight Computer (adapter/computer.py). Writing computer_enabled leaves the HUD as it is.
    ("computer_enabled", "settings", "computer_enabled", "i", 1),
    ("computer/available", "computer", "available", "i", 0),  # X-Plane and XPPython3 have browser windows
    ("computer/window", "computer", "window_open", "i", 0),
    ("computer/open_failures", "computer", "open_failures", "i", 0),  # tries in a row the window did not open
    ("computer/loaded", "computer", "loaded", "i", 0),  # 1 once its page loaded
    ("computer/requests", "computer", "requests", "i", 0),  # bridge calls served: the page is alive
    ("computer/tick_us", "computer", "tick_us", "f", 0),
    ("computer/poll_hz", "computer", "poll_hz", "i", 1),  # how often the page asks; for the next window
    ("computer/track_n", "computer", "track.count", "i", 0),  # the track's points in this epoch
    ("computer/track_epoch", "computer", "track.epoch", "i", 0),
    ("computer/track_shown", "computer", "track.sent", "i", 0),  # the points the page holds
    ("computer/track_dump", "computer", "track_dump", "i", 1),  # write 1: the track to computer-track.json
    ("computer/task_rev", "computer", "task_rev", "i", 0),  # changes with each task loaded or cleared
    ("computer/nav_index", "computer", "nav_index", "i", 0),  # the task point flown to (0 the start), -1 without a task
    ("computer/nav_dist_m", "computer", "nav_dist_m", "f", 0),  # to it, as the page shows
    ("computer/nav_bearing_deg", "computer", "nav_bearing_deg", "f", 0),
    ("computer/target_index", "computer", "target_index", "i", 0),  # the Glide Computer's target: -1 the takeoff, -2 no task
    ("computer/target_dist_m", "computer", "target_dist_m", "f", 0),  # to it along the route
    ("computer/ld", "computer", "ld", "f", 0),  # E, the glide ratio achieved; 0 when not shown
    ("computer/ddh_m", "computer", "ddh_m", "f", 0),  # the target's arrival height; 0 when not shown
    ("computer/ttg_s", "computer", "ttg_s", "f", 0),  # the time to it; 0 when not shown
    ("computer/auto_thermal", "computer", "auto_thermal", "i", 0),  # THERMAL shown by itself while circling
    ("seed", "settings", "seed", "i", 1),
    ("wstar_ms", "settings", "wstar_ms", "f", 1),
    ("zi_m", "settings", "zi_m", "f", 1),  # the setting; day/zi_m is the one in use
    ("weather_base_enabled", "settings", "weather_base_enabled", "i", 1),
    ("day/zi_m", "injector", "zi_m", "f", 0),
    # Less lift under X-Plane's clouds, none in rain (engine/shade.py): the share of w* left now,
    # the share it is heading for, the sun the layers stop, and the rain.
    ("day/shade_share", "injector", "shade.share", "f", 0),
    ("day/shade_target", "injector", "shade.target", "f", 0),
    ("day/sky_cover", "injector", "sky_cover", "f", 0),
    ("day/rain", "injector", "rain", "f", 0),  # the afternoon's: the field's, maybe the weather's
    ("day/weather_base_m", "injector", "weather.published_m", "f", 0),  # m above the ground, -1: none
    ("day/weather_reads", "injector", "weather.reads", "i", 0),
    # The place of the sky in engine.field.SKY_NAMES. Tools can write it; that is not saved.
    ("sky_index", "injector", "sky_index", "i", 1),
    ("debug/uniform_ms", "injector", "uniform_ms", "f", 1),
    ("debug/dw_dy", "injector", "debug_dwdy", "f", 1),
    ("active", "status", "active", "i", 0),
    ("frame_us", "status", "frame_us", "f", 0),
    ("frame_us_max", "status", "frame_us_max", "f", 1),
    ("slow_us_max", "status", "slow_us_max", "f", 1),  # the slowest slow update since set to 0
    ("bad_frames", "injector", "bad_frames", "i", 0),  # frames without force: a reading not a number
    ("lift_ms", "out", "w_span", "f", 0),
    ("lift_centre_ms", "out", "w_centre", "f", 0),
    ("lift_left_ms", "out", "w_left", "f", 0),
    ("lift_right_ms", "out", "w_right", "f", 0),
    ("lift_tail_ms", "out", "w_tail", "f", 0),
    ("dw_dy", "out", "dw_dy", "f", 0),
    ("dw_dy_helix", "out", "dw_dy_helix", "f", 0),
    ("force_n", "out", "force_n", "f", 0),
    ("kick_n", "out", "kick_n", "f", 0),  # the kick's lift (sharper edges), before its split
    ("turbulence_ms", "injector", "turb_ms", "f", 0),  # the edge's bumps, their amplitude
    ("roll_nm", "out", "roll_nm", "f", 0),
    # Mountain wave (engine/wave.py): the peak (0: none), whether it stands, the wind across its
    # ridge at the crest, its wavelength, and at the glider its lift and where it is (downwind of
    # the crest, along the ridge).
    ("wave_ms", "settings", "wave_ms", "f", 1),
    ("oxygen_enabled", "settings", "oxygen_enabled", "i", 1),
    ("wave_weather", "settings", "wave_weather", "i", 1),
    ("wave_terrain", "settings", "wave_terrain", "i", 1),
    ("wave_lens", "settings", "wave_lens", "i", 1),
    ("wave/kind", "injector", "wave_kind", "i", 0),  # 0 none, 1 trapped in bands, 2 going up over the ridge
    ("wave/share", "injector", "wave.share", "f", 0),  # of the pilot's strength, from the wind (weather's air)
    ("wave/active", "injector", "wave.active", "i", 0),
    ("wave/trapped", "injector", "wave.trapped", "i", 0),
    ("wave/across_ms", "injector", "wave.across_ms", "f", 0),
    ("wave/angle_deg", "injector", "wave.angle_deg", "f", 0),
    ("wave/wavelength_m", "injector", "wave.wavelength_m", "f", 0),
    ("wave/w_ms", "injector", "wave_w_ms", "f", 0),
    ("wave/x_m", "injector", "wave_x_m", "f", 0),
    ("wave/s_m", "injector", "wave_s_m", "f", 0),
    ("wave/marks", "markers", "status.bands", "i", 0),  # band marks shown (training markers)
    ("wave/lenses", "lens", "count", "i", 0),  # lenticular clouds standing, one a band
    # The wave over the terrain: its ground's strips, reference level and crest, and its survey: the
    # probes left, the plans probed, the last and slowest frame's survey (microseconds).
    ("wave/strips", "injector", "terrain_wave.strip_count", "i", 0),
    ("wave/ref_msl_m", "injector", "terrain_wave.ref_msl_m", "f", 0),
    ("wave/crest_msl_m", "injector", "terrain_wave.crest_msl_m", "f", 0),
    ("wave/survey_left", "wave_survey_status", "left", "i", 0),
    ("wave/surveys", "wave_survey_status", "done", "i", 0),
    ("wave/survey_us", "wave_survey_status", "us", "f", 0),
    ("wave/survey_us_max", "wave_survey_status", "us_max", "f", 1),
    ("water/checked", "injector", "water_checked", "i", 0),
    ("water/rejected", "injector", "water_rejected", "i", 0),
    ("nearest/distance_m", "injector", "nearest.distance_m", "f", 0),
    ("nearest/bearing_deg", "injector", "nearest.bearing_deg", "f", 0),
    ("nearest/core_ms", "injector", "nearest.core_ms", "f", 0),
    ("nearest/floor_m", "injector", "nearest.floor_m", "f", 0),
    ("nearest/depth", "injector", "nearest.depth", "f", 0),  # its zi over the afternoon's; 0: none
    ("floors_us", "injector", "floors_us", "f", 0),
    ("floors_us_max", "injector", "floors_us_max", "f", 0),
    ("field_builds", "injector", "builds", "i", 0),  # new skies loaded over several frames
    ("thermals_alive", "injector", "nearest.alive", "i", 0),
    ("native_saved_ms", "guard", "saved", "f", 0),
    # X-Plane's sky (engine/xpsky.py): the last reading of the pilot's weather.
    ("xpsky/reads", "xpsky", "reads", "i", 0),
    ("xpsky/base_agl_m", "xpsky", "base_agl_m", "f", 0),  # the cumulus layer's base; -1: none (blue)
    ("xpsky/cover", "xpsky", "cover", "f", 0),  # the cumulus layer's cover, 0-1
    ("xpsky/thermal_rate_ms", "xpsky", "thermal_rate_ms", "f", 0),  # the pilot's; 0: not set
    ("xpsky/issues", "xpsky", "issues", "i", 0),  # things to change for the first conditions
    ("xpsky/cloud_spots", "xpsky", "spots", "i", 0),  # X-Plane's cloud map: cells with cloud in use
    ("xpsky/map_points", "xpsky", "map_points", "i", 0),  # points of its last sweep
    ("xpsky/map_sweeps", "xpsky", "map_sweeps", "i", 0),  # sweeps that gave a map
    ("xpsky/map_us", "xpsky", "map_us", "f", 0),  # the longest a frame spent making the last map
    ("xpsky/probe_calls", "xpsky", "probe_calls", "i", 0),  # X-Plane's cloud asked ahead, a few a frame
    # X-Plane's cloud asked while the map in use loaded thermals, not ahead: apart from probe_calls
    ("xpsky/probe_calls_loading", "xpsky", "probe_calls_loading", "i", 0),
    ("view/from_above_on", "sky_view", "on", "i", 0),  # 1 while the view from above holds the camera
    # The thermals on it, with the training markers on (`xpio.ThermalOverview`).
    ("view/thermals_shown", "sky_view", "overview.shown", "i", 0),
    ("view/thermals_count", "sky_view", "overview.count", "i", 0),
    ("view/thermals_spots", "sky_view", "overview.spots", "i", 0),
    ("view/thermals_px_per_km", "sky_view", "overview.px_per_km", "f", 0),
    ("view/thermals_draw_us", "sky_view", "overview.draw_us", "f", 0),
    ("view/thermals_record_us", "sky_view", "overview.record_us", "f", 0),
    ("view/thermals_choose_us", "sky_view", "overview.choose_us", "f", 0),
    ("view/thermals_check", "sky_view", "overview.check", "i", 1),  # 1: the first one drawn straight too
    ("view/bands_count", "sky_view", "overview.bands", "i", 0),  # the wave's band marks on it
    # X-Plane's sky, the third kind of flight: 0 not chosen, 1-3 low, medium, high (a setting).
    ("xpsky_level", "settings", "xpsky_level", "i", 1),
    ("span_m", "injector", "geometry.span_m", "f", 0),
    ("area_m2", "injector", "geometry.area_m2", "f", 0),
    ("markers/light", "markers", "status.light", "f", 1),
    ("markers/count", "markers", "status.count", "i", 0),
    ("markers/created", "markers", "status.created", "i", 0),
    ("markers/destroyed", "markers", "status.destroyed", "i", 0),
    ("markers/swapped", "markers", "status.swapped", "i", 0),
    ("markers/update_us", "markers", "status.update_us", "f", 0),
    ("markers/update_us_max", "markers", "status.update_us_max", "f", 0),
    ("markers/select_us", "markers", "status.select_us", "f", 0),
    ("markers/probe_distance_m", "markers", "status.probe_distance_m", "f", 0),
    ("markers/probe_local_distance_m", "markers", "status.probe_local_distance_m", "f", 0),
    ("markers/probe_dy_m", "markers", "status.probe_dy_m", "f", 0),
    ("markers/probe_core_ms", "markers", "status.probe_core_ms", "f", 0),
    ("markers/probe_r1_m", "markers", "status.probe_r1_m", "f", 0),
    ("markers/probe_size_m", "markers", "status.probe_size_m", "f", 0),
    ("markers/probe_strength", "markers", "status.probe_strength", "i", 0),
) + tuple((f"clouds/rate_{ring}", "clouds", "status.rate_dummy", "f", 0) for ring in range(RINGS))


RING_SIZES = tuple(RING_HEIGHTS_M)


class RouteChoice:
    """The tow route as a number, its place in tug.ROUTE_CHOICES, for a dataref. changed: called
    when a script picks another, for the menu to show it."""

    def __init__(self, settings, changed=None):
        self.settings = settings
        self.changed = changed

    @property
    def index(self):
        route = self.settings.tow_route
        return ROUTE_CHOICES.index(route) if route in ROUTE_CHOICES else -1

    @index.setter
    def index(self, value):
        if 0 <= value < len(ROUTE_CHOICES) and self.settings.tow_route != ROUTE_CHOICES[value]:
            self.settings.lend({"tow_route": ROUTE_CHOICES[value]})
            if self.changed is not None:
                self.changed()


class RingChoice:
    """The markers' ring size as a number, its place in RING_SIZES, for a dataref. changed: called
    when a script picks another, for the menu to show it."""

    def __init__(self, settings, changed=None):
        self.settings = settings
        self.changed = changed

    @property
    def index(self):
        size = self.settings.marker_ring
        return RING_SIZES.index(size) if size in RING_SIZES else -1

    @index.setter
    def index(self, value):
        if 0 <= value < len(RING_SIZES) and self.settings.marker_ring != RING_SIZES[value]:
            self.settings.lend({"marker_ring": RING_SIZES[value]})
            if self.changed is not None:
                self.changed()


class Status:
    __slots__ = ("active", "frame_us", "frame_us_max", "slow_us_max")

    def __init__(self):
        self.active = 0
        self.frame_us = 0.0
        # The slowest frame since it was last set to 0 (writable): hitches. Every frame's work counts,
        # a paused one's too (the cloud map is read then).
        self.frame_us_max = 0.0
        self.slow_us_max = 0.0  # the slowest slow update (the field's loading) since set to 0 (writable)


class SkyReading:
    """The last reading of the pilot's weather for X-Plane's sky, for the menu and datarefs."""
    __slots__ = ("reads", "base_agl_m", "cover", "thermal_rate_ms", "issues", "text", "check", "plan",
                 "brief", "plan_brief", "core_ms", "cells", "spots", "map_points", "map_sweeps", "map_us", "probe_calls", "probe_calls_loading")

    def __init__(self):
        self.reads = 0
        self.base_agl_m = -1.0
        self.cover = 0.0
        self.thermal_rate_ms = 0.0
        self.issues = 0
        self.text = ""
        self.check = ""
        self.plan = ""  # how X-Plane's sky lays its thermals out, while that kind of flight is chosen
        self.brief = ""  # `text` and `plan` short, for the menu
        self.plan_brief = ""
        self.core_ms = None  # the core a pilot meets, measured on the field to 0.1 m/s; None: not yet
        self.cells = 0  # the cells with cloud of the map in use
        self.spots = 0  # X-Plane's cloud map: its cloud spots (cells with cloud) in use
        self.map_points = 0  # and the points of its last sweep
        self.map_sweeps = 0  # sweeps that ended with a map
        self.map_us = 0.0  # the longest a frame spent making the last map from its sweep
        self.probe_calls = 0  # X-Plane's cloud asked at a point ahead, in all maps (`CloudMap.resolve`)
        self.probe_calls_loading = 0  # and asked while the map in use loaded thermals, not ahead


SAME_SPOTS = 0.02  # a new map whose spots differ from the last by less than this share is the same
SAME_BOX_M = 5000.0  # if its box's middle is this near the last one's
SAME_DRIFT_M = 900.0  # and the two have drifted with the clouds within this of each other: half a cell


def real_weather_drift(before, after):
    """Are two of X-Plane's weather fingerprints (`XPlaneIO.weather_key`) real weather both, so
    that the change between them is X-Plane's own update of it and not a new weather? Real weather
    turned on or off is a new one."""
    return (before is not None and after is not None
            and before[0] == REAL_WEATHER_SOURCE and after[0] == REAL_WEATHER_SOURCE)


def same_weather_source(before, after):
    """Are two of X-Plane's weather fingerprints (`XPlaneIO.weather_key`) real weather both, or
    the pilot's own both (a preset, the control pad, a plugin), so that the change between them is
    an edit in the weather window (or real weather's own update), not real weather turned on or
    off? A preset chosen in the window is an edit too: the window shows the guard's 0 for it."""
    return (before is not None and after is not None
            and (before[0] == REAL_WEATHER_SOURCE) == (after[0] == REAL_WEATHER_SOURCE))


def clouds_reached(at, setting):
    """Are the cloud layers at the aircraft (`XPlaneIO.cloud_layers`) the pilot's setting
    (`XPlaneIO.cloud_layers_set`) yet: each layer's cover within `CLOUD_REACHED_COVER` and, if the
    setting has some, its kind the same and its base and top within `CLOUD_REACHED_M`? A layer not
    in use differs in kind: 2 in the setting, 0 at the aircraft (12.4.4, seen 2026-12-03, where the
    test waited for the cap). X-Plane moves the weather at
    the aircraft to a new setting over about a minute, and may start only at its next weather update,
    so clouds holding still between two looks could still be the old weather's (ChatGPT's review,
    2026-12-03). False when a number is missing or not finite."""
    if len(at) != 4 or len(setting) != 4:
        return False
    for i in range(max(len(v) for v in setting)):
        try:
            t, c, b, top = (v[i] for v in at)
            st, sc, sb, stop = (v[i] for v in setting)
        except IndexError:
            return False
        if not all(math.isfinite(x) for x in (t, c, st, sc)):
            return False
        if abs(c - sc) > CLOUD_REACHED_COVER:
            return False
        if sc > CLOUD_REACHED_COVER and not (
                round(t) == round(st) and all(math.isfinite(x) for x in (b, top, sb, stop))
                and abs(b - sb) <= CLOUD_REACHED_M and abs(top - stop) <= CLOUD_REACHED_M):
            return False
    return True


def drift_apart_m(old, new):
    """How far apart two cloud maps' frames have drifted with X-Plane's clouds (m): a map's
    spots are its sweep's cells carried by its drift, so two maps with the same cells are the same
    clouds only if they have drifted alike."""
    def offset(m):
        d = m.drift
        return (0.0, 0.0) if d is None else (d.dlat_deg, d.dlon_deg)

    (lat_a, lon_a), (lat_b, lon_b) = offset(old), offset(new)
    lat = new.box[0] if new.box is not None else 0.0
    return math.hypot(lat_a - lat_b, wrap_lon_deg(lon_a - lon_b) * math.cos(math.radians(lat))) * 111320.0


def same_spots(old, new):
    """Do two cloud maps hold nearly the same spots (by their cells), at the same level, asked at
    nearly the same height, over nearly the same ground, drifted alike? In wind the map in use has
    drifted since its sweep: the same cells in a new sweep are then clouds that did not move as it
    says, and the new map, where they are now, is the one to keep (ChatGPT's audit, 2026-12-03)."""
    if old.probe_m is None or new.probe_m is None or not new.same_height(old):
        return False
    if (old.box is None) != (new.box is None) or (
            old.box is not None and box_distance_m(old.box, new.box) > SAME_BOX_M):
        return False  # the old one's box would stay, away from the aircraft
    if drift_apart_m(old, new) > SAME_DRIFT_M:
        return False
    a, b = old.duty_of, new.duty_of
    if not a and not b:
        return True  # no cloud, again
    if not a or not b or set(a.values()) != set(b.values()):
        return False
    differ = len(a.keys() ^ b.keys())
    return differ <= SAME_SPOTS * max(len(a), len(b))


def box_distance_m(a, b):
    """How far apart two boxes' middles are, roughly (m)."""
    return math.hypot(a[0] - b[0], wrap_lon_deg(a[1] - b[1]) * math.cos(math.radians(a[0]))) * 111320.0


def map_box(lat, lon, half_m=CLOUD_MAP_KEEP_M):
    """The box a map keeps around (lat, lon): (lat, lon, half_lat_deg, half_lon_deg)."""
    half_lat = half_m / 111320.0
    return lat, lon, half_lat, min(half_lat / max(math.cos(math.radians(lat)), 1e-6), 180.0)


def in_box(box):
    """The test a RADR point passes to be kept in a box (`map_box`)."""
    lat0, lon0, half_lat, half_lon = box
    return lambda lat, lon: abs(lat - lat0) <= half_lat and abs(wrap_lon_deg(lon - lon0)) <= half_lon


def box_points(box):
    """How many of RADR's lattice points a box holds (E7: 1856 m apart both ways)."""
    from ..engine.cloudmap import LATTICE_M
    return (2.0 * box[2] * 111320.0 / LATTICE_M) ** 2


def probe_height_m(cumulus):
    """Where X-Plane's cloud at a point is asked (m MSL): `CLOUD_PROBE_ABOVE_BASE_M` over the
    cumulus layer's base, or halfway up it if it is thinner than twice that."""
    return cumulus.base_m + min(CLOUD_PROBE_ABOVE_BASE_M, 0.5 * (cumulus.top_m - cumulus.base_m))


def menu_text(text, limit=MENU_TEXT_MAX):
    """text for one menu item: whole if it fits, else cut at its last "; " that fits, with "...";
    without one, at a word."""
    if len(text) <= limit:
        return text
    room = limit - 4
    cut = text.rfind("; ", 0, room)
    if cut < 0:
        cut = text.rfind(" ", 0, room)
    return (text[:cut] if cut > 0 else text[:room]) + " ..."


def base_limits_note():
    """Why a cloud base outside the heights the engine flies is not where its thermals end."""
    return f"{BASE_MIN_M:.0f}-{BASE_MAX_M:.0f} m above the ground only"


class WaveSurveyStatus:
    """The wave's ground survey, for datarefs: probes left, plans done, a frame's cost (us)."""

    __slots__ = ("left", "done", "us", "us_max")

    def __init__(self):
        self.left = self.done = 0
        self.us = self.us_max = 0.0


def _resolve(refcon):
    obj, path = refcon
    *parents, attr = path.split(".")
    for name in parents:
        obj = getattr(obj, name)
    return obj, attr


def _read_int(refcon):
    obj, attr = _resolve(refcon)
    return int(getattr(obj, attr))


def _write_int(refcon, value):
    obj, attr = _resolve(refcon)
    old = getattr(obj, attr)
    setattr(obj, attr, bool(value) if isinstance(old, bool) else int(value))


# A setting's dataref writes through the plugin (its write refcon is (plugin, setting)), so that
# it gets the menu's limits and does what the menu's command does (`PythonInterface.apply_setting`).

def _write_setting_int(refcon, value):
    plugin, attr = refcon
    old = getattr(plugin.settings, attr)
    plugin.apply_setting(attr, bool(value) if isinstance(old, bool) else int(value), lent=True)


def _write_setting_float(refcon, value):
    plugin, attr = refcon
    value = float(value)
    if math.isfinite(value):
        plugin.apply_setting(attr, value, lent=True)


def _read_float(refcon):
    obj, attr = _resolve(refcon)
    return float(getattr(obj, attr))


def _write_float(refcon, value):
    obj, attr = _resolve(refcon)
    value = float(value)
    if math.isfinite(value):
        setattr(obj, attr, value)


class PythonInterface:
    def XPluginStart(self):
        self.Name = "XP-Gliding"
        self.Sig = "jlgabriel.xp_gliding"
        self.Desc = "Soaring layer for X-Plane 12: thermals as energy-based forces."

        folder = os.path.join(xp.getSystemPath(), "Output", "xp-gliding")
        os.makedirs(folder, exist_ok=True)
        self.config_path = os.path.join(folder, "config.json")
        self.settings, how = load_settings(self.config_path)
        self.settings.oxygen_enabled = False  # off at the start of every flight (see `oxygen_off`)
        print(f"{TAG} {__version__} starting; settings {how}")

        self.io = XPlaneIO()
        self.oxygen = Oxygen()  # the pilot's, held while the plugin is active and it is on
        self.wave_survey = None  # the ground being probed for the wave over the terrain (`WaveSurvey`)
        self.wave_survey_status = WaveSurveyStatus()
        self.last_run = 0.0  # when the flight loop last ran the sim's frame (time.monotonic)
        self.sky_view = SkyView(self.io, time.monotonic, log=lambda text: print(f"{TAG} {text}"))
        self.injector = Injector(self.settings, DEFAULT_GEOMETRY)
        self.guard = NativeThermalGuard(self.io.read_native_thermals, self.io.write_native_thermals,
                                        weather_key=self.io.weather_key, drifts=real_weather_drift,
                                        settle_s=WEATHER_SETTLE_MAX_S, same_source=same_weather_source)
        self.state = AircraftState()
        self.out = Injection()
        self.status = Status()
        self.xpsky = SkyReading()
        self.radar = CloudRadar(port=self.settings.xplane_udp_port, log=lambda text: print(f"{TAG} {text}"))
        self.pending_map = None  # a cloud map waiting for its thermals' places before it is used
        self.map_build = None  # a sweep's map being made, a part a frame (`cloudmap.MapBuild`)
        self.map_note = ""  # what its sweep gave, for the log
        self.sweep_box = None  # the box the sweep under way keeps (`map_box`)
        self.next_sweep_s = None  # when a sweep is wanted again (a failed or interrupted one); None: not
        self.sweep_failures = 0  # in a row, for the wait before the next
        self.last_sweep_s = None  # when the last sweep was asked for
        self.sweep_reading = False  # was it asked by a reading of the weather (`use_built_map`)
        self.sweep_drift = None  # the clouds' drift since the last sweep began (`AirDrift`), for its map
        self.cloud_wind = (0.0, 0.0)  # how X-Plane's clouds drift, m/s east and north (`cloudmap.cloud_drift`)
        self.ahead_keys = set()  # the spots' slots last asked ahead (`ask_ahead`)
        self.sky_key = None  # the fingerprint of the pilot's weather X-Plane's sky was last read from
        self.next_sky_key = 0.0  # when it is looked at again (`weather_changed`)
        self.sky_change = None  # when the pilot's last change of the weather was seen, until acted on
        self.cumulus_turn = None  # since when the looks have seen a cumulus layer come or go (`cumulus_turned`)
        self.output_folder = folder
        self.sky_items = None  # the menu's two lines for the last reading of the weather
        self.markers = TrainingMarkers(SkyObjects(), lambda text: print(f"{TAG} {text}"))
        standard = os.path.join(CLOUD_STYLES, FALLBACK_STYLE, OBJECT_FILE)
        self.styles = self.find_cloud_styles(OWN_STYLES)
        style = style_named(self.styles, self.settings.cloud_style)
        self.clouds = CumulusClouds(SkyObjects(), standard if style is None else style.object_path,
                                    os.path.join(folder, "cloud-objects"),
                                    lambda text: print(f"{TAG} {text}"), fallback_path=standard)
        self.lens = Lenticular(self.clouds.sky, os.path.join(PACKAGE_DIR, "assets", "wave", "lenticular.obj"),
                               os.path.join(folder, "wave-objects"),
                               lambda text: print(f"{TAG} {text}"))
        self.next_lens = 0.0
        self.injector.is_wet = self.clouds.sky.is_wet  # one probe for both
        self.injector.ground_at = self.clouds.sky.ground_at
        self.ground_missed = 0  # of the sunny slopes' ground, as last told in the log
        self.injector.heights = self.clouds.heights
        self.hotspots_folder = os.path.join(folder, "hotspots")
        self.hotspot_files = self.find_hotspot_files()
        self.hotspot_note = ""  # why a hotspot flight chosen is not flown, for the status line
        self.use_hotspots()
        self.hud = Hud(self.settings, lambda text: print(f"{TAG} {text}"))
        self.tow = TowRope(TowIO(), SkyObjects("rope"), lambda text: print(f"{TAG} {text}"))
        self.tow_failed = False
        self.launch_io = LaunchIO()
        self.tug = TugControl(self.launch_io, self.say, lambda text: print(f"{TAG} {text}"), )
        self.winch = WinchControl(self.launch_io, self.say, lambda text: print(f"{TAG} {text}"))
        self.wake = WakeControl(self.launch_io, lambda text: print(f"{TAG} {text}"))
        self.route_choice = RouteChoice(self.settings, changed=lambda: self.refresh_menu())
        self.ring_choice = RingChoice(self.settings, changed=lambda: self.refresh_menu())
        self.launch_failed = False
        self.winch_missing_said = False
        self.short_cable_said = False
        self.native_cable_m = None  # X-Plane's own winch cable while ours is written, None while it is X-Plane's
        self.tasks_folder = os.path.join(folder, "tasks")
        self.make_tasks_folder()
        self.computer = Computer(self.settings, self.hud, lambda text: print(f"{TAG} {text}"),
                                 self.settings_changed, os.path.join(folder, "computer-track.json"),
                                 self.tasks_folder)
        self.stand_in()
        self.adventures_folder = os.path.join(folder, "adventures")
        self.import_folder = os.path.join(folder, "import")  # for packages that are not in Downloads
        self.adventures = []
        self.aircraft_found = {}
        self.adventure_start = None
        self.find_adventures()
        self.attempt = None  # `attempt.Attempt` at an adventure with a task; kept after it, for its card
        self.adventure_start = Start(FlightIO(), self.lend_adventure, self.take_adventure_back, self.wave_stands,
                                     lambda: self.lens.filled,
                                     lambda text: print(f"{TAG} {text}"), self.cumulus_stand)
        self.briefing = Briefing(self.adventure_start, self.adventure_act, lambda text: print(f"{TAG} {text}"),
                                 len(self.adventures) > 1)
        if browser_available():
            self.briefing = AdventureWindow(self.adventure_start, self.adventure_act, lambda text: print(f"{TAG} {text}"),
                                            self.adventure_posters, self.adventure_place, self.briefing,
                                            Importer(xp.getSystemPath(), self.adventures_folder,
                                                     [("Downloads", downloads()), ("import", self.import_folder)],
                                                     lambda text: print(f"{TAG} {text}")))
        self.eligible = False
        self.acf_path = ""
        self.acf = ""  # the user's aircraft file name, "" when none is loaded
        self.native_glider = False  # a glider without the pilot saying so: filed as one, or no engines
        self.failed = False  # the flight loop stopped on an error
        self.failures = 0  # errors in the flight loop since the plugin was enabled
        self.placed_at = None  # when the glider was last put near a cloud (time.monotonic)
        self.placing = False  # and X-Plane's new-flight message for that move is still to come
        self.next_slow = 0.0
        self.next_markers = 0.0
        self.next_wave_marks = 0.0
        self.next_overview = 0.0
        self.next_core = 0.0  # the next measure of the core a pilot meets (`measure_core`)
        self.next_clouds = 0.0
        self.next_lean = 0.0
        self.sky_zi_m = None  # the zi the clouds were made for: a new one starts them over
        self.status_item = None  # the menu's last line, greyed out: what the plugin is doing
        self.status_text = None
        self.wave_item = None  # (menu, item) of the Mountain wave submenu's last line (`tell_wave`)
        self.wave_text = WAVE_NONE_LINE
        self._menu_state = None  # what the menu's ticks show, so they are set only when it changes

        self.datarefs = []
        for name, holder, attr, kind, writable in DATAREFS:
            refcon = (getattr(self, holder), attr)
            setting = holder == "settings"
            write_refcon = (self, attr) if setting else refcon
            if kind == "i":
                writer = _write_setting_int if setting else _write_int
                ref = xp.registerDataAccessor(
                    "xp_gliding/" + name, xp.Type_Int, writable, readInt=_read_int,
                    writeInt=writer if writable else None,
                    readRefCon=refcon, writeRefCon=write_refcon)
            else:
                writer = _write_setting_float if setting else _write_float
                ref = xp.registerDataAccessor(
                    "xp_gliding/" + name, xp.Type_Float, writable, readFloat=_read_float,
                    writeFloat=writer if writable else None,
                    readRefCon=refcon, writeRefCon=write_refcon)
            self.datarefs.append(ref)

        self.commands = (
            (xp.createCommand("xp_gliding/toggle", "XP-Gliding: plugin effect on/off"),
             self.on_toggle, "enabled", ENABLED_LABEL),
            (xp.createCommand("xp_gliding/thermals/toggle", "XP-Gliding: thermals on/off"),
             self.on_toggle, "thermals_enabled", "Thermals"),
            (xp.createCommand("xp_gliding/edge/toggle",
                              "XP-Gliding: sharper thermal edges on/off (a kick, a sink ring, more sink)"),
             self.on_toggle, "edge_enabled", "Sharper thermal edges"),
            (xp.createCommand("xp_gliding/day/cycle/toggle",
                              "XP-Gliding: daily cycle on/off (off: the same strength all day, sun or not)"),
             self.on_toggle, "sun_enabled", "Daily cycle"),
            (xp.createCommand("xp_gliding/day/areas/toggle",
                              "XP-Gliding: good and bad areas on/off (off: the same sky everywhere)"),
             self.on_toggle, "areas_enabled", "Good and bad areas"),
            (xp.createCommand("xp_gliding/wind/toggle", "XP-Gliding: thermals follow the wind on/off"),
             self.on_toggle, "wind_enabled", "Thermals follow the wind"),
            (xp.createCommand("xp_gliding/streets/toggle",
                              "XP-Gliding: thermal streets in a firm wind on/off"),
             self.on_toggle, "streets_enabled", "Streets in wind"),
            (xp.createCommand("xp_gliding/slopes/toggle",
                              "XP-Gliding: more thermals from the slopes in the sun, on a blue day, on/off"),
             self.on_toggle, "slopes_enabled", "Sunny slopes, blue days only"),
            (xp.createCommand("xp_gliding/lean/toggle", "XP-Gliding: thermals lean with the wind on/off"),
             self.on_toggle, "lean_enabled", "Thermals lean with the wind"),
            (xp.createCommand("xp_gliding/wind/clouds/toggle",
                              "XP-Gliding: the sky moves with the wind at the clouds, not at the glider"),
             self.on_toggle, "wind_at_clouds", "Sky moves with the wind at the clouds"),
            (xp.createCommand("xp_gliding/markers/toggle", "XP-Gliding: training markers on/off"),
             self.on_toggle, "markers_enabled", "Training markers"),
            (xp.createCommand("xp_gliding/clouds/toggle", "XP-Gliding: cumulus on/off"),
             self.on_toggle, "clouds_enabled", "Cumulus clouds"),
            (xp.createCommand("xp_gliding/day/weather/toggle",
                              "XP-Gliding: cloud base from X-Plane's weather, not the menu's zi"),
             self.on_toggle, "weather_base_enabled", "Cloud base from X-Plane's weather"),
            (xp.createCommand("xp_gliding/tow/rope/toggle",
                              "XP-Gliding: our tow rope over X-Plane's aerotow on/off"),
             self.on_toggle, "tow_rope_enabled", "Our tow rope"),
            (xp.createCommand("xp_gliding/winch/driver/toggle",
                              "XP-Gliding: our winch driver for X-Plane's winch launch on/off"),
             self.on_toggle, "winch_driver_enabled", "Our winch driver"),
            (xp.createCommand("xp_gliding/wave/weather/toggle",
                              "XP-Gliding: the wave's air from X-Plane's weather, or set by hand"),
             self.on_toggle, "wave_weather", "Wave from X-Plane's weather"),
            (xp.createCommand("xp_gliding/wave/lens/toggle",
                              "XP-Gliding: one lenticular cloud on a trapped wave"),
             self.on_toggle, "wave_lens", "Lenticular cloud"),
            (xp.createCommand("xp_gliding/wave/terrain/toggle",
                              "XP-Gliding: the wave over any terrain, or over the one ridge at Bishop"),
             self.on_toggle, "wave_terrain", "Wave over any terrain"),
            (xp.createCommand("xp_gliding/oxygen/toggle",
                              "XP-Gliding: oxygen for the pilot on/off (no hypoxia at wave heights)"),
             self.on_toggle, "oxygen_enabled", "Oxygen for the pilot"),
            (xp.createCommand("xp_gliding/winch/break_practice/toggle",
                              "XP-Gliding: a cable break, once, in each winch launch (practice)"),
             self.on_toggle, "winch_break_practice", "Cable break practice"),
        )
        for cmd, handler, attr, _ in self.commands:
            xp.registerCommandHandler(cmd, handler, 1, attr)
        self.audio_cmd = xp.createCommand("xp_gliding/audio_vario/toggle",
                                          "XP-Gliding: X-Plane's audio vario on/off (total energy)")
        xp.registerCommandHandler(self.audio_cmd, self.on_audio_toggle, 1, None)
        self.glider_cmd = xp.createCommand("xp_gliding/aircraft/glider/toggle",
                                           "XP-Gliding: treat this aircraft as a glider (motor gliders)")
        xp.registerCommandHandler(self.glider_cmd, self.on_glider_toggle, 1, None)
        self.near_cloud_cmd = xp.createCommand("xp_gliding/airstart/near_cloud",
                                               "XP-Gliding: put the glider in the air near a cloud")
        xp.registerCommandHandler(self.near_cloud_cmd, self.on_near_cloud, 1, None)
        self.adventure_cmds = tuple((xp.createCommand(f"xp_gliding/adventures/{name}", f"XP-Gliding: {text}"), name)
                                    for name, text in (
                                        ("toggle", "the Soaring Adventures window on/off"),
                                        ("fly", "start the adventure, or start it again"),
                                        ("next", "the next adventure's card"),
                                        ("take_over", "take over an adventure that is ready")))
        for cmd, name in self.adventure_cmds:
            xp.registerCommandHandler(cmd, self.on_adventure, 1, name)
        self.read_sky_cmd = xp.createCommand("xp_gliding/xpsky/read",
                                             "XP-Gliding: read X-Plane's weather and say what it means")
        xp.registerCommandHandler(self.read_sky_cmd, self.on_read_sky, 1, None)
        self.sky_view_cmd = xp.createCommand("xp_gliding/view/from_above",
                                             "XP-Gliding: look at the clouds from high above (again: back)")
        xp.registerCommandHandler(self.sky_view_cmd, self.on_sky_view, 1, None)
        self.write_thermals_cmd = xp.createCommand("xp_gliding/debug/write_thermals",
                                                   "XP-Gliding: write the thermals around to a file, for checks")
        xp.registerCommandHandler(self.write_thermals_cmd, self.on_write_thermals, 1, None)
        # The instruments' switches are not menu items: the Instruments submenu chooses between them.
        self.instrument_cmds = (
            (xp.createCommand("xp_gliding/hud/toggle", "XP-Gliding: soaring HUD on/off"), "hud"),
            (xp.createCommand("xp_gliding/computer/toggle", "XP-Gliding: Flight Computer on/off"), "computer"),
            (xp.createCommand("xp_gliding/glide_computer/toggle", "XP-Gliding: Glide Computer on/off"), "glide"),
        )
        for cmd, name in self.instrument_cmds:
            xp.registerCommandHandler(cmd, self.on_instrument_toggle, 1, name)
        self.next_style_cmd = xp.createCommand("xp_gliding/clouds/style/next", "XP-Gliding: next cloud style")
        xp.registerCommandHandler(self.next_style_cmd, self.on_next_style, 1, None)
        self.maccready_cmds = (
            (xp.createCommand("xp_gliding/maccready/up", "XP-Gliding: MacCready up (0.5 m/s, about 1 kt)"), 1),
            (xp.createCommand("xp_gliding/maccready/down", "XP-Gliding: MacCready down (0.5 m/s, about 1 kt)"), -1),
        )
        for cmd, step in self.maccready_cmds:
            xp.registerCommandHandler(cmd, self.on_maccready, 1, step)
        self.build_menu()
        self.refresh_menu()

        self.loop = xp.createFlightLoop(self.flight_loop, xp.FlightLoop_Phase_BeforeFlightModel, None)
        # The rope's object, instances and probe are made before the flight model (the SDK warns
        # against making resources after it); the rope is moved after it, so that it is drawn
        # where the aircraft are this frame.
        self.tow_prepare_loop = xp.createFlightLoop(self.tow_prepare, xp.FlightLoop_Phase_BeforeFlightModel, None)
        self.tow_loop = xp.createFlightLoop(self.tow_flight_loop, xp.FlightLoop_Phase_AfterFlightModel, None)
        # The tug and the winch before the flight model, so that X-Plane's line pulls from where
        # the tug is this frame, at the winch's power for this frame.
        self.launch_loop = xp.createFlightLoop(self.launch_flight_loop, xp.FlightLoop_Phase_BeforeFlightModel, None)
        # Runs only while an adventure is on its way (`adventure_act`).
        self.adventure_loop = xp.createFlightLoop(self.adventure_flight_loop, xp.FlightLoop_Phase_BeforeFlightModel, None)
        return self.Name, self.Sig, self.Desc

    def build_menu(self):
        """The menu: what a pilot uses in flight at the top, the rest in a submenu per subject,
        then the aircraft, X-Plane's weather and the status line.

        Each item is found again by the menu and the index X-Plane gave it, for its tick and its
        greying: `switch_items`, `submenus`, `day_items`, `zi_item` and the single items. An item
        carries only its place in `choices`: a tuple made for the call did not come back intact in
        X-Plane (2026-11-07), and XPPython3's samples pass plain numbers or functions kept alive
        elsewhere."""
        switches = {attr: (cmd, label) for cmd, _, attr, label in self.commands}
        titled = {attr: (title, options) for title, attr, options in MENU_CHOICES}
        self.menus = []  # every menu made, the top one first, to destroy
        self.switch_items = []  # (menu, item, setting) of each switch
        self.submenus = []  # (menu, setting, ((item, value), ...)) of each set of choices
        self.choices = []
        self.day_items = []  # (menu, item) of the choices X-Plane's sky sets for itself, greyed out while it flies
        self.zi_item = None  # (menu, item) of the depth, greyed out while the weather sets it

        def submenu(parent, title, handler=None):
            item = xp.appendMenuItem(parent, title, None)
            menu = xp.createMenu(title, parent, item, handler, None)
            self.menus.append(menu)
            return item, menu

        def switch(menu, attr):
            cmd, label = switches[attr]
            self.switch_items.append((menu, xp.appendMenuItemWithCommand(menu, label, cmd), attr))

        def options(menu, attr, pairs):
            items = []
            for label, value in pairs:
                items.append((xp.appendMenuItem(menu, label, len(self.choices)), value))
                self.choices.append((attr, value))
            self.submenus.append((menu, attr, tuple(items)))
            return items

        def chooser(parent, attr):
            title, pairs = titled[attr]
            item, menu = submenu(parent, title, self.on_choice)
            options(menu, attr, pairs)
            return parent, item

        self.menu_item = xp.appendMenuItem(xp.findPluginsMenu(), "XP-Gliding", 0)
        top = self.menu = xp.createMenu("XP-Gliding", xp.findPluginsMenu(), self.menu_item, None, None)
        self.menus.append(top)
        switch(top, "enabled")  # item 0, whose name says when the plugin stopped on an error
        switch(top, "oxygen_enabled")  # at hand in flight, off at every new one (Juan Luis, 2026-12-12)
        switch(top, "markers_enabled")
        self.sky_view_item = xp.appendMenuItemWithCommand(top, SKY_VIEW_LABEL, self.sky_view_cmd)
        xp.appendMenuItemWithCommand(top, "Put me near a cloud", self.near_cloud_cmd)
        xp.appendMenuItemWithCommand(top, ADVENTURES_LABEL, self.adventure_cmds[0][0])
        xp.appendMenuSeparator(top)

        _, menu = submenu(top, HOTSPOTS_TITLE, self.on_choice)
        # The kind of flight: (xpsky_level, hotspots) together, since one excludes the other.
        options(menu, "flight", [(NORMAL_FLIGHT_LABEL, (0, ""))]
                + [(label, (k + 1, "")) for k, label in enumerate(XPSKY_LABELS)]
                + [(name, (0, name)) for name in self.hotspot_files])
        self.day_items.append(chooser(top, "day"))

        _, menu = submenu(top, THERMALS_TITLE)
        switch(menu, "thermals_enabled")
        for attr in ("sky", "wstar_ms", "zi_m"):
            self.day_items.append(chooser(menu, attr))
        self.zi_item = self.day_items[-1]
        chooser(menu, "seed")
        for attr in ("sun_enabled", "areas_enabled", "wind_enabled", "streets_enabled", "slopes_enabled"):
            switch(menu, attr)
        chooser(menu, "roll_gain")
        chooser(menu, "marker_ring")  # set once: out of the top since 2.8.2
        xp.appendMenuSeparator(menu)  # what changes the air or the base, off by default
        for attr in ("edge_enabled", "lean_enabled", "wind_at_clouds", "weather_base_enabled"):
            switch(menu, attr)

        # The mountain wave: its strength (None: no wave). The pilot's oxygen, which its heights need, is
        # in the top menu.
        _, menu = submenu(top, WAVE_TITLE, self.on_choice)
        options(menu, "wave_ms", titled["wave_ms"][1])
        xp.appendMenuSeparator(menu)
        switch(menu, "wave_weather")
        switch(menu, "wave_terrain")
        switch(menu, "wave_lens")
        xp.appendMenuSeparator(menu)
        self.wave_item = (menu, xp.appendMenuItem(menu, WAVE_NONE_LINE, None))  # what the wave is, greyed
        xp.enableMenuItem(menu, self.wave_item[1], 0)

        _, menu = submenu(top, CLOUDS_TITLE)
        switch(menu, "clouds_enabled")
        if self.styles:
            _, styles = submenu(menu, CLOUD_STYLE_TITLE, self.on_choice)
            options(styles, "cloud_style", [(style.label, style.key) for style in self.styles])

        _, menu = submenu(top, INSTRUMENT_TITLE, self.on_choice)
        for item, name in options(menu, "instrument", INSTRUMENTS):
            if name in COMPUTERS and not self.computer.available:
                xp.enableMenuItem(menu, item, 0)
        xp.appendMenuSeparator(menu)
        chooser(menu, "hud_units")
        chooser(menu, "speed_units")
        chooser(menu, "maccready_ms")
        self.audio_item = (menu, xp.appendMenuItemWithCommand(menu, AUDIO_LABEL, self.audio_cmd))

        _, menu = submenu(top, AEROTOW_TITLE)
        for attr in ("tow_route", "tow_release_m", "tow_wake_share"):
            chooser(menu, attr)
        switch(menu, "tow_rope_enabled")

        _, menu = submenu(top, WINCH_TITLE)
        switch(menu, "winch_driver_enabled")
        chooser(menu, "winch_cable_m")
        switch(menu, "winch_break_practice")

        xp.appendMenuSeparator(top)
        self.glider_item = xp.appendMenuItemWithCommand(top, "Treat this aircraft as a glider", self.glider_cmd)
        xp.appendMenuItemWithCommand(top, READ_SKY_LABEL, self.read_sky_cmd)
        xp.appendMenuSeparator(top)
        self.sky_items = tuple(xp.appendMenuItem(top, text, None) for text in SKY_LINES)
        for item in self.sky_items:
            xp.enableMenuItem(top, item, 0)
        self.status_item = xp.appendMenuItem(top, "Starting", None)
        xp.enableMenuItem(top, self.status_item, 0)

    def XPluginStop(self):
        self.radar.stop()
        xp.destroyFlightLoop(self.loop)
        xp.destroyFlightLoop(self.tow_prepare_loop)
        xp.destroyFlightLoop(self.tow_loop)
        xp.destroyFlightLoop(self.launch_loop)
        xp.destroyFlightLoop(self.adventure_loop)
        self.briefing.stop()
        for cmd, name in self.adventure_cmds:
            xp.unregisterCommandHandler(cmd, self.on_adventure, 1, name)
        self.tow.shutdown()
        self.launch_io.release()
        self.computer.stop()
        self.hud.stop()
        for cmd, name in self.instrument_cmds:
            xp.unregisterCommandHandler(cmd, self.on_instrument_toggle, 1, name)
        for cmd, handler, attr, _ in self.commands:
            xp.unregisterCommandHandler(cmd, handler, 1, attr)
        xp.unregisterCommandHandler(self.audio_cmd, self.on_audio_toggle, 1, None)
        xp.unregisterCommandHandler(self.glider_cmd, self.on_glider_toggle, 1, None)
        xp.unregisterCommandHandler(self.near_cloud_cmd, self.on_near_cloud, 1, None)
        xp.unregisterCommandHandler(self.read_sky_cmd, self.on_read_sky, 1, None)
        xp.unregisterCommandHandler(self.sky_view_cmd, self.on_sky_view, 1, None)
        xp.unregisterCommandHandler(self.write_thermals_cmd, self.on_write_thermals, 1, None)
        xp.unregisterCommandHandler(self.next_style_cmd, self.on_next_style, 1, None)
        for cmd, step in self.maccready_cmds:
            xp.unregisterCommandHandler(cmd, self.on_maccready, 1, step)
        for menu in reversed(self.menus):  # each submenu before the menu it is in
            xp.destroyMenu(menu)
        xp.removeMenuItem(xp.findPluginsMenu(), self.menu_item)
        for ref in self.datarefs:
            xp.unregisterDataAccessor(ref)

    def XPluginEnable(self):
        self.failed = False
        self.failures = 0
        xp.setMenuItemName(self.menu, 0, ENABLED_LABEL)
        self.load_aircraft()
        xp.scheduleFlightLoop(self.loop, -1, 1)
        self.tow_failed = False
        xp.scheduleFlightLoop(self.tow_prepare_loop, -1, 1)
        xp.scheduleFlightLoop(self.tow_loop, -1, 1)
        self.launch_failed = False
        xp.scheduleFlightLoop(self.launch_loop, -1, 1)
        self.use_cable_length()
        self.hud.enable()
        self.computer.enable()
        # X-Plane's first spoken line of a session holds the sim about 200 ms (12.4.4, measured
        # 2026-12-05); on tow X-Plane's rope then went slack and snapped back. A silent line here,
        # while X-Plane loads, takes that, so the tug's "release height" in flight does not; the
        # later lines cost about 20 ms.
        xp.speakString(" ")
        return 1

    def XPluginDisable(self):
        self.stop_radar()  # first: nothing after it can leave X-Plane sending
        xp.scheduleFlightLoop(self.adventure_loop, 0, 1)
        self.adventure_start.stop()
        self.briefing.close()
        xp.scheduleFlightLoop(self.loop, 0, 1)
        xp.scheduleFlightLoop(self.tow_prepare_loop, 0, 1)
        xp.scheduleFlightLoop(self.tow_loop, 0, 1)
        xp.scheduleFlightLoop(self.launch_loop, 0, 1)
        self.end_launches("the plugin is disabled")
        self.use_cable_length(on=False)
        self.tow.clear()
        self.sky_view.hide()
        self.guard.release()
        self.markers.shutdown()
        self.lens.shutdown()
        self.clouds.shutdown()
        self.computer.disable()
        self.hud.disable()
        self.oxygen.release()
        self.status.active = 0
        self.out.clear()

    def XPluginReceiveMessage(self, inFromWho, inMessage, inParam):
        new_flight = inMessage == xp.MSG_AIRPORT_LOADED or (inMessage == xp.MSG_PLANE_LOADED and inParam == 0)
        self.view_message(inMessage, inParam)
        own_move = inMessage == xp.MSG_AIRPORT_LOADED and self.placing and self.just_placed(time.monotonic())
        if new_flight and not own_move:
            try:  # first: the pilot's own settings are back before the new flight's sky is made
                self.adventure_start.new_flight()
            except Exception:
                print(f"{TAG} error ending an adventure, ignored:\n" + traceback.format_exc())
        if new_flight and not own_move:  # the glider put near a cloud is the same flight
            self.oxygen_off()
            self.forget_wave_terrain()
            self.computer.new_flight()
        if new_flight and not self.tow_failed:
            # A new flight, or the same one restarted near where a tow ended: no rope carried over.
            try:
                self.tow.new_flight()
            except Exception:
                self.tow_stopped("a new flight")
        if new_flight and not self.launch_failed:
            for step in (self.tug.new_flight, self.winch.new_flight, lambda: self.wake.restore("a new flight"),
                         self.use_cable_length):
                try:  # each on its own: one that fails does not keep the others from their new flight
                    step()
                except Exception:
                    self.launch_stopped("a new flight")
        if inMessage == xp.MSG_PLANE_LOADED and inParam == 0:
            if self.failed:
                self.restart("a new aircraft")
            else:
                self.load_aircraft()
        elif inMessage == xp.MSG_AIRPORT_LOADED and self.failed:
            self.restart("a new flight")
        elif inMessage == xp.MSG_AIRPORT_LOADED:
            # A new flight with the same aircraft sends this and not MSG_PLANE_LOADED (seen in
            # X-Plane 12.4.3, 2026-11-09): its weather may be another day's. Putting the glider
            # near a cloud sends it too, and keeps the sky: only the one message that move brings,
            # so that a real new flight soon after is still one.
            placed = self.placing and self.just_placed(time.monotonic())
            self.placing = False
            if placed:
                self.sky_view.refresh()
            else:
                self.forget_cloud_map()  # another flight's clouds, maybe elsewhere: read them again
                self.injector.weather.reset(time.monotonic())
                self.new_sky()
            self.guard.renew()  # maybe a new weather and its own thermal rate
            self.hud.reset_instruments()
            self.next_slow = 0.0

    def forget_wave_terrain(self):
        """A new flight may be elsewhere: the ground probed for the wave is forgotten and probed again."""
        self.wave_survey = None
        self.injector.terrain_wave.forget_terrain()
        self.injector.wave_handover.clear()
        self.wave_survey_status.left = 0

    def oxygen_off(self):
        """Oxygen off at the start of every flight, new or restarted, and X-Plane's own system back:
        the pilot turns it on when needed, from the menu or a button, wave or no wave. Forgetting it
        is part of the training, and X-Plane's hypoxia goes on while it is off (Juan Luis,
        2026-12-11). A pause keeps the pilot's choice: it sends no new flight."""
        try:
            self.oxygen.release()
            if self.settings.oxygen_enabled:
                self.apply_setting("oxygen_enabled", False)
                print(f"{TAG} oxygen_enabled = False (a new flight)")
                self.save()
        except Exception:
            print(f"{TAG} error turning the oxygen off for a new flight, ignored:\n" + traceback.format_exc())

    def view_message(self, message, param):
        """The view from above is given back when what it shows is gone: a new flight (not the
        plugin's own move near a cloud), a new or unloaded aircraft of the pilot's, or VR."""
        if not self.sky_view.on:
            return
        user = param == 0
        if ((message in (xp.MSG_PLANE_LOADED, xp.MSG_PLANE_UNLOADED) and user)
                or message == xp.MSG_ENTERED_VR
                or (message == xp.MSG_AIRPORT_LOADED and not (self.placing and self.just_placed(time.monotonic())))):
            self.sky_view.hide()
            self.refresh_menu()

    def make_tasks_folder(self):
        """The Flight Computer's CUP files go in Output/xp-gliding/tasks/, made at start if missing.
        A folder without a CUP file gets the example tasks that come with the plugin."""
        try:
            os.makedirs(self.tasks_folder, exist_ok=True)
        except OSError as exc:
            print(f"{TAG} could not make {self.tasks_folder}: {exc}")
            return
        copied, error = add_task_examples(self.tasks_folder, EXAMPLE_TASKS)
        if copied:
            print(f"{TAG} example tasks put in {self.tasks_folder}: {', '.join(copied)}")
        if error:
            print(f"{TAG} could not copy an example task: {error}")

    # --- hotspot flight -------------------------------------------------------

    def find_hotspot_files(self):
        """The hotspot files, once at start. The folder is made if it is missing, so that it is
        there to put a file in."""
        try:
            os.makedirs(self.hotspots_folder, exist_ok=True)
        except OSError as exc:
            print(f"{TAG} could not make {self.hotspots_folder}: {exc}")
        files = hotspot_files_in(self.hotspots_folder)
        print(f"{TAG} hotspot files: " + (", ".join(files) or "none") + f" (in {self.hotspots_folder})")
        return files

    def use_hotspots(self):
        """The kind of flight chosen in the settings: X-Plane's sky, a hotspot flight or a normal
        flight. From the next slow update, a new sky. X-Plane's sky reads the weather first."""
        name = self.settings.hotspots
        self.injector.hotspots, self.hotspot_note = None, ""
        self.injector.plan = None
        self.forget_cloud_map()
        self.injector.weather.reset(time.monotonic())  # X-Plane's sky reads it; the others may
        self.clouds.clear()  # another sky
        self.show_sky_lines()  # the plan of X-Plane's sky gone from them (Gemini's audit, 2026-12-03)
        if self.settings.xpsky_level:
            print(f"{TAG} X-Plane's sky, {XPSKY_LEVELS[self.settings.xpsky_level - 1]} difficulty")
            return
        if not name:
            print(f"{TAG} normal flight")
            return
        try:
            found = load_hotspots(os.path.join(self.hotspots_folder, name))
        except OSError as exc:
            self.hotspot_note = f"Normal flight: hotspot file {name} not found"
            print(f"{TAG} hotspot file {name} could not be read ({exc}); a normal flight")
            return
        self.injector.hotspots = found
        print(f"{TAG} hotspot flight: {len(found)} hotspots from {name}"
              + (f", {found.skipped} lines skipped" if found.skipped else ""))

    # --- cloud styles ---------------------------------------------------------

    def find_cloud_styles(self, own_folder):
        """The plugin's cloud styles and the pilot's, once at start. The pilot's folder is made
        if it is missing, so that it is there to put a style in."""
        try:
            os.makedirs(own_folder, exist_ok=True)
        except OSError as exc:
            print(f"{TAG} could not make {own_folder}: {exc}")
        styles, notes = find_styles(CLOUD_STYLES, own_folder)
        for note in notes:
            print(f"{TAG} cloud styles: {note}")
        print(f"{TAG} cloud styles: " + (", ".join(
            f"{s.key}{' (yours)' if s.own else ''}" for s in styles) or "none found"))
        style = style_named(styles, self.settings.cloud_style)
        if style is not None and style.key != self.settings.cloud_style:
            print(f"{TAG} cloud style {self.settings.cloud_style!r} not found; drawing {style.key}")
        return styles

    def use_cloud_style(self):
        """The style chosen in the settings, from the clouds' next update."""
        style = style_named(self.styles, self.settings.cloud_style)
        if style is not None and self.clouds.set_style(style.object_path):
            license = f", {style.license}" if style.license else ""
            by = f" by {style.author}" if style.author else ""
            print(f"{TAG} cloud style: {style.name}{by}{license} ({style.folder})")

    def on_next_style(self, commandRef, phase, refcon):
        """The style after the one chosen, back to the first after the last; saved as a menu choice."""
        if phase == xp.CommandBegin and self.styles:
            try:
                # From the one chosen, not the one drawn: one that failed is drawn as the standard
                # style, and the next after that would be the failed one again.
                keys = [style.key for style in self.styles]
                chosen = self.settings.cloud_style
                at = chosen if chosen in keys else self.chosen("cloud_style")
                key = keys[(keys.index(at) + 1) % len(keys)] if at in keys else keys[0]
                self.settings.cloud_style = key
                self.use_cloud_style()
                self.refresh_menu()
                self.save()
            except Exception:
                print(f"{TAG} error choosing the next cloud style, ignored:\n" + traceback.format_exc())
        return 1

    def on_maccready(self, commandRef, phase, refcon):
        """The MacCready setting a step up or down, kept within its limits and on the menu's steps;
        saved as a menu choice."""
        if phase == xp.CommandBegin:
            try:
                low, high = LIMITS["maccready_ms"]
                steps = round(self.settings.maccready_ms / MC_STEP_MS) + refcon
                self.settings.maccready_ms = min(max(steps * MC_STEP_MS, low), high)
                self.refresh_menu()
                self.save()
            except Exception:
                print(f"{TAG} error changing the MacCready setting, ignored:\n" + traceback.format_exc())
        return 1

    # --- aircraft -----------------------------------------------------------

    def load_aircraft(self):
        path = self.io.user_aircraft_path()
        geometry = read_acf_geometry(path) if path else None
        self.injector.set_geometry(geometry or DEFAULT_GEOMETRY)
        engines = self.io.engine_count()
        glider = self.io.is_glider()
        self.forget_cloud_map()  # X-Plane's clouds are another flight's
        self.new_sky()
        self.injector.weather.reset(time.monotonic())  # a new flight, maybe a new day
        self.guard.renew()  # and its weather's own thermal rate
        # At the main menu the "aircraft" is X-Plane's own folder: stay inert until
        # a real aircraft is loaded (a plane-loaded message follows).
        self.acf_path = path
        self.acf = os.path.basename(path) if path.lower().endswith(".acf") else ""
        self.native_glider = glider or engines == 0
        self.update_eligibility()
        print(f"{TAG} aircraft {path or '(none)'}: {engines} engines, "
              f"{'filed as a glider' if glider else 'not filed as a glider'}, "
              f"{'treated as a glider' if self.settings.treated_as_glider(self.acf) else 'not in also_gliders'}, "
              f"{'eligible' if self.eligible else 'not a glider, inactive'}; "
              f"{self.injector.geometry}")

    def new_sky(self):
        """A new flight, with this glider or another, starts from the sky as the field drew it: at the
        same place, day, hour and wind it is the same sky, wherever the last flight's wind had taken
        it. Kept with the same glider, two minutes in 8 kt put every thermal 345 m off (2026-12-23)."""
        self.clouds.clear()  # X-Plane may have dropped the particles
        self.injector.drift.reset()
        self.injector.forget_past()  # the drift's past is another sky's
        self.injector.reset_field()  # which ground each thermal was born over depends on that
        self.new_wind()

    def new_wind(self):
        """A new flight, place or time may have another wind: its lean at once, not eased in over
        a minute from the last flight's, and the markers drawn again with it. Paused, they would
        otherwise keep the last flight's lean until the pilot flies."""
        self.injector.new_wind()
        self.next_lean = 0.0
        self.markers.clear()
        self.markers.clear_wave()
        self.lens.clear()
        self.next_lens = 0.0

    def restart(self, why):
        """Start the flight loop again after an error, from a clean state, while restarts are left."""
        if not self.failed or self.failures > MAX_RESTARTS:
            return
        self.failed = False
        xp.setMenuItemName(self.menu, 0, ENABLED_LABEL)
        self.load_aircraft()
        xp.scheduleFlightLoop(self.loop, -1, 1)
        print(f"{TAG} flight loop started again after an error ({why})")

    def update_eligibility(self):
        """A glider is an aircraft filed as one, one with no engines, or one the pilot treats as a
        glider from the menu: a motor glider, which its author files as something else, since
        X-Plane would launch an aircraft filed as a glider by tow. The air rises for a motor glider
        with its engine running too, so the engine's state does not matter."""
        glider = self.native_glider or self.settings.treated_as_glider(self.acf)
        self.eligible = bool(self.acf) and (glider or not self.settings.gliders_only)
        self.hud.set_aircraft(self.acf_path, self.eligible)
        self.use_cable_length()  # X-Plane's own for an aircraft we leave alone
        self.refresh_menu()

    # --- commands and menu ----------------------------------------------------

    def on_toggle(self, commandRef, phase, attr):
        if phase == xp.CommandBegin:
            self.apply_setting(attr, not getattr(self.settings, attr))
            print(f"{TAG} {attr} = {getattr(self.settings, attr)}")
            self.save()
        return 1

    def apply_setting(self, attr, value, lent=False):
        """A setting from a switch's command or its dataref: within the menu's limits, and what
        changing it starts. Not saved here: a command saves. lent: a dataref's, so a script's: in
        use for now, and never saved in place of the pilot's (`Settings.lend`).

        Only a change starts anything, so a script writing the same value every frame does not
        start the weather's reading over and over."""
        old = getattr(self.settings, attr)
        (self.settings.lend if lent else self.settings.update)({attr: value})
        if getattr(self.settings, attr) == old:
            return
        if attr == "enabled" and self.settings.enabled:
            self.restart("Enabled ticked again")
        if attr == "enabled" and not self.settings.enabled:
            self.pause_sweep(time.monotonic())  # off at once; asked again when it is back on
        if attr == "thermals_enabled" and not self.settings.thermals_enabled:
            self.pause_sweep(time.monotonic())  # X-Plane's clouds are read only to place thermals
        if attr == "weather_base_enabled":
            self.injector.weather.reset(time.monotonic())
        if attr == "xpsky_level":
            self.use_hotspots()
        if attr in ("enabled", "winch_cable_m"):
            self.use_cable_length()
        self.wave_setting(attr)
        self.next_slow = 0.0  # a new sky, seed, strength or depth: in the slow path at once
        self.refresh_menu()

    def on_instrument_toggle(self, commandRef, phase, name):
        """An instrument's command (the HUD, the Flight Computer, the Glide Computer): on or off, and on
        turns the others off."""
        if phase == xp.CommandBegin:
            if instrument_on(self.settings, name):
                if name == "hud":
                    self.settings.hud_enabled = False
                else:
                    self.settings.computer_enabled = False
            elif name == "hud" or self.computer.available:
                choose_instrument(self.settings, name)
            print(f"{TAG} instrument: {instrument_of(self.settings)}")
            self.settings_changed()
        return 1

    def settings_changed(self):
        """Something chosen outside the menu (the Flight Computer's window, its close box): saved,
        and the menu's ticks follow."""
        self.refresh_menu()
        self.save()

    def on_audio_toggle(self, commandRef, phase, refcon):
        """X-Plane's own audio vario, on or off: the same switch as the AUDIO on the ASK 21's panel.
        It is X-Plane's, so the plugin does not save it; the menu's tick follows the panel."""
        if phase == xp.CommandBegin:
            on = self.io.te_audio()
            if on is not None:
                self.io.set_te_audio(not on)
                self.refresh_menu()
                print(f"{TAG} X-Plane's audio vario {'off' if on else 'on'}")
        return 1

    def on_glider_toggle(self, commandRef, phase, refcon):
        """Treat the user's aircraft as a glider, or no longer. Nothing to do with no aircraft, or
        with one that is a glider already."""
        if phase == xp.CommandBegin and self.acf and not self.native_glider:
            wanted = not self.settings.treated_as_glider(self.acf)
            self.settings.treat_as_glider(self.acf, wanted)
            self.update_eligibility()
            print(f"{TAG} {self.acf} {'treated as a glider' if wanted else 'no longer treated as a glider'}")
            self.save()
        return 1

    def on_near_cloud(self, commandRef, phase, refcon):
        """Put the glider in the air near a cloud. What went wrong is said on screen and logged;
        an exception would stop the plugin's effect in the next flight loop, so it is only logged."""
        if phase == xp.CommandBegin:
            try:
                why = self.put_near_cloud()
                if why:
                    print(f"{TAG} put near a cloud: {why}")
                    xp.speakString(f"XP-Gliding: {why}")
            except Exception:
                print(f"{TAG} error putting the glider near a cloud, ignored:\n" + traceback.format_exc())
        return 1

    def on_write_thermals(self, commandRef, phase, refcon):
        """The thermals alive within 15 km of the aircraft to Output/xp-gliding/thermals.json, each
        where it is over the ground now, its `thermal_key` and whether a cloud spot fired it, with
        its width and strength over Allen's (`stretch`, `gain`: a thermal with no cloud is weaker), and
        whether its cloud is drawn;
        and the cloud map's spots to xpsky-clouds.csv. For checks; logged if it fails."""
        if phase != xp.CommandBegin:
            return 1
        try:
            injector = self.injector
            field = injector.field
            if field is None:
                print(f"{TAG} write_thermals: no sky yet")
                return 1
            s = self.state
            e0, n0 = injector.frame.to_enu(*injector.drift.to_air(s.lat, s.lon))
            is_spot = self.spot_test(field) or (lambda th: False)
            found, drawn = [], {thermal_key(th) for th in self.clouds.planner.shown}
            for th, r in field.alive_within(e0, n0, s.sky_t_s, 15000.0):
                lat, lon = injector.drift.to_ground(*injector.frame.to_latlon(th.e, th.n))
                found.append({"lat": lat, "lon": lon, "key": thermal_key(th), "spot": is_spot(th), "cloud": thermal_key(th) in drawn,
                              "distance_m": r, "stretch": th.stretch, "gain": th.gain,
                              "birth_s": th.birth - s.sky_t_s, "death_s": th.death - s.sky_t_s,
                              "core_ms": field.lift_at(th.e, th.n, 0.5 * injector.zi_now_m, s.sky_t_s,
                                                       injector.wstar_ms, injector.field_zi_m)})
            path = os.path.join(self.output_folder, "thermals.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"lat": s.lat, "lon": s.lon, "sky_t_s": s.sky_t_s, "zi_m": injector.zi_m,
                           "spots": self.xpsky.spots, "thermals": found}, f)
            print(f"{TAG} write_thermals: {len(found)} thermals ({sum(t['spot'] for t in found)} from cloud spots) "
                  f"to {path}")
            if injector.spots is not None:
                self.write_cloud_map(injector.spots)
        except Exception:
            print(f"{TAG} write_thermals failed:\n" + traceback.format_exc())
        return 1

    def on_read_sky(self, commandRef, phase, refcon):
        """Read the pilot's weather for X-Plane's sky and say it back: in the menu's two last
        lines, the log, and a short spoken line. Only logged if it fails, as for a cloud."""
        if phase == xp.CommandBegin:
            try:
                self.read_sky()
            except Exception:
                print(f"{TAG} error reading X-Plane's weather, ignored:\n" + traceback.format_exc())
        return 1

    # --- adventures -----------------------------------------------------------

    def on_adventure(self, commandRef, phase, name):
        """The window opened or closed, or what its buttons do."""
        if phase == xp.CommandBegin:
            try:
                if name != "toggle":
                    self.adventure_act(name)
                elif self.briefing.visible:
                    self.briefing.close()
                else:
                    self.look_for_adventures()
                    self.show_adventure("card" if self.choose_flown() else None)
            except Exception:
                print(f"{TAG} error in an adventure's command, ignored:\n" + traceback.format_exc())
        return 1

    def stand_in(self):
        """A computer chosen under a newer X-Plane or XPPython3, and none here: the HUD stands in. Lent, so that what
        is saved meanwhile is still the computer."""
        if self.settings.computer_enabled and not self.computer.available:
            self.settings.lend({"computer_enabled": False, "hud_enabled": True})

    def find_adventures(self):
        """The plugin's adventures and then the pilot's, whose folders are made if they are missing."""
        for folder in (self.adventures_folder, self.import_folder):
            try:
                os.makedirs(folder, exist_ok=True)
            except OSError as exc:
                print(f"{TAG} could not make {folder}: {exc}")
        if self.adventure_start is None or self.adventure_start.stage != FLYING:
            # One installed meanwhile is seen as the window opens. Not in an adventure's flight: to look all over
            # Aircraft/ for one that is not there took 0.2 s with 3200 folders (2027-01-01).
            self.aircraft_found = {name: acf for name, acf in self.aircraft_found.items()
                                   if acf is not None and os.path.isfile(os.path.join(xp.getSystemPath(), *acf.split("/")))}
        own = find_adventures(self.adventures_folder)
        found = find_adventures(ADVENTURES) + own
        if found != self.adventures:
            print(f"{TAG} adventures: {len(found)}, {len(own)} of them in {self.adventures_folder}")
        self.adventures = found

    def look_for_adventures(self):
        """As the window opens: a folder put there meanwhile is seen without a restart. The card stays
        on its adventure, which may have another place in the list now."""
        chosen = self.adventures[self.briefing.chosen] if self.adventures else None
        self.find_adventures()
        self.briefing.chosen = self.adventures.index(chosen) if chosen in self.adventures else 0
        self.briefing.more = len(self.adventures) > 1

    def adventure_posters(self):
        """Every adventure for the window's first page."""
        return [poster(*self.adventure_card(n), folder, own=os.path.dirname(folder) == self.adventures_folder)
                for n, folder in enumerate(self.adventures)]

    def adventure_place(self, adventure):
        """An adventure's place in the list, or None."""
        folder = adventure.folder if adventure is not None else None
        return self.adventures.index(folder) if folder in self.adventures else None

    def choose_adventure(self, adventure):
        """The card chosen is this adventure's. False, and nothing changed, if it is no longer in the list."""
        place = self.adventure_place(adventure)
        if place is not None:
            self.briefing.chosen = place
        return place is not None

    def choose_flown(self):
        """Opened in flight, the window is for reading the card of the adventure being flown again (Juan Luis,
        2026-12-30), whichever was looked at last: it is chosen. False with none in the air or its folder gone, and
        when another was asked for and refused, whose card says why."""
        start = self.adventure_start
        return start.stage == FLYING and start.refused is None and self.choose_adventure(start.adventure)

    def adventure_card(self, n=None):
        """(the adventure or None, what keeps it from starting or ""), of the one chosen or of number n.
        Read each time, so that a file changed is seen without a restart. Nothing of the flight is touched."""
        try:
            if not self.adventures:
                raise AdventureError("there is none in the plugin's folder")
            adventure = read_adventure(self.adventures[self.briefing.chosen if n is None else n])
        except AdventureError as exc:
            return None, f"The adventure's file cannot be used: {exc}."
        except Exception:  # one not foreseen: this card says so, and the others are there as always
            print(f"{TAG} error reading an adventure, ignored:\n" + traceback.format_exc())
            return None, "The adventure's file cannot be used: an error, see XPPython3Log.txt."
        if not self.adventure_start.io.can_start():
            return adventure, "it needs X-Plane 12.4 and XPPython3 4.8.0 or later"
        look_for_aircraft(adventure, xp.getSystemPath(), self.aircraft_found)
        return adventure, missing(adventure, xp.getSystemPath()) or ""

    def show_adventure(self, view=None):
        """The window, on the adventure chosen, with the last try at it if there was one."""
        adventure, lacking = self.adventure_card()
        self.briefing.show(adventure, lacking, self.attempt, view)

    def adventure_act(self, action, n=None):
        """A button: only asks. The loading itself is done before the flight model."""
        if action in ("next", "open"):
            if self.adventures and not self.adventure_start.busy:
                wanted = self.briefing.chosen + 1 if n is None else n
                self.briefing.chosen = wanted % len(self.adventures)
                self.show_adventure("card")
            return
        if action == "imported":  # n: its folder
            self.find_adventures()
            self.briefing.chosen = self.adventures.index(n) if n in self.adventures else 0
            self.briefing.more = len(self.adventures) > 1
            self.show_adventure("card")
            return
        if action == "take_over":
            self.adventure_start.take_over()
            self.briefing.close_later()
            return
        # The one whose button it is, which may not be the last one looked at, and never another in its place.
        shown = self.briefing.shown
        if shown is not None and not self.choose_adventure(shown):
            adventure, lacking = shown, "its folder is no longer there"
        else:
            adventure, lacking = self.adventure_card()
            if shown is not None and adventure is not None and adventure.id != shown.id:
                # Its folder has another adventure now: that one's card first, and a click of its own.
                print(f"{TAG} adventure not started: its folder has {adventure.id} now, not {shown.id}")
                self.briefing.show(adventure, lacking, self.attempt, "card")
                return
        if adventure is None or lacking:
            print(f"{TAG} adventure not started: {lacking}")
            self.briefing.show(adventure, lacking, self.attempt, "card")
            return
        if self.adventure_start.ask(adventure, time.monotonic()):
            self.briefing.show(adventure, "", self.attempt)
            xp.scheduleFlightLoop(self.adventure_loop, -1, 1)

    def adventure_flight_loop(self, sinceLast, elapsedTime, counter, refCon):
        try:
            if self.adventure_start.step(time.monotonic()):
                return -1
            return ATTEMPT_PERIOD_S if self.follow_attempt() else 0
        except Exception:
            print(f"{TAG} error starting an adventure:\n" + traceback.format_exc())
            try:
                self.adventure_start.fail("an error, see XPPython3Log.txt")
            except Exception:
                print(f"{TAG} and giving the settings back failed too:\n" + traceback.format_exc())
            return 0

    def follow_attempt(self):
        """The try being flown looked at; False once there is none. Its window comes by itself when the
        flight has ended, landed or not: before that it would be in the pilot's way."""
        if self.computer.lent_task is None or self.attempt is None:
            return False
        seen, on_tow = self.adventure_start.io.look(), self.attempt.on_tow
        ended = seen is not None and self.attempt.look(*seen, self.computer.lent_progress())
        if self.attempt.on_tow and not on_tow:
            self.briefing.close_later()  # the wheel brake is off: the pilot has to see the tug
        if ended:
            print(f"{TAG} adventure {self.attempt.adventure.id}: {' '.join(self.attempt.lines)}")
            self.adventure_start.refused = None  # its result now, not what was refused on the way
            self.choose_adventure(self.attempt.adventure)
            self.briefing.show(self.attempt.adventure, "", self.attempt)
        self.computer.start_closed = not self.attempt.start_open
        return True

    def lend_adventure(self, adventure):
        """An adventure's settings and task in use, all at once; the pilot's own stay what is saved."""
        hotspots = self.settings.hotspots
        lent = adventure.settings()
        if not self.computer.available:
            lent.pop("computer_enabled", None)  # there is none to show
        # What only the adventure flown before this one had lent (a tow's, the computer) goes back first.
        for attr, value in self.settings.give_back([key for key in LENT_KEYS if key not in lent]).items():
            self.apply_setting(attr, value)
        for attr, value in lent.items():
            self.apply_setting(attr, value, lent=True)
        self.stand_in()
        if self.settings.hotspots != hotspots:
            self.use_hotspots()
        self.clouds.clear()  # the ones of the flight before are none of this one's
        if adventure.task is None:
            self.computer.take_task_back()  # of the adventure flown before this one
        else:
            self.attempt = self.briefing.attempt = Attempt(adventure)
            self.computer.lend_task(adventure.task)
            self.computer.start_closed, self.computer.start_after_tow = True, adventure.on_tow

    def take_adventure_back(self):
        """The pilot's own settings and task again, those an adventure had lent."""
        hotspots = self.settings.hotspots
        for attr, value in self.settings.give_back(LENT_KEYS).items():
            self.apply_setting(attr, value)
        self.stand_in()
        if self.settings.hotspots != hotspots:
            self.use_hotspots()
        self.computer.take_task_back()

    def wave_stands(self):
        """The wave of the flight begun now: its ground probed, and standing."""
        return self.wave_survey is None and self.wave_survey_status.left == 0 and self.injector.wave.active

    def cumulus_stand(self):
        """The thermals' clouds of the flight begun now, if it has any: all there to be seen."""
        return not self.settings.clouds_enabled or self.settings.blue_day or self.clouds.stands()

    def on_sky_view(self, commandRef, phase, refcon):
        """The view from above X-Plane's clouds, or back to the pilot's view."""
        if phase == xp.CommandBegin:
            try:
                if self.sky_view.on:
                    self.sky_view.hide(back_to_cockpit=True)
                else:
                    why = self.sky_view.show(bool(self.acf))
                    if why:
                        print(f"{TAG} view from above: {why}")
                        xp.speakString(f"XP-Gliding: view from above, {why}")
                    else:
                        print(f"{TAG} view from above: {self.sky_view.alt_m:.0f} m MSL")
                        self.next_overview = 0.0  # its thermals at the next frame
                self.refresh_menu()
            except Exception:
                print(f"{TAG} error in the view from above, ignored:\n" + traceback.format_exc())
        return 1

    def read_sky(self):
        """The command: the pilot's weather read and said back, with a short spoken line."""
        day = self.read_day()
        if self.settings.xpsky_level:
            issues, fits = day.issues(), "it fits"
        else:
            issues, fits = day.normal_issues(), "it fits a normal flight"
        said = fits if not issues else f"{len(issues)} thing{'s' if len(issues) > 1 else ''} to change, see the menu"
        xp.speakString(f"XP-Gliding: weather read, {said}")

    def read_day(self):
        """The pilot's weather read now (`engine/xpsky.Day`), published, logged and written in the
        menu's two lines above the status line: what was read, and what fits or is to change."""
        # The pilot's thermal rate: X-Plane's own setting, which the guard holds at 0 under our
        # thermals after saving it; a value set a moment ago, before the guard's next look, too.
        rate = self.guard.rate()
        weather = Weather(self.io.ground_m(), self.io.cloud_layers(), self.io.air_layers(),
                          self.io.wind_layers(), self.io.sky_layers()[2], rate)
        day = Day(weather)
        issues = day.issues()
        r = self.xpsky
        r.reads += 1
        r.base_agl_m = -1.0 if day.base_agl_m is None else day.base_agl_m
        r.cover = 0.0 if day.blue else day.cumulus.cover
        r.thermal_rate_ms = day.thermal_rate_ms or 0.0
        r.issues = len(issues)
        r.text = day.describe()
        r.brief = day.brief()
        if self.settings.xpsky_level:
            r.check = ("Fits X-Plane's sky as it starts" if not issues
                       else "To change: " + "; ".join(issues))
        else:
            # A normal flight draws its own clouds: what X-Plane's sky would ask, such as a cumulus
            # layer, is not to be set here (a pilot set one on reading it, forum 2026-12-13).
            normal = day.normal_issues()
            r.check = ("Fits a normal flight" if not normal
                       else "For a normal flight: " + "; ".join(normal))
            if not issues:
                r.check += "; or fly it in X-Plane's sky, which it fits"
        print(f"{TAG} X-Plane's weather: {r.text}")
        print(f"{TAG} X-Plane's weather: {r.check}")
        self.show_sky_lines()
        return day

    def show_sky_lines(self):
        if self.sky_items is None:
            return  # the menu is not made yet
        r = self.xpsky
        line = r.check
        if self.injector.plan is not None and r.plan_brief and not r.issues:
            line = r.plan_brief
            if self.injector.spots is not None:
                line += f"; {r.cells} cells of cloud"
        for item, text in zip(self.sky_items, (r.brief, line)):
            xp.setMenuItemName(self.menu, item, menu_text(text))

    def just_placed(self, now):
        """Was the glider put near a cloud a moment ago? Then the sky, and the weather it was made
        from, stay: X-Plane takes the move as a new flight (seen in X-Plane 12.4.3, 2026-11-11),
        and a new reading of the weather's base, a metre off, made a new sky with no clouds."""
        return self.placed_at is not None and now - self.placed_at < PLACED_GRACE_S

    def why_no_cloud(self, s, catalog):
        """What to tell the pilot when no cloud is worth flying to. In the morning the daily cycle
        is blue, so say from when there will be clouds, in the sim's local time. In rain there are
        no thermals, so no cumulus."""
        if self.injector.rain > RAIN_OFF:
            return "it is raining here: no thermals and no clouds"
        cycle = catalog.cycle
        if cycle is not None:
            when = clouds_from(cycle, s.lat, s.lon, s.sky_t_s)
            t = s.sky_t_s
            if when is None:
                return "no clouds today any more"
            if when > t:
                local = (s.t_local_s + (when - t)) % 86400.0
                return (f"no clouds yet, the morning is blue: the first form at about "
                        f"{int(local // 3600):02d}:{int(local % 3600 // 60):02d} local time, try a few minutes after")
        return "no cloud within reach"

    def put_near_cloud(self):
        """Place the glider (`engine/airstart.py`). None if done, else why not, for the pilot."""
        st = self.settings
        if not (st.enabled and self.eligible and st.thermals_enabled and not self.failed):
            return "no thermals now, see the menu's last line"
        if st.xpsky_level:
            return "in X-Plane's sky the clouds are X-Plane's, and their places are not known yet"
        if st.blue_day:
            return "a blue day has no clouds; choose another day"
        if not st.clouds_enabled:
            return "tick Cumulus clouds first"
        catalog, heights, frame = self.clouds.catalog, self.clouds.heights, self.injector.frame
        s = self.state
        if (catalog is None or not catalog.started or heights.level_m is None or frame is None
                or getattr(s, "sky_t_s", None) is None):
            return "the clouds are still forming, try again in a few seconds"
        drift, t = self.injector.drift, s.sky_t_s
        e, n = frame.to_enu(*drift.to_air(s.lat, s.lon))
        th, r = pick_cloud(self.clouds.thermals(), e, n, t, self.clouds.planner.params)
        if th is None:
            return self.why_no_cloud(s, catalog)
        pe, pn, heading = place_near(th.e, th.n, e, n, s.psi_deg)
        lat, lon = drift.to_ground(*frame.to_latlon(pe, pn))
        ground_m = self.clouds.sky.ground_m(lat, lon)
        if ground_m is None:
            ground_m = s.msl_m - s.agl_m
        base_m = heights.base_m(th, t, drift)
        msl_m = start_height_m(ground_m, base_m)
        # Before the call: X-Plane sends its new flight's message from inside it (2026-11-11).
        self.placed_at = time.monotonic()
        self.placing = True
        self.injector.moved_to(lat, lon, t)
        self.io.place_user(lat, lon, msl_m, heading, SPEED_MS)
        self.hud.reset_instruments()
        self.next_slow = 0.0
        print(f"{TAG} put near a cloud {r / 1000.0:.1f} km away: at {lat:.5f}, {lon:.5f}, "
              f"{msl_m:.0f} m MSL ({msl_m - ground_m:.0f} m above the ground, base {base_m:.0f} m), "
              f"heading {heading:.0f}")
        return None

    def on_choice(self, menuRef, itemRef):
        """A value chosen in a submenu. A new sky or seed gives a new field in the slow path,
        and the clouds and markers follow it. The clouds' base comes from zi when each is
        created, so a new zi starts them over, once its field is in use.

        An exception here would stay pending and surface in the next flight loop, which would
        stop the plugin's effect, so a failed choice is only written to the log."""
        if itemRef is None:  # an item that opens a submenu (Units, in the Instruments submenu)
            return
        try:
            attr, value = self.choices[itemRef]
            if attr == "instrument":
                if value in COMPUTERS and not self.computer.available:
                    return
                choose_instrument(self.settings, value)
                print(f"{TAG} instrument: {value}")
            elif attr == "day":
                label, values = DAYS[value]
                self.settings.update(values)
                print(f"{TAG} day: {label} ({', '.join(f'{k} = {v}' for k, v in values.items())})")
                if self.settings.weather_base_enabled:
                    # The day's zi is overridden: say so, or a day feels like another (2026-11-12).
                    print(f"{TAG} day: {DAY_WEATHER_NOTE}")
                    xp.speakString(f"XP-Gliding: {DAY_WEATHER_NOTE}")
            elif attr != "flight":
                self.settings.update({attr: value})
                print(f"{TAG} {attr} = {getattr(self.settings, attr)}")
            if attr == "flight":
                level, name = value
                self.settings.update({"xpsky_level": level, "hotspots": name})
                print(f"{TAG} kind of flight: xpsky_level = {level}, hotspots = {name!r}")
                self.use_hotspots()
            if attr == "cloud_style":
                self.use_cloud_style()
            if attr == "winch_cable_m":
                self.use_cable_length()
            self.wave_setting(attr)
            self.next_slow = 0.0
            self.refresh_menu()
            self.save()
        except Exception:
            print(f"{TAG} error in a menu choice, ignored:\n" + traceback.format_exc())

    def wave_setting(self, attr):
        """A wave or oxygen setting changed: worked out in the next frame, not after up to
        LEAN_PERIOD_S, and what is off said or given back at once, paused too (Gemini's audit,
        2026-12-11)."""
        if attr in ("wave_lens", "wave_terrain", "wave_weather", "xpsky_level", "flight", "enabled") or (
                attr == "wave_ms" and self.settings.wave_ms <= 0.0):
            self.lens.clear()
            self.next_lens = 0.0
        if attr not in ("wave_ms", "wave_weather", "wave_terrain", "oxygen_enabled"):
            return
        self.next_lean = 0.0
        if attr == "wave_terrain":
            self.markers.clear_wave()  # the other wave's marks
        if attr == "oxygen_enabled" and not self.settings.oxygen_enabled:
            self.oxygen.release()
        if attr == "wave_ms" and self.settings.wave_ms <= 0.0:
            self.injector.clear_wave()
            self.markers.clear_wave()
            self.tell_wave()

    def save(self):
        failed = save_settings(self.settings, self.config_path)
        if failed:
            print(f"{TAG} {failed}")

    def status_line(self):
        """The menu's last line: what the plugin is doing, and why there are no thermals when
        there are none. Plain ASCII: a menu may not draw other characters."""
        st = self.settings
        if self.failed:
            return "Stopped by an error, see XPPython3Log.txt"
        if not st.enabled:
            return "Off: Enabled is unticked"
        if not self.acf:
            return "Waiting for an aircraft"
        if not self.eligible:
            return "Inactive: this aircraft has engines and is not treated as a glider"
        if not st.thermals_enabled:
            if st.wave_ms > 0.0:
                return "No thermals: Thermals is unticked; the wave is on"
            return "No thermals: Thermals is unticked"
        injector = self.injector
        if injector.field is None:
            return "Starting"
        zi, zi_now = injector.zi_m, injector.zi_now_m
        alive = injector.nearest.alive
        hotspot = injector.hotspots is not None
        if alive == 0:
            if st.sun_enabled and injector.sun_elevation_deg < SUN_MIN_DEG:
                return f"No thermals: the sun is under {SUN_MIN_DEG:.0f} degrees"
            if hotspot:
                return "Hotspot flight: no hotspot working within reach"
            return self.hotspot_note or "No thermals within reach"
        if self.hotspot_note:
            return self.hotspot_note
        what = "Hotspot flight" if hotspot else "Active"
        if injector.plan is not None:
            what = f"X-Plane's sky, {injector.plan.level}"
        if round(zi_now) < round(zi):
            return f"{what}: {alive} thermals within reach, zi {zi_now:.0f} m, {zi:.0f} m by mid-afternoon"
        return f"{what}: {alive} thermals within reach, zi {zi:.0f} m"

    def survey_wave_ground(self, st):
        """A few of the wave's ground probes this frame (`WaveSurvey`); when the plan is all probed, the
        wave over the terrain takes it. Dropped when the wave over the terrain is turned off."""
        if st.wave_ms <= 0.0 or not st.wave_terrain:
            self.wave_survey = None
            self.wave_survey_status.left = 0
            return
        status, survey = self.wave_survey_status, self.wave_survey
        t0 = time.perf_counter()
        done = survey.step(self.clouds.sky.ground_m, WAVE_PROBES_PER_FRAME)
        if done:
            self.injector.terrain_wave.set_terrain(survey.plan, survey.strips)
            self.wave_survey = None
            status.done += 1
        status.us = (time.perf_counter() - t0) * 1e6
        status.us_max = max(status.us_max, status.us)
        status.left = 0 if done else survey.left
        if done:
            wave = self.injector.terrain_wave
            print(f"{TAG} wave over the terrain: plan {survey.plan.plan_id} probed toward "
                  f"{survey.plan.bearing_deg:.0f} deg, crest {wave.crest_msl_m:.0f} m, reference "
                  f"{wave.ref_msl_m:.0f} m, {wave.strip_count} strips")
            self.tell_wave()

    def tell_wave(self):
        """What the wave is, in the Mountain wave submenu's last line and the log, when it changes."""
        st, wave = self.settings, self.injector.wave
        if st.wave_ms <= 0.0:
            text = WAVE_NONE_LINE
        elif not wave.wind_read:
            text = "Wave: no wind read yet"
        else:
            text = f"Wave: {wave.describe()}"
        if text == self.wave_text:
            return
        self.wave_text = text
        if st.wave_ms > 0.0:
            print(f"{TAG} {wave.ridge.name}: {text}")
        if self.wave_item is not None:
            menu, item = self.wave_item
            xp.setMenuItemName(menu, item, text[:MENU_TEXT_MAX])

    def update_status(self):
        if self.status_item is None:
            return
        text = self.status_line()
        if text != self.status_text:
            self.status_text = text
            xp.setMenuItemName(self.menu, self.status_item, text)

    def chosen(self, attr):
        """What a submenu shows as chosen: a setting, the place in DAYS of the day the settings
        make (None, no tick, when they make none), or the cloud style drawn."""
        if attr == "day":
            return day_index(self.settings)
        if attr == "instrument":
            return instrument_of(self.settings)
        if attr == "flight":
            st = self.settings
            return (st.xpsky_level, "") if st.xpsky_level else (0, st.hotspots)
        if attr == "cloud_style":  # the style drawn, which is the standard one if the chosen one failed
            return next((s.key for s in self.styles if s.object_path == self.clouds.object_path), None)
        return getattr(self.settings, attr)

    def refresh_menu(self):
        """The menu's ticks and greyed-out items. Called once a second too, since a dataref can
        change a setting, so the SDK is only called when what the menu shows has changed."""
        self.update_status()
        self.sky_view.sync_mark()
        st = self.settings
        state = (tuple(getattr(st, attr) for _, _, attr, _ in self.commands),
                 tuple(self.chosen(attr) for _, attr, _ in self.submenus),
                 self.acf, self.native_glider, st.treated_as_glider(self.acf), self.sky_view.on,
                 st.weather_base_enabled, self.io.te_audio())
        if state == self._menu_state:
            return
        self._menu_state = state
        for menu, item, attr in self.switch_items:
            check = xp.Menu_Checked if getattr(self.settings, attr) else xp.Menu_Unchecked
            xp.checkMenuItem(menu, item, check)
        for menu, attr, items in self.submenus:
            current = self.chosen(attr)
            for item, value in items:
                xp.checkMenuItem(menu, item, xp.Menu_Checked if value == current else xp.Menu_Unchecked)
        xp.checkMenuItem(self.menu, self.sky_view_item, xp.Menu_Checked if self.sky_view.on else xp.Menu_Unchecked)
        audio = state[-1]
        menu, item = self.audio_item
        xp.checkMenuItem(menu, item, xp.Menu_Checked if audio else xp.Menu_Unchecked)
        xp.enableMenuItem(menu, item, int(audio is not None))
        # Checked for any glider; only an aircraft with engines that is not filed as a glider can change it.
        glider = self.native_glider or self.settings.treated_as_glider(self.acf)
        xp.checkMenuItem(self.menu, self.glider_item, xp.Menu_Checked if glider else xp.Menu_Unchecked)
        xp.enableMenuItem(self.menu, self.glider_item, int(bool(self.acf) and not self.native_glider))
        xpsky = bool(self.settings.xpsky_level)
        for menu, item in self.day_items:
            weather_zi = (menu, item) == self.zi_item and self.settings.weather_base_enabled
            xp.enableMenuItem(menu, item, int(not xpsky and not weather_zi))

    def read_xpsky(self, s, now):
        """X-Plane's sky: the day from the pilot's weather, and the sky laid out in it at the level
        chosen. The base, the cumulus layer's or on a blue day Espy's, goes through the same
        readings as the weather's base of the other mode (`core.WeatherBase`): a second reading
        later, for real weather that arrives late, and a new sky only for a base that moved."""
        injector = self.injector
        weather = injector.weather
        if weather.reads == 0:
            # A first reading (a new flight, a jump, the pilot's change acted on) reads whatever
            # change there was, and takes the fingerprint `weather_changed` compares with. Not the
            # second, 90 s later: one the pilot made just before it was taken as the weather read,
            # while X-Plane still had the old one at the aircraft, and never acted on (ChatGPT's
            # audit, 2026-12-03). A second in the middle of X-Plane moving its weather to the
            # pilot's leaves that waiting.
            self.sky_change = None
            self.cumulus_turn = None
            self.sky_key = self.io.weather_key()
            self.next_sky_key = now + WEATHER_KEY_PERIOD_S
        day = self.read_day()
        plan = SkyPlan(day, XPSKY_LEVELS[self.settings.xpsky_level - 1])
        ground_m = s.msl_m - s.agl_m
        if plan.base_msl_m is not None:
            weather.read_layer(ground_m, plan.base_msl_m, now)
        else:
            weather.read(ground_m, *self.io.air_layers(), now)
        injector.plan = plan
        if day.blue:
            self.forget_cloud_map()  # no cumulus: nothing to put thermals under
        elif self.settings.thermals_enabled:
            self.start_sweep(s, now, reading=True)  # each reading asks for X-Plane's clouds again
        else:
            # No thermals to place under them (a wave flight): this reading's sweep waits until
            # Thermals is ticked again (`want_sweep`). A RADR sweep costs a quarter of a core for 12 s
            # and placing a map's thermals hundreds of cloud queries (Astra's review of 2.9).
            self.pause_sweep(now)
            self.map_build = None  # the last weather's, as a sweep asked now would drop it
            self.next_sweep_s, self.sweep_reading = now, True
        self.xpsky.core_ms = None  # the plan's until the new sky's is measured
        self.next_core = 0.0
        self.describe_plan()
        print(f"{TAG} X-Plane's sky: {self.xpsky.plan} (reading {weather.reads})")
        self.show_sky_lines()

    def describe_plan(self):
        """The plan of X-Plane's sky in use, in the menu's line and its dataref's long text."""
        injector, r = self.injector, self.xpsky
        plan = injector.plan
        if plan is None:
            return
        day, base = plan.day, injector.weather.base_m
        # Said only when X-Plane's base is outside what the engine flies: a reading a few metres
        # off the base kept (the ground under the glider changes) is not news (seen 2026-12-02).
        held = (base is not None and day.base_agl_m is not None
                and not BASE_MIN_M <= day.base_agl_m <= BASE_MAX_M)
        r.plan = plan.describe(base, injector.zi_m, r.core_ms)
        r.plan_brief = plan.brief(base, injector.zi_m, day.base_agl_m if held else None, r.core_ms)
        if held:
            r.plan += f" (X-Plane's base {day.base_agl_m:.0f} m: the thermals fly {base_limits_note()})"
        if injector.spots is not None:
            r.plan += f"; under {injector.spots.cells} cells of X-Plane's clouds"

    def measure_core(self, s, now):
        """Every `CORE_PERIOD_S` in X-Plane's sky: the core a pilot meets under its clouds now
        (`overview.typical_core`), in the plan's lines when it changed by 0.1 m/s."""
        injector = self.injector
        field = injector.field
        if now < self.next_core or field is None or injector.plan is None or injector.building:
            return
        self.next_core = now + CORE_PERIOD_S
        top_m = field.config.sky.cloud_base_zzi * injector.zi_now_m
        core = sky_overview.typical_core(field, injector.frame, injector.drift, s.lat, s.lon, top_m,
                                         s.sky_t_s, injector.wstar_ms, injector.field_zi_m, self.spot_test(field))
        core = None if core is None else round(core, 1)
        if core != self.xpsky.core_ms:
            self.xpsky.core_ms = core
            self.describe_plan()
            self.show_sky_lines()
            print(f"{TAG} X-Plane's sky: {self.xpsky.plan_brief}")

    def follow_rate(self):
        """Once a slow update in X-Plane's sky: the pilot's thermal rate as the guard holds it now,
        in the plan. A rate set in the weather window in flight changes nothing else in X-Plane's
        weather, so no new sky follows it; the strength is worked out from the plan every frame
        (`Injector.wstar_ms`), so the thermals take it at once (ChatGPT's audit, 2026-12-03: the
        plan kept the rate of its reading)."""
        plan, guard = self.injector.plan, self.guard
        if plan is None or not guard.engaged:
            return
        rate = guard.saved if guard.saved > 0.0 else None
        if rate == plan.rate_ms:
            return
        plan.rate_ms = plan.day.thermal_rate_ms = rate
        r = self.xpsky
        r.thermal_rate_ms = rate or 0.0
        r.text = plan.day.describe()
        r.brief = plan.day.brief()
        self.describe_plan()
        print(f"{TAG} X-Plane's sky: the pilot's thermal rate is now "
              f"{'not set' if rate is None else f'{rate:.2f} m/s'}: {r.plan}")
        self.show_sky_lines()

    # --- X-Plane's cloud map (X-Plane's sky, stage 4) ------------------------------
    #
    # A RADR sweep (`radar.py`) at each reading of the weather under a cumulus layer, the points kept
    # in a box 200 km wide around the aircraft as they come. A sweep that does not cover most of its
    # box gives no map: the one in use stays, and another is asked for later, waiting longer each time.
    # Another is asked for as the aircraft nears its map's edge, and after one stopped because the
    # plugin was off. A new map is made from its sweep a part a frame, then has its first thermals'
    # places asked of X-Plane, a few a frame, while the sky in use flies on; then its sky is loaded
    # a little a frame too (`Injector.build`) and put in use whole. The map
    # in use has the places of the thermals it will load soon asked the same way. A new flight, or
    # a jump, forgets it; the plugin's own move near a cloud keeps it.

    def start_sweep(self, s, now, reading=False):
        """Ask X-Plane for its cloud map around the aircraft: the points in a box around it.
        `reading`: asked by a reading of the weather, whose map is taken even with no cloud."""
        self.next_sweep_s = None
        self.last_sweep_s = now
        self.sweep_reading = reading
        self.sweep_box = map_box(s.lat, s.lon)
        self.sweep_drift = AirDrift()  # the map's frame: where the clouds are as it is swept (`carry_clouds`)
        # A map being made from the last sweep is dropped: this one is newer, and the frame the old
        # one drifted in is no longer carried; if this sweep failed, the old one was put in use
        # where its clouds had stopped drifting (Gemini's audit, 2026-12-03).
        self.map_build = None
        print(f"{TAG} X-Plane's cloud map: asked of X-Plane at {self.radar.endpoint}")
        # It settles once it holds the share of its box a map needs (`take_cloud_map`), not before.
        self.radar.start(now, keep=in_box(self.sweep_box),
                         settle_points=CLOUD_MAP_COVER_MIN * box_points(self.sweep_box))

    def stop_radar(self):
        """X-Plane told to stop sending, whatever else fails (an error, the plugin stopping)."""
        try:
            self.radar.stop()
        except Exception:
            print(f"{TAG} error stopping X-Plane's cloud map:\n" + traceback.format_exc())

    def pause_sweep(self, now):
        """A sweep under way stopped while the plugin is off or inactive; asked again when back."""
        if self.radar.busy:
            self.stop_radar()
            self.next_sweep_s = now

    def forget_cloud_map(self):
        """No cloud map: a sweep under way stopped, the spots gone (a new sky follows)."""
        self.stop_radar()
        self.injector.spots = None
        self.pending_map = None
        self.map_build = None
        self.next_sweep_s = None
        self.last_sweep_s = None
        self.sweep_drift = None
        self.sweep_failures = 0
        self.ahead_keys = set()
        self.xpsky.spots = 0

    def sweep_failed(self, now, why):
        """A sweep that gave no map: the map in use stays (said), another asked for later."""
        self.sweep_failures += 1
        wait = min(SWEEP_RETRY_S * 2 ** (self.sweep_failures - 1), SWEEP_RETRY_MAX_S)
        self.next_sweep_s = now + wait
        kept = "the map in use stays" if self.injector.spots is not None else "no map yet"
        print(f"{TAG} X-Plane's cloud map: {why}; {kept}, asked again in {wait:.0f} s")

    def want_sweep(self, s, now):
        """Once a slow update in X-Plane's sky under cumulus: a sweep again after one failed or was
        stopped, or as the aircraft nears its map's edge (`CLOUD_MAP_REFRESH_M` from its middle)."""
        plan = self.injector.plan
        if self.radar.busy or self.map_build is not None or plan is None or plan.base_msl_m is None:
            # Not while a sweep's map is being made either: the map that counts is still the old
            # one, so 50 km from it a sweep was asked every second, and at 10 fps a build that took
            # longer was dropped each time and no new map came (Gemini's audit, 2026-12-03).
            return
        if self.next_sweep_s is not None:
            if now >= self.next_sweep_s:
                self.start_sweep(s, now, reading=self.sweep_reading)  # a reading's sweep again is its
            return
        m = self.pending_map or self.injector.spots
        if m is not None and m.box is not None and box_distance_m(m.box, (s.lat, s.lon)) > CLOUD_MAP_REFRESH_M:
            print(f"{TAG} X-Plane's cloud map: {CLOUD_MAP_REFRESH_M / 1000:.0f} km from its middle, read again")
            self.start_sweep(s, now)
        elif (m is not None and self.last_sweep_s is not None
              and now - self.last_sweep_s >= SWEEP_IN_WIND_S and math.hypot(*self.cloud_wind) >= SWEEP_WIND_MIN_MS):
            print(f"{TAG} X-Plane's cloud map: the clouds drift at {math.hypot(*self.cloud_wind):.1f} m/s "
                  f"and change, read again")
            self.start_sweep(s, now)

    def take_cloud_map(self, now):
        """A RADR sweep has ended: its cloud spots for X-Plane's sky, if it is still that sky and
        the sweep covers its box. Its map is made over the next frames (`build_cloud_map`)."""
        radar, injector, r = self.radar, self.injector, self.xpsky
        plan = injector.plan
        if plan is None or plan.base_msl_m is None:
            return
        if radar.result is None:
            self.sweep_failed(now, "no map from this sweep")
            return
        box = self.sweep_box
        cover = len(radar.result) / box_points(box)
        if cover < CLOUD_MAP_COVER_MIN:
            self.sweep_failed(now, f"{radar.why}, {cover:.0%} of its box, too little")
            return
        self.sweep_failures = 0
        io = self.io
        # Asked in X-Plane's cumulus layer as it is now at the aircraft, not as the sky's reading
        # left it: real weather updating itself moves the layer, the sky's base stays (on purpose),
        # and a sweep asked 600 m under a risen layer found no cloud at all, so no thermals
        # (ChatGPT's review, 2026-12-03). The reading's layer if there is none now.
        layer = cumulus_layer(io.cloud_layers())
        probe_m = probe_height_m(layer or plan.day.cumulus)
        self.map_build = MapBuild(radar.result, LEVEL_SPOTS.get(plan.level, LEVEL_SPOTS["medium"]),
                                  cloud_at=lambda lat, lon: io.cloud_at(lat, lon, probe_m), probe_m=probe_m,
                                  box=box, drift=self.sweep_drift)
        self.map_note = f"{radar.why}, {cover:.0%} of its box"
        if layer is None:
            self.map_note += "; no cumulus layer at the aircraft now, asked in the reading's"
        r.map_sweeps += 1
        r.map_points = len(radar.result)
        r.map_us = 0.0

    def build_cloud_map(self, now):
        """Every frame while a sweep's map is being made, a part of it; once made, kept as the map
        waiting for its thermals' places (`resolve_cloud_map`), unless it holds the same clouds as
        the one in use. A new flight or another kind of flight drops it (`forget_cloud_map`).
        True in the frame it is made."""
        t0 = time.perf_counter()
        r = self.xpsky
        found = self.map_build.step(MAP_BUILD_BUDGET_S)
        if found is not None:
            self.map_build = None
            self.use_built_map(found, now)
        r.map_us = max(r.map_us, (time.perf_counter() - t0) * 1e6)
        return found is not None

    def use_built_map(self, found, now):
        """A map just made: waiting for its thermals' places, or dropped as the same clouds, or as
        no cloud at all from a sweep no reading asked for while the map in use has some."""
        injector, plan = self.injector, self.injector.plan
        if plan is None:
            return
        old = self.pending_map or injector.spots
        if not self.sweep_reading and not len(found) and old is not None and len(old):
            # An empty map puts no thermal anywhere under it. From a sweep near the map's edge or in
            # wind it is more likely asked at the wrong height than a sky gone clear: the map in use
            # stays and another sweep is asked later, as after a failed one (ChatGPT's review,
            # 2026-12-03). A reading's empty map is taken: the weather was just read.
            self.sweep_failed(now, f"{self.map_note}; no cloud at {found.probe_m:.0f} m MSL "
                                   f"where the map in use has {len(old)} cloud spots")
            return
        if old is not None and same_spots(old, found):
            # The same clouds: the sky stays, with no new load.
            print(f"{TAG} X-Plane's cloud map: {self.map_note}; the same clouds as before "
                  f"({found.cells} cells against {old.cells}), the sky stays")
            return
        found.adopt(injector.spots)
        found.adopt(self.pending_map)
        self.pending_map = found
        field = injector.field
        if injector.spots is not None:
            # After an earlier map only the births from now on are this one's (`use_cloud_map`):
            # those before were asked of X-Plane and dropped, half of them in wind (Gemini's
            # audit, 2026-12-03).
            found.t_from = self.state.sky_t_s
        if field is not None and len(found):
            st, c = self.state, field.config
            lat, lon = injector.drift.to_air(st.lat, st.lon)
            found.queue(c, hotspot_keys(found, c, c.range_m, st.sky_t_s, lat, lon, injector.drift.to_ground_at,
                                        SPOT_KEY), st.lat, st.lon)
        print(f"{TAG} X-Plane's cloud map: {self.map_note}; {found.cells} cells with cloud "
              f"hold {len(found)} cloud spots (level {plan.level}), probed {found.probe_m:.0f} m MSL; "
              f"{found.queued} thermals' places to ask first")

    def resolve_cloud_map(self):
        """Every frame, a few of X-Plane's cloud at a point: the places of a new map's thermals, then
        it is used (a new sky in the next slow update); the map in use's ahead of time."""
        pending, spots = self.pending_map, self.injector.spots
        m = pending if pending is not None and pending.queued else spots
        if m is not None and m.queued:
            self.xpsky.probe_calls += m.resolve(PROBES_PER_FRAME)
        if pending is not None and not pending.queued:
            self.pending_map = None
            self.use_cloud_map(pending)

    def use_cloud_map(self, found):
        """A map whose first thermals' places are known: in use. One with no cloud too: X-Plane
        draws none there, so neither do the field's carriers."""
        injector, r = self.injector, self.xpsky
        # After an earlier map, the births from now on: those before are the earlier map's, and
        # its thermals alive go on (`ThermalField.inherit`). The first map makes them all.
        found.t_from = None if injector.spots is None else self.state.sky_t_s
        injector.spots = found
        self.ahead_keys = set()
        r.spots = len(found)
        r.cells = found.cells
        self.next_core = 0.0  # the core under these clouds, at the next slow update
        self.describe_plan()
        print(f"{TAG} X-Plane's cloud map in use: {found.cells} cells, {len(found)} cloud spots")
        self.show_sky_lines()
        self.next_slow = 0.0  # its sky at once

    def carry_clouds(self, s):
        """Every frame: the cloud maps' frames drift with X-Plane's clouds (`cloud_wind`), the map in
        use, the one waiting and the one being swept, whether or not the wind carries the thermals."""
        e, n = self.cloud_wind
        for drift in (self.sweep_drift, None if self.injector.spots is None else self.injector.spots.drift,
                      None if self.pending_map is None else self.pending_map.drift):
            if drift is not None:
                drift.advance(e, n, s.lat, s.sky_t_s)  # twice in a frame moves it once

    def ask_ahead(self, s):
        """Once a slow update: queue the places of the thermals the map in use will load soon, half
        a slot ahead and a little beyond the field's range, so loading them seldom asks. Those of
        now too: a time's keys are its slot's and the one before's, so in a slot's second half the
        time half a slot ahead has lost the slot before, whose thermals still live (Gemini's audit,
        2026-12-02)."""
        spots, field = self.injector.spots, self.injector.field
        if spots is None or field is None or field.spots is not spots:
            return
        c = field.config
        lat, lon = self.injector.drift.to_air(s.lat, s.lon)
        reach, to_ground = c.range_m + PROBE_AHEAD_M, self.injector.drift.to_ground_at
        keys = (hotspot_keys(spots, c, reach, s.sky_t_s, lat, lon, to_ground, SPOT_KEY)
                | hotspot_keys(spots, c, reach, s.sky_t_s + 0.5 * c.slot_s, lat, lon, to_ground, SPOT_KEY))
        new = keys - self.ahead_keys
        if new:
            spots.queue(c, new, s.lat, s.lon)
        self.ahead_keys = keys
        self.xpsky.probe_calls_loading = spots.calls_loading

    def spot_test(self, field):
        """Whether a thermal of the field was fired by a cloud spot of X-Plane's cloud map, as a
        test on the thermal; None without spots."""
        ids = {id(t) for key, ts in field._tiles.items() if key[0] == SPOT_KEY or key == INHERIT_KEY for t in ts}
        return (lambda th: id(th) in ids) if ids else None

    def update_overview(self, s, thermals, waves, wave_ms):
        """The thermals on the view from above, chosen again (`engine/overview.py`), halfway up the
        layer, and drawn on a plane where their clouds are: in X-Plane's sky under cumulus, at
        X-Plane's cloud base, which stays at its height over any ground (a plane that rose with the
        ground under the glider moved the marks against the clouds on the screen: ChatGPT's audit,
        2026-12-03); else at the field's top over the glider's ground. Each thermal is read halfway up
        its own layer, not over the glider's ground (Gemini's audit, 2026-12-03). With the wave's band
        marks on (waves), those too, at the glider's height; with no thermals, on a plane there."""
        injector = self.injector
        field = injector.field
        view = self.sky_view.overview
        t0 = time.perf_counter()
        marks, plane_m, range_m = [], s.msl_m, None
        if thermals:
            ground_m = s.msl_m - s.agl_m
            top_m = field.config.sky.cloud_base_zzi * injector.zi_now_m
            marks = sky_overview.choose(field, injector.frame, injector.drift, s.lat, s.lon, top_m,
                                        s.sky_t_s, injector.wstar_ms, self.sky_zi_m, self.spot_test(field))
            base_m = None if injector.plan is None else injector.plan.base_msl_m
            plane_m = ground_m + top_m if base_m is None else base_m
            range_m = field.config.range_m
        bands = (sky_overview.wave_bands(injector.wave, s.lat, s.lon, s.msl_m, wave_ms, injector.wave_handover)
                 if waves else [])
        view.set_marks(marks, LocalFrame(s.lat, s.lon), plane_m, range_m, bands)
        view.choose_us = (time.perf_counter() - t0) * 1e6
        view.show()

    def write_cloud_map(self, found):
        """The spots of the map in use in Output/xp-gliding/xpsky-clouds.csv, for checks and tools."""
        path = os.path.join(self.output_folder, "xpsky-clouds.csv")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("latitude,longitude,base_m,share,duty\n")
                for h, share in zip(found.hotspots, found.shares):
                    f.write(f"{h.lat:.5f},{h.lon:.5f},{h.alt_m:.0f},{share:.3f},{h.p:.2f}\n")
        except OSError as exc:
            print(f"{TAG} could not write {path}: {exc}")

    def cumulus_turned(self, now):
        """At a look of `weather_changed` that found no change of the pilot's: has a cumulus layer
        come to the aircraft on a blue plan, or gone from it under cumulus, at every look for
        `CUMULUS_TURN_S`? Real weather updates itself and differs from place to place, and its
        changes are followed, not acted on (`real_weather_drift`), so a blue sky stayed blue all
        flight under cumulus that came after its readings, and no cloud map was asked for
        (ChatGPT's review, 2026-12-05). Then the weather is read again, a new sky, as the pilot's
        change makes one; the guard's rate is not touched, it is the same weather. A look whose
        layers have a problem tells nothing, so the wait starts again after it: past 30 s of bad
        looks, the first good one acted at once (ChatGPT's review, 2026-12-05). True in the update
        it is acted on."""
        plan = self.injector.plan
        if plan is None:
            self.cumulus_turn = None
            return False
        problems = []
        layers = cloud_layers(self.io.cloud_layers(), problems)[0]
        if problems:
            self.cumulus_turn = None
            return False
        cumulus = any(layer.is_cumulus for layer in layers)
        if cumulus != plan.day.blue:
            self.cumulus_turn = None  # as the plan has it
            return False
        if self.cumulus_turn is None:
            self.cumulus_turn = now
            return False
        if now - self.cumulus_turn < CUMULUS_TURN_S:
            return False
        print(f"{TAG} X-Plane's sky: a cumulus layer {'came to' if cumulus else 'left'} the aircraft "
              f"{now - self.cumulus_turn:.0f} s ago without a change of the pilot's; read again, a new sky")
        self.cumulus_turn = None
        self.forget_cloud_map()  # a map of clouds that left, or none
        self.injector.weather.reset(now)  # read now
        self.sky_key = None  # until it is read
        self.next_slow = 0.0
        return True

    def weather_changed(self, now):
        """Once a slow update in X-Plane's sky, every `WEATHER_KEY_PERIOD_S`: has the pilot changed
        X-Plane's weather since the sky was read from it (its fingerprint, `XPlaneIO.weather_key`)?
        Then it is read again and makes a new sky, as a new flight does: the cloud map forgotten,
        the base read again (Juan Luis, 2026-12-02: "Yes, build it"). Not at once: X-Plane moves
        the weather at the aircraft to the new setting over about a minute (12.4.4, measured
        2026-12-02), and a reading then took the old weather's clouds. So once the clouds at the
        aircraft are the pilot's setting (`clouds_reached`), at the earliest at the look after the
        one that saw the change, or after `WEATHER_SETTLE_MAX_S`; the old sky flies on meanwhile,
        under X-Plane's clouds as they change. A second change before then waits from its own
        start, as the guard's rate does. Without a change the base stays after its two readings,
        on purpose. Real weather changing by itself (X-Plane's own updates, the source real before
        and after) is not the pilot's change: followed, not acted on; turning real weather on or
        off is. True in the update it is acted on."""
        if self.sky_key is None or now < self.next_sky_key:
            return False
        self.next_sky_key = now + WEATHER_KEY_PERIOD_S
        key = self.io.weather_key()
        old, self.sky_key = self.sky_key, key
        changed = key != old and not real_weather_drift(old, key)
        if self.sky_change is None or changed:
            if not changed:
                return self.cumulus_turned(now)
            self.cumulus_turn = None  # the pilot's change is acted on instead
            again = "" if self.sky_change is None else " again"
            print(f"{TAG} X-Plane's sky: the pilot changed X-Plane's weather{again} (source "
                  f"{old[0] if old else '?'} to {key[0]}); read again once it reaches the aircraft")
            self.sky_change = now  # the guard sees the change itself, for its rate
            return False
        since = self.sky_change
        reached = clouds_reached(self.io.cloud_layers(), self.io.cloud_layers_set())
        if not reached and now - since < WEATHER_SETTLE_MAX_S:
            return False  # still on its way to the new setting
        how = "reached the aircraft" if reached else "not yet at the aircraft"
        print(f"{TAG} X-Plane's sky: X-Plane's weather {how} after {now - since:.0f} s; "
              f"read again, a new sky")
        self.forget_cloud_map()  # its clouds are another weather's
        self.injector.weather.reset(now)  # read now, not kept from the old weather
        self.guard.weather_settled()  # its own thermal rate, 0 if it brought none
        self.new_wind()
        self.sky_key = None  # until it is read
        self.next_slow = 0.0  # read at the next frame, so the old weather's depth goes at once
        return True

    def read_weather(self, s, now):
        """The cloud base from X-Plane's weather, over the ground under the aircraft. A new base
        gives a new sky in the slow update that follows."""
        if self.settings.xpsky_level:
            self.read_xpsky(s, now)
            return
        weather = self.injector.weather
        if weather.read(s.msl_m - s.agl_m, *self.io.air_layers(), now):
            print(f"{TAG} cloud base from X-Plane's weather: {weather.base_m:.0f} m above the ground, "
                  f"zi {self.injector.zi_m:.0f} m (reading {weather.reads})")
        elif weather.base_m is None:
            print(f"{TAG} X-Plane's weather has no temperatures and dew points yet; zi stays "
                  f"{self.settings.zi_m:.0f} m (reading {weather.reads})")

    # --- per frame -------------------------------------------------------------

    def flight_loop(self, sinceLast, elapsedTime, counter, refCon):
        try:
            return self.step()
        except Exception:
            # Never leave a half-working force behind, and never log every frame. X-Plane is told
            # to stop sending first, whatever fails after.
            self.stop_radar()
            self.failed = True
            self.failures += 1
            again = ("it starts again with a new flight or aircraft, or by unticking and ticking Enabled"
                     if self.failures <= MAX_RESTARTS else "it starts again only when the plugin is re-enabled")
            print(f"{TAG} error in the flight loop; plugin effect stopped, {again}:\n"
                  + traceback.format_exc())
            xp.setMenuItemName(self.menu, 0, FAILED_LABEL)
            self.update_status()
            self.status.active = 0
            self.out.clear()
            self.guard.release()
            self.oxygen.release()
            self.markers.clear()
            self.markers.clear_wave()
            self.lens.clear()
            self.clouds.clear()
            return 0

    def tow_prepare(self, sinceLast, elapsedTime, counter, refCon):
        """Before the flight model: what the rope needs made (`TowRope.prepare`)."""
        if self.tow_failed:
            return 0
        try:
            self.tow.prepare(self.settings.enabled and self.settings.tow_rope_enabled)
            return -1
        except Exception:
            self.tow_stopped("making what it needs")
            return 0

    def tow_flight_loop(self, sinceLast, elapsedTime, counter, refCon):
        """Our tow rope, every frame. Apart from the thermals: an error in one stops only that one.
        An error here gives X-Plane's line back and stops the rope until the plugin is re-enabled."""
        if self.tow_failed:
            return 0
        try:
            self.tow.update(self.sim_dt(sinceLast), self.settings.enabled and self.settings.tow_rope_enabled)
            return -1
        except Exception:
            self.tow_stopped("moving it")
            return 0

    def launch_flight_loop(self, sinceLast, elapsedTime, counter, refCon):
        """Our tug pilot and winch driver, every frame before the flight model. Apart from the rest:
        an error here gives the tug and the winch back to X-Plane until the plugin is re-enabled."""
        if self.launch_failed:
            return 0
        if self.launch_io.missing:
            self.launch_failed = True
            print(f"{TAG} this X-Plane lacks {', '.join(self.launch_io.missing)}: X-Plane flies its tug and "
                  f"runs its winch")
            self.use_cable_length()
            return 0
        if self.launch_io.winch_missing and not self.winch_missing_said:
            self.winch_missing_said = True
            print(f"{TAG} this X-Plane lacks {', '.join(self.launch_io.winch_missing)}: X-Plane runs its winch")
        try:
            st = self.settings
            # Off, or an aircraft that is not a glider: nothing read, once nothing is ours.
            active = st.enabled and self.eligible
            if not active and not self.launches_ours():
                return -1
            self.launch_io.prepare()
            r = self.launch_io.read()
            sinceLast = self.sim_dt(sinceLast)
            self.tug.update(sinceLast, r, st.tow_route, st.tow_release_m, enabled=active)
            self.wake.update(sinceLast, r, st.tow_wake_share, enabled=active and not self.launch_io.wake_missing)
            self.winch.update(sinceLast, r, enabled=active and st.winch_driver_enabled
                              and not self.launch_io.winch_missing, practice=st.winch_break_practice)
            return -1
        except Exception:
            self.launch_stopped("flying the tug or driving the winch")
            return 0

    def sim_dt(self, since_last):
        """The simulated seconds X-Plane moves the flight by in this frame, for the tug, the winch, the
        wake and the rope. A flight loop is given the wall's, which part from them at 2x (the tug flew at
        half its speed for the glider, 2026-12-09) and at every hitch: X-Plane moves the flight 0.05 s a
        frame at most, and what a long frame leaves over in the frames after it (measured in X-Plane
        12.4.4, 2026-12-30, at 1x and 2x). Moved by the wall's and a rate measured over a second, the
        tug ran ahead of the glider at a hitch and then fell behind it, 8 m at once, and the rope went
        slack and whipped taut (Juan Luis, Schanis, 2026-12-30)."""
        step = self.io.frame_step()
        return step if math.isfinite(step) else since_last

    def launch_stopped(self, where):
        self.launch_failed = True
        print(f"{TAG} error in the tug pilot or winch driver ({where}); X-Plane flies its tug and runs its "
              f"winch until the plugin is re-enabled:\n" + traceback.format_exc())
        self.end_launches("an error")
        self.use_cable_length()  # X-Plane's own back with the rest

    def end_launches(self, why):
        """The tug, the winch and the wake back to X-Plane, each on its own: one that fails does not
        keep the others from going back."""
        for what, back in (("the tug", self.tug.give_back), ("the winch", self.winch.stop),
                           ("the wake", self.wake.restore)):
            try:
                back(why)
            except Exception:
                print(f"{TAG} and giving {what} back failed too:\n" + traceback.format_exc())

    def launches_ours(self):
        """The tug, the winch or the wake is ours now."""
        return (self.tug.pilot is not None or self.tug.owned or self.winch.driver is not None
                or self.wake.saved is not None)

    def say(self, text):
        """Tell the pilot: on screen and spoken, as X-Plane does, and in the log."""
        print(f"{TAG} {text}")
        xp.speakString(text)

    def use_cable_length(self, on=True):
        """The menu's winch cable, written for X-Plane to read when a winch launch starts. X-Plane's
        own is read before ours is first written and put back when the menu says X-Plane's own, the
        plugin is turned off or disabled, the aircraft is not one of ours or the launches stopped on
        an error; while it is X-Plane's, nothing is written, so a length set in X-Plane stays. A
        length too short to be seen as a winch launch (`config.json`) is not used, and the log says so."""
        if self.launch_io.winch_missing:
            return
        try:
            st = self.settings
            length = st.winch_cable_m if on and st.enabled and self.eligible and not self.launch_failed else 0.0
            if 0.0 < length < CABLE_MIN_M and not self.short_cable_said:
                self.short_cable_said = True
                print(f"{TAG} a winch cable of {length:.0f} m is too short to be seen as a winch launch "
                      f"(under {CABLE_MIN_M:.0f} m): X-Plane's own is used")
            if length >= CABLE_MIN_M:
                if self.native_cable_m is None:
                    self.native_cable_m = self.launch_io.cable_length()
                self.launch_io.set_cable_length(length)
            elif self.native_cable_m is not None:
                self.launch_io.set_cable_length(self.native_cable_m)
                self.native_cable_m = None
        except Exception:
            print(f"{TAG} the winch cable's length could not be set, ignored:\n" + traceback.format_exc())

    def tow_stopped(self, where):
        """An error in the tow rope: X-Plane's line back, the rope stopped until re-enabled."""
        self.tow_failed = True
        print(f"{TAG} error in the tow rope ({where}); X-Plane's line is back until the plugin is re-enabled:\n"
              + traceback.format_exc())
        try:
            self.tow.clear()
        except Exception:
            print(f"{TAG} and clearing the tow rope failed too:\n" + traceback.format_exc())

    def step(self):
        t0 = time.perf_counter()  # the whole frame's work, X-Plane's cloud map's too
        st = self.settings
        now = time.monotonic()
        active = st.enabled and self.eligible
        # X-Plane's cloud map is only for placing thermals: with Thermals unticked none of its work
        # goes on (a sweep, its map, its thermals' places), and it picks up where it was when ticked.
        clouds_read = active and st.thermals_enabled
        made = False  # a map made this frame: its first places are asked from the next on
        if self.radar.busy:
            if not clouds_read:
                self.pause_sweep(now)  # off, not a glider or no thermals: asked again when back
            elif self.radar.poll(now):
                self.take_cloud_map(now)
        elif clouds_read and self.map_build is not None:
            made = self.build_cloud_map(now)
        if clouds_read and not made and (self.pending_map is not None or self.injector.spots is not None):
            self.resolve_cloud_map()
        self.guard.want(active and st.thermals_enabled, now)
        markers = active and st.thermals_enabled and st.markers_enabled
        if not markers and self.markers.shown:
            self.markers.clear()
        # The wave's bands are marked with the markers on, whether or not our thermals are.
        wave_marks = active and st.markers_enabled and st.wave_ms > 0.0 and self.injector.wave.active
        if not wave_marks and self.markers.bands:
            self.markers.clear_wave()
        # Independent of the thermal and marker switches. Leave X-Plane's sky alone.
        lens = active and st.wave_lens and not st.xpsky_level and st.wave_ms > 0.0
        if self.lens.lenses and not (lens and self.injector.wave.active and self.injector.wave.trapped):
            self.lens.clear()
        # The thermals and the wave's band marks on the view from above.
        thermals_seen = markers and self.injector.field is not None
        overview = (thermals_seen or wave_marks) and self.sky_view.on
        if not overview and self.sky_view.overview.marks is not None:
            self.sky_view.overview.hide()
            self.next_overview = 0.0  # drawn at once when back
        # X-Plane's sky draws none of ours: the clouds are X-Plane's.
        clouds = active and st.thermals_enabled and st.clouds_enabled and not st.blue_day and not st.xpsky_level
        if not clouds and self.clouds.holding:
            self.clouds.clear()
        if not active:
            self.oxygen.release()  # X-Plane's own oxygen system back: off, or not a glider
        if not active or self.io.frozen():
            self.status.active = 0
            self.clouds.rest()
            self.lens.rest()
            self.out.clear()
            self.timed(t0)
            return -1
        s = self.io.read_state(self.state)
        if not self.injector.readings_ok(s):
            self.clouds.rest()  # or the cloud being fed is fed on until the next good frame
            self.lens.rest()
            self.out.clear()
            self.timed(t0)
            return -1
        self.injector.carry(s)
        self.carry_clouds(s)
        # A new plan's or a new air's wave eased in over the frames the sim runs (a long gap, a pause,
        # counts as 0.1 s).
        self.injector.advance_wave(min(0.1, max(0.0, now - self.last_run)))
        self.last_run = now
        if now >= self.next_lean:
            self.next_lean = now + LEAN_PERIOD_S
            if st.oxygen_enabled:
                self.oxygen.hold(s.msl_m)
            else:
                self.oxygen.release()
            in_xpsky = self.injector.plan is not None
            streets = self.injector.streets_on
            layers = (self.io.wind_layers() if st.lean_enabled or st.wind_at_clouds or in_xpsky or st.wave_ms > 0.0
                      or streets else None)
            if layers is None:
                self.injector.clear_wave()
            else:
                air = self.io.air_layers() if st.wave_ms > 0.0 and st.wave_weather else None
                plan = self.injector.wave_update(*layers, air, (s.lat, s.lon, s.msl_m - s.agl_m))
                if plan is not None and self.wave_survey is None:
                    self.wave_survey = WaveSurvey(plan)
                    self.wave_survey_status.left = plan.probes()
            self.tell_wave()
            if streets:
                self.injector.read_streets_wind(*layers)
                self.injector.streets_update(s)
            else:
                self.injector.wind_msl = None  # read again before the streets need it
            if in_xpsky:
                self.cloud_wind = cloud_drift(*wind_layers(*layers, s.msl_m - s.agl_m))
            else:
                self.cloud_wind = (0.0, 0.0)
            if st.wind_at_clouds:
                self.injector.sky_wind_update(s, *layers, s.msl_m,
                                              self.clouds.heights.level_at(self.injector.depth_share))
            if st.lean_enabled:
                self.injector.lean_update(s, *layers, s.msl_m)
            else:
                self.injector.lean.reset()
        if now >= self.next_slow:
            self.next_slow = now + SLOW_PERIOD_S
            self.next_markers = now + 0.5 * SLOW_PERIOD_S
            self.next_clouds = now + CLOUDS_PERIOD_S
            # A jump (the map, the clock) is seen before the sky is kept loaded: the cloud map of
            # before is forgotten first, not loaded and asked of X-Plane at the new place or time
            # (Gemini's audit, 2026-12-02). The weather's base stays for this update, so the new
            # sky keeps its depth until its weather is read, at the next one, as before.
            jumped = self.injector.will_jump(s) and not self.just_placed(now)
            if jumped:
                self.forget_cloud_map()  # a reload makes other clouds (E2): read them again
                self.wave_survey, self.wave_survey_status.left = None, 0  # the last place's
                self.new_wind()  # before the new sky is made, which takes its wind just below
            elif (st.weather_base_enabled or st.xpsky_level) and self.injector.weather.due(now):
                self.read_weather(s, now)
            if self.injector.streets_on and (jumped or self.injector.wind_msl is None):
                # A new place's wind, not the last one's, or the first of all.
                self.injector.read_streets_wind(*self.io.wind_layers())
            t_slow = time.perf_counter()
            self.injector.slow_update(s, self.io.sky_layers())
            self.status.slow_us_max = max(self.status.slow_us_max, (time.perf_counter() - t_slow) * 1e6)
            if jumped:
                self.injector.weather.reset(now)  # a new place or time: read its weather
                self.hud.reset_instruments()  # and the vario's average starts over
            elif st.xpsky_level and not self.weather_changed(now):
                self.follow_rate()
                if st.thermals_enabled:
                    self.measure_core(s, now)
                    self.want_sweep(s, now)
                    self.ask_ahead(s)
            zi = self.injector.field_zi_m  # the new one once its sky is in use: the clouds go with theirs
            if zi != self.sky_zi_m:
                if self.sky_zi_m is not None:
                    self.clouds.clear()
                self.sky_zi_m = zi
            missed = self.injector.ground.given_up
            if missed > self.ground_missed:
                print(f"{TAG} sunny slopes: {missed} points of the ground here did not answer, taken as flat")
            self.ground_missed = missed
            self.hud.zi_m = self.injector.zi_now_m
            self.hud.sky_name = self.injector.sky_name
            self.hud.set_top(self.clouds.status.nearest_base_m,
                             self.clouds.heights.level_at(self.injector.depth_share))
            self.refresh_menu()
        elif self.injector.ground_due(now):
            self.injector.read_ground(SLOPE_POINTS_PER_FRAME)
        elif self.injector.building:
            if self.injector.build(BUILD_BUDGET_S):
                self.next_slow = 0.0  # loaded: in use at the next frame
        elif clouds and now >= self.next_clouds and self.injector.field is not None:
            self.next_clouds = now + CLOUDS_PERIOD_S
            self.clouds.update(self.injector.field, self.injector.frame, s, s.msl_m, self.sky_zi_m, now,
                               self.injector.drift, self.injector.shade.share)
            if self.clouds.hurry:
                self.next_clouds = now
        elif markers and now >= self.next_markers and self.injector.field is not None:
            self.next_markers = now + SLOW_PERIOD_S
            self.markers.set_ring_height(st.marker_ring)
            self.markers.update(self.injector.field, self.injector.frame, s, s.msl_m,
                                self.io.local_position(), self.injector.wstar_ms, self.sky_zi_m, now,
                                self.injector.drift, self.injector.lean_e_m, self.injector.lean_n_m)
        elif self.wave_survey is not None:
            self.survey_wave_ground(st)
        elif wave_marks and now >= self.next_wave_marks:
            self.next_wave_marks = now + SLOW_PERIOD_S
            self.markers.set_ring_height(st.marker_ring)
            self.markers.update_wave(self.injector.wave, st.wave_ms, s, s.msl_m, self.injector.wave_handover)
        elif lens and now >= self.next_lens:
            self.next_lens = now + SLOW_PERIOD_S
            self.lens.update(self.injector.wave, self.injector.wave_handover, s, st.wave_ms, s.sky_t_s)
        elif overview and now >= self.next_overview:
            self.next_overview = now + sky_overview.PERIOD_S
            self.update_overview(s, thermals_seen, wave_marks, st.wave_ms)
        elif self.injector.loading_ahead:
            # The next 30 minutes' thermals, the streets' margin and the floors far away, before they
            # are due: last, in the frames that what the pilot sees leaves free.
            self.injector.load_ahead(BUILD_BUDGET_S)
        if clouds:
            self.clouds.feed(s.sky_t_s, self.injector.drift)
        if lens:
            self.lens.feed(s.sky_t_s)
        self.injector.step(s, self.out)
        self.io.apply(self.out)
        self.status.active = 1
        self.timed(t0, smooth=True)
        return -1

    def timed(self, t0, smooth=False):
        """A frame's time: the slowest's, and the smoothed of the frames that fly."""
        us = (time.perf_counter() - t0) * 1e6
        if smooth:
            self.status.frame_us += 0.02 * (us - self.status.frame_us)
        if us > self.status.frame_us_max:
            self.status.frame_us_max = us
