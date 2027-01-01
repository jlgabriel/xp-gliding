"""The Flight Computer (adapter/computer.py) with a fake `xp` that has browser windows.

Not a simulation of X-Plane's browser: it checks the life cycle the stage 0 lab found (the close
box only hides, so a closed window is destroyed; functions before the URL; the keyboard handed
back after a click; a page that does not answer reloaded once), the Instrument submenu, that the
two instruments share one set of instruments, and that a failure stops only the Flight Computer.
"""

import importlib
import json
import math
import pathlib
import re
import sys
import time

import pytest

from test_plugin_smoke import ADAPTER_MODULES, DATA, OWN_STYLES, dataref, make_fake_xp

ROOT = pathlib.Path(__file__).resolve().parents[1]

ASK21 = "Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf"


def add_browser(xp):
    """Browser windows as X-Plane 12.4.4 and XPPython3 4.8.0 have them, recorded."""
    xp.WindowContentTypeBrowser = "browser"
    xp.WindowDecorationRoundRectangle = "round"
    xp.WindowLayerFloatingWindows = "floating"
    xp.windows = {}  # id -> dict
    xp.calls_log = []
    counter = iter(range(1, 1000))

    def create(left, top, right, bottom, visible=0, **kw):
        wid = next(counter)
        xp.windows[wid] = {"geometry": [left, top, right, bottom], "visible": visible, "kw": kw,
                           "functions": [], "url": None, "refreshed": 0, "popped": 0}
        xp.calls_log.append(("create", wid))
        return wid

    def add_function(wid, name, function, refCon=None):
        w = xp.windows[wid]
        assert w["url"] is None, "a function added after the URL is ignored by X-Plane"
        w["functions"].append((name, function))

    def set_url(wid, url):
        xp.windows[wid]["url"] = url

    def destroy(wid):
        xp.calls_log.append(("destroy", wid))
        del xp.windows[wid]

    xp.createWindowEx = create
    xp.windowAddBrowserFunction = add_function
    xp.windowSetURL = set_url
    xp.windowRefresh = lambda wid, ignoreCache=0: xp.windows[wid].__setitem__(
        "refreshed", xp.windows[wid]["refreshed"] + 1)
    xp.destroyWindow = destroy
    xp.setWindowTitle = lambda wid, title: xp.windows[wid].__setitem__("title", title)
    xp.setWindowResizingLimits = lambda wid, *limits: None
    xp.getWindowIsVisible = lambda wid: xp.windows[wid]["visible"]
    xp.setWindowIsVisible = lambda wid, visible: wid in xp.windows and xp.windows[wid].__setitem__("visible", visible)
    xp.getWindowGeometry = lambda wid: tuple(xp.windows[wid]["geometry"])
    xp.windowIsPoppedOut = lambda wid: xp.windows[wid]["popped"]
    xp.getScreenBoundsGlobal = lambda: (0, 1440, 2560, 0)
    xp.takeKeyboardFocus = lambda wid: xp.calls_log.append(("focus", wid))
    xp.WindowPositionFree = "free"
    xp.WindowVR = "vr"
    xp.windowIsInVR = lambda wid: int(xp.windows[wid].get("vr", False))

    def set_mode(wid, mode, index=-1):
        assert mode in ("free", "vr")
        xp.calls_log.append(("mode", wid, mode))
        xp.windows[wid]["vr"] = mode == "vr"
        if mode == "vr":
            xp.windows[wid]["geometry"] = [-9000, 0, -8500, -400]  # no place on the monitor
        xp.windows[wid]["popped"] = 0

    def set_geometry(wid, left, top, right, bottom):
        xp.windows[wid]["geometry"] = [left, top, right, bottom]

    xp.setWindowPositioningMode = set_mode
    xp.setWindowGeometry = set_geometry


def start(tmp_path, monkeypatch, browser=True, config=None):
    data = dict(DATA)
    data["acf_path"] = ASK21
    data["sim/flightmodel/position/local_vx"] = 0.0
    data["sim/flightmodel/position/local_vz"] = -25.0
    xp = make_fake_xp(tmp_path, data)
    if browser:
        add_browser(xp)
    if config is not None:
        folder = tmp_path / "Output" / "xp-gliding"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.json").write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setitem(sys.modules, "xp", xp)
    for mod in ADAPTER_MODULES:
        sys.modules.pop(mod, None)
    plugin_mod = importlib.import_module("xp_gliding.adapter.plugin")
    plugin_mod.OWN_STYLES = str(tmp_path / OWN_STYLES)
    # The tasks folder holds only what a test writes: the example task is test_plugin_smoke's.
    plugin_mod.EXAMPLE_TASKS = str(tmp_path / "no examples")
    pi = plugin_mod.PythonInterface()
    pi.XPluginStart()
    pi.XPluginEnable()
    pi.hud._load_drawing = lambda: setattr(pi.hud, "window", "hud window")
    pi.hud._drop_drawing = lambda: setattr(pi.hud, "window", None)
    return pi, xp, data


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    pi, xp, data = start(tmp_path, monkeypatch)
    yield pi, xp, data
    pi.XPluginDisable()
    pi.XPluginStop()
    assert not xp.windows  # no window left behind


def choose(xp, label):
    menu = xp.menus["Instruments"]
    refcon = next(refcon for name, refcon in menu["items"] if name == label)
    menu["handler"]("Instruments", refcon)


def ticked(xp):
    menu = xp.menus["Instruments"]
    return [menu["items"][k][0] for k in sorted(menu["checked"])]


def saved(pi):
    with open(pi.config_path, encoding="utf-8") as f:
        return json.load(f)


def the_window(xp):
    (wid, window), = xp.windows.items()
    return wid, window


def call(window, name, arg=None):
    function = dict(window["functions"])[name]
    return function(None, json.dumps(arg if arg is not None else {}), None)


def tick(pi, seconds=0.1):
    """A tick of the Flight Computer's loop, `seconds` after the last: on the clock the computer
    itself uses (time.monotonic), moved on by each test's own offset so that tests need not wait."""
    pi.test_later = getattr(pi, "test_later", 0.0) + seconds
    pi.computer.tick(time.monotonic() + pi.test_later)


def test_the_instrument_submenu_keeps_at_most_one_on_and_is_saved(plugin):
    pi, xp, data = plugin
    assert [name for name, _ in xp.menus["Instruments"]["items"]] == ["Soaring HUD", "Flight Computer",
                                                                      "Glide Computer", "None", "-", "Units",
                                                                      "Speed unit", "MacCready", "X-Plane's audio vario"]
    assert ticked(xp) == ["Soaring HUD"]  # a fresh install shows the HUD, as before
    choose(xp, "Flight Computer")
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (False, True)
    assert ticked(xp) == ["Flight Computer"]
    assert saved(pi)["computer_enabled"] is True and saved(pi)["hud_enabled"] is False
    choose(xp, "Glide Computer")
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled, pi.settings.computer_layout) == (False, True, "glide")
    assert ticked(xp) == ["Glide Computer"] and saved(pi)["computer_layout"] == "glide"
    choose(xp, "Flight Computer")
    assert pi.settings.computer_layout == "flight" and ticked(xp) == ["Flight Computer"]
    choose(xp, "None")
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (False, False) and ticked(xp) == ["None"]
    choose(xp, "Soaring HUD")
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (True, False)


def test_each_instruments_command_turns_the_other_off(plugin):
    pi, xp, data = plugin
    for cmd in ("xp_gliding/computer/toggle", "xp_gliding/hud/toggle"):
        assert cmd not in dict(xp.menus["XP-Gliding"]["items"]).values()  # the submenu, not items
    handler, name = xp.handlers["xp_gliding/computer/toggle"]
    handler("xp_gliding/computer/toggle", xp.CommandBegin, name)
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (False, True)
    handler("xp_gliding/computer/toggle", xp.CommandBegin, name)
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (False, False)
    handler, name = xp.handlers["xp_gliding/hud/toggle"]
    handler("xp_gliding/hud/toggle", xp.CommandBegin, name)
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (True, False)
    assert ticked(xp) == ["Soaring HUD"]
    glide, name = xp.handlers["xp_gliding/glide_computer/toggle"]
    glide("xp_gliding/glide_computer/toggle", xp.CommandBegin, name)
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled, pi.settings.computer_layout) == (False, True, "glide")
    handler, name = xp.handlers["xp_gliding/computer/toggle"]
    handler("xp_gliding/computer/toggle", xp.CommandBegin, name)  # the other computer: switched to it
    assert pi.settings.computer_enabled and pi.settings.computer_layout == "flight"
    handler("xp_gliding/computer/toggle", xp.CommandBegin, name)
    assert not pi.settings.computer_enabled and ticked(xp) == ["None"]


def test_both_on_in_the_file_leaves_the_computer_alone(tmp_path, monkeypatch):
    pi, xp, data = start(tmp_path, monkeypatch, config={"hud_enabled": True, "computer_enabled": True})
    tick(pi)
    pi.hud.tick()
    assert len(xp.windows) == 1 and pi.hud.window is None
    assert ticked(xp) == ["Flight Computer"]
    pi.XPluginDisable()
    pi.XPluginStop()


def test_without_browser_windows_the_entry_is_greyed_and_the_hud_stands_in(tmp_path, monkeypatch):
    pi, xp, data = start(tmp_path, monkeypatch, browser=False,
                         config={"hud_enabled": False, "computer_enabled": True})
    assert not pi.computer.available and dataref(xp, "computer/available") == 0
    assert {1, 2} <= xp.menus["Instruments"]["disabled"]
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (True, False)
    choose(xp, "Flight Computer")
    assert (pi.settings.hud_enabled, pi.settings.computer_enabled) == (True, False)
    handler, name = xp.handlers["xp_gliding/computer/toggle"]
    handler("xp_gliding/computer/toggle", xp.CommandBegin, name)
    assert not pi.settings.computer_enabled
    pi.computer.tick(1.0)
    pi.XPluginDisable()
    pi.XPluginStop()


def test_the_window_is_a_browser_with_its_functions_before_its_page(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    assert window["kw"]["contentType"] == "browser" and window["visible"] == 1
    assert [name for name, _ in window["functions"]] == ["xpg_setup", "xpg_state", "xpg_track", "xpg_do",
                                                         "xpg_tasks", "xpg_task"]
    assert window["url"].startswith("file:///") and window["url"].endswith("/xp_gliding/web/index.html")
    assert window["title"] == "XP-Gliding Flight Computer"
    assert dataref(xp, "computer/window") == 1


def test_the_hud_is_hidden_and_its_instruments_run_for_the_computer(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    for _ in range(30):
        data["sim/time/total_running_time_sec"] += 0.1
        data["sim/flightmodel/position/elevation"] -= 0.1
        tick(pi)
        pi.hud.tick()
    assert pi.hud.window is None  # never made
    assert dataref(xp, "hud/te_ms") == pytest.approx(-1.0, abs=0.01)
    wid, window = the_window(xp)
    state = json.loads(call(window, "xpg_state"))
    # The same numbers as the HUD's datarefs: one set of instruments.
    assert state["te_ms"] == pytest.approx(dataref(xp, "hud/te_ms"), abs=0.01)
    assert state["avg_ms"] == pytest.approx(dataref(xp, "hud/average_ms"), abs=0.01)
    assert state["valid"] is True and state["units"] == "metric" and state["poll_hz"] == 5
    assert state["speed_units"] == "kmh"  # the units' own, until another is chosen
    assert state["track_deg"] == pytest.approx(0.0) and state["gs_ms"] == pytest.approx(25.0)
    assert state["local_s"] == data["sim/time/local_time_sec"]  # for the clock
    assert state["ias_ms"] == pytest.approx(48.6 * 0.514444, abs=0.01)
    assert state["top_m"] is not None
    assert dataref(xp, "computer/requests") == 1
    pi.settings.speed_units = "kt"
    for _ in range(sys.modules["xp_gliding.adapter.computer"].SNAPSHOT_EVERY):
        tick(pi)  # the state is made every few ticks
    assert json.loads(call(window, "xpg_state"))["speed_units"] == "kt"
    pi.settings.speed_units = "units"
    # Back to the HUD: the window goes, the HUD shows again.
    choose(xp, "Soaring HUD")
    tick(pi)
    pi.hud.tick()
    assert not xp.windows and pi.hud.window == "hud window"


def test_top_is_left_out_without_our_thermals(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    pi.settings.thermals_enabled = False
    pi.hud.top_m = 500.0
    tick(pi)
    tick(pi)
    wid, window = the_window(xp)
    assert json.loads(call(window, "xpg_state"))["top_m"] is None


def test_the_close_box_closes_the_flight_computer_and_keeps_its_place(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    window["geometry"] = [300, 1200, 900, 700]  # the pilot moved and resized it
    window["visible"] = 0  # then clicked its close box, which only hides it
    for _ in range(5):  # looked at twice a second
        tick(pi)
    assert not xp.windows and not pi.settings.computer_enabled
    assert ticked(xp) == ["None"]
    assert saved(pi)["computer_enabled"] is False
    assert saved(pi)["computer_window"] == [300, 1200, 900, 700]
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    assert window["geometry"] == [300, 1200, 900, 700]  # where it was


@pytest.mark.parametrize("label", ["Flight Computer", "Glide Computer"])
def test_opened_in_vr_it_goes_to_the_headset(plugin, label, capsys):
    pi, xp, data = plugin
    data["sim/graphics/VR/enabled"] = 1
    choose(xp, label)
    tick(pi)
    wid, window = the_window(xp)
    assert xp.windowIsInVR(wid) and window["url"]
    window["kw"]["browserLoadFinished"](wid, window["url"], None)
    for _ in range(150):
        call(window, "xpg_state")
        tick(pi)
    assert xp.calls_log.count(("mode", wid, "vr")) == 1  # never put back in front of the pilot
    assert capsys.readouterr().out.count("in VR 5 s after try 1 (page loaded: yes") == 1
    window["visible"] = 0  # its close box
    for _ in range(5):
        tick(pi)
    assert not xp.windows and saved(pi)["computer_window"] == []  # VR's place is not the monitor's


def test_into_vr_and_back_keeps_the_page_and_the_place_on_the_monitor(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    rect = [270, 1160, 840, 700]
    window["geometry"] = list(rect)  # moved, and VR begins before the place has settled
    for _ in range(5):
        tick(pi)
    assert saved(pi)["computer_window"] == []
    data["sim/graphics/VR/enabled"] = 1
    window["geometry"] = [0, 400, 480, 0]  # X-Plane's own rearranging for VR, if any
    for _ in range(5):
        tick(pi)
    assert xp.windowIsInVR(wid) and saved(pi)["computer_window"] == rect
    choose(xp, "Glide Computer")
    for _ in range(20):
        tick(pi)
    assert state_of(window)["layout"] == "glide" and xp.windowIsInVR(wid)
    data["sim/graphics/VR/enabled"] = 0
    for _ in range(20):
        tick(pi)
    assert the_window(xp)[0] == wid and not xp.windowIsInVR(wid)
    assert window["geometry"] == rect and window["refreshed"] == 0
    assert saved(pi)["computer_window"] == rect
    assert xp.calls_log.count(("mode", wid, "free")) == 1


def test_not_taken_to_vr_it_is_tried_a_few_times_and_logged(plugin, capsys):
    pi, xp, data = plugin
    tries = []
    xp.setWindowPositioningMode = lambda wid, mode, index: tries.append(mode)
    data["sim/graphics/VR/enabled"] = 1
    choose(xp, "Flight Computer")
    for _ in range(300):
        tick(pi)
    assert tries == ["vr"] * 3
    assert capsys.readouterr().out.count("not in VR 5 s after try") == 3
    assert pi.computer.window_open and not pi.computer.failed


def test_a_move_into_vr_that_raises_is_tried_again_and_stops_nothing(plugin, capsys):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    rect = list(window["geometry"])
    move, raised = xp.setWindowPositioningMode, []

    def refuse(wid, mode, index=-1):
        if len(raised) < 1:
            raised.append(mode)
            raise RuntimeError("not now")
        move(wid, mode, index)

    def on(seconds):
        for _ in range(round(seconds / 0.1)):
            call(window, "xpg_state")
            tick(pi)

    xp.setWindowPositioningMode = refuse
    data["sim/graphics/VR/enabled"] = 1
    on(1.0)
    assert raised == ["vr"] and not xp.windowIsInVR(wid) and not pi.computer.failed
    on(6.0)
    assert xp.windowIsInVR(wid) and the_window(xp)[0] == wid
    raised.clear()
    data["sim/graphics/VR/enabled"] = 0
    on(1.0)
    assert raised == ["free"] and xp.windowIsInVR(wid)
    on(6.0)
    assert not xp.windowIsInVR(wid) and window["geometry"] == rect
    assert saved(pi)["computer_window"] == []  # VR's place was never taken for the monitor's
    assert window["refreshed"] == 0 and not pi.computer.failed
    out = capsys.readouterr().out
    assert "try 1 of 3 to move its window into VR failed" in out
    assert "try 1 of 3 to move its window back from VR failed" in out


def test_moves_that_always_raise_are_given_up_and_the_computer_goes_on(plugin, capsys):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    tries = []

    def refuse(wid, mode, index=-1):
        tries.append(mode)
        raise RuntimeError("never")

    xp.setWindowPositioningMode = refuse
    for enabled in (1, 0):
        data["sim/graphics/VR/enabled"] = enabled
        for _ in range(300):
            tick(pi)
    assert tries == ["vr"] * 3 + ["free"] * 3
    assert the_window(xp)[0] == wid and not pi.computer.failed and saved(pi)["computer_window"] == []


@pytest.mark.parametrize("into", [True, False])
def test_a_page_that_stops_asking_after_a_vr_move_is_reloaded_once(plugin, capsys, into):
    pi, xp, data = plugin
    data["sim/graphics/VR/enabled"] = int(not into)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    window["kw"]["browserLoadFinished"](wid, window["url"], None)
    for _ in range(120):
        call(window, "xpg_state")
        tick(pi)
    data["sim/graphics/VR/enabled"] = int(into)
    tick(pi)
    call(window, "xpg_do", {"cmd": "release_keys"})  # a call, but not for the readings
    data["sim/time/paused"] = 1
    for _ in range(200):
        tick(pi)
    assert window["refreshed"] == 0  # paused: not judged
    data["sim/time/paused"] = 0
    for _ in range(200):
        tick(pi)
    assert window["refreshed"] == 1
    window["kw"]["browserLoadFinished"](wid, window["url"], None)
    for _ in range(300):
        tick(pi)
    assert window["refreshed"] == 1  # once for the move, answered or not
    assert capsys.readouterr().out.count("stopped asking for its readings") == 1


def test_a_short_silence_after_a_vr_move_is_not_a_page_stopped(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    window["kw"]["browserLoadFinished"](wid, window["url"], None)
    call(window, "xpg_state")
    tick(pi)
    data["sim/graphics/VR/enabled"] = 1
    for _ in range(70):  # 7 s: one look without a call
        tick(pi)
    for _ in range(200):
        call(window, "xpg_state")
        tick(pi)
    assert window["refreshed"] == 0


def test_a_place_off_the_screen_is_not_used(plugin):
    pi, xp, data = plugin
    pi.settings.computer_window = [5000, 1200, 5400, 800]  # a monitor that is gone
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    assert window["geometry"] == [120, 1280, 600, 860]


def test_a_moved_window_is_saved_once_it_stays_put(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    for x in range(100, 200, 20):  # a drag
        window["geometry"] = [x, 1200, x + 480, 780]
        tick(pi)
    assert saved(pi)["computer_window"] == []
    for _ in range(20):
        tick(pi)
    assert saved(pi)["computer_window"] == [180, 1200, 660, 780]
    window["popped"] = 1  # popped out: its own OS window, nothing to save
    window["geometry"] = [100010, 710, 101010, 10]
    for _ in range(20):
        tick(pi)
    assert pi.settings.computer_window == [180, 1200, 660, 780]


def test_a_popped_out_window_is_put_back_inside_x_plane(plugin, capsys):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    placed = list(window["geometry"])
    window["popped"] = 1  # the pilot popped it out, and X-Plane moved it far out of its desktop
    window["geometry"] = [100010, 430, 100490, 10]
    for _ in range(5):
        tick(pi)
    assert window["popped"] == 0 and window["geometry"] == placed
    window["popped"] = 1  # again: put back again, said once in the log
    for _ in range(5):
        tick(pi)
    assert window["popped"] == 0
    assert capsys.readouterr().out.count("kept inside X-Plane") == 1
    for _ in range(20):
        tick(pi)
    assert saved(pi)["computer_window"] == []  # its place was never the popped-out one


def test_after_a_click_the_keyboard_goes_back_to_the_sim(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    assert json.loads(call(window, "xpg_do", {"cmd": "release_keys"})) == {"ok": True}
    assert ("focus", 0) not in xp.calls_log  # not from CEF's call: the next tick does it
    tick(pi)
    assert xp.calls_log[-2:] == [("focus", wid), ("focus", 0)]
    tick(pi)
    assert xp.calls_log[-2:] == [("focus", wid), ("focus", 0)]  # once per click


def test_the_page_may_set_its_view_and_nothing_else(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    assert json.loads(call(window, "xpg_do", {"cmd": "set", "view": "map"}))["ok"] is True
    assert pi.settings.computer_view == "map" and saved(pi)["computer_view"] == "map"
    assert json.loads(call(window, "xpg_do", {"cmd": "set", "view": "flight"}))["ok"] is True
    assert json.loads(call(window, "xpg_do", {"cmd": "set", "view": "../../etc"}))["ok"] is False
    assert json.loads(call(window, "xpg_do", {"cmd": "delete_everything"}))["ok"] is False
    assert json.loads(dict(window["functions"])["xpg_do"](None, "not json", None))["ok"] is False
    assert pi.settings.computer_view == "flight" and not pi.computer.failed


def test_a_page_that_does_not_answer_after_loading_is_reloaded_once(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    on_load = window["kw"]["browserLoadFinished"]
    on_load(wid, "about:blank", None)  # CEF's own blank page first: ignored
    assert dataref(xp, "computer/loaded") == 0
    on_load(wid, window["url"], None)
    on_load(wid, window["url"], None)  # it can come twice for one load
    assert dataref(xp, "computer/loaded") == 1
    tick(pi, seconds=-pi.test_later)  # back to the load's own time: not yet overdue
    assert window["refreshed"] == 0
    tick(pi, seconds=5.0)  # no call for 5 s: window.xplane was missing
    assert window["refreshed"] == 1
    on_load(wid, window["url"], None)
    call(window, "xpg_state")  # now the page answers
    tick(pi, seconds=5.0)
    assert window["refreshed"] == 1


def test_a_page_that_answers_is_left_alone(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    window["kw"]["browserLoadFinished"](wid, window["url"], None)
    call(window, "xpg_state")
    tick(pi, seconds=5.0)
    assert window["refreshed"] == 0


def test_the_computer_needs_a_glider_and_the_plugin_enabled(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    assert xp.windows
    pi.settings.enabled = False
    tick(pi)
    assert not xp.windows and pi.settings.computer_enabled  # gone, but still chosen
    pi.settings.enabled = True
    pi.hud.eligible = False
    tick(pi)
    assert not xp.windows and not pi.hud.also_wanted


def test_a_failure_stops_the_computer_and_nothing_else(plugin, capsys):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    del data["sim/flightmodel/position/local_vx"]  # the snapshot fails
    for _ in range(3):
        assert pi.computer.on_loop(0.1, 0.1, 0, None) == pytest.approx(0.1)
    out = capsys.readouterr().out
    assert out.count("Flight Computer stopped") == 1
    assert pi.computer.failed and not xp.windows and not pi.hud.also_wanted
    # The thermals go on.
    data["sim/flightmodel/position/local_vx"] = 0.0
    assert pi.flight_loop(0.016, 0.016, 0, None) == -1


def test_a_window_that_will_not_open_is_tried_again_later(plugin, capsys):
    pi, xp, data = plugin
    refused = []

    def limits(wid, *sizes):  # as X-Plane 12.4.4 did with a flight loading under its main menu
        if len(refused) < 2:
            refused.append(wid)
            raise RuntimeError("XPLMSetWindowResizingLimits is available only in XPLM300 and up.")

    xp.setWindowResizingLimits = limits
    choose(xp, "Flight Computer")
    pi.computer.tick(100.0)
    assert not xp.windows and pi.computer.window is None and not pi.computer.failed
    assert pi.computer.open_failures == 1
    pi.computer.tick(102.0)  # too soon: no try
    assert len(refused) == 1 and not xp.windows
    pi.computer.tick(105.0)  # refused again, and not logged again
    assert len(refused) == 2 and not xp.windows
    pi.computer.tick(110.0)
    assert len(xp.windows) == 1 and pi.computer.open_failures == 0
    out = capsys.readouterr().out
    assert out.count("window did not open") == 1 and "opened, after 2 tries" in out
    assert pi.settings.computer_window == []  # a window that never opened leaves no place saved


def test_disabling_the_plugin_destroys_the_window(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    assert xp.windows
    pi.XPluginDisable()
    assert not xp.windows
    pi.XPluginEnable()
    tick(pi)
    assert xp.windows


def test_a_slower_poll_reaches_the_page_through_the_snapshot(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    dataref(xp, "computer/poll_hz", 2)
    tick(pi)
    wid, window = the_window(xp)
    assert json.loads(call(window, "xpg_state"))["poll_hz"] == 2


# --- the map's track (nav/track.py) and setup ----------------------------------------------------


def fly(pi, data, seconds, step=0.1, north_ms=25.0):
    """The glider flies north at north_ms: the computer's ticks with the simulator's time and place."""
    for _ in range(round(seconds / step)):
        data["sim/time/total_running_time_sec"] += step
        data["sim/flightmodel/position/latitude"] += north_ms * step / 111195.0
        tick(pi, step)


def test_the_track_has_the_climb_the_vario_measured(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    vario = pi.computer.hud.vario
    msl = data["sim/flightmodel/position/elevation"]
    for k in range(60):  # climbing 1.5 m/s at a steady 25 m/s, the vario sampled as the HUD does
        data["sim/time/total_running_time_sec"] += 0.1
        data["sim/flightmodel/position/latitude"] += 2.5 / 111195.0
        data["sim/flightmodel/position/elevation"] = msl + 0.15 * (k + 1)
        vario.update(data["sim/time/total_running_time_sec"], data["sim/flightmodel/position/elevation"],
                     25.0, 90.0, 0.0, 600.0)
        tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_state")
    got = json.loads(call(window, "xpg_track", {"epoch": None, "from": 0}))
    climbs = [climb for lat, lon, m, climb in got["points"]]
    assert climbs[-3:] == [1.5, 1.5, 1.5]


def test_the_page_is_told_the_maps_tiles_and_their_attribution(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    setup = json.loads(call(window, "xpg_setup"))
    assert setup["tiles"] == "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png"
    assert "OpenStreetMap" in setup["attribution"] and "OpenTopoMap" in setup["attribution"]
    assert setup["max_zoom"] == 17


def test_the_track_is_kept_once_a_second_and_the_page_gets_it_in_pieces(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    fly(pi, data, 10.0)
    wid, window = the_window(xp)
    state = json.loads(call(window, "xpg_state"))
    epoch = pi.computer.track.epoch  # the aircraft's loading started one
    assert 9 <= state["track_n"] <= 10 and state["track_epoch"] == epoch
    got = json.loads(call(window, "xpg_track", {"epoch": None, "from": 0}))
    assert got["epoch"] == epoch and got["from"] == 0 and len(got["points"]) == got["n"] == pi.computer.track.count
    lats = [lat for lat, lon, msl, climb in got["points"]]
    climbs = [climb for lat, lon, msl, climb in got["points"]]
    assert climbs == [None] * len(climbs)  # the HUD's vario was never sampled: no climb, not a stale one
    assert lats == sorted(lats) and got["points"][0][1] == pytest.approx(-103.217)
    assert got["points"][0][2] == round(data["sim/flightmodel/position/elevation"])
    assert dataref(xp, "computer/track_shown") == got["n"]
    fly(pi, data, 3.0)
    more = json.loads(call(window, "xpg_track", {"epoch": epoch, "from": got["n"]}))
    assert more["from"] == got["n"] and len(more["points"]) == 3
    assert dataref(xp, "computer/track_n") == got["n"] + 3


def test_nothing_is_kept_while_paused_or_in_replay(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    fly(pi, data, 3.0)
    n = pi.computer.track.count
    data["sim/time/paused"] = 1
    fly(pi, data, 3.0)
    data["sim/time/paused"] = 0
    data["sim/time/is_in_replay"] = 1
    fly(pi, data, 3.0)
    assert pi.computer.track.count == n


def test_the_track_is_kept_with_the_window_closed_but_not_with_the_hud_chosen(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    pi.settings.enabled = False  # no window, the Flight Computer still chosen ... but not wanted
    fly(pi, data, 3.0)
    assert pi.computer.track.count == 0
    pi.settings.enabled = True
    fly(pi, data, 3.0)
    n = pi.computer.track.count
    assert n >= 2
    choose(xp, "Soaring HUD")
    fly(pi, data, 3.0)
    assert pi.computer.track.count == n


def test_a_jump_seen_by_the_instruments_starts_the_track_again(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    fly(pi, data, 5.0)
    assert pi.computer.track.count >= 4
    epoch = pi.computer.track.epoch
    pi.hud.reset_instruments()  # the plugin saw a jump, a placement or a new flight
    fly(pi, data, 2.0)
    wid, window = the_window(xp)
    assert json.loads(call(window, "xpg_state"))["track_epoch"] == epoch + 1
    got = json.loads(call(window, "xpg_track", {"epoch": epoch, "from": 5}))
    assert got["epoch"] == epoch + 1 and got["from"] == 0 and len(got["points"]) == pi.computer.track.count <= 2


def test_a_bad_track_request_gets_the_whole_track(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    fly(pi, data, 3.0)
    wid, window = the_window(xp)
    function = dict(window["functions"])["xpg_track"]
    for arg in ("not json", "[1, 2]", '{"from": "x"}'):
        got = json.loads(function(None, arg, None))
        assert got["from"] == 0 and len(got["points"]) == pi.computer.track.count
    assert not pi.computer.failed


def test_the_test_pilot_can_write_the_track_to_a_file(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    fly(pi, data, 4.0)
    dataref(xp, "computer/track_dump", 1)
    tick(pi)
    with open(pi.computer.track_path, encoding="utf-8") as f:
        dumped = json.load(f)
    assert dumped["n"] == len(dumped["points"]) == pi.computer.track.count
    t, lat, lon, msl = dumped["points"][0]
    assert lon == pytest.approx(-103.217) and dataref(xp, "computer/track_dump") == 0


# --- tasks ------------------------------------------------------------------------------------

START_LAT, START_LON = 32.6875, -103.217  # where the fake glider is, flying north (fly)


def cup_angle(value, positive, negative, width):
    hemisphere = positive if value >= 0 else negative
    value = abs(value)
    degrees = int(value)
    return f"{degrees:0{width}d}{(value - degrees) * 60.0:06.3f}{hemisphere}"


def write_tasks(tmp_path, name="short.cup"):
    """A task straight ahead of the glider: its start line 300 m north, a turn point 2 km past
    the start, the finish 4 km past it; with our default zones."""
    folder = tmp_path / "Output" / "xp-gliding" / "tasks"
    folder.mkdir(parents=True, exist_ok=True)
    lines = ["name,code,country,lat,lon,elev,style"]
    for label, north_m in (("Start", 300.0), ("Turn", 2300.0), ("Goal", 4300.0)):
        lat = START_LAT + north_m / 111195.0
        lines.append(f'"{label}",,,{cup_angle(lat, "N", "S", 2)},{cup_angle(START_LON, "E", "W", 3)},1000m,1')
    lines += ["-----Related Tasks-----", '"Short","Start","Start","Turn","Goal","Goal"',
              '"Other","Start","Start","Goal","Start"']
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "notes.txt").write_text("not a task file", encoding="utf-8")
    return folder


def load_request(tmp_path, index, file="short.cup"):
    """The page's load_task for task `index` of `file`, with its key as the list gives it."""
    from xp_gliding.nav import taskfiles
    from xp_gliding.nav.task import task_key
    found = taskfiles.load(str(tmp_path / "Output" / "xp-gliding" / "tasks" / file))
    return {"cmd": "load_task", "file": file, "index": index, "key": task_key(found.tasks[index])}


def state_of(window):
    return json.loads(call(window, "xpg_state"))


def test_the_picker_lists_the_task_files_and_loads_one(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    before = state_of(window)
    assert before["nav"] is None and before["task_rev"] == 0
    assert json.loads(call(window, "xpg_do", {"cmd": "list_tasks"}))["ok"]
    tick(pi), tick(pi)
    listed = json.loads(call(window, "xpg_tasks"))
    assert state_of(window)["tasks_rev"] == listed["rev"] > before["tasks_rev"]
    (entry,) = listed["files"]
    assert entry["file"] == "short.cup" and entry["error"] is None
    assert [(t["index"], t["name"], t["points"]) for t in entry["tasks"]] == [(0, "Short", 3), (1, "Other", 2)]
    assert entry["tasks"][0]["total_m"] == pytest.approx(4000.0, abs=5.0)
    assert listed["current"] is None
    assert json.loads(call(window, "xpg_do", load_request(tmp_path, 0)))["ok"]
    tick(pi), tick(pi)
    task = json.loads(call(window, "xpg_task"))
    assert task["name"] == "Short" and [p["role"] for p in task["points"]] == ["start", "point", "finish"]
    assert task["points"][0]["zone"]["kind"] == "line"
    state = state_of(window)
    assert state["task_rev"] == task["rev"] and state["nav"]["name"] == "Start" and state["nav"]["index"] == 0
    assert state["nav"]["dist_m"] == pytest.approx(300.0, abs=3.0)
    assert saved(pi)["computer_task"] == "short.cup#0"
    assert dataref(xp, "computer/nav_index") == 0
    call(window, "xpg_do", {"cmd": "list_tasks"})
    tick(pi)
    assert json.loads(call(window, "xpg_tasks"))["current"] == {"file": "short.cup", "index": 0}


def test_a_task_flown_takes_its_points_in_order(plugin, tmp_path, capsys):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    fly(pi, data, 20.0)  # 500 m: across the start line
    assert dataref(xp, "computer/nav_index") == 1 and state_of(window)["nav"]["started"]
    fly(pi, data, 60.0)  # 2 km on: inside the turn point's cylinder
    assert dataref(xp, "computer/nav_index") == 2
    fly(pi, data, 80.0)
    nav = state_of(window)["nav"]
    assert nav["finished"] and nav["task_left_m"] == 0.0 and nav["task_done"] == 1.0
    out = capsys.readouterr().out
    assert "start 'Start' taken (line)" in out and "point 1 'Turn' taken (zone)" in out
    assert "finish 'Goal' taken (zone)" in out


def write_plan(tmp_path, name="ssc.pln"):
    """A PLN soaring task (nav/pln.py) straight ahead of the glider: its start line 300 m north, at most
    5000 ft (1524 m); a turn point 2.3 km north, 1 km across, at most 4000 ft (1219.2 m); the
    finish 4.3 km north, at least 2000 ft (609.6 m)."""
    folder = tmp_path / "Output" / "xp-gliding" / "tasks"
    folder.mkdir(parents=True, exist_ok=True)

    def place(north_m):
        lat = START_LAT + north_m / 111195.0
        d, m = int(lat), (lat - int(lat)) * 60.0
        lon = abs(START_LON)
        e, n = int(lon), (lon - int(lon)) * 60.0
        return f"N{d}° {m:.6f}',W{e}° {n:.6f}',+003000.00"

    points = (("Hobbs", -1000.0), ("*Start+3000|5000x2000", 300.0), ("WP 1+3000|4000x1000", 2300.0),
              ("*Finish+3000/2000x1000", 4300.0), ("Hobbs", -1000.0))
    items = "".join(f'<ATCWaypoint id="{wid}"><ATCWaypointType>User</ATCWaypointType>'
                    f"<WorldPosition>{place(m)}</WorldPosition></ATCWaypoint>\n" for wid, m in points)
    (folder / name).write_text('<?xml version="1.0" encoding="UTF-8"?>\n<SimBase.Document><FlightPlan.FlightPlan>'
                               f"<Title>SSC check</Title>\n{items}</FlightPlan.FlightPlan></SimBase.Document>\n",
                               encoding="utf-8")
    return folder


def test_a_b21_flight_plan_is_listed_loaded_and_flown_within_its_height_limits(plugin, tmp_path, capsys):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    write_plan(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", {"cmd": "list_tasks"})
    tick(pi)
    listed = json.loads(call(window, "xpg_tasks"))
    assert [e["file"] for e in listed["files"]] == ["short.cup", "ssc.pln"]
    (entry,) = [e for e in listed["files"] if e["file"] == "ssc.pln"]
    assert [(t["index"], t["name"], t["points"]) for t in entry["tasks"]] == [(0, "SSC check", 3)]
    call(window, "xpg_do", {"cmd": "load_task", "file": "ssc.pln", "index": 0, "key": entry["tasks"][0]["key"]})
    tick(pi)
    task = json.loads(call(window, "xpg_task"))
    assert [p["max_m"] for p in task["points"]] == [1524.0, 1219.2, None]
    assert task["points"][2]["min_m"] == 609.6 and task["remarks"] == []
    assert saved(pi)["computer_task"] == "ssc.pln#0"
    data["sim/flightmodel/position/elevation"] = 1600.0
    fly(pi, data, 20.0)  # 500 m: across the start line, too high
    nav = state_of(window)["nav"]
    assert not nav["started"] and nav["height"] == "high" and nav["max_m"] == 1524.0
    assert "start 'Start' not taken: too high, 1600 m against at most 1524 m" in capsys.readouterr().out
    data["sim/flightmodel/position/latitude"] -= 400.0 / 111195.0  # put back south of the line
    pi.computer.progress.forget_place()
    data["sim/flightmodel/position/elevation"] = 1400.0
    fly(pi, data, 20.0)
    assert state_of(window)["nav"]["started"] and dataref(xp, "computer/nav_index") == 1
    fly(pi, data, 70.0)  # inside the turn point's cylinder, above its 1219 m
    assert dataref(xp, "computer/nav_index") == 1 and state_of(window)["nav"]["height"] == "high"
    data["sim/flightmodel/position/elevation"] = 1200.0
    fly(pi, data, 0.4)  # down into the band, still inside: taken
    assert dataref(xp, "computer/nav_index") == 2
    fly(pi, data, 100.0)
    assert state_of(window)["nav"]["finished"]
    out = capsys.readouterr().out
    assert "point 1 'WP 1' not taken: too high" in out and "point 1 'WP 1' taken (zone)" in out
    assert "finish 'Finish' taken (zone)" in out


@pytest.mark.parametrize("which", ["Flight Computer", "Glide Computer"])
def test_a_flight_plan_with_a_damaged_point_is_listed_with_the_reason(plugin, tmp_path, which):
    pi, xp, data = plugin
    path = write_plan(tmp_path) / "ssc.pln"
    head, wp1 = path.read_text(encoding="utf-8").split('id="WP 1', 1)
    path.write_text(head + 'id="WP 1' + re.sub(r"° [\d.]+'", "° 99'", wp1, count=1), encoding="utf-8")
    choose(xp, which)
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", {"cmd": "list_tasks"})
    tick(pi)
    (entry,) = json.loads(call(window, "xpg_tasks"))["files"]
    why = "no task: the place of 'WP 1' is not understood"
    assert entry == {"file": "ssc.pln", "tasks": [], "error": why}


def test_points_by_hand_and_clearing_the_task(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    call(window, "xpg_do", {"cmd": "next_point"})
    call(window, "xpg_do", {"cmd": "next_point"})
    tick(pi), tick(pi)
    assert state_of(window)["nav"]["name"] == "Goal"
    call(window, "xpg_do", {"cmd": "prev_point"})
    tick(pi), tick(pi)
    assert state_of(window)["nav"]["name"] == "Turn"
    rev = state_of(window)["task_rev"]
    call(window, "xpg_do", {"cmd": "clear_task", "over": rev})
    tick(pi), tick(pi)
    state = state_of(window)
    assert state["nav"] is None and state["task_rev"] == rev + 1
    assert json.loads(call(window, "xpg_task"))["name"] is None
    assert saved(pi)["computer_task"] == "" and dataref(xp, "computer/nav_index") == -1


def test_a_task_being_flown_is_lost_only_when_the_pilot_confirmed_it(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    other = load_request(tmp_path, 1)

    def do(request):
        assert json.loads(call(window, "xpg_do", request))["ok"]
        tick(pi), tick(pi)
        return pi.computer.task and pi.computer.task.name, json.loads(call(window, "xpg_tasks"))["note"]

    assert do(other) == ("Other", "")  # not begun: one click, as always
    assert do({"cmd": "clear_task"}) == (None, "")
    assert do({**load_request(tmp_path, 0), "over": None}) == ("Short", "")
    fly(pi, data, 20.0)  # across the start line
    progress, rev = pi.computer.progress, pi.computer.task_rev
    assert progress.started
    for over in ({}, {"over": None}, {"over": True}, {"over": "1"}):
        assert do({**other, **over}) == ("Short", "Not loaded: your task has just begun.")
        assert do({"cmd": "clear_task", **over}) == ("Short", "Not cleared: your task has just begun.")
    assert do({**other, "over": rev - 1}) == ("Short", "Not loaded: the task in use has changed.")
    assert do({"cmd": "clear_task", "over": rev - 1}) == ("Short", "Not cleared: the task in use has changed.")
    assert do({**other, "over": rev, "key": "0" * 12}) == (  # confirmed, but the file has it no more
        "Short", "That task is no longer in its file as listed: pick it again.")
    assert pi.computer.progress is progress and pi.computer.task_rev == rev  # nothing of it was lost
    assert saved(pi)["computer_task"] == "short.cup#0"
    assert do({**other, "over": rev}) == ("Other", "")
    assert do(load_request(tmp_path, 0)) == ("Short", "")  # the new one is not begun
    pi.computer.progress.started = pi.computer.progress.finished = True
    assert do(other) == ("Other", "")  # finished: nothing to lose


@pytest.mark.parametrize("late", [False, True])  # asked in the flight before and not done yet, or come after it
@pytest.mark.parametrize("begun", [False, True])
@pytest.mark.parametrize("cmd", ["clear_task", "load_task"])
def test_what_the_page_asked_in_one_flight_is_not_done_in_the_next(plugin, tmp_path, late, begun, cmd):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi), tick(pi)
    computer = pi.computer
    computer.progress.started = begun
    seen = state_of(window)["flight"]
    request = {**(load_request(tmp_path, 1) if cmd == "load_task" else {"cmd": cmd}), "flight": seen,
               "over": computer.task_rev if begun else None}
    if not late:
        call(window, "xpg_do", request)
    computer.new_flight()
    computer.progress.started = begun
    if late:
        call(window, "xpg_do", request)
    tick(pi), tick(pi)
    assert state_of(window)["flight"] != seen and computer.task.name == "Short"
    assert "a new flight has begun" in json.loads(call(window, "xpg_tasks"))["note"]
    call(window, "xpg_do", {**request, "flight": state_of(window)["flight"]})  # asked again in this one
    tick(pi)
    assert computer.task is None or computer.task.name == "Other"


def test_only_a_listed_file_and_a_task_in_it_can_be_loaded(plugin, tmp_path):
    pi, xp, data = plugin
    folder = write_tasks(tmp_path)
    (folder.parent / "outside.cup").write_text((folder / "short.cup").read_text(), encoding="utf-8")
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    for bad in ({"file": "../outside.cup", "index": 0}, {"file": "notes.txt", "index": 0},
                {"file": "short.cup", "index": "0"}, {"file": "short.cup", "index": True},
                {"file": "short.cup"}, {"file": None, "index": 0}):
        assert not json.loads(call(window, "xpg_do", {"cmd": "load_task", **bad}))["ok"], bad
    for bad in ({"file": "short.cup", "index": 0}, {"file": "short.cup", "index": 0, "key": ""},
                {"file": "short.cup", "index": 0, "key": 5}):
        assert not json.loads(call(window, "xpg_do", {"cmd": "load_task", **bad}))["ok"], bad
    assert json.loads(call(window, "xpg_do", {"cmd": "load_task", "file": "short.cup", "index": 7,
                                              "key": "0" * 12}))["ok"]
    tick(pi), tick(pi)
    assert pi.computer.task is None and state_of(window)["task_rev"] == 0 and not pi.computer.failed


def test_the_task_chosen_is_loaded_again_at_start(tmp_path, monkeypatch, capsys):
    write_tasks(tmp_path)
    pi, xp, data = start(tmp_path, monkeypatch, config={"computer_enabled": True, "hud_enabled": False,
                                                         "computer_task": "short.cup#1"})
    try:
        assert pi.computer.task is not None and pi.computer.task.name == "Other"
        assert "task 'Other' from short.cup: 2 points" in capsys.readouterr().out
    finally:
        pi.XPluginDisable()
        pi.XPluginStop()


def reorder_tasks(tmp_path, file="short.cup", rename=None):
    """Swap the file's two tasks, as a pilot editing it would; `rename` renames the first."""
    path = tmp_path / "Output" / "xp-gliding" / "tasks" / file
    lines = path.read_text(encoding="utf-8").splitlines()
    lines[-2], lines[-1] = lines[-1], lines[-2]
    if rename:
        lines[-1] = lines[-1].replace('"Short"', f'"{rename}"', 1)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_a_task_moved_in_its_file_after_the_list_is_still_the_one_loaded(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    request = load_request(tmp_path, 0)  # "Short" as listed, first in the file
    reorder_tasks(tmp_path)  # now second
    call(window, "xpg_do", request)
    tick(pi), tick(pi)
    assert pi.computer.task.name == "Short" and json.loads(call(window, "xpg_task"))["name"] == "Short"
    assert saved(pi)["computer_task"] == "short.cup#1"
    assert saved(pi)["computer_task_key"] == request["key"]
    listed = json.loads(call(window, "xpg_tasks"))  # the load made the list again
    assert listed["current"] == {"file": "short.cup", "index": 1} and listed["note"] == ""


def test_a_task_of_the_same_name_with_another_route_is_not_loaded(plugin, tmp_path, capsys):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    request = load_request(tmp_path, 0)  # "Short": Start, Turn, Goal
    reorder_tasks(tmp_path, rename="Other")  # both are "Other" now; the one first goes to Goal only
    reorder_tasks(tmp_path)  # and back in place: the number and the name match, the route not
    call(window, "xpg_do", request)
    tick(pi), tick(pi)
    assert pi.computer.task is None and state_of(window)["task_rev"] == 0
    listed = json.loads(call(window, "xpg_tasks"))
    assert listed["current"] is None and "pick it again" in listed["note"]
    assert "it was changed or removed" in capsys.readouterr().out


def test_a_saved_task_is_found_by_its_key_when_its_file_was_reordered(tmp_path, monkeypatch, capsys):
    write_tasks(tmp_path)
    key = load_request(tmp_path, 1)["key"]  # "Other"
    reorder_tasks(tmp_path)  # now first
    pi, xp, data = start(tmp_path, monkeypatch, config={"computer_enabled": True, "hud_enabled": False,
                                                         "computer_task": "short.cup#1",
                                                         "computer_task_key": key})
    try:
        assert pi.computer.task.name == "Other"
        assert "(now task 0 of the file)" in capsys.readouterr().out
        tick(pi)  # saved by the first tick: at start the plugin cannot save yet
        assert saved(pi)["computer_task"] == "short.cup#0" and saved(pi)["computer_task_key"] == key
    finally:
        pi.XPluginDisable()
        pi.XPluginStop()


def test_a_saved_task_no_longer_in_its_file_is_not_loaded(tmp_path, monkeypatch, capsys):
    write_tasks(tmp_path)
    pi, xp, data = start(tmp_path, monkeypatch, config={"computer_enabled": True, "hud_enabled": False,
                                                         "computer_task": "short.cup#1",
                                                         "computer_task_key": "0123456789ab"})
    try:
        assert pi.computer.task is None
        assert "was not loaded" in capsys.readouterr().out
    finally:
        pi.XPluginDisable()
        pi.XPluginStop()


def test_a_jump_into_the_turn_points_zone_does_not_take_it(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    fly(pi, data, 20.0)  # across the start line
    assert dataref(xp, "computer/nav_index") == 1
    data["sim/flightmodel/position/latitude"] = START_LAT + 2300.0 / 111195.0  # placed on the turn point
    pi.hud.reset_instruments()
    fly(pi, data, 2.0)
    assert dataref(xp, "computer/nav_index") == 1 and state_of(window)["nav"]["in_zone"]


def test_a_short_move_on_the_map_into_the_zone_does_not_take_it(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    fly(pi, data, 20.0)  # across the start line, 1.3 km short of the turn point's cylinder
    assert dataref(xp, "computer/nav_index") == 1
    resets = pi.hud.resets
    data["sim/flightmodel/position/latitude"] = START_LAT + 2200.0 / 111195.0  # moved, nobody told
    fly(pi, data, 2.0)
    assert pi.hud.resets == resets  # the adapter's own jump test did not see it
    assert dataref(xp, "computer/nav_index") == 1 and state_of(window)["nav"]["in_zone"]


def test_a_file_gone_since_the_list_was_made_makes_the_list_again(plugin, tmp_path):
    pi, xp, data = plugin
    folder = write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", {"cmd": "list_tasks"})
    tick(pi)
    rev = json.loads(call(window, "xpg_tasks"))["rev"]
    request = load_request(tmp_path, 0)
    (folder / "short.cup").rename(folder / "renamed.cup")
    assert not json.loads(call(window, "xpg_do", request))["ok"]
    tick(pi)
    listed = json.loads(call(window, "xpg_tasks"))
    assert listed["rev"] > rev and [f["file"] for f in listed["files"]] == ["renamed.cup"]
    assert "pick it again" in listed["note"] and pi.computer.task is None
    call(window, "xpg_do", {"cmd": "list_tasks"})
    tick(pi)
    assert json.loads(call(window, "xpg_tasks"))["note"] == ""


def test_a_jump_does_not_take_the_start(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    fly(pi, data, 1.0)
    data["sim/flightmodel/position/latitude"] += 600.0 / 111195.0  # placed past the start line
    pi.hud.reset_instruments()
    fly(pi, data, 2.0)
    assert dataref(xp, "computer/nav_index") == 0 and not state_of(window)["nav"]["started"]


@pytest.mark.parametrize("bad", [float("inf"), float("nan")])
def test_a_place_that_is_not_a_number_is_skipped_by_the_task_readings(plugin, tmp_path, bad):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    fly(pi, data, 2.0)
    before = state_of(window)["nav"]["dist_m"]
    lon = data["sim/flightmodel/position/longitude"]
    data["sim/flightmodel/position/longitude"] = bad
    fly(pi, data, 0.4)  # two snapshots
    state = state_of(window)
    assert not pi.computer.failed and xp.windows
    assert state["nav"]["dist_m"] <= before and state["vmg_ms"] is None  # never 20 015 km
    target = state["nav"]["target"]  # still named, with nothing predicted from the last place
    assert target["name"] == "Start" and target["label"] == "S"
    assert all(target[k] is None for k in ("dh_m", "req_ld", "ddh_m", "ttg_s", "glide_ias_ms"))
    assert dataref(xp, "computer/ddh_m") == dataref(xp, "computer/ttg_s") == 0.0
    data["sim/flightmodel/position/longitude"] = lon
    fly(pi, data, 0.4)
    state = state_of(window)
    assert state["nav"]["target"]["ddh_m"] is not None and state["nav"]["target"]["ttg_s"] > 0.0
    assert state["nav"]["dist_m"] < before and state["vmg_ms"] == pytest.approx(25.0, abs=0.5)


def test_a_jump_straight_down_starts_the_track_and_e_over(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")

    def glide(seconds):  # 20:1 at 25 m/s, the HUD's instruments sampled as in the simulator
        for _ in range(round(seconds / 0.1)):
            data["sim/time/total_running_time_sec"] += 0.1
            data["sim/flightmodel/position/latitude"] += 2.5 / 111195.0
            data["sim/flightmodel/position/elevation"] -= 0.125
            tick(pi)
            pi.hud.tick()

    glide(40.0)
    assert pi.computer.ld == pytest.approx(20.0, abs=0.5)
    epoch, resets = pi.computer.track.epoch, pi.hud.resets
    data["sim/flightmodel/position/elevation"] -= 300.0  # placed lower, nothing else moved
    glide(5.0)
    assert pi.hud.resets == resets + 1 and pi.computer.track.epoch != epoch
    assert pi.computer.ld == 0.0  # E not shown until it has flown its window again
    wid, window = the_window(xp)
    got = json.loads(call(window, "xpg_track", {"epoch": None, "from": 0}))
    assert all(climb is None or abs(climb) < 5.0 for lat, lon, m, climb in got["points"])


def test_gusts_do_not_start_the_track_over(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tas = data["sim/flightmodel/position/true_airspeed"]
    epoch, resets = None, None
    for k in range(400):  # the airspeed 4 m/s up and down in a tenth of a second: 11 m of height in its energy
        data["sim/time/total_running_time_sec"] += 0.1
        data["sim/flightmodel/position/latitude"] += 2.5 / 111195.0
        data["sim/flightmodel/position/true_airspeed"] = tas + (4.0 if k % 2 else 0.0)
        tick(pi)
        pi.hud.tick()
        if k == 10:
            epoch, resets = pi.computer.track.epoch, pi.hud.resets
    assert pi.computer.track.epoch == epoch and pi.hud.resets == resets
    assert pi.computer.track.count >= 39 and pi.hud.vario.te_ms == pytest.approx(0.0, abs=0.01)


@pytest.mark.parametrize("name", ["position/psi", "position/phi", "position/true_airspeed", "position/y_agl",
                                  "position/elevation", "position/local_vy", "weight/m_total"])
def test_one_reading_that_is_not_a_number_does_not_stay_in_the_instruments(plugin, name):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    name = "sim/flightmodel/" + name
    good = data[name]
    tick(pi)
    for k in range(100):
        data["sim/time/total_running_time_sec"] += 0.1
        data[name] = float("nan") if k == 50 else good
        pi.hud.tick()
    hud = pi.hud
    assert not hud.failed and hud.vario.valid
    assert all(math.isfinite(v) for v in (hud.vario.te_ms, hud.vario.netto_ms, hud.vario.average_ms, hud.aid._rate,
                                          hud.stf.kmh, hud.top_m))


def short_of_the_start(tmp_path, pi, xp, data, behind_m):
    """A task loaded with the glider so many metres short of its start line, flying at it."""
    write_tasks(tmp_path)
    choose(xp, "Flight Computer")
    tick(pi)
    wid, window = the_window(xp)
    data["sim/flightmodel/position/latitude"] = START_LAT + (300.0 - behind_m) / 111195.0
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    tick(pi)
    return window


@pytest.mark.parametrize("ticks", [1, 2, 3])
def test_a_start_crossed_just_before_a_pause_counts(plugin, tmp_path, ticks):
    pi, xp, data = plugin
    short_of_the_start(tmp_path, pi, xp, data, 1.5)
    data["sim/time/total_running_time_sec"] += 0.1
    data["sim/flightmodel/position/latitude"] += 4.0 / 111195.0
    data["sim/time/paused"] = 1
    for _ in range(ticks):
        tick(pi)
    if ticks == 1:  # and a task asked for at once in the pause finds it counted
        pi.computer._actions.append({"cmd": "follow"})
        tick(pi)
    assert pi.computer.progress.taken == [(0, "line")]


def test_a_task_loaded_in_a_pause_counts_the_start_crossed_on_going_on(plugin, tmp_path):
    pi, xp, data = plugin
    data["sim/time/paused"] = 1
    short_of_the_start(tmp_path, pi, xp, data, 1.5)
    data["sim/time/paused"] = 0
    fly(pi, data, 0.4)
    assert pi.computer.progress.taken == [(0, "line")]


@pytest.mark.parametrize("clock", [0.0, 0.1])  # whether or not X-Plane's clock goes on in a pause
def test_moved_over_the_start_in_a_pause_is_no_start(plugin, tmp_path, clock):
    pi, xp, data = plugin
    short_of_the_start(tmp_path, pi, xp, data, 5.0)
    data["sim/time/paused"] = 1
    for k in range(100):
        data["sim/time/total_running_time_sec"] += clock
        if k == 50:
            data["sim/flightmodel/position/latitude"] += 10.0 / 111195.0
        tick(pi)
    data["sim/time/paused"] = 0
    fly(pi, data, 1.0)
    assert pi.computer.progress.taken == [] and not pi.computer.progress.started


def test_a_pause_adds_nothing_to_the_track(plugin, tmp_path):
    pi, xp, data = plugin
    short_of_the_start(tmp_path, pi, xp, data, 100.0)
    fly(pi, data, 2.0)
    count = pi.computer.track.count
    data["sim/time/paused"] = 1
    for _ in range(40):
        data["sim/time/total_running_time_sec"] += 0.1
        tick(pi)
    assert pi.computer.track.count == count


# --- the Glide Computer ------------------------------------------------------------------------


def press(xp, name):
    handler, refcon = xp.handlers[f"xp_gliding/computer/{name}"]
    handler(f"xp_gliding/computer/{name}", xp.CommandBegin, refcon)


def test_the_glide_computer_is_the_same_window_in_its_own_layout(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    assert window["title"] == "XP-Gliding Glide Computer"
    state = state_of(window)
    assert state["layout"] == "glide" and state["screen"] == "glide" and state["keys"] == []
    choose(xp, "Flight Computer")  # the other computer: the same window, its title and layout
    tick(pi), tick(pi)
    assert the_window(xp) == (wid, window) and window["title"] == "XP-Gliding Flight Computer"
    assert state_of(window)["layout"] == "flight"


def test_the_commands_ship_unbound_and_change_screens_in_order(plugin):
    pi, xp, data = plugin
    for name in ("screen_next", "screen_prev", "zoom_in", "zoom_out", "map_mode_next", "map_mode_prev",
                 "target_next", "target_prev"):
        assert f"xp_gliding/computer/{name}" in xp.handlers
    press(xp, "screen_next")  # the HUD shown: no computer, no change
    assert pi.settings.computer_screen == "glide"
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    press(xp, "screen_next")
    assert pi.settings.computer_screen == "info" and saved(pi)["computer_screen"] == "info"
    press(xp, "screen_next"), press(xp, "screen_next")
    assert pi.settings.computer_screen == "glide"
    press(xp, "screen_prev")
    tick(pi), tick(pi)
    assert state_of(window)["screen"] == "thermal"
    choose(xp, "Flight Computer")  # the same commands step the Flight Computer's views
    press(xp, "screen_next")
    assert pi.settings.computer_view == "flight"


def test_zoom_and_map_display_go_to_the_page_numbered(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    press(xp, "zoom_in"), press(xp, "map_mode_next")
    tick(pi), tick(pi)
    assert state_of(window)["keys"] == [[1, "zoom_in"], [2, "map_mode_next"]]
    for _ in range(10):
        press(xp, "zoom_out")
    tick(pi), tick(pi)
    keys = state_of(window)["keys"]
    assert len(keys) == 8 and keys[-1] == [12, "zoom_out"]


def test_the_glide_readings_with_a_task(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    data["sim/flightmodel/position/elevation"] = 2000.0
    fly(pi, data, 1.0)
    nav = state_of(window)["nav"]
    target = nav["target"]
    assert target["index"] == 0 and target["label"] == "S" and target["elev_m"] == 1000.0
    assert target["dh_m"] == pytest.approx(1000.0, abs=0.1)
    assert target["req_ld"] == pytest.approx(target["dist_m"] / 1000.0, abs=0.05)
    assert state_of(window)["vmg_ms"] == pytest.approx(25.0, abs=0.5)  # flying north, straight at it
    press(xp, "target_next"), press(xp, "target_next")
    tick(pi), tick(pi)
    target = state_of(window)["nav"]["target"]
    assert target["label"] == "F" and target["dist_m"] == pytest.approx(4300.0 - 25.0, abs=10.0)
    assert dataref(xp, "computer/target_index") == 2
    assert pi.computer.progress.active == 0  # browsing moved nothing
    assert json.loads(call(window, "xpg_do", {"cmd": "target", "delta": -1}))["ok"]
    assert not json.loads(call(window, "xpg_do", {"cmd": "target", "delta": 5}))["ok"]
    tick(pi), tick(pi)
    assert state_of(window)["nav"]["target"]["label"] == "1"


def test_ddh_and_ttg_with_the_polar_and_the_hud_maccready(plugin, tmp_path):
    from xp_gliding.nav.glide import arrival
    from xp_gliding.nav.polar import ASK21_LAMINAR
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    data["sim/flightmodel/position/elevation"] = 1400.0
    press(xp, "target_next"), press(xp, "target_next")  # the finish, through the turn point
    fly(pi, data, 1.0)
    state = state_of(window)
    target = state["nav"]["target"]
    assert state["has_polar"] is True and state["mc_ms"] == 1.0  # the HUD's setting
    ratio = 28.0 / (48.6 * 0.514444)
    ddh, ttg = arrival(ASK21_LAMINAR, 1.0, 400.0, [(target["dist_m"] - 4000.0, 0.0), (2000.0, 0.0), (2000.0, 0.0)],
                       None, 0.0, 541.0, ratio)[:2]
    assert target["ddh_m"] == pytest.approx(ddh, abs=1.0) and target["ttg_s"] == pytest.approx(ttg, abs=1.0)
    assert 0.0 < target["ddh_m"] < 400.0
    assert dataref(xp, "computer/ddh_m") == pytest.approx(target["ddh_m"], abs=0.1)
    assert dataref(xp, "computer/ttg_s") == pytest.approx(target["ttg_s"], abs=0.1)
    # A headwind (from the north, the way it flies) costs height; MC up costs more and shortens the glide
    data["sim/weather/aircraft/wind_now_z_msc"] = 8.0  # the air going south
    tick(pi), tick(pi)
    windy = state_of(window)["nav"]["target"]
    assert windy["ddh_m"] < target["ddh_m"] - 20.0 and windy["ttg_s"] > target["ttg_s"]
    data["sim/weather/aircraft/wind_now_z_msc"] = 0.0
    pi.settings.maccready_ms = 3.0
    tick(pi), tick(pi)
    fast = state_of(window)
    assert fast["mc_ms"] == 3.0
    assert fast["nav"]["target"]["ddh_m"] < target["ddh_m"] and fast["nav"]["target"]["ttg_s"] < target["ttg_s"]


def load_first(pi, xp, tmp_path, file):
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0, file))
    tick(pi)
    return window


def target_now(pi, window):
    tick(pi), tick(pi)
    return state_of(window)["nav"]["target"]


def test_ttg_counts_the_climb_to_a_minimum_height_on_the_way(plugin, tmp_path):
    """The case of the review of 2.10: at 1400 m, WP 1 to be passed at 4800 ft (1463 m) or more."""
    pi, xp, data = plugin
    plan = write_plan(tmp_path) / "ssc.pln"
    plan.write_text(plan.read_text(encoding="utf-8").replace("WP 1+3000|4000x1000", "WP 1+3000/4800x1000"),
                    encoding="utf-8")
    window = load_first(pi, xp, tmp_path, "ssc.pln")
    data["sim/flightmodel/position/elevation"] = 1400.0
    fly(pi, data, 20.0)
    first = target_now(pi, window)
    nav = state_of(window)["nav"]
    assert nav["index"] == 1 and nav["min_m"] == 1463.0 and first["index"] == 1
    assert first["ddh_m"] == pytest.approx(-124.2, abs=0.5) and first["ttg_s"] == pytest.approx(170.3, abs=0.5)
    assert "needs" not in first
    press(xp, "target_next")
    finish = target_now(pi, window)
    assert state_of(window)["nav"]["index"] == 1 and finish["index"] == 2
    assert finish["ddh_m"] == pytest.approx(356.5, abs=0.5)  # the glide's, as before
    assert finish["ttg_s"] == pytest.approx(221.5, abs=0.5) and finish["ttg_s"] > first["ttg_s"]
    assert finish["needs"] == {"label": "1", "m": pytest.approx(-first["ddh_m"], abs=0.2)}
    pi.settings.maccready_ms = 0.0
    assert target_now(pi, window)["ttg_s"] is None  # no climb to count on


def test_the_glide_needed_is_to_the_height_ddh_counts_from(plugin, tmp_path):
    """The target's elevation, or its minimum when that is higher; DH stays over the elevation."""
    pi, xp, data = plugin
    write_plan(tmp_path)
    window = load_first(pi, xp, tmp_path, "ssc.pln")
    data["sim/flightmodel/position/elevation"] = 1400.0  # within the start's limits
    fly(pi, data, 20.0)
    zone, point = pi.computer.task.zones[1], pi.computer.task.points[1]
    data["sim/flightmodel/position/elevation"] = msl = point.elev_m + 1000.0

    def reads(low, elev=point.elev_m):
        zone.min_m, point.elev_m = low, elev
        return target_now(pi, window)
    plain = reads(None)
    assert plain["index"] == 1 and plain["dh_m"] == pytest.approx(1000.0, abs=0.1)
    assert plain["req_ld"] == pytest.approx(plain["dist_m"] / 1000.0, abs=0.1)
    assert reads(point.elev_m - 100.0)["req_ld"] == pytest.approx(plain["req_ld"], abs=0.1)  # below the ground: the ground
    high = reads(msl - 400.0)
    assert high["dh_m"] == pytest.approx(1000.0, abs=0.1)
    assert high["req_ld"] == pytest.approx(high["dist_m"] / 400.0, abs=0.1)
    assert reads(msl + 50.0)["req_ld"] is None  # above the glider: no glide gets there, as DDH below zero says
    unknown = reads(msl - 400.0, None)
    assert unknown["dh_m"] is None and unknown["req_ld"] == pytest.approx(high["req_ld"], abs=0.1)


def test_a_point_passed_below_its_elevation_is_told_and_costs_no_time(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)  # every point at 1000 m
    window = load_first(pi, xp, tmp_path, "short.cup")
    pi.settings.maccready_ms = 0.0
    data["sim/flightmodel/position/elevation"] = 1400.0
    fly(pi, data, 1.0)
    press(xp, "target_next")
    high = target_now(pi, window)
    assert "under" not in high and "needs" not in high
    points = pi.computer.task.points
    points[1].elev_m = 500.0  # the target, low in the valley
    data["sim/flightmodel/position/elevation"] = 1002.0
    low = target_now(pi, window)
    assert low["under"]["label"] == "S" and 0.0 < low["under"]["m"] < 30.0
    assert low["ddh_m"] > 0.0 and low["ttg_s"] == pytest.approx(high["ttg_s"], abs=1.0)


def test_the_speed_ddh_is_worked_out_at(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    window = load_first(pi, xp, tmp_path, "short.cup")
    data["sim/flightmodel/position/elevation"] = 1400.0
    fly(pi, data, 1.0)
    polar = pi.hud.vario.polar
    calm = target_now(pi, window)["glide_ias_ms"]
    assert calm * 3.6 == pytest.approx(polar.speed_to_fly(1.0, 0.0, 541.0, 28.0 / (48.6 * 0.514444)), abs=0.1)
    data["sim/weather/aircraft/wind_now_z_msc"] = 12.0  # against it: faster than the speed to fly
    assert target_now(pi, window)["glide_ias_ms"] > calm + 1.0


def test_the_task_flown_has_no_arrival_left_to_predict(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    window = load_first(pi, xp, tmp_path, "short.cup")
    data["sim/flightmodel/position/elevation"] = 1400.0
    fly(pi, data, 1.0)
    assert target_now(pi, window)["ttg_s"] > 0.0
    for _ in range(3):
        call(window, "xpg_do", {"cmd": "next_point"})
    target = target_now(pi, window)
    assert state_of(window)["nav"]["finished"] and target["role"] == "finish"
    assert target["ddh_m"] is None and target["ttg_s"] is None and "glide_ias_ms" not in target
    assert target["dist_m"] > 0.0 and dataref(xp, "computer/ttg_s") == 0.0
    press(xp, "target_prev")  # on to the landing: the takeoff keeps its arrival
    home = target_now(pi, window)
    assert home["role"] == "takeoff" and home["ddh_m"] is not None and home["ttg_s"] > 0.0


def test_no_polar_no_ddh_ttg_or_speed_to_fly(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    pi.hud.vario.polar = None  # an aircraft with no measured polar
    data["sim/flightmodel/position/elevation"] = 1400.0
    fly(pi, data, 1.0)
    state = state_of(window)
    assert state["has_polar"] is False and state["stf_ms"] is None and state["stf_cmd"] == 0
    target = state["nav"]["target"]
    assert target["ddh_m"] is None and target["ttg_s"] is None and target["dh_m"] is not None
    assert dataref(xp, "computer/ddh_m") == 0.0


def test_the_speed_to_fly_is_the_huds(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    for _ in range(30):
        data["sim/time/total_running_time_sec"] += 0.1
        data["sim/flightmodel/position/elevation"] -= 0.1
        tick(pi)
        pi.hud.tick()
    wid, window = the_window(xp)
    state = state_of(window)
    stf = pi.hud.stf
    assert stf.valid and state["stf_ms"] == pytest.approx(stf.kmh / 3.6, abs=0.01)
    assert state["stf_cmd"] == stf.command == dataref(xp, "hud/stf_command") != 0  # 90 km/h at MC 1: faster
    assert state["stf_ms"] * 3.6 == pytest.approx(dataref(xp, "hud/stf_kmh"), abs=0.05)


def test_e_and_the_task_time_while_flying(plugin, tmp_path):
    pi, xp, data = plugin
    write_tasks(tmp_path)
    choose(xp, "Glide Computer")
    tick(pi)
    wid, window = the_window(xp)
    call(window, "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    data["sim/flightmodel/position/elevation"] = 2000.0
    for _ in range(40):  # 40 s north at 25 m/s, losing 1 m/s: 25:1
        data["sim/flightmodel/position/elevation"] -= 1.0
        fly(pi, data, 1.0)
    tick(pi)
    state = state_of(window)
    assert state["ld"] == pytest.approx(25.0, rel=0.02) and dataref(xp, "computer/ld") == pytest.approx(25.0, rel=0.02)
    nav = state["nav"]
    assert nav["started"] and nav["task_s"] == pytest.approx(28.0, abs=1.5)  # the line at 300 m, 12 s in
    assert nav["task_speed_ms"] > 0.0


def turn(pi, data, seconds, way, step=0.1):
    """The glider turning one way (or flying straight, way 0) for some simulator seconds."""
    for _ in range(round(seconds / step)):
        data["sim/time/total_running_time_sec"] += step
        pi.hud.aid.turning = way
        tick(pi, step)


def test_the_glide_computer_shows_thermal_while_circling_and_goes_back(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tick(pi)
    pi.settings.computer_screen = "info"
    turn(pi, data, 8.0, 1)  # a turn onto a new course: nothing
    turn(pi, data, 5.0, 0)
    assert pi.settings.computer_screen == "info"
    turn(pi, data, 16.0, 1)  # circling
    assert pi.settings.computer_screen == "thermal" and dataref(xp, "computer/auto_thermal") == 1
    turn(pi, data, 10.0, 0)  # straight a while to move the circle: still the thermal
    turn(pi, data, 5.0, 1)
    assert pi.settings.computer_screen == "thermal"
    turn(pi, data, 21.0, 0)  # left
    assert pi.settings.computer_screen == "info" and dataref(xp, "computer/auto_thermal") == 0


def test_the_automatic_thermal_is_not_saved_as_the_pilots_screen(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tick(pi)
    pi.settings.computer_screen = "info"
    turn(pi, data, 16.0, 1)
    assert pi.settings.computer_screen == "thermal"
    pi.save()  # the window moved or closed while circling: saved meanwhile
    assert pi.settings.as_dict()["computer_screen"] == "info"
    turn(pi, data, 21.0, 0)
    assert pi.settings.computer_screen == "info" and pi.settings.as_dict()["computer_screen"] == "info"
    turn(pi, data, 16.0, 1)
    press(xp, "screen_next")  # chosen while circling: that one is saved
    assert pi.settings.as_dict()["computer_screen"] == pi.settings.computer_screen != "thermal"


def test_leaving_the_glide_computer_while_circling_gives_back_the_pilots_screen(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tick(pi)
    pi.settings.computer_screen = "info"
    turn(pi, data, 16.0, 1)
    assert pi.settings.computer_screen == "thermal"
    choose(xp, "Flight Computer")
    tick(pi)
    assert pi.settings.computer_screen == "info" and pi.settings.as_dict()["computer_screen"] == "info"
    assert dataref(xp, "computer/auto_thermal") == 0
    choose(xp, "Glide Computer")
    turn(pi, data, 1.0, 0)
    assert pi.settings.computer_screen == "info"
    turn(pi, data, 16.0, 1)  # circling again: THERMAL by itself, then the pilot turns it off
    assert pi.settings.computer_screen == "thermal"
    pi.settings.computer_auto_thermal = False
    tick(pi)
    assert pi.settings.computer_screen == "info" and pi.settings.as_dict()["computer_screen"] == "info"


def test_a_screen_chosen_while_circling_is_kept(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    tick(pi)
    turn(pi, data, 16.0, -1)
    assert pi.settings.computer_screen == "thermal"
    press(xp, "screen_next")  # the pilot wants GLIDE while circling
    assert pi.settings.computer_screen == "glide"
    turn(pi, data, 21.0, 0)
    assert pi.settings.computer_screen == "glide"


def test_no_automatic_thermal_when_turned_off_or_in_the_flight_computer(plugin):
    pi, xp, data = plugin
    choose(xp, "Flight Computer")
    tick(pi)
    turn(pi, data, 20.0, 1)
    assert pi.settings.computer_screen == "glide" and pi.settings.computer_view == "map"
    choose(xp, "Glide Computer")
    pi.settings.computer_auto_thermal = False
    turn(pi, data, 20.0, 1)
    assert pi.settings.computer_screen == "glide"


# --- what an outside review before 3.0 found ----------------------------------------------------


def fly_round(pi, xp, data, zone, radius_m, begin_deg, seconds, hide):
    """Half a circle about a zone, from begin_deg to the other side by the east, with the window open or closed."""
    from xp_gliding.nav.geodesy import destination
    if hide:
        the_window(xp)[1]["visible"] = 0
    steps = round(seconds / 0.1)
    for i in range(-10, steps + 1):
        data["sim/time/total_running_time_sec"] += 0.1
        (data["sim/flightmodel/position/latitude"],
         data["sim/flightmodel/position/longitude"]) = destination(zone.lat, zone.lon, begin_deg - 180 * max(i, 0) / steps, radius_m)
        tick(pi)
    if hide:
        assert pi.computer.window is None
        choose(xp, "Flight Computer")
    for _ in range(6):
        data["sim/time/total_running_time_sec"] += 0.1
        tick(pi)


@pytest.mark.parametrize("hide", [False, True])
def test_a_start_flown_round_with_the_window_closed_is_not_taken(plugin, tmp_path, hide):
    pi, xp, data = plugin
    short_of_the_start(tmp_path, pi, xp, data, 1300)
    p = pi.computer.progress
    fly_round(pi, xp, data, p.task.zones[0], 1300.0, 180.0, 140.0, hide)
    assert p.task.zones[0].line and not p.started and p.taken == []


@pytest.mark.parametrize("hide", [False, True])
def test_a_finish_flown_round_with_the_window_closed_is_not_taken(plugin, tmp_path, hide):
    pi, xp, data = plugin
    path = write_tasks(tmp_path) / "short.cup"
    path.write_text(path.read_text().replace('"Other",', 'ObsZone=2,Style=3,R1=500m,Line=1\n"Other",'))
    choose(xp, "Flight Computer")
    tick(pi)
    call(the_window(xp)[1], "xpg_do", load_request(tmp_path, 0))
    tick(pi)
    fly(pi, data, 144.0)
    p = pi.computer.progress
    assert p.taken == [(0, "line"), (1, "zone")] and p.task.zones[2].line
    fly_round(pi, xp, data, p.task.zones[2], 700.0, 180.0, 88.0, hide)
    assert p.taken == [(0, "line"), (1, "zone")] and not p.finished  # and what was taken before stays


def test_with_the_window_closed_the_task_goes_on_from_where_it_was(plugin, tmp_path):
    pi, xp, data = plugin
    short_of_the_start(tmp_path, pi, xp, data, 50)
    fly(pi, data, 6.0)
    p = pi.computer.progress
    assert p.started
    the_window(xp)[1]["visible"] = 0
    fly(pi, data, 10.0)
    choose(xp, "Flight Computer")
    fly(pi, data, 70.0)
    assert p is pi.computer.progress and p.taken == [(0, "line"), (1, "zone")]


def test_a_step_from_the_page_is_not_done_once_the_task_moved_on(plugin, tmp_path):
    pi, xp, data = plugin
    window = short_of_the_start(tmp_path, pi, xp, data, 1.5)
    c = pi.computer
    step = {"cmd": "next_point", "flight": c.link.flight, "only_at": [c.task_rev, 0]}
    call(window, "xpg_do", step)
    fly(pi, data, 0.1, north_ms=40.0)  # over the line in the tick that does it
    assert c.progress.active == 1 and c.progress.taken == [(0, "line")]
    call(window, "xpg_do", {**step, "only_at": [c.task_rev, 1]})
    tick(pi)
    assert c.progress.active == 2


def test_a_step_from_the_page_asked_in_another_flight_is_not_done(plugin, tmp_path):
    pi, xp, data = plugin
    window = short_of_the_start(tmp_path, pi, xp, data, 500)
    c = pi.computer
    step = {"cmd": "next_point", "flight": c.link.flight, "only_at": [c.task_rev, 0]}
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    call(window, "xpg_do", step)
    tick(pi)
    assert not c.progress.started and c.progress.taken == []


def test_the_page_says_where_the_task_stood_with_each_step():
    page = (ROOT / "xp_gliding" / "web" / "task.js").read_text(encoding="utf-8")
    assert "only_at: [taskRev, lastNav.finished ? task.points.length : lastNav.index]" in page


def test_a_new_flight_begins_with_the_pilots_screen_and_not_the_automatic_thermal(plugin):
    pi, xp, data = plugin
    choose(xp, "Glide Computer")
    pi.settings.computer_screen = "info"
    turn(pi, data, 16, 1)
    assert pi.settings.computer_screen == "thermal"
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert pi.settings.computer_screen == "info" and not pi.computer.auto_thermal
    pi.settings.computer_screen = "thermal"  # the pilot's own stays
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    turn(pi, data, 25, 0)
    assert pi.settings.computer_screen == "thermal"


DAMAGED_PLN = ('<FlightPlan.FlightPlan><ATCWaypoint id="*Start+50;AAT0²:00;"><WorldPosition>N47,E9</WorldPosition></ATCWaypoint>'
               '<ATCWaypoint id="*Finish"><WorldPosition>N48,E9</WorldPosition></ATCWaypoint></FlightPlan.FlightPlan>')


def test_a_damaged_task_kept_from_the_last_time_does_not_stop_the_plugin(tmp_path, monkeypatch):
    folder = tmp_path / "Output" / "xp-gliding" / "tasks"
    folder.mkdir(parents=True)
    (folder / "saved.pln").write_text(DAMAGED_PLN, encoding="utf-8")
    pi, xp, data = start(tmp_path, monkeypatch, config={"computer_task": "saved.pln#0"})
    assert pi.computer.task is not None  # its clock left out, the rest of the task is good
    pi, xp, data = start(tmp_path, monkeypatch, config={"computer_task": "saved.pln#²"})
    assert pi.computer.task is None


def test_a_task_file_its_reader_did_not_foresee_is_one_with_no_task(tmp_path, monkeypatch, capsys):
    from xp_gliding.nav import pln

    def breaks(path):
        raise IndexError("list index out of range")

    folder = tmp_path / "Output" / "xp-gliding" / "tasks"
    folder.mkdir(parents=True)
    (folder / "saved.pln").write_text(DAMAGED_PLN, encoding="utf-8")
    write_tasks(tmp_path)
    monkeypatch.setattr(pln, "load", breaks)
    pi, xp, data = start(tmp_path, monkeypatch, config={"computer_task": "saved.pln#0"})
    assert pi.computer.task is None and "damaged (list index out of range)" in capsys.readouterr().out
    choose(xp, "Flight Computer")
    tick(pi)
    window = the_window(xp)[1]
    call(window, "xpg_do", {"cmd": "list_tasks"})
    tick(pi)
    files = {f["file"]: f for f in json.loads(call(window, "xpg_tasks"))["files"]}
    assert files["saved.pln"]["error"].startswith("not read: damaged") and len(files["short.cup"]["tasks"]) == 2


def test_the_computer_the_hud_stands_in_for_is_still_the_pilots_when_something_is_saved(tmp_path, monkeypatch):
    chosen = {"hud_enabled": False, "computer_enabled": True, "computer_layout": "glide"}
    pi, xp, data = start(tmp_path, monkeypatch, browser=False, config=chosen)
    assert pi.settings.hud_enabled and not pi.settings.computer_enabled
    pi.on_maccready(None, xp.CommandBegin, 1)
    assert {key: saved(pi)[key] for key in chosen} == chosen
    from xp_gliding.adapter.adventure import read_adventure
    pi.lend_adventure(read_adventure(ROOT / "xp_gliding" / "assets" / "adventures" / "santiago-first-triangle"))
    assert pi.settings.hud_enabled and not pi.settings.computer_enabled
    pi.take_adventure_back()
    pi.save()
    assert pi.settings.hud_enabled and not pi.settings.computer_enabled
    assert {key: saved(pi)[key] for key in chosen} == chosen
    choose(xp, "Soaring HUD")  # and the HUD chosen is the HUD from then on
    assert saved(pi)["hud_enabled"] and not saved(pi)["computer_enabled"]
