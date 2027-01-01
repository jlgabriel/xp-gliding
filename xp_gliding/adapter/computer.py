"""The Flight Computer and the Glide Computer: a browser window showing a local page, the other
instrument beside the HUD.

Both computers are this one window and page, in two layouts (`computer_layout`): the Flight
Computer's strip, MAP, FLIGHT and TASK; or the Glide Computer's three screens, GLIDE, INFO and
THERMAL, with the functions of Condor 3's flight computer drawn our own way. What follows says
"Flight Computer" for both.

The window's content is X-Plane 12.4.4's browser (CEF, SDK 440, through XPPython3 4.8.0): one page
from `xp_gliding/web/` covers it, and Python owns the data. The page asks for it through two
functions, registered before the page is loaded as the SDK requires:

  xplane.xpg_setup()     what the page needs once: the map's tiles and their attribution
  xplane.xpg_state()     the state snapshot (`nav/snapshot.py`), JSON; the page polls it at the
                         rate the snapshot gives (`poll_hz`, 5 by default)
  xplane.xpg_track({epoch, from})
                         the track's points the page does not have yet (`nav/track.py`); the page
                         asks when the snapshot's `track_n` or `track_epoch` say there are some
  xplane.xpg_tasks()     the task files in the tasks folder (CUP files and PLN soaring tasks,
                         `nav/taskfiles.py`) and the tasks in each, for the picker;
                         made again by the next tick after the page asks with "list_tasks", and
                         the snapshot's `tasks_rev` says when it is ready
  xplane.xpg_task()      the task loaded, whole (`nav/task.py`), asked when `task_rev` changes
  xplane.xpg_do({cmd})   an action: "release_keys" (after every click on the page, see below),
                         "set" a view or a screen, "target" (delta +1 or -1: browse the Glide
                         Computer's target), "log" a line from the page; for tasks "list_tasks",
                         "load_task" (a file's name among those listed, never a path, the task's
                         number in it and its key as listed), "clear_task", "next_point",
                         "prev_point", all done by the next tick; a load also makes the list
                         again, so the page sees the file as it now is

Both callbacks return a string built beforehand or queue the work for the next tick, so the page
costs Python next to nothing. The page never reads the simulator and computes nothing that matters.

Its own flight loop runs at the HUD's 10 Hz, also while paused, since the window needs looking after
then too. It reads the HUD's instruments (`hud.Hud`: the vario, the 30 s average, the thermal's
climb, the centring aid), never a second copy, and sets `Hud.also_wanted` so they are sampled while
only this instrument is shown. It reads nothing of the engine's thermals: what it shows is what the
glider can observe. Every second tick (5 Hz) it builds the snapshot, only while its window exists.
While the Flight Computer is the chosen instrument, window open or not, it offers the glider's
place to the track, which keeps one point a second of simulator time (none paused or in replay),
and starts the track again when the HUD's instruments start again: a jump or a new flight. With a
task loaded it gives the place to the task's progress too (`nav/task.py`) five times a second, which
takes each point as its zone is reached, with the glider's height for zones with height limits
(PLN tasks); a jump makes the progress forget the last place, so no
line is crossed by it nor zone entered. A jump it is not told of, such as a short move on X-Plane's
map, the progress sees by itself from the speed between two places (`nav.task.Progress.update`). The task chosen is kept in the settings (`computer_task`,
"file.cup#n" or "file.pln#0", and `computer_task_key`, `nav.task.task_key`) and loaded again at start, its progress
from the start. A file may be edited after the choice: the number is trusted only while the key
matches, else the task with that key is loaded, and with none nothing is (the pilot picks again).

The window, found by measuring (2026-11-17, X-Plane 12.4.4, XPPython3 4.8.0):
- stays inside X-Plane: popped out into a window of its own, X-Plane draws a corner of the page,
  enlarged, so a popped-out Flight Computer is put back at the next look (`_keep_in`);
- exists only while the Flight Computer is wanted: closing it in any way destroys it. Its close box
  only hides it, and a hidden page keeps running and costing, so the next tick sees it hidden,
  saves its place, destroys it and unticks the Flight Computer;
- keeps the keys from the simulator after a click on the page, while X-Plane says the window has
  no keyboard focus. Taking the focus for the window and then giving it to X-Plane gives the keys
  back, so the page asks for that after every pointer release;
- may load its page before `window.xplane` exists on the first window after a cold start: the page
  waits for it, and if no call arrives within LOAD_WATCHDOG_S of the load, the page is reloaded once.

Commands, shipped with no key: the pilot binds them in X-Plane's settings (Condor's keys would
clash with X-Plane's own). They act while a computer is shown:
  xp_gliding/computer/screen_next, screen_prev     the next or previous screen (the Glide
                                                   Computer's) or view (the Flight Computer's)
  xp_gliding/computer/zoom_in, zoom_out            the map's zoom
  xp_gliding/computer/map_mode_next, map_mode_prev the map's display: with tiles, or the grid only
  xp_gliding/computer/target_next, target_prev     browse the target along the task (and back to
                                                   the takeoff), never changing the progress
The zoom and the map's display are the page's own: those commands go to it in the snapshot
(`keys`, numbered, so each is done once). The screen and the target are Python's.

The Glide Computer goes to THERMAL by itself (`computer_auto_thermal`, on by default) once the
glider has turned one way for AUTO_IN_S, so a turn onto a new course does not; and back to the
screen it was on once it has flown straight for AUTO_OUT_S, as the thermal's average ends
(`ThermalAverage.LEAVE_S`). A screen the pilot chooses meanwhile is kept.

An instrument in the cockpit, XP-Soar, can ask for the same work with no window open and neither computer
chosen (`link.py`): the task's progress, the target and the final glide then go to it through datarefs.
What it asks for changes the same task, target and setting that the computers show.

Where X-Plane or XPPython3 is older, there is no Flight Computer (`browser_available`): the menu
greys it out and the HUD is the instrument. An error here stops the Flight Computer only: it is
logged, the window goes at the next tick (never from its own callback), and the thermals go on.
"""

import json
import math
import os
import pathlib
import time
import traceback

import xp

from ..nav import link as link_text
from ..nav import taskfiles
from ..nav.geodesy import distance_m
from ..nav.glide import GlideRatio, arrival, height_over, required_ld, vmg
from ..nav.polar import Polar
from ..nav.snapshot import snapshot_json, track, wind_from
from ..nav.task import TAKEOFF, Progress, Task, find_task, task_key
from ..nav.track import Track
from .config import COMPUTER_SCREENS, speed_unit
from .link import Link

PERIOD_S = 0.1  # as the HUD's sampling
SNAPSHOT_EVERY = 2  # ticks: 5 Hz
NAV_EVERY = 2  # ticks between places given to the task: 5 Hz, steps of about 6 m, enough for a line
LOOK_EVERY = 5  # ticks between looks at the window's close box and place: 2 Hz is soon enough
POLL_HZ = 5  # how often the page asks for the snapshot; xp_gliding/computer/poll_hz changes it for a new window
DEFAULT_SIZE = (480, 420)
DEFAULT_OFFSET = (120, 160)  # the default place, from the screen's top left corner
MIN_SIZE, MAX_SIZE = (320, 240), (1400, 1000)
ON_SCREEN_PX = 80  # a saved place is used only if this much of the window is on the screen
GEOMETRY_SETTLE_S = 1.0  # a moved or resized window is saved once it has stayed so this long
LOAD_WATCHDOG_S = 3.0
# A window that will not open is tried again this long after: seen in X-Plane 12.4.4 when a flight
# loads under its main menu (2026-11-19, a flight started through the web API), where
# setWindowResizingLimits raised that it "is available only in XPLM300 and up".
OPEN_RETRY_S = 5.0
VR_CHECK_S = 5.0  # sent to the headset, this long until looking whether the window got there
VR_TRIES = 3  # times it is sent there before it is left on the monitor; and back, the same
# After a move into or out of VR the page must go on asking for the state: looked at this often, and
# reloaded, once for each move, if two looks in a row saw no call.
PAGE_CHECK_S = 5.0
TITLES = {"flight": "XP-Gliding Flight Computer", "glide": "XP-Gliding Glide Computer"}
# (name, what X-Plane's keyboard settings show for it)
COMMANDS = (
    ("screen_next", "next screen"),
    ("screen_prev", "previous screen"),
    ("zoom_in", "zoom the map in"),
    ("zoom_out", "zoom the map out"),
    ("map_mode_next", "next map display"),
    ("map_mode_prev", "previous map display"),
    ("target_next", "next target"),
    ("target_prev", "previous target"),
)
PAGE_COMMANDS = ("zoom_in", "zoom_out", "map_mode_next", "map_mode_prev")  # done by the page
KEYS_KEPT = 8  # the page's commands, the last ones, in each snapshot
AUTO_IN_S = 15.0  # turning one way this long (simulator time): circling, THERMAL shown
AUTO_OUT_S = 20.0  # straight this long: the thermal left, the screen before it back
KT_TO_MS = 0.514444
WEB_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
PAGE = os.path.join(WEB_DIR, "index.html")
DO_VIEWS = ("map", "flight", "task")  # what "set view" accepts: the built views (config.COMPUTER_VIEWS)
MAX_ZOOM = 17  # the map's closest zoom: OpenTopoMap's last level
TASK_ACTIONS = ("list_tasks", "load_task", "clear_task", "next_point", "prev_point")
NO_TASK = '{"rev":%d,"name":null}'
# The target's readings that come from where the glider is, with no such place: unknown
NO_PREDICTION = dict.fromkeys(("dh_m", "req_ld", "ddh_m", "ttg_s", "glide_ias_ms", "needs", "under"))
REFUSED_S = 15.0  # simulator time a refused start, turn point or finish is told of
TAKEN_S = 8.0  # and one taken by flying
HELD_M = 1.0  # moved further than this in a pause, the glider was moved by hand
GONE_NOTE = "That task is no longer in its file as listed: pick it again."
BEGUN_NOTE = "Not loaded: your task has just begun."  # short: an instrument's screen has one line for it
OTHER_NOTE = "Not loaded: the task in use has changed."
FLIGHT_NOTE = "Not loaded: a new flight has begun."
NOT_CLEARED = "Not cleared:"  # instead of "Not loaded:" in those three


def browser_available():
    """Browser windows need X-Plane 12.4.4 (SDK 440) and XPPython3 4.8.0."""
    return all(hasattr(xp, name) for name in ("WindowContentTypeBrowser", "windowSetURL",
                                               "windowAddBrowserFunction", "takeKeyboardFocus"))


def overlaps(rect, bounds, margin):
    """Does `margin` of rect (left, top, right, bottom, y up) lie inside bounds, both ways?"""
    left, top, right, bottom = rect
    b_left, b_top, b_right, b_bottom = bounds
    return (min(right, b_right) - max(left, b_left) >= margin
            and min(top, b_top) - max(bottom, b_bottom) >= margin)


class Computer:
    def __init__(self, settings, hud, log, on_settings_changed, track_path=None, tasks_folder=None):
        self.settings = settings
        self.hud = hud
        self.log = log
        self.on_settings_changed = on_settings_changed  # the plugin saves them and updates its menu
        self.available = browser_available()
        self.window = None
        self.failed = False
        self.link = Link(log)
        self._rows = []  # the link's list of tasks: (file, index, key) of each row
        self._refused = None  # (simulator time, "index why") of the last refusal, for the link
        self._taken = None  # (simulator time, index) of the last point taken by flying, for the link
        self.open_failures = 0  # tries in a row that did not open the window
        self._open_after = 0.0  # no try before this (time.monotonic)
        self.loaded = 0  # 1 once the window's page has loaded
        self.requests = 0  # bridge calls served, for the test pilot to see the page is alive
        self.state_calls = 0  # those for the state, which the page makes poll_hz times a second
        self.tick_us = 0.0
        self.poll_hz = POLL_HZ
        self.track = Track()
        self.track_dump = 0  # the test pilot writes 1: the track goes to track_path at the next tick
        self.track_path = track_path
        self._resets_seen = hud.resets
        self.tasks_folder = tasks_folder
        self.task = None  # nav.task.Task, or None
        self.progress = None  # nav.task.Progress of the task
        self.lent_task = None  # an adventure's task, in use for its flight and never saved (`lend_task`)
        self._chosen = False  # the pilot chose the task in use since the plugin started (`chosen`)
        self._own_chosen = False  # and the one put aside for an adventure's
        self.start_closed = False  # the lent task's start does not count yet: the glider is on tow, or held in the air
        self.start_after_tow = False  # and it is a tow, for the page to say so
        self.task_rev = 0  # changes with each task loaded or cleared: the page asks for it again
        self._task_json = NO_TASK % 0
        self.tasks_rev = 0  # changes with each list of the tasks folder made
        self._tasks_json = '{"rev":0,"folder":"","files":[],"current":null,"note":""}'
        self._list_note = ""  # why the last load failed, shown with the next list
        self._save_settings = False  # the settings changed at start, before the plugin can save them
        self._actions = []  # the page's task actions, done by the next tick
        self._nav_ticks = 0
        self._held = None  # (lat, lon, msl) the task was last given in this pause, None out of one
        self._nav = None  # the snapshot's nav, the last made
        self.nav_index = -1  # for the test pilot: the point flown to, -1 without a task
        self.nav_dist_m = 0.0
        self.nav_bearing_deg = 0.0
        self.target_index = -2  # for the test pilot: the target's index, -1 the takeoff, -2 no task
        self.target_dist_m = 0.0
        self.glide = GlideRatio()  # E
        self.ld = 0.0  # E for the test pilot, 0 when not shown
        self.ddh_m = 0.0  # DDH and TTG for the test pilot, 0 when not shown
        self.ttg_s = 0.0
        self._keys = []  # [number, command] of the page's last commands
        self._key_number = 0
        self._title = None
        self._turn_since = None  # simulator time the glider began turning this way, or None
        self._turn_way = 0
        self._straight_since = None
        self.auto_thermal = False  # THERMAL shown by itself, for the test pilot too
        self.url = pathlib.Path(PAGE).as_uri()
        self._state = snapshot_json({})
        self._ticks = 0
        self._looks = 0
        self._release_keys = False
        self._loaded_at = None  # when the page last loaded, until its first call after that
        self._requests_at_load = 0
        self._refreshed = False  # the watchdog reloads a window's page once at most
        self._error_logged = False
        self._seen_geometry = None
        self._seen_since = 0.0
        self._placed = None  # where the window was put or last saved: a place only a move changes
        self._popped_logged = False
        self._vr_on = False  # X-Plane is in VR, as last seen
        self._vr_away = False  # the window was sent to the headset, and not yet brought back
        self._vr_tries = 0
        self._vr_check = None  # (when to look whether it got there, the bridge calls when sent)
        self._page_check = None  # [when to look, the state calls then, looks without a call]
        ref = xp.findDataRef
        self._vr = ref("sim/graphics/VR/enabled")
        self._lat = ref("sim/flightmodel/position/latitude")
        self._lon = ref("sim/flightmodel/position/longitude")
        self._elevation = ref("sim/flightmodel/position/elevation")
        self._agl = ref("sim/flightmodel/position/y_agl")
        self._vx = ref("sim/flightmodel/position/local_vx")
        self._vz = ref("sim/flightmodel/position/local_vz")
        self._psi = ref("sim/flightmodel/position/psi")
        self._ias = ref("sim/flightmodel/position/indicated_airspeed")
        self._tas = ref("sim/flightmodel/position/true_airspeed")
        self._mass = ref("sim/flightmodel/weight/m_total")
        self._time = ref("sim/time/total_running_time_sec")
        self._local = ref("sim/time/local_time_sec")
        self._paused = ref("sim/time/paused")
        self._replay = ref("sim/time/is_in_replay")
        self._wind_x = ref("sim/weather/aircraft/wind_now_x_msc")
        self._wind_z = ref("sim/weather/aircraft/wind_now_z_msc")
        self.loop = xp.createFlightLoop(self.on_loop, xp.FlightLoop_Phase_AfterFlightModel, None)
        self.commands = []
        for name, what in COMMANDS:
            cmd = xp.createCommand(f"xp_gliding/computer/{name}", f"XP-Gliding computer: {what}")
            xp.registerCommandHandler(cmd, self.on_command, 1, name)
            self.commands.append((cmd, name))
        if not self.available:
            log("Flight Computer: not available here (it needs X-Plane 12.4.4 and XPPython3 4.8.0); "
                "the HUD is the instrument")
        elif settings.computer_task:
            self._load_saved_task()

    # --- life cycle ------------------------------------------------------------

    def enable(self):
        xp.scheduleFlightLoop(self.loop, PERIOD_S, 1)

    def disable(self):
        xp.scheduleFlightLoop(self.loop, 0, 1)
        self.hud.also_wanted = False
        self.link.clear()
        if self.progress is not None:
            self.progress.forget_place()  # enabled again, the glider may be anywhere
        self._close()

    def stop(self):
        xp.destroyFlightLoop(self.loop)
        for cmd, name in self.commands:
            xp.unregisterCommandHandler(cmd, self.on_command, 1, name)
        self.link.stop()
        self._close()

    @property
    def window_open(self):
        return int(self.window is not None)

    @property
    def wanted(self):
        st = self.settings
        return (st.enabled and st.computer_enabled and self.hud.eligible and self.available
                and not self.failed)

    @property
    def linked(self):
        """An instrument in the cockpit asks for the readings, whichever of ours is chosen."""
        return self.settings.enabled and self.hud.eligible and not self.failed and self.link.asked()

    @property
    def follows(self):
        """An adventure's task is followed with no window open too: its result is told at the end."""
        return (self.lent_task is not None and self.settings.enabled and self.hud.eligible and not self.failed)

    def _fail(self, where):
        self.failed = True
        self.hud.also_wanted = False
        self.link.clear()
        self.log(f"Flight Computer stopped, error in {where}:\n" + traceback.format_exc())

    # --- ten times a second -------------------------------------------------------

    def on_loop(self, sinceLast, elapsedTime, counter, refCon):
        t0 = time.perf_counter()
        try:
            self.tick(time.monotonic())
        except Exception:
            self._fail("its loop")
            try:
                self._close()
            except Exception:
                pass
        self.tick_us += 0.05 * ((time.perf_counter() - t0) * 1e6 - self.tick_us)
        return PERIOD_S

    def tick(self, now):
        if self._save_settings:  # the saved task found elsewhere in its file at start
            self._save_settings = False
            self.on_settings_changed()
        wanted, linked = self.wanted, self.linked
        follows = self.follows
        if self.progress is not None and not (wanted or linked or follows):
            # No one follows the task: what is flown until someone does again is not seen. Without this the
            # straight line between the two places crossed a start or a finish flown round (Astra's audit,
            # 2027-01-01).
            self.progress.forget_place()
            self._held = None
        self.hud.also_wanted = wanted or linked or follows
        if not linked:
            self.link.clear()
        window = self.window
        self._looks += 1
        look = self._looks >= LOOK_EVERY
        if look:
            self._looks = 0
        if window is not None and look and not xp.getWindowIsVisible(window):
            # Its close box, which only hides it: the pilot closed the Flight Computer.
            self._close()
            self.settings.computer_enabled = False
            self.hud.also_wanted = follows
            self.log("Flight Computer closed")
            self.on_settings_changed()
            return
        if not wanted:
            self._close()
            if not linked and not follows:
                return
        self._record()
        if linked:
            self._do_requests()
        if wanted and self.settings.computer_layout == "glide" and self.settings.computer_auto_thermal:
            self._auto_screen(xp.getDataf(self._time))
        elif self.auto_thermal:
            # The Flight Computer, or THERMAL by itself turned off, while circling: the pilot's
            # screen comes back now, or the automatic THERMAL would stay and be saved as theirs.
            self._end_auto_thermal()
        if self._actions:
            self._do_actions()
        if (self._tick_window(now, look) if wanted else linked) or linked:
            self._ticks += 1
            if self._ticks >= SNAPSHOT_EVERY:
                self._ticks = 0
                values = self.values()
                self._state = snapshot_json(values)
                if linked:
                    self._publish(values)

    def _tick_window(self, now, look):
        """The window's part of the tick; False while it could not be opened."""
        window = self.window
        if window is None:
            if now < self._open_after:
                return False
            try:
                self._open(now)
            except Exception:
                self._open_failed(now)
                return False
            if self.open_failures:
                self.log(f"Flight Computer opened, after {self.open_failures} tries that did not")
                self.open_failures = 0
            window = self.window
        if self._title != self.settings.computer_layout:  # the other computer chosen, window open
            self._set_title(window)
        if self._release_keys:
            self._release_keys = False
            # After a click the page keeps the keys although X-Plane says it has no focus:
            # taking it for the window and then giving it to X-Plane gives them back (V7).
            xp.takeKeyboardFocus(window)
            xp.takeKeyboardFocus(0)
        if look and not self._follow_vr(window, now):
            if xp.windowIsPoppedOut(window):
                self._keep_in(window)
            self._watch_geometry(window, now)
        self._watch_load(window, now)
        self._watch_page(window, now)
        return True

    # --- the link to an instrument in the cockpit -------------------------------------------

    def _publish(self, values):
        link = self.link
        extra = [("run", link.run), ("flight", link.flight), ("task_chosen", self._chosen),
                 ("adventure", self.lent_task is not None)]
        for key, told, seconds in (("refused", self._refused, REFUSED_S), ("taken", self._taken, TAKEN_S)):
            if told is not None and 0.0 <= values["t"] - told[0] <= seconds:
                extra.append((key, told[1]))
        link.seq += 1
        link.put("state", link_text.state_text(values, link.seq, extra))

    def _do_requests(self):
        requests, self.link.requests = self.link.requests, []
        for text in requests:
            flight, _, text = text.partition("\t")
            if flight != self.link.flight:
                self.log(f"link: not done, asked in another flight: {text[:80]!r}")
                continue
            request = link_text.parse_request(text)
            if request is None:
                self.log(f"link: not understood: {text[:80]!r}")
                continue
            word, args = request
            if word == "polar":
                self._use_polar(*args)
            elif word == "target":
                self._actions.append({"cmd": "target", "delta": args[0]})
            elif word == "step":
                self._actions.append({"cmd": "next_point" if args[0] > 0 else "prev_point", "only_at": args[1:]})
            elif word == "clear":
                self._actions.append({"cmd": "clear_task", "over": args[0] if args else None})
            elif word == "follow":
                self._actions.append({"cmd": "follow"})
            elif word == "load":
                row, rev, *over = args
                if rev == self.tasks_rev and row <= len(self._rows):
                    file, index, key = self._rows[row - 1]
                    self._actions.append({"cmd": "load_task", "file": file, "index": index, "key": key,
                                          "over": over[0] if over else None})
                else:  # chosen from a list that is no longer this one
                    self._actions.append({"cmd": "list_tasks", "note": GONE_NOTE})
            else:
                self._actions.append({"cmd": "list_tasks"})

    def _use_polar(self, table, mass_kg, turn_k_ms):
        """The instrument's polar for its glider, where we measured none: with it the final glide, and
        the HUD's netto and speed to fly, are known there too, until another aircraft is loaded."""
        vario = self.hud.vario
        if vario.polar is None:
            vario.polar = Polar(table, mass_kg, turn_k_ms, link_text.TURN_V_KMH)
            vario.has_netto = True
            self.log(f"link: the polar of the instrument in the cockpit is used, {len(table)} points at {mass_kg:g} kg")

    def _open(self, now):
        st = self.settings
        bounds = xp.getScreenBoundsGlobal()
        rect = st.computer_window
        if not rect or not overlaps(rect, bounds, ON_SCREEN_PX):
            left, top = bounds[0] + DEFAULT_OFFSET[0], bounds[1] - DEFAULT_OFFSET[1]
            rect = [left, top, left + DEFAULT_SIZE[0], top - DEFAULT_SIZE[1]]
        left, top, right, bottom = rect
        window = xp.createWindowEx(left, top, right, bottom, visible=1,
                                   decoration=xp.WindowDecorationRoundRectangle,
                                   layer=xp.WindowLayerFloatingWindows,
                                   contentType=xp.WindowContentTypeBrowser,
                                   browserLoadFinished=self.on_load, browserLoadError=self.on_load_error)
        self.window = window
        self._set_title(window)
        xp.setWindowResizingLimits(window, MIN_SIZE[0], MIN_SIZE[1], MAX_SIZE[0], MAX_SIZE[1])
        # Before the first URL: functions added after it are ignored.
        xp.windowAddBrowserFunction(window, "xpg_setup", self.on_setup)
        xp.windowAddBrowserFunction(window, "xpg_state", self.on_state)
        xp.windowAddBrowserFunction(window, "xpg_track", self.on_track)
        xp.windowAddBrowserFunction(window, "xpg_do", self.on_do)
        xp.windowAddBrowserFunction(window, "xpg_tasks", self.on_tasks)
        xp.windowAddBrowserFunction(window, "xpg_task", self.on_task)
        self._ticks = 0
        self._state = self.snapshot()
        self._refreshed = False
        self._loaded_at = None
        self._error_logged = False
        self._seen_geometry = list(rect)
        self._seen_since = now
        self._placed = list(rect)
        self._vr_on = self._vr_away = False
        self._vr_check = None
        self._page_check = None
        self._follow_vr(window, now)
        xp.windowSetURL(window, self.url)

    def _follow_vr(self, window, now):
        """Into the headset with VR and back to its place on the monitor after it: X-Plane leaves
        a plugin's window on the monitor unless the plugin moves it. Moved once each way: sending
        a window already in VR there again would put it back in front of the pilot. A move that
        raises or does not take is tried VR_TRIES times in all, and never stops the computer.
        True in VR, or while the window is not back from it."""
        on = bool(xp.getDatai(self._vr))
        if on != self._vr_on:
            self._vr_on = on
            if on and not self._vr_away:
                # The place seen before VR, even if not yet settled: what X-Plane gives now may
                # no longer be the monitor's.
                self._save_place(self._seen_geometry)
            self._vr_tries = 0
            self._move_for_vr(window, now)
            self._page_check = [now + PAGE_CHECK_S, self.state_calls, 0]
        elif self._vr_check is not None and now >= self._vr_check[0]:
            there = on and self._arrived_in_vr(window)
            self._vr_check = None
            if not there and self._vr_tries < VR_TRIES:
                self._move_for_vr(window, now)
        return on or self._vr_away

    def _move_for_vr(self, window, now):
        """One try at the move VR asks for now. Into VR it is looked at VR_CHECK_S later; back, only
        an error brings another try."""
        self._vr_tries += 1
        on = self._vr_on
        self._vr_check = (now + VR_CHECK_S, self.requests)
        try:
            if on:
                self._vr_away = True  # from here on its place may not be the monitor's
                xp.setWindowPositioningMode(window, xp.WindowVR, -1)
            else:
                xp.setWindowPositioningMode(window, xp.WindowPositionFree, -1)
                xp.setWindowGeometry(window, *self._placed)
                self._vr_away = False
                self._vr_check = None
        except Exception as exc:
            self.log(f"Flight Computer: try {self._vr_tries} of {VR_TRIES} to move its window "
                     f"{'into' if on else 'back from'} VR failed: {exc!r}")

    def _arrived_in_vr(self, window):
        try:
            there = bool(xp.windowIsInVR(window))
        except Exception as exc:
            self.log(f"Flight Computer: could not tell whether its window is in VR: {exc!r}")
            return False
        self.log(f"Flight Computer: {'in' if there else 'not in'} VR {VR_CHECK_S:.0f} s after try "
                 f"{self._vr_tries} (page loaded: {'yes' if self.loaded else 'no'}, its calls since: "
                 f"{self.requests - self._vr_check[1]})")
        return there

    def _watch_page(self, window, now):
        """After a move into or out of VR: a page that had loaded and stopped asking for the state is
        reloaded, once for each move. Not judged while it loads (`_watch_load` does), nor with the
        simulator paused or the page told to ask less than once a second (the test pilot's `poll_hz`);
        a second look must agree, as X-Plane may stand still while VR starts."""
        check = self._page_check
        if check is None or now < check[0]:
            return
        if self.state_calls != check[1]:
            self._page_check = None  # it asks: nothing to do
            return
        check[0] = now + PAGE_CHECK_S
        if not self.loaded or self._loaded_at is not None or self.poll_hz < 1 or xp.getDatai(self._paused):
            check[2] = 0
            return
        check[2] += 1
        if check[2] >= 2:
            self._page_check = None
            self._refreshed = True  # this is its reload: `_watch_load` only reports what follows
            self.log("Flight Computer: the page stopped asking for its readings after the move "
                     f"{'into' if self._vr_on else 'out of'} VR; reloading it once")
            xp.windowRefresh(window, 0)

    def _set_title(self, window):
        self._title = self.settings.computer_layout
        xp.setWindowTitle(window, TITLES.get(self._title, TITLES["flight"]))

    def _open_failed(self, now):
        """The window did not open: what was made of it goes, unsaved, and it is tried again
        later, rather than the Flight Computer stopping for the session. Logged the first time."""
        self.open_failures += 1
        if self.open_failures == 1:
            self.log(f"Flight Computer window did not open; trying again every {OPEN_RETRY_S:.0f} s:\n"
                     + traceback.format_exc())
        window, self.window = self.window, None
        if window is not None:
            try:
                xp.destroyWindow(window)
            except Exception:
                pass
        self._open_after = now + OPEN_RETRY_S

    def _keep_in(self, window):
        """Popped out into a window of its own, X-Plane 12.4.4 draws a browser window's page wrong:
        a corner of it, enlarged and blurred, while the page itself measures the right size
        (measured 2026-11-17; reloading does not help). So it goes back inside X-Plane, at its
        last place and size, until X-Plane draws it right."""
        xp.setWindowPositioningMode(window, xp.WindowPositionFree, -1)
        if self._placed is not None:
            xp.setWindowGeometry(window, *self._placed)
        if not self._popped_logged:
            self._popped_logged = True
            self.log("Flight Computer: kept inside X-Plane; popped out, X-Plane 12.4.4 does not draw "
                     "its page right")

    def _close(self):
        window = self.window
        if window is None:
            return
        self.window = None
        self.loaded = 0
        self._loaded_at = None
        try:
            self._save_geometry(window)
        finally:
            xp.destroyWindow(window)

    def _geometry(self, window):
        """The window's place, or None while it is in VR or popped out into a window of its own."""
        if self._vr_on or self._vr_away or xp.windowIsPoppedOut(window):
            return None
        return list(xp.getWindowGeometry(window))

    def _save_geometry(self, window):
        """Saved only once the pilot moved or resized it: the default place is not written."""
        self._save_place(self._geometry(window))

    def _save_place(self, rect):
        if rect is not None and rect != self._placed:
            self._placed = rect
            self.settings.computer_window = rect
            self.on_settings_changed()

    def _watch_geometry(self, window, now):
        """Saved once it has stayed put for GEOMETRY_SETTLE_S, not at every step of a drag."""
        rect = self._geometry(window)
        if rect is None:
            return
        if rect != self._seen_geometry:
            self._seen_geometry = rect
            self._seen_since = now
        elif now - self._seen_since >= GEOMETRY_SETTLE_S:
            self._save_geometry(window)

    def _watch_load(self, window, now):
        """A page loaded but not calling: `window.xplane` was missing, or the page broke. Reload once."""
        if self._loaded_at is None:
            return
        if self.requests != self._requests_at_load:
            self._loaded_at = None
        elif now - self._loaded_at >= LOAD_WATCHDOG_S:
            self._loaded_at = None
            if not self._refreshed:
                self._refreshed = True
                self.log("Flight Computer: the page did not answer after loading; reloading it once")
                xp.windowRefresh(window, 0)
            else:
                self.log("Flight Computer: the page still does not answer")

    # --- the track -------------------------------------------------------------------

    def _record(self):
        """Offer the glider's place to the track once a second of simulator time, and to the
        task's progress at each tick."""
        if self.hud.resets != self._resets_seen:
            self._resets_seen = self.hud.resets
            self.track.restart()
            self.glide.reset()
            if self.progress is not None:
                self.progress.forget_place()
        if self.track_dump:
            self.track_dump = 0
            self._dump_track()
        progress = self.progress
        if progress is not None and self._start_waits():
            progress.forget_place()  # once it is open, the line is crossed only from places seen after
            progress = None
        if progress is not None:
            self._nav_ticks += 1
            # What was flown until now counts before what is asked in this same tick: a start just crossed
            # would be lost under a task loaded over it.
            if self._nav_ticks >= NAV_EVERY or self._actions or self.link.requests:
                self._nav_ticks = 0
            else:
                progress = None  # not this tick
        t = xp.getDataf(self._time)
        due = self.track.due(t)
        if (not due and progress is None) or xp.getDatai(self._replay):
            return
        paused = xp.getDatai(self._paused)
        if not paused:
            self._held = None
        elif progress is None:
            return
        lat, lon = xp.getDatad(self._lat), xp.getDatad(self._lon)
        msl = xp.getDatad(self._elevation)
        if paused:
            # The first look in a pause counts as any other: the glider flew up to here, and a task loaded
            # in the pause would lose a start just crossed. From then on it can only be moved by hand,
            # which crosses nothing: the task goes on from the new place.
            due, held = False, self._held
            if held is not None:
                if distance_m(held[0], held[1], lat, lon) <= HELD_M and abs(msl - held[2]) <= HELD_M:
                    return
                progress.forget_place()
            self._held = (lat, lon, msl)
        if due:
            # The total energy, for the climb along each second of track (THERMAL's colours)
            self.track.add(t, lat, lon, msl, self.hud.vario.energy_at(t))
            self.glide.add(t, lat, lon, msl)
        if progress is not None:
            refused = len(progress.refused)
            if progress.update(lat, lon, t, msl):
                self._log_taken()
            if len(progress.refused) > refused:
                self._log_refused()

    def _start_waits(self):
        """The task is an adventure's and nothing of it counts yet: neither by flying, as the tug crosses the
        line, nor by hand, which would run the clock on the tow. On a second tow too, with the task begun before
        landing. The target can still be moved."""
        return self.start_closed and self.task is self.lent_task

    def _dump_track(self):
        """For the test pilot: the track as kept, to compare with the flight log."""
        if not self.track_path:
            return
        with open(self.track_path, "w", encoding="utf-8") as f:
            json.dump({"epoch": self.track.epoch, "start": self.track.start, "n": self.track.count,
                       "points": self.track.points()}, f)
        self.log(f"Flight Computer: track written to {self.track_path}")

    # --- tasks ---------------------------------------------------------------------------

    def _log_taken(self):
        index, how = self.progress.taken[-1]
        self._refused = None  # taken now: no longer worth telling
        self._taken = (xp.getDataf(self._time), index)
        name = self.task.points[index].name
        if self.progress.finished:
            what = "finish"
        elif index == 0:
            what = "start"
        else:
            what = f"point {index}"
        self.log(f"Flight Computer: {what} {name!r} taken ({how})")

    def _log_refused(self):
        index, why, msl = self.progress.refused[-1]
        self._refused = (xp.getDataf(self._time), f"{index} {why}")
        zone = self.task.zones[index]
        what = "start" if index == 0 else "finish" if index == len(self.task.points) - 1 else f"point {index}"
        limit = zone.max_m if why == "high" else zone.min_m
        self.log(f"Flight Computer: {what} {self.task.points[index].name!r} not taken: too {why}, "
                 f"{msl:.0f} m against {'at most' if why == 'high' else 'at least'} {limit:.0f} m above sea level")

    def _do_actions(self):
        actions, self._actions = self._actions, []
        for action in actions:
            cmd = action["cmd"]
            if cmd == "list_tasks":
                self._list_note = action.get("note", "")
                self._list_tasks()
            elif cmd == "load_task":
                self._list_note = self._why_not_over(action)
                if not self._list_note:
                    if self._load_task(action["file"], action["index"], action["key"]):
                        self._look_from_here()
                    else:
                        self._list_note = GONE_NOTE
                self._list_tasks()
            elif cmd == "target":
                if self.progress is not None:
                    self.progress.browse(action["delta"])
            elif cmd == "follow":
                if self.progress is not None:
                    self.progress.follow()
            elif cmd == "clear_task":
                why = self._why_not_over(action)
                if why:
                    self._list_note = why.replace("Not loaded:", NOT_CLEARED)
                    self._list_tasks()
                elif self.task is not None:
                    lent = self.task is self.lent_task
                    self._set_task(None)
                    if not lent:  # the pilot's own stays chosen for when the adventure is over
                        self.settings.computer_task = ""
                        self.settings.computer_task_key = ""
                        self.on_settings_changed()
                    self.log("Flight Computer: task cleared")
                    self._list_tasks()  # none of its rows is loaded any more
            elif self.progress is not None and self._start_waits():
                self.log("Flight Computer: a step by hand not done, the task counts once "
                         + ("off the tow" if self.start_after_tow else "the flight is taken over"))
            elif self.progress is not None:
                if action.get("flight", self.link.flight) != self.link.flight:
                    self.log("Flight Computer: a step by hand not done, asked in another flight")
                    continue
                # Asked for where the task stood on the page or the instrument: a point taken by flying
                # meanwhile, in this same tick even, is not followed by another.
                only_at = action.get("only_at")
                if only_at and tuple(only_at) != (self.task_rev, self.progress.at()):
                    self.log("Flight Computer: a step by hand not done, the task had moved on")
                    continue
                self._refused = self._taken = None  # told of the task as it stood
                self.progress.step(1 if cmd == "next_point" else -1, xp.getDataf(self._time))
                self._look_from_here()
                index = self.progress.active
                self.log(f"Flight Computer: by hand to point {index} {self.task.points[index].name!r}"
                         + (", finished" if self.progress.finished else ""))

    def _look_from_here(self):
        """A task just loaded, or a step by hand, leaves the progress with no last place. It is given the place
        now, which takes nothing, or a line crossed before its next look (`NAV_EVERY`) would be lost; in a
        pause too, for the line crossed as the flight goes on."""
        if not xp.getDatai(self._replay):
            self.progress.update(xp.getDatad(self._lat), xp.getDatad(self._lon), xp.getDataf(self._time),
                                 xp.getDatad(self._elevation))

    def _why_not_over(self, action):
        """Why the task in use is not to be lost to what the action asks, or "". A task being flown, begun and not
        finished, goes only if the pilot confirmed it: `over` is then its `task_rev`, else None. The page and the
        instruments ask the pilot, but only here is it known whether the start was crossed meanwhile. What was asked
        in another flight (`flight`, the one on the page then) is not done in this one, whatever was confirmed."""
        if action.get("flight", self.link.flight) != self.link.flight:
            return FLIGHT_NOTE
        if "over" not in action or self.task is None:
            return ""
        if action["over"] is not None:
            return "" if action["over"] == self.task_rev else OTHER_NOTE
        return BEGUN_NOTE if self.progress.started and not self.progress.finished else ""

    def _task_files(self):
        return taskfiles.find_files(self.tasks_folder) if self.tasks_folder else []

    def _list_tasks(self):
        """The picker's list: each task file with its tasks, or why it offers none."""
        files = []
        for name in self._task_files():
            entry = {"file": name, "tasks": [], "error": None}
            try:
                found = taskfiles.load(os.path.join(self.tasks_folder, name))
            except OSError as exc:
                entry["error"] = str(exc)
            else:
                for i, taskdef in enumerate(found.tasks):
                    entry["tasks"].append({"index": i, "name": taskdef.label(), "key": task_key(taskdef),
                                           "points": len(taskdef.points),
                                           "total_m": round(Task(taskdef).total_m, 1)})
                if not found.tasks:
                    entry["error"] = found.refused or "no tasks in this file"
            files.append(entry)
        current = None
        if self.task is not None:  # the task loaded, as this list has it: maybe moved, maybe gone
            file = self.settings.computer_task.rpartition("#")[0]
            for entry in files:
                if entry["file"] == file:
                    current = next(({"file": file, "index": t["index"]} for t in entry["tasks"]
                                    if t["key"] == self.task.key), None)
        self.tasks_rev += 1
        self._tasks_json = json.dumps({"rev": self.tasks_rev, "folder": self.tasks_folder or "",
                                       "files": files, "current": current, "note": self._list_note},
                                      separators=(",", ":"))
        text, self._rows = link_text.tasks_text(self.tasks_rev, files, current, self._list_note)
        self.link.put("tasks", text)
        self._list_note = ""

    def _load_task(self, file, index, key, saved=False):
        """Load the task of `file` (a name in the tasks folder, never a path) that `index` and `key`
        name (`nav.task.find_task`). True if loaded."""
        if file not in self._task_files():
            self.log(f"Flight Computer: no task file {file!r} in {self.tasks_folder}")
            return False
        path = os.path.join(self.tasks_folder, file)
        try:
            found = taskfiles.load(path)
        except OSError as exc:
            self.log(f"Flight Computer: could not read {path}: {exc}")
            return False
        for note in found.notes[:20]:
            self.log(f"Flight Computer: {file}, {note}")
        at = find_task(found.tasks, index, key)
        if at is None:
            self.log(f"Flight Computer: {file} has no task {index} as chosen (key {key!r}): "
                     "it was changed or removed")
            return False
        task = Task(found.tasks[at], file)
        self._set_task(task, chosen=not saved)
        self.log(f"Flight Computer: task {task.name!r} from {file}: {len(task.points)} points, "
                 f"{task.total_m / 1000.0:.1f} km" + (f" (now task {at} of the file)" if at != index else ""))
        for remark in task.remarks:
            self.log(f"Flight Computer: {file}: {remark}")
        if not saved or at != index or key != task.key:
            self.settings.computer_task = f"{file}#{at}"
            self.settings.computer_task_key = task.key
            if saved:  # at start: saved by the first tick
                self._save_settings = True
            else:
                self.on_settings_changed()
        return True

    def _load_saved_task(self):
        file, _, index = self.settings.computer_task.rpartition("#")
        if (not file or not index.isdecimal()
                or not self._load_task(file, int(index), self.settings.computer_task_key, saved=True)):
            self.log(f"Flight Computer: the task saved ({self.settings.computer_task!r}) was not loaded")

    def lend_task(self, task):
        """An adventure's task in use for its flight. What is saved is still the pilot's; a task the
        pilot loads meanwhile is theirs, and stays."""
        if self.lent_task is None or self.task not in (self.lent_task, None):
            self._own_chosen = self._chosen  # not that of the adventure flown before, which was lent too
        self.lent_task = task
        self._set_task(task, chosen=True)
        self.log(f"Flight Computer: task {task.name!r}, the adventure's: {len(task.points)} points, "
                 f"{task.total_m / 1000.0:.1f} km")

    def take_task_back(self):
        """The adventure is over: the pilot's task again."""
        lent, self.lent_task, self.start_closed = self.lent_task, None, False
        if lent is None or self.task not in (lent, None):
            return
        self._set_task(None)
        if self.settings.computer_task and self.available:
            self._load_saved_task()
            self._choose(self._own_chosen and self.task is not None)

    def lent_progress(self):
        """The lent task's progress while it is the one in use, else None."""
        return self.progress if self.lent_task is not None and self.task is self.lent_task else None

    def _choose(self, chosen):
        """Whether the task in use is one the pilot chose since the plugin started, an adventure's too, or only the
        one kept from the last time: an instrument with tasks of its own leaves them for the first, not the second."""
        self._chosen = chosen
        self.link.chosen = self.task_rev if chosen else 0

    def _set_task(self, task, chosen=False):
        self.task = task
        self.progress = Progress(task) if task is not None else None
        self.task_rev += 1
        self._task_json = task.to_json(self.task_rev) if task is not None else NO_TASK % self.task_rev
        self._nav = None
        self._refused = self._taken = None
        self.nav_index = -1
        self.link.put("task", link_text.task_text(task, self.task_rev))
        self._choose(chosen)

    def new_flight(self):
        """A new flight, or another glider: the task chosen stays, not yet started, without the last
        flight's times. A jump on the map, or the glider put near a cloud, is the same flight. What was asked
        in the last flight and not yet done is not done in this one; a task picked or cleared on the page stays
        here only for `_why_not_over` to tell the pilot so."""
        self.link.new_flight()
        self._actions = [a for a in self._actions if a["cmd"] in ("list_tasks", "load_task", "clear_task")]
        self._held = None
        if self.auto_thermal:  # of the last flight's circles
            self._end_auto_thermal()
        self._turn_since = self._straight_since = None
        if self.progress is not None:
            self.progress = Progress(self.task)
            self._nav = None
            self._refused = self._taken = None

    # --- the snapshot ---------------------------------------------------------------

    def snapshot(self):
        """The readings as the page takes them."""
        return snapshot_json(self.values())

    def values(self):
        """The readings now, by the names of `nav/snapshot.py`."""
        hud = self.hud
        vario, thermal, aid = hud.vario, hud.thermal, hud.aid
        getf = xp.getDataf
        track_deg, gs_ms = track(getf(self._vx), getf(self._vz))
        wind_deg, wind_ms = wind_from(getf(self._wind_x), getf(self._wind_z))
        st = self.settings
        lat, lon = xp.getDatad(self._lat), xp.getDatad(self._lon)
        t = getf(self._time)
        msl = xp.getDatad(self._elevation)
        thermal_gain = thermal.gain_m if thermal.valid else None
        target_vmg = None
        ias_ms, tas_ms = getf(self._ias) * KT_TO_MS, getf(self._tas)
        polar, mc_ms = vario.polar, st.maccready_ms
        ddh = ttg = None
        nav = self._nav if self.progress is not None else None
        # With a task, a place that is not a number is skipped, as the progress skips it: the last
        # nav stands (None before the first), without what was predicted from it, and VMG is unknown,
        # rather than a distance from nowhere or an error that stops the computer. The next place
        # read right is used as usual.
        if self.progress is not None and math.isfinite(lat) and math.isfinite(lon):
            nav = self._nav = self.progress.nav(lat, lon, t, msl)
            self.nav_index, self.nav_dist_m, self.nav_bearing_deg = nav["index"], nav["dist_m"], nav["bearing_deg"]
            target = nav["target"]
            dh = height_over(msl, target["elev_m"])
            req = required_ld(target["dist_m"], height_over(msl, self.progress.target_floor()))  # as DDH, not DH
            target["dh_m"] = None if dh is None else round(dh, 1)
            target["req_ld"] = None if req is None else round(req, 1)
            target_vmg = vmg(gs_ms, track_deg, target["bearing_deg"])
            # The task flown, there is no arrival at its finish to predict; at the takeoff there is.
            flown = self.progress.finished and target["index"] != TAKEOFF
            if polar is not None and not flown and math.isfinite(msl):
                ddh, ttg = self._predict(target, polar, mc_ms, lat, lon, msl, wind_deg, wind_ms,
                                         tas_ms / ias_ms if ias_ms > 10.0 else 1.0)
            target["ddh_m"] = None if ddh is None else round(ddh, 1)
            target["ttg_s"] = None if ttg is None else round(ttg, 1)
            self.target_index, self.target_dist_m = target["index"], target["dist_m"]
        elif nav is not None:
            nav = dict(nav, target=dict(nav["target"], **NO_PREDICTION))
        elif self.progress is None:
            self.target_index, self.target_dist_m = -2, 0.0
        if nav is not None and self.start_after_tow and self._start_waits():
            nav = dict(nav, waits=True)  # the page says it, or a line crossed on the tow looks missed
        ld = self.glide.ld
        self.ld = ld or 0.0
        self.ddh_m, self.ttg_s = ddh or 0.0, ttg or 0.0
        stf = hud.stf  # the HUD's speed to fly, never a second copy
        return {
            "t": t, "local_s": getf(self._local),
            "valid": vario.valid and not hud.failed,
            "units": st.hud_units, "speed_units": speed_unit(st),
            "view": st.computer_view,
            "layout": st.computer_layout, "screen": st.computer_screen, "keys": self._keys,
            "poll_hz": self.poll_hz,
            "lat": lat, "lon": lon,
            "msl_m": msl, "agl_m": getf(self._agl),
            "track_deg": track_deg, "heading_deg": getf(self._psi), "gs_ms": gs_ms,
            "ias_ms": ias_ms, "tas_ms": tas_ms,
            "te_ms": vario.te_ms, "netto_ms": vario.netto_ms if vario.has_netto else None,
            "avg_ms": vario.average_ms,
            "thm_ms": thermal.average_ms, "thm_valid": thermal.valid, "thm_active": thermal.active,
            "thm_gain_m": thermal_gain, "thm4_ms": thermal.recent_ms,
            "ld": ld, "vmg_ms": target_vmg,
            "has_polar": polar is not None, "mc_ms": mc_ms,
            "stf_ms": stf.kmh / 3.6 if stf.valid else None, "stf_cmd": stf.command if stf.valid else 0,
            "circling": aid.turning,
            "aid_valid": aid.valid, "aid_core_az_deg": aid.core_az_deg, "aid_amp_ms": aid.amp_ms,
            "wind_from_deg": wind_deg, "wind_ms": wind_ms,
            "top_m": hud.top_m if st.thermals_enabled else None,
            "track_n": self.track.count, "track_epoch": self.track.epoch,
            "task_rev": self.task_rev, "tasks_rev": self.tasks_rev, "flight": self.link.flight,
            "nav": nav,
        }

    def _predict(self, target, polar, mc_ms, lat, lon, msl, wind_deg, wind_ms, tas_per_ias):
        """The final glide to the target (`nav/glide.py`, `arrival`): the polar at the glider's mass and
        the air's density now, the wind now along the whole route. (DDH, TTG); the target gains the
        speed the first leg is worked out at and what to know of the points on the way: `needs`, the
        one whose minimum height asks for the most climb, when that is more than the target's; or
        else `under`, the one whose elevation the glide passes furthest below, which costs no time:
        an elevation is where the ground is, not a rule of the task."""
        progress = self.progress
        glide = arrival(polar, mc_ms, height_over(msl, progress.target_floor()), progress.route(lat, lon),
                        wind_deg, wind_ms, xp.getDataf(self._mass), tas_per_ias,
                        [height_over(msl, low) for low in progress.way_minimums()])
        if glide.ias_kmh is not None:
            target["glide_ias_ms"] = round(glide.ias_kmh / 3.6, 2)
        on_way = len(glide.spent_m) - 1
        if glide.climb_leg is not None and glide.climb_leg < on_way:
            target["needs"] = {"label": progress.label(progress.active + glide.climb_leg),
                               "m": round(glide.climb_m, 1)}
        else:
            deepest = 0.0
            for i in range(on_way):
                over = height_over(msl, self.task.points[progress.active + i].elev_m)
                if over is not None and glide.spent_m[i] - over > deepest:
                    deepest = glide.spent_m[i] - over
                    target["under"] = {"label": progress.label(progress.active + i), "m": round(deepest, 1)}
        return glide.ddh_m, glide.ttg_s

    # --- THERMAL by itself -------------------------------------------------------------

    def _auto_screen(self, t):
        st = self.settings
        turning = self.hud.aid.turning
        if turning:
            if self._turn_since is None or turning != self._turn_way or t < self._turn_since:
                self._turn_since, self._turn_way = t, turning
            self._straight_since = None
            if not self.auto_thermal and t - self._turn_since >= AUTO_IN_S:
                self.auto_thermal = True
                self._auto_back = st.computer_screen if st.computer_screen != "thermal" else None
                st.computer_screen = "thermal"
            return
        self._turn_since = None
        if not self.auto_thermal:
            return
        if self._straight_since is None or t < self._straight_since:
            self._straight_since = t
        elif t - self._straight_since >= AUTO_OUT_S:
            self._end_auto_thermal()

    def _end_auto_thermal(self):
        """The pilot's screen back, if THERMAL came by itself and they have chosen none since."""
        st = self.settings
        self.auto_thermal = False
        if self._auto_back is not None and st.computer_screen == "thermal":
            st.computer_screen = self._auto_back
        self._auto_back = None

    @property
    def _auto_back(self):
        """The screen THERMAL by itself goes back to, None to stay. Kept in the settings, unsaved,
        so that what is saved meanwhile is the pilot's screen and not the automatic THERMAL."""
        return self.settings.pilot_screen

    @_auto_back.setter
    def _auto_back(self, screen):
        self.settings.pilot_screen = screen

    def _screen_chosen(self):
        """The pilot chose a screen: an automatic THERMAL does not take it back."""
        self._auto_back = None

    # --- the computers' commands --------------------------------------------------------

    def on_command(self, commandRef, phase, name):
        if phase == xp.CommandBegin:
            try:
                if self.wanted or self.linked and name in ("target_next", "target_prev"):
                    self.command(name)
            except Exception:
                self._fail(f"its command {name}")
        return 1

    def command(self, name):
        st = self.settings
        if name in ("screen_next", "screen_prev"):
            step = 1 if name == "screen_next" else -1
            if st.computer_layout == "glide":
                at = COMPUTER_SCREENS.index(st.computer_screen) if st.computer_screen in COMPUTER_SCREENS else 0
                st.computer_screen = COMPUTER_SCREENS[(at + step) % len(COMPUTER_SCREENS)]
                self._screen_chosen()
            else:
                at = DO_VIEWS.index(st.computer_view) if st.computer_view in DO_VIEWS else 0
                st.computer_view = DO_VIEWS[(at + step) % len(DO_VIEWS)]
            self.on_settings_changed()
        elif name in PAGE_COMMANDS:
            self._key_number += 1
            self._keys = (self._keys + [[self._key_number, name]])[-KEYS_KEPT:]
        elif name in ("target_next", "target_prev") and self.progress is not None:
            self.progress.browse(1 if name == "target_next" else -1)

    # --- callbacks from the page and from CEF ------------------------------------------

    def on_setup(self, windowID, json_str, refCon):
        self.requests += 1
        st = self.settings
        return json.dumps({"tiles": st.map_tiles, "attribution": st.map_attribution, "max_zoom": MAX_ZOOM})

    def on_state(self, windowID, json_str, refCon):
        self.requests += 1
        self.state_calls += 1
        return self._state

    def on_tasks(self, windowID, json_str, refCon):
        self.requests += 1
        return self._tasks_json

    def on_task(self, windowID, json_str, refCon):
        self.requests += 1
        return self._task_json

    def on_track(self, windowID, json_str, refCon):
        """The points the page does not have: it says its epoch and the number of its next point."""
        try:
            self.requests += 1
            try:
                request = json.loads(json_str)
            except ValueError:
                request = None
            if not isinstance(request, dict):
                request = {}
            return self.track.json_from(request.get("epoch"), request.get("from"))
        except Exception:
            self._fail("xpg_track")
            return '{"epoch":-1,"from":0,"n":0,"more":false,"points":[]}'

    def on_do(self, windowID, json_str, refCon):
        try:
            self.requests += 1
            try:
                request = json.loads(json_str)
            except ValueError:
                return '{"ok": false, "error": "not JSON"}'
            cmd = request.get("cmd") if isinstance(request, dict) else None
            if cmd == "release_keys":
                self._release_keys = True  # done by the next tick, outside CEF's call
            elif cmd == "set" and request.get("view") in DO_VIEWS:
                if self.settings.computer_view != request["view"]:
                    self.settings.computer_view = request["view"]
                    self.on_settings_changed()
            elif cmd == "set" and request.get("screen") in COMPUTER_SCREENS:
                if self.settings.computer_screen != request["screen"]:
                    self.settings.computer_screen = request["screen"]
                    self._screen_chosen()
                    self.on_settings_changed()
            elif cmd == "target" and request.get("delta") in (-1, 1) and not isinstance(request.get("delta"), bool):
                self._actions.append({"cmd": "target", "delta": request["delta"]})  # by the next tick
            elif cmd in TASK_ACTIONS:
                action = {"cmd": cmd}
                if cmd == "load_task":
                    file, index, key = request.get("file"), request.get("index"), request.get("key")
                    if (not isinstance(file, str) or not isinstance(index, int) or isinstance(index, bool)
                            or not isinstance(key, str) or not key or len(key) > 64):
                        return '{"ok": false, "error": "no such task"}'
                    if file not in self._task_files():  # removed or renamed since the list was made
                        self._actions.append({"cmd": "list_tasks", "note": GONE_NOTE})
                        return '{"ok": false, "error": "no such task"}'
                    action.update(file=file, index=index, key=key)
                if cmd in ("load_task", "clear_task"):
                    over = request.get("over")
                    action["over"] = over if isinstance(over, int) and not isinstance(over, bool) else None
                elif cmd in ("next_point", "prev_point"):
                    at = request.get("only_at")  # where the task stood on the page: [its rev, its place]
                    if isinstance(at, list) and len(at) == 2 and all(type(n) is int for n in at):
                        action["only_at"] = at
                flight = request.get("flight")  # the page's; one that does not say asks it of this one
                action["flight"] = flight if isinstance(flight, str) else self.link.flight
                self._actions.append(action)  # done by the next tick, outside CEF's call
            elif cmd == "log":
                self.log("Flight Computer page: " + str(request.get("text", ""))[:300])
            else:
                return '{"ok": false, "error": "unknown command"}'
            return '{"ok": true}'
        except Exception:
            self._fail("xpg_do")
            return '{"ok": false, "error": "failed"}'

    def on_load(self, windowID, url, refCon):
        if url.startswith("about:"):  # CEF's own blank page before ours (XPPython3's documentation)
            return
        # It can fire twice for one load (seen in the lab, 2026-11-17): the second only restarts the watch.
        self.loaded = 1
        self._loaded_at = time.monotonic()
        self._requests_at_load = self.requests

    def on_load_error(self, windowID, url, error, refCon):
        if not self._error_logged:
            self._error_logged = True
            self.log(f"Flight Computer: its page did not load ({url}): {error}")
