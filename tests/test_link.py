"""The link to an instrument in the cockpit (nav/link.py, adapter/link.py): the computers' work with no
window, texts in which a reading not known differs from one that is zero, and what may be asked."""

import json
import math
import time

import pytest

from test_computer import ASK21, start
from xp_gliding.nav import link, taskfiles
from xp_gliding.nav.geodesy import bearing_deg, destination
from xp_gliding.nav.task import Task

TASKS = "Output/xp-gliding/tasks"
EXAMPLE = "xp_gliding/assets/tasks/santiago-short-triangle.cup"
KT = 0.514444


def fields(text):
    return dict(line.split("\t", 1) for line in text.splitlines())


class Cockpit:
    """What the instrument does: asks, reads the texts, writes requests; and time going by."""

    def __init__(self, pi, xp, data):
        self.pi, self.xp, self.data = pi, xp, data

    def read(self, name):
        read, _, refcon, _ = self.xp.accessors["xp_gliding/link/" + name]
        size, out = read(refcon, None, 0, 0), []
        assert read(refcon, out, 0, size) == size == len(out)
        return bytes(out).decode("utf-8")

    def do(self, *words, flight=None):
        """A request, of the flight now or of the one given."""
        sent = list("\t".join(str(w) for w in (flight or self.pi.computer.link.flight, *words)).encode("utf-8"))
        self.xp.accessors["xp_gliding/link/do"][1](None, sent, 0, len(sent))

    def fly(self, ticks=4, ask=True):
        for _ in range(ticks):
            if ask:
                self.xp.accessors["xp_gliding/link/ask"][1](None, 1)
            self.data["sim/time/total_running_time_sec"] += 0.1
            self.pi.hud.tick()
            self.pi.computer.tick(time.monotonic())
        return fields(self.read("state"))


@pytest.fixture
def cockpit(tmp_path, monkeypatch):
    folder = tmp_path / TASKS
    folder.mkdir(parents=True)
    with open(EXAMPLE, encoding="utf-8") as f:
        (folder / "triangle.cup").write_text(f.read(), encoding="utf-8")
    (folder / "empty.cup").write_text("name,code,country,lat,lon,elev,style\n", encoding="utf-8")
    pi, xp, data = start(tmp_path, monkeypatch, config={"hud_enabled": False, "computer_enabled": False})
    yield Cockpit(pi, xp, data)
    pi.XPluginDisable()
    pi.XPluginStop()
    assert not [name for name in xp.accessors if "/link/" in name]


def load(cockpit):
    cockpit.fly()
    cockpit.do("list")
    cockpit.fly()
    head = cockpit.read("tasks").splitlines()[0].split("\t")
    cockpit.do("load", 1, head[1])
    return cockpit.fly()


def test_nobody_asking_nothing_is_worked_out(cockpit):
    assert cockpit.fly(ask=False) == {}
    assert cockpit.pi.hud.also_wanted is False


def test_asked_it_works_with_no_window_and_nothing_chosen_in_the_menu(cockpit):
    state = cockpit.fly()
    assert state["units"] == "metric" and "nav_index" not in state
    assert not cockpit.xp.windows and not cockpit.pi.settings.computer_enabled
    before = state["seq"]
    assert cockpit.fly()["seq"] != before


@pytest.mark.parametrize("stop", ["asking", "plugin", "glider", "error"])
def test_when_it_ends_the_readings_go(cockpit, monkeypatch, stop):
    assert cockpit.fly()
    if stop == "asking":
        cockpit.pi.computer.link._asked_at -= 10.0
    elif stop == "plugin":
        cockpit.pi.settings.enabled = False
    elif stop == "glider":
        cockpit.pi.hud.eligible = False
    else:
        monkeypatch.setattr(cockpit.pi.computer, "values", lambda: 1 / 0)
        cockpit.pi.computer.on_loop(0, 0, 0, None)
        cockpit.pi.computer.on_loop(0, 0, 0, None)
    assert cockpit.fly(ask=stop != "asking") == {}


def test_the_list_a_task_loaded_and_unloaded(cockpit):
    state = load(cockpit)
    lines = [line.split("\t") for line in cockpit.read("tasks").splitlines()]
    assert lines[0][0] == "tasks" and lines[0][2] == "1"  # the row loaded
    assert ["bad", "empty.cup", "no tasks in this file"] in lines
    row = next(line for line in lines if line[0] == "row")
    assert row[2] == "4" and float(row[3]) == pytest.approx(29470, abs=20) and row[4:6] == ["triangle.cup", "Santiago short triangle"]
    assert (state["nav_index"], state["nav_started"], state["target_label"]) == ("0", "0", "S")
    task = [line.split("\t") for line in cockpit.read("task").splitlines()]
    assert [t[0] for t in task] == ["task", "takeoff", "point", "line", "point", "circle", "point", "circle", "point", "circle"]
    assert task[2][9:] == ["line 2 km", "Tobalaba"] and task[4][9] == "cylinder 500 m"
    cockpit.do("clear")
    assert "nav_index" not in cockpit.fly()
    assert cockpit.read("task").split("\t")[0] == "task" and len(cockpit.read("task").splitlines()) == 1


def chosen(cockpit):
    """The dataref, there without `ask`, and the state's word for the same."""
    read, _, refcon, _ = cockpit.xp.accessors["xp_gliding/link/chosen"]
    state = cockpit.fly()
    assert read(refcon) in (0, int(state["task_rev"])) and state["task_chosen"] == str(int(read(refcon) != 0))
    return read(refcon) != 0


def test_the_task_in_use_says_whether_the_pilot_chose_it(cockpit):
    computer = cockpit.pi.computer
    assert not chosen(cockpit)
    load(cockpit)
    assert chosen(cockpit)
    computer.new_flight()
    assert chosen(cockpit)  # still the one chosen
    own = computer.task
    computer.lend_task(Task(taskfiles.load(EXAMPLE).tasks[0]))
    assert chosen(cockpit)  # an adventure begun is a choice
    computer.take_task_back()
    assert computer.task.name == own.name and chosen(cockpit)  # his again, chosen as it was
    cockpit.do("clear")
    assert not chosen(cockpit)


def test_a_task_kept_from_the_last_time_is_not_one_chosen(cockpit):
    computer = cockpit.pi.computer
    load(cockpit)
    computer._set_task(None)
    computer._load_saved_task()  # as the plugin starts
    assert computer.task is not None and not chosen(cockpit)
    computer.lend_task(Task(taskfiles.load(EXAMPLE).tasks[0]))
    assert chosen(cockpit)
    computer.take_task_back()
    assert computer.task is not None and not chosen(cockpit)


@pytest.mark.parametrize("before", ["kept", "chosen", "none"])
@pytest.mark.parametrize("adventures", [1, 2, 3])
def test_an_adventure_flown_again_leaves_the_pilots_task_chosen_or_not_as_it_was(cockpit, before, adventures):
    computer = cockpit.pi.computer
    if before != "none":
        load(cockpit)
    if before == "kept":
        computer._set_task(None)
        computer._load_saved_task()
    for _ in range(adventures):
        computer.lend_task(Task(taskfiles.load(EXAMPLE).tasks[0]))
        assert chosen(cockpit)
    computer.take_task_back()
    assert chosen(cockpit) == (before == "chosen") and (computer.task is None) == (before == "none")


def test_a_task_loaded_in_an_adventure_stays_chosen_after_the_next(cockpit):
    computer = cockpit.pi.computer
    computer.lend_task(Task(taskfiles.load(EXAMPLE).tasks[0]))
    load(cockpit)
    computer.lend_task(Task(taskfiles.load(EXAMPLE).tasks[0]))
    computer.take_task_back()
    assert computer.task is not None and chosen(cockpit)


def test_a_row_is_known_again_in_a_newer_list_and_from_its_twin():
    def ids(*keys):
        files = [{"file": "a.cup", "error": None,
                  "tasks": [{"index": i, "name": "T", "key": k, "points": 2, "total_m": 1.0} for i, k in enumerate(keys)]}]
        lines = [line.split("\t") for line in link.tasks_text(1, files, None, "")[0].splitlines()]
        return [line[6] for line in lines if line[0] == "row"]
    assert ids("k1", "k2", "k1") == ["k1.1", "k2.1", "k1.2"] and ids("k0", "k1")[1] == "k1.1"


def test_a_clear_with_no_rev_is_not_done_over_a_task_being_flown(cockpit):
    computer = cockpit.pi.computer
    load(cockpit)
    computer.progress.started = True
    cockpit.do("clear")
    cockpit.fly()
    assert computer.task is not None and "Not cleared" in cockpit.read("tasks").splitlines()[0]
    cockpit.do("clear", computer.task_rev)
    cockpit.fly()
    assert computer.task is None


def test_a_new_flight_takes_away_the_readings_of_the_one_before(cockpit):
    before = load(cockpit)
    link = cockpit.pi.computer.link
    seq = link.seq
    cockpit.pi.XPluginReceiveMessage(0, cockpit.xp.MSG_AIRPORT_LOADED, 0)
    assert cockpit.read("state") == "" and link.seq == seq
    state = cockpit.fly()
    assert int(state["seq"]) > seq and state["flight"] != before["flight"] and state["nav_started"] == "0"


def test_a_row_of_an_old_list_loads_nothing(cockpit):
    cockpit.fly()
    cockpit.do("list")
    cockpit.fly()
    cockpit.do("load", 1, 99)
    assert "nav_index" not in cockpit.fly()
    assert "pick it again" in cockpit.read("tasks").splitlines()[0]


def place(cockpit, lat, lon, msl, ias_ms=30.0, tas_per_ias=1.10):
    cockpit.data.update({
        "sim/flightmodel/position/latitude": lat, "sim/flightmodel/position/longitude": lon,
        "sim/flightmodel/position/elevation": msl, "sim/flightmodel/position/indicated_airspeed": ias_ms / KT,
        "sim/flightmodel/position/true_airspeed": ias_ms * tas_per_ias, "sim/flightmodel/weight/m_total": 399.2,
        "sim/weather/aircraft/wind_now_x_msc": 0.0, "sim/weather/aircraft/wind_now_z_msc": 0.0})


def on_the_first_leg(cockpit):
    """Juan Luis's reference flight: 1,025 m from the start towards Manquehue, 2,000 m, ASG29 NG, MC 1."""
    from xp_gliding.nav.polar import ASG29_B21_NG
    cockpit.pi.hud.vario.polar = ASG29_B21_NG
    load(cockpit)
    a, b = cockpit.pi.computer.task.points[:2]
    place(cockpit, *destination(a.lat, a.lon, bearing_deg(a.lat, a.lon, b.lat, b.lon), 1025.0), 2000.0)
    cockpit.do("step", "+1")
    return cockpit.fly()


def test_the_reference_flight_looked_at_from_the_first_leg(cockpit):
    state = on_the_first_leg(cockpit)
    looks = [("1", 10.48, 344.5, 117, 4 * 60 + 15), ("2", 19.77, 344.5, 652, 8 * 60 + 1), ("F", 28.44, 344.5, 677, 11 * 60 + 32)]

    def matches(state, label, km, course, ddh, ttg):
        assert state["target_label"] == label and state["nav_index"] == "1"  # Manquehue stays the point flown to
        assert float(state["target_dist_m"]) / 1000 == pytest.approx(km, abs=0.01)
        assert float(state["target_bearing_deg"]) == pytest.approx(course, abs=0.1)
        assert float(state["target_ddh_m"]) == pytest.approx(ddh, abs=1.0)
        assert float(state["target_ttg_s"]) == pytest.approx(ttg, abs=1.0)

    matches(state, *looks[0])
    for look in looks[1:]:
        cockpit.do("target", "+1")
        matches(cockpit.fly(), *look)
    for _ in range(3):
        cockpit.do("target", "-1")
    matches(cockpit.fly(), "T", 1.03, 164.5, 1326, 25)


def test_a_minimum_on_the_way_costs_time_and_not_height(cockpit):
    on_the_first_leg(cockpit)
    cockpit.pi.computer.task.zones[1].min_m = 1900.0
    cockpit.do("target", "+1")
    cockpit.do("target", "+1")
    state = cockpit.fly()
    assert float(state["target_ddh_m"]) == pytest.approx(677, abs=1.0)
    assert state["target_needs_label"] == "1" and float(state["target_needs_m"]) == pytest.approx(148, abs=1.0)
    assert float(state["target_ttg_s"]) == pytest.approx(14 * 60, abs=5.0)


def test_arriving_with_nothing_left_is_zero_and_no_polar_is_no_line(cockpit):
    state = on_the_first_leg(cockpit)
    cockpit.data["sim/flightmodel/position/elevation"] -= float(state["target_ddh_m"])
    assert float(cockpit.fly()["target_ddh_m"]) == pytest.approx(0.0, abs=0.1)
    cockpit.pi.hud.vario.polar = None
    state = cockpit.fly()
    assert "target_ddh_m" not in state and "target_ttg_s" not in state and state["has_polar"] == "0"


def test_the_instruments_polar_serves_a_glider_without_ours_only(cockpit):
    vario = cockpit.pi.hud.vario
    ours = vario.polar  # the ASK 21's, measured
    polar = ("polar", 541, 0.85, 77, 0.86, 80, 0.86, 90, 0.86, 100, 0.90, 120, 1.11, 140, 1.50, 150, 1.82, 160, 2.23, 170, 2.80)
    cockpit.do(*polar)
    cockpit.fly()
    assert vario.polar is ours is not None
    vario.polar, vario.has_netto = None, False
    cockpit.do(*polar)
    assert cockpit.fly()["has_polar"] == "1" and vario.has_netto
    for mc in (0.0, 1.0, 3.0):
        assert vario.polar.speed_to_fly(mc) == pytest.approx(ours.speed_to_fly(mc), abs=1e-6)
    cockpit.pi.hud.set_aircraft(ASK21, True)
    assert vario.polar is ours


def test_the_maccready_set_is_the_one_used(cockpit):
    slow = float(on_the_first_leg(cockpit)["target_glide_ias_ms"])
    cockpit.xp.accessors["xp_gliding/maccready_ms"][1](cockpit.xp.accessors["xp_gliding/maccready_ms"][3], 3.0)
    state = cockpit.fly()
    assert state["mc_ms"] == "3" and float(state["target_glide_ias_ms"]) > slow + 3.0


def test_a_refused_point_is_told_for_a_while(cockpit):
    on_the_first_leg(cockpit)
    zone = cockpit.pi.computer.task.zones[1]
    zone.max_m = 1500.0
    cockpit.fly(ticks=10)  # a place seen outside
    p = cockpit.pi.computer.task.points[1]
    place(cockpit, p.lat, p.lon, 2000.0)
    cockpit.pi.computer.progress._last = None  # flown there, not put
    assert cockpit.fly()["refused"] == "1 high"
    cockpit.data["sim/time/total_running_time_sec"] += 20.0
    assert "refused" not in cockpit.fly()


def test_a_step_confirmed_for_a_point_is_done_only_there(cockpit):
    state = on_the_first_leg(cockpit)
    rev = state["task_rev"]
    for words in (("+1", rev, 0), ("+1", int(rev) + 1, 1), ("-1", rev, 2)):
        cockpit.do("step", *words)
        assert cockpit.fly()["nav_index"] == "1"
    cockpit.do("step", "+1", rev, 1)
    cockpit.do("step", "+1", rev, 1)  # the same touch twice moves it once
    assert cockpit.fly()["nav_index"] == "2"
    cockpit.do("step", "+1")
    cockpit.do("step", "+1")
    assert cockpit.fly()["nav_finished"] == "1"
    cockpit.do("step", "-1", rev, 3)
    assert cockpit.fly()["nav_finished"] == "1"
    cockpit.do("step", "-1", rev, 4)  # finished: the number of points
    assert cockpit.fly()["nav_finished"] == "0"


def test_looking_back_at_the_point_flown_to_from_anywhere(cockpit):
    on_the_first_leg(cockpit)
    for look, label in ((("+1", "+1"), "F"), (("-1",), "T")):
        for way in look:
            cockpit.do("target", way)
        assert cockpit.fly()["target_label"] == label
        cockpit.do("follow")
        assert cockpit.fly()["target_label"] == "1"


def test_unloading_a_task_that_is_no_longer_the_one_seen_does_nothing(cockpit):
    rev = load(cockpit)["task_rev"]
    cockpit.do("clear", int(rev) - 1)
    assert cockpit.fly()["nav_index"] == "0"
    cockpit.do("clear", rev)
    assert "nav_index" not in cockpit.fly()
    assert cockpit.read("tasks").splitlines()[0].split("\t")[2] == "0"  # and no row is the loaded one


def test_a_point_taken_by_flying_is_told_for_a_while_and_not_after_a_step(cockpit):
    def take():
        p = cockpit.pi.computer.task.points[1]
        place(cockpit, *destination(p.lat, p.lon, 180, 600), 2000.0)
        cockpit.fly()
        place(cockpit, *destination(p.lat, p.lon, 180, 480), 2000.0)
        cockpit.pi.computer.progress._last = None  # flown there, not put
        return cockpit.fly()
    assert "taken" not in on_the_first_leg(cockpit)  # by hand
    state = take()
    assert (state["taken"], state["nav_index"]) == ("1", "2")
    cockpit.do("step", "-1")
    assert "taken" not in cockpit.fly()
    assert take()["taken"] == "1"
    cockpit.data["sim/time/total_running_time_sec"] += 20.0
    assert "taken" not in cockpit.fly()


def test_each_start_of_the_plugin_has_its_own_name(cockpit):
    state = cockpit.fly()
    assert state["run"] == cockpit.pi.computer.link.run == cockpit.fly()["run"]
    assert state["run"].startswith("r")  # never read as a number
    assert state["flight"].startswith(state["run"] + ".")


POLAR = ("polar", 500, 0.5, 80, 1, 90, 1.1, 100, 1.3, 110, 1.6)


@pytest.mark.parametrize("words", [("step", "+1"), ("clear",), ("target", "+1"), POLAR])
def test_what_was_asked_in_the_last_flight_is_not_done_in_this_one(cockpit, words):
    before = load(cockpit)
    cockpit.pi.hud.vario.polar = None
    cockpit.do(*words)  # waiting for the next tick when the new flight comes
    cockpit.pi.XPluginReceiveMessage(0, cockpit.xp.MSG_AIRPORT_LOADED, 0)
    cockpit.pi.hud.vario.polar = None
    cockpit.do(*words, flight=before["flight"])  # and one from a screen that has not read the new one yet
    state = cockpit.fly()
    assert state["flight"] != before["flight"] and state["run"] == before["run"]
    assert (state["nav_index"], state["target_index"], state["task_rev"]) == ("0", "0", before["task_rev"])
    assert cockpit.pi.hud.vario.polar is None
    cockpit.do(*words)
    cockpit.fly()
    assert (cockpit.pi.computer.task is None or cockpit.pi.computer.progress.active == 1
            or cockpit.pi.computer.progress.target_index() == 1 or cockpit.pi.hud.vario.polar is not None)


def test_of_the_pages_requests_a_new_flight_keeps_only_the_choice_of_a_task(cockpit):
    load(cockpit)
    computer = cockpit.pi.computer
    computer._actions = [{"cmd": "next_point"}, {"cmd": "target", "delta": 1}, {"cmd": "clear_task"}]
    cockpit.pi.XPluginReceiveMessage(0, cockpit.xp.MSG_AIRPORT_LOADED, 0)
    assert computer._actions == [{"cmd": "clear_task"}]


def test_a_task_being_flown_is_replaced_only_when_that_was_confirmed(cockpit):
    def note():
        return cockpit.read("tasks").splitlines()[0].split("\t")[3]
    before = on_the_first_leg(cockpit)
    rev, tasks_rev = int(before["task_rev"]), before["tasks_rev"]
    cockpit.do("load", 1, tasks_rev)  # asked before the start was taken
    state = cockpit.fly()
    assert (state["task_rev"], state["nav_index"]) == (str(rev), "1") and "just begun" in note()
    cockpit.do("load", 1, state["tasks_rev"], rev + 1)  # confirmed over another task
    state = cockpit.fly()
    assert (state["task_rev"], state["nav_index"]) == (str(rev), "1") and "changed" in note()
    cockpit.do("load", 1, state["tasks_rev"], rev)
    state = cockpit.fly()
    assert (state["task_rev"], state["nav_index"]) == (str(rev + 1), "0") and note() == "-"
    for _ in range(4):
        cockpit.do("step", "+1")
    state = cockpit.fly()
    assert state["nav_finished"] == "1"
    cockpit.do("load", 1, state["tasks_rev"])  # flown: nothing to lose
    assert cockpit.fly()["nav_index"] == "0"


@pytest.mark.parametrize("ticks", [1, 2])
def test_a_start_crossed_just_before_a_task_is_loaded_over_it_counts(cockpit, ticks):
    """The progress looks at the place every second tick: a crossing between two looks is seen before the load."""
    load(cockpit)
    computer = cockpit.pi.computer
    start, first = computer.task.points[:2]
    way = bearing_deg(start.lat, start.lon, first.lat, first.lon)
    place(cockpit, *destination(start.lat, start.lon, way + 180, 2), 2000.0)
    cockpit.fly(ticks)
    assert not computer.progress.started
    place(cockpit, *destination(start.lat, start.lon, way, 1), 2000.0)
    cockpit.do("load", 1, computer.tasks_rev)
    assert cockpit.fly(1) is not None and computer.progress.taken == [(0, "line")]


@pytest.mark.parametrize("ticks", [1, 2])
@pytest.mark.parametrize("words", ["load", "step"])
def test_a_line_crossed_just_after_a_task_is_loaded_or_stepped_back_counts(cockpit, ticks, words):
    """The new progress knows where the glider is from that moment, not from its next look on."""
    load(cockpit)
    computer = cockpit.pi.computer
    start, first = computer.task.points[:2]
    way = bearing_deg(start.lat, start.lon, first.lat, first.lon)
    place(cockpit, *destination(start.lat, start.lon, way + 180, 2), 2000.0)
    if words == "step":
        cockpit.do("step", "+1")
    cockpit.fly(ticks)
    cockpit.do(*(("load", 1, computer.tasks_rev) if words == "load" else ("step", "-1")))
    cockpit.fly(1)
    assert not computer.progress.started
    place(cockpit, *destination(start.lat, start.lon, way, 1), 2000.0)
    cockpit.fly(2)
    assert computer.progress.taken[-1] == (0, "line")


def test_a_start_by_hand_while_paused_is_timed(cockpit):
    cockpit.data["sim/time/paused"] = 1
    load(cockpit)
    cockpit.do("step", "+1")
    assert cockpit.fly(2)["nav_started"] == "1"
    begun = cockpit.pi.computer.progress.start_t
    assert begun == pytest.approx(cockpit.data["sim/time/total_running_time_sec"], abs=0.21)
    cockpit.data["sim/time/paused"] = 0
    assert float(cockpit.fly(40)["nav_task_s"]) == pytest.approx(4.0, abs=0.41)


@pytest.mark.parametrize("message", ["MSG_PLANE_LOADED", "MSG_AIRPORT_LOADED"])
def test_a_new_flight_keeps_the_task_and_begins_it_again(cockpit, message):
    rev = load(cockpit)["task_rev"]
    for _ in range(4):
        cockpit.do("step", "+1")
    assert cockpit.fly()["nav_finished"] == "1"
    cockpit.pi.XPluginReceiveMessage(0, getattr(cockpit.xp, message), 0)
    state = cockpit.fly()
    assert (state["task_rev"], state["nav_index"], state["nav_started"], state["nav_finished"]) == (rev, "0", "0", "0")
    assert "nav_task_s" not in state


def test_a_jump_or_a_place_near_a_cloud_is_the_same_flight(cockpit, monkeypatch):
    on_the_first_leg(cockpit)
    cockpit.pi.hud.reset_instruments()
    assert cockpit.fly()["nav_index"] == "1"
    cockpit.pi.placing = True
    monkeypatch.setattr(cockpit.pi, "just_placed", lambda now: True)
    cockpit.pi.XPluginReceiveMessage(0, cockpit.xp.MSG_AIRPORT_LOADED, 0)
    assert cockpit.fly()["nav_index"] == "1"


# --- the texts ----------------------------------------------------------------------------


def test_what_is_not_known_has_no_line_and_zero_has_one():
    text = link.state_text({"ld": None, "mc_ms": 0.0, "vmg_ms": float("nan"), "thm_ms": 1.0, "thm_valid": False,
                            "nav": {"index": 0, "name": "A\tB\nC", "height": None,
                                    "target": {"ddh_m": 0.0, "ttg_s": None, "needs": {"label": "1", "m": 5.0}}}}, 7)
    assert fields(text) == {"seq": "7", "mc_ms": "0", "nav_index": "0", "nav_name": "A B C", "target_ddh_m": "0",
                            "target_needs_label": "1", "target_needs_m": "5"}


@pytest.mark.parametrize("text", ["", "go", "target", "target\t2", "target\t1", "step\t+2", "load\t1", "load\t0\t1",
                                  "load\ta\t1", "load\t1\t2\ta", "load\t1\t2\t3\t4", "list\t1", "follow\t1", "clear\ta", "step\t+1\t1", "step\t+1\t1\ta", "polar", "polar\t500\t1\t80\t1",
                                  "polar\t500\t1\t80\t1\t90\t1\t85\t1\t100\t2",  # speeds that go back
                                  "polar\t500\t1\t80\t4\t90\t3\t100\t2\t110\t1",  # nothing past its least sink
                                  "polar\t0\t1\t80\t1\t90\t2\t100\t3\t110\t4", "polar\t500\tnan\t80\t1\t90\t2\t100\t3\t110\t4"])
def test_what_is_no_request_is_refused(text):
    assert link.parse_request(text) is None


def test_the_requests():
    assert link.parse_request("target\t-1") == ("target", (-1,))
    assert link.parse_request("load\t3\t12") == ("load", (3, 12))
    assert link.parse_request("load\t3\t12\t2") == ("load", (3, 12, 2))
    assert link.parse_request("step\t+1\t4\t2") == ("step", (1, 4, 2)) and link.parse_request("step\t-1") == ("step", (-1,))
    assert link.parse_request("clear") == ("clear", ()) and link.parse_request("clear\t4") == ("clear", (4,))
    word, (table, mass, turn) = link.parse_request("polar\t500\t0.5\t80\t1\t90\t1.1\t100\t1.3\t110\t1.6")
    assert word == "polar" and table[0] == (80.0, 1.0) and (mass, turn) == (500.0, 0.5)


def test_every_zone_of_the_test_files_can_be_written():
    import glob
    for path in glob.glob("tests/data/**/*.*", recursive=True):
        if path.lower().endswith((".cup", ".pln")):
            for taskdef in taskfiles.load(path).tasks:
                task = Task(taskdef, path)
                lines = [line.split("\t") for line in link.task_text(task, 1).splitlines()]
                points = [line for line in lines if line[0] == "point"]
                assert len(points) == len(task.points) and all(len(line) == 11 for line in points)
                assert all("" not in line for line in lines)
                shapes = {line[1] for line in lines if line[0] in ("line", "circle", "ring")}
                assert shapes == {str(i) for i in range(len(points))}
                assert math.isfinite(sum(float(line[8]) for line in points))
                assert json.dumps(lines)
