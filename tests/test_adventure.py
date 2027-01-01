"""Prepared flights: the file, checked before anything is touched, and the way to a glider flying."""

import copy
import json
import math
import pathlib
import sys
import types

import pytest

from xp_gliding.adapter import adventure as adv
from xp_gliding.adapter.attempt import Attempt
from xp_gliding.adapter.config import DEFAULTS, Settings
from xp_gliding.nav import taskfiles
from xp_gliding.nav.geodesy import destination
from xp_gliding.nav.task import Progress, task_key

FOLDERS = sorted((pathlib.Path(adv.__file__).parent.parent / "assets" / "adventures").iterdir())
BISHOP = next(f for f in FOLDERS if f.name == "bishop-first-wave")
SANTIAGO = next(f for f in FOLDERS if f.name == "santiago-first-triangle")


@pytest.fixture
def data():
    return json.loads((BISHOP / adv.FILE).read_text(encoding="utf-8"))


@pytest.fixture
def santiago():
    return json.loads((SANTIAGO / adv.FILE).read_text(encoding="utf-8"))


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_every_adventure_shipped_reads_and_is_named_as_its_folder(folder):
    a = adv.read_adventure(folder)
    assert a.id == folder.name
    # X-Plane's own font has no other characters.
    assert all(t.isascii() for t in (a.name, a.place, a.about, a.goal, a.glider, a.lift, a.level, *a.tips))


def test_bishop_is_the_tutorials_flight():
    a = adv.read_adventure(BISHOP)
    init = a.init()
    assert init["local_time"] == {"day_of_year": 345, "time_in_24_hours": 13.0}  # 12 December, from 0
    assert init["lle_air_start"]["elevation_in_meters"] == 4100
    assert sum(init["weight"]["payload_weight_in_kilograms"]) == pytest.approx(180.4)
    east, north = a.wind_at(4100.0)
    assert math.hypot(east, north) == pytest.approx(30 * 0.514444) and east > 0 and north > 0
    assert (a.sky["wave_ms"], a.sky["wave_terrain"], a.sky["thermals_enabled"]) == (3.0, True, False)


def test_santiago_is_a_tow_and_the_example_triangle():
    a = adv.read_adventure(SANTIAGO)
    init = a.init()
    assert init["local_time"] == {"day_of_year": 322, "time_in_24_hours": 14.0}  # 19 November, from 0
    assert init["runway_start"] == {"airport_id": "SCTB", "runway": "01", "tow_type": "tug",
                                    "tow_aircraft": {"path": a.tug_acf}} and "lle_air_start" not in init
    example = taskfiles.load(SANTIAGO.parent.parent / "tasks" / "santiago-short-triangle.cup").tasks[0]
    assert a.task.key == task_key(example) and a.task.total_m == pytest.approx(29500, abs=100)
    lent = a.settings()
    assert set(lent) == set(adv.LENT_KEYS)
    assert (lent["tow_route"], lent["tow_release_m"], lent["computer_enabled"]) == ("left_circuit", 600.0, True)
    # One without a tow or a task leaves the pilot's tug and instruments alone.
    assert set(adv.read_adventure(BISHOP).settings()) == set(adv.SKY_KEYS)


@pytest.mark.parametrize("where, value, told", [
    (("start", "tow_route"), "xplane", "start.tow_route"),  # the route would not be the one on the card
    (("start", "tow_route"), "nowhere", "start.tow_route"),
    (("start", "release_above_field_m"), 50, "start.release_above_field_m"),
    (("start", "tug", "path"), "Aircraft/../x.acf", "start.tug.path"),
    (("start", "runway"), "", "start.runway"),
    (("task", "file"), "../task.cup", "task.file"),
    (("task", "file"), "task.tsk", "task.file"),
    (("task", "height_when_left", "point"), 0, "task.height_when_left.point"),
])
def test_a_mistake_in_a_tow_or_a_task_is_told(santiago, where, value, told):
    part = santiago
    for key in where[:-1]:
        part = part[key]
    part[where[-1]] = value
    with pytest.raises(adv.AdventureError, match=told):
        adv.Adventure(santiago)


def test_the_task_beside_the_file_is_checked_too(santiago, tmp_path):
    def read():
        (tmp_path / adv.FILE).write_text(json.dumps(santiago), encoding="utf-8")
        return adv.read_adventure(tmp_path)

    with pytest.raises(adv.AdventureError, match="task.cup could not be read"):
        read()
    (tmp_path / "task.cup").write_text("name,code,country,lat,lon,elev,style\n")
    with pytest.raises(adv.AdventureError, match="task.cup has no task"):
        read()
    (tmp_path / "task.cup").write_bytes((SANTIAGO / "task.cup").read_bytes())
    assert len(read().task.points) == 4
    santiago["task"]["height_when_left"]["point"] = 3  # the finish is not left
    with pytest.raises(adv.AdventureError, match="turn point"):
        read()


def test_the_adventures_in_a_folder_from_the_first_to_fly(tmp_path):
    assert adv.find_adventures(tmp_path / "not there") == []
    assert [pathlib.Path(p).name for p in adv.find_adventures(BISHOP.parent)] == list(adv.ORDER)  # none is missing in it
    assert sorted(adv.ORDER) == [f.name for f in FOLDERS]
    for name in ("b", "a", "bishop-first-wave"):  # the pilot's own, by name
        (tmp_path / name).mkdir()
        (tmp_path / name / adv.FILE).write_text("{}")
    assert [pathlib.Path(p).name for p in adv.find_adventures(tmp_path)] == ["bishop-first-wave", "a", "b"]


def test_what_the_file_does_not_say_is_the_plugins_default(data):
    data["sky"] = {"wave_ms": 2.0}
    sky = adv.Adventure(data).sky
    assert set(sky) == set(adv.SKY_KEYS)
    assert {k: v for k, v in sky.items() if v != DEFAULTS[k]} == {"wave_ms": 2.0}


def test_the_wind_between_two_layers(data):
    data["weather"]["wind"] = [{"altitude_msl_ft": 0, "speed_kt": 0, "from_true_deg": 270},
                               {"altitude_msl_ft": 10000, "speed_kt": 40, "from_true_deg": 270}]
    a = adv.Adventure(data)
    assert a.wind_at(5000 * 0.3048) == pytest.approx((20 * 0.514444, 0.0), abs=1e-9)
    assert a.wind_at(9000.0) == pytest.approx((40 * 0.514444, 0.0), abs=1e-9)


@pytest.mark.parametrize("where, value, told", [
    (("format",), 2, "format 2"),
    (("name",), "", "name"),
    (("name",), "two\nlines", "name"),
    (("briefing", "tips"), "one", "briefing.tips"),
    (("glider", "path"), "Aircraft/../../secret.acf", "glider.path"),
    (("glider", "path"), "C:/Aircraft/x.acf", "glider.path"),
    (("glider", "path"), "Aircraft/x.exe", "glider.path"),
    (("glider", "payload_kg"), [90, -5], "payload_kg[1]"),
    (("start", "kind"), "winch", "winch"),
    (("start", "latitude"), 137.0, "start.latitude"),
    (("start", "latitude"), float("nan"), "start.latitude"),
    (("start", "altitude_msl_m"), "4100", "start.altitude_msl_m"),
    (("start", "trim"), True, "start.trim"),
    (("time",), {"month": 2, "day": 30, "local_hour": 12}, "time.day"),
    (("weather", "wind"), [], "weather.wind"),
    (("weather", "wind"), [{"altitude_msl_ft": 5000, "speed_kt": 1, "from_true_deg": 0}] * 2, "layer by layer"),
    (("sky", "wave_ms"), 300.0, "sky.wave_ms"),
    (("sky", "sky"), "nowhere", "sky.sky"),
    (("sky", "hud_enabled"), True, "sky.hud_enabled"),  # how things are shown is the pilot's
    (("sky", "hotspots"), "mine.csv", "sky.hotspots"),
    (("briefing", "oxygen"), "yes", "briefing.oxygen"),
])
def test_a_mistake_in_the_file_is_told_by_its_name(data, where, value, told):
    part = data
    for key in where[:-1]:
        part = part[key]
    part[where[-1]] = value
    with pytest.raises(adv.AdventureError, match=told.replace("[", r"\[")):
        adv.Adventure(data)


def test_each_key_is_needed(data):
    for section in ("briefing", "glider", "start", "time", "weather"):
        for key in data[section].keys() - {"question", "hint", "oxygen"}:  # those a file may do without
            less = copy.deepcopy(data)
            del less[section][key]
            with pytest.raises(adv.AdventureError, match=f"{section}.{key} is missing"):
                adv.Adventure(less)


@pytest.mark.parametrize("text", ["", "{", "[]", "null", "[" * 100000])
def test_a_file_that_is_not_an_adventure(tmp_path, text):
    (tmp_path / adv.FILE).write_text(text)
    with pytest.raises(adv.AdventureError):
        adv.read_adventure(tmp_path)
    with pytest.raises(adv.AdventureError, match="could not be read"):
        adv.read_adventure(tmp_path / "not there")


def test_a_glider_not_installed_is_named(tmp_path):
    a = adv.read_adventure(BISHOP)
    assert "Schleicher ASK 21 is not installed" in adv.missing(a, tmp_path)
    path = tmp_path.joinpath(*a.acf.split("/"))
    path.parent.mkdir(parents=True)
    path.write_text("")
    assert adv.missing(a, tmp_path) is None
    assert "Piper PA-18 Super Cub is not installed" in adv.missing(adv.read_adventure(SANTIAGO), tmp_path)
    minden = adv.read_adventure(BISHOP.parent / "minden-the-return-ticket")
    assert adv.missing(minden, tmp_path) == "Schleicher ASG 29 (B21 NG) is not installed (free on x-plane.org: ASG29 B21 NG)"


def test_a_glider_in_another_folder_is_found(tmp_path):
    folder, known = BISHOP.parent / "minden-the-return-ticket", {}
    a = adv.read_adventure(folder)
    adv.look_for_aircraft(a, tmp_path, known)
    assert known == {"asg29_b21_ng.acf": None, "pa-18-150.acf": None} and adv.missing(a, tmp_path)
    for path in ("Aircraft/Addons/My gliders/B21/NG/ASG29_B21_NG/ASG29_B21_NG.acf", a.tug_acf):
        tmp_path.joinpath(*path.split("/")).parent.mkdir(parents=True)
        tmp_path.joinpath(*path.split("/")).write_text("")
    adv.look_for_aircraft(a, tmp_path, {})
    assert a.acf == "Aircraft/Addons/My gliders/B21/NG/ASG29_B21_NG/ASG29_B21_NG.acf" and adv.missing(a, tmp_path) is None
    assert a.init()["aircraft"]["path"] == a.acf
    b = adv.read_adventure(folder)  # where the file says comes first
    tmp_path.joinpath(*b.acf.split("/")).parent.mkdir(parents=True)
    tmp_path.joinpath(*b.acf.split("/")).write_text("")
    asked = b.acf
    adv.look_for_aircraft(b, tmp_path, {})
    assert b.acf == asked


def found_by_name(folder, name):
    steps = adv.installed(folder, [name])
    opened = 0
    while True:
        try:
            next(steps)
            opened += 1
        except StopIteration as done:
            return done.value[0], opened


def test_the_copy_in_the_fewest_folders_and_laminars_first(tmp_path):
    for path in ("Backup/old/NG.acf", "Club/NG.ACF", "Backup/deep/er/K.acf", "laminar research/K/more/K.acf", "K.acf"):
        (tmp_path / "Aircraft" / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "Aircraft" / path).write_text("")
    assert found_by_name(tmp_path, "NG.acf")[0] == "Aircraft/Club/NG.ACF"
    assert found_by_name(tmp_path, "k.acf")[0] == "Aircraft/laminar research/K/more/K.acf"


def test_links_to_a_folder_over_them_are_not_followed(tmp_path):
    aircraft, elsewhere = tmp_path / "Aircraft", tmp_path / "elsewhere"
    (aircraft / "club").mkdir(parents=True)
    elsewhere.mkdir()
    (elsewhere / "NG.acf").write_text("")
    links = {aircraft / "a": aircraft, aircraft / "b": aircraft, aircraft / "club" / "c": aircraft, aircraft / "club" / "ng": elsewhere,
             elsewhere / "back": elsewhere}
    for link, to in links.items():
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(to), str(link))
        else:
            link.symlink_to(to, target_is_directory=True)
    assert found_by_name(tmp_path, "NG.acf") == ("Aircraft/club/ng/NG.acf", 3)


def test_an_aircraft_file_named_in_capitals(data):
    data["glider"]["path"] = "Aircraft/Club/ASK21.ACF"
    assert adv.Adventure(data).acf == "Aircraft/Club/ASK21.ACF"


class FakeIO:
    """X-Plane as seen on 2026-12-24: the wind and the load a frame after loading, the airspeed later."""

    def __init__(self, a):
        self.a, self.frames, self.held, self.refuse = a, 0, 0, None
        self.is_paused, self.axis, self.trimmed, self.inside = False, False, None, None
        self.wind_after, self.ias_after, self.loads = 2, 240, 0
        self.tug = True
        self.wheel, self.lets_go, self.tank = 1.0, None, 0.0  # lets_go: the frame the glider's own script does so

    def init_flight(self, init):
        if self.inside:
            self.inside()  # X-Plane's messages come from inside the call
        if self.refuse:
            raise RuntimeError(self.refuse)
        self.loads, self.frames = self.loads + 1, 0
        return 16.7

    def read(self):
        a, there = self.a, self.frames > self.wind_after
        slowed = 0.57 if a.on_tow else 1.0  # near the ground, as X-Plane does
        wind_e, wind_n = (slowed * w for w in a.wind_at(a.msl_m)) if there else (0.0, 0.0)
        return types.SimpleNamespace(
            acf="D:\\X-Plane 12/" + a.acf, lat=a.lat, lon=a.lon, msl_m=a.msl_m - 4.0, load_kg=(sum(a.payload_kg) + 0.4 if there else -5.0) + self.tank,
            day=a.day_of_year, local_s=3600.0 * a.hour + self.frames / 60.0, wind_e=wind_e, wind_n=wind_n,
            ias_ms=a.ias_ms if not a.on_tow and self.frames > self.ias_after else 0.0)

    def brake(self):
        if self.frames == self.lets_go:
            self.wheel = 0.0
        return self.wheel

    def set_brake(self, ratio):
        self.wheel = ratio

    def set_water(self, kg):
        self.tank = kg

    def tug_there(self):
        return self.tug

    def hold(self, *flight):
        self.held += 1

    def paused(self):
        return self.is_paused

    def pause(self, on):
        self.is_paused = on

    def trim(self, ratio):
        self.trimmed = None if self.axis else ratio
        return not self.axis


class Flight:
    def __init__(self, folder=BISHOP):
        self.a = adv.read_adventure(folder)
        self.io, self.settings, self.log = FakeIO(self.a), Settings(), []
        self.wave = self.cloud = self.cumulus = True
        self.start = adv.Start(self.io, lambda a: self.settings.lend(a.settings()), self.back, lambda: self.wave, lambda: self.cloud,
                               self.log.append, lambda: self.cumulus)
        self.now = 100.0

    def back(self):
        self.settings.update(self.settings.give_back(adv.LENT_KEYS))

    def run(self, seconds):
        for _ in range(int(60 * seconds)):
            self.now += 1.0 / 60.0
            if not self.io.is_paused:
                self.io.frames += 1
            if not self.start.step(self.now):
                return


def test_asked_held_ready_and_flying():
    f = Flight()
    assert f.start.ask(f.a, f.now) and not f.start.ask(f.a, f.now)
    f.run(0.1)
    assert f.io.loads == 0  # the window says that it is loading first
    f.run(3.0)
    assert f.io.loads == 1 and f.start.stage == adv.HOLDING and f.io.held > 100  # no airspeed yet
    f.run(3.0)
    assert f.start.stage == adv.READY and f.io.is_paused and f.io.trimmed == 0.7
    held = f.io.held
    f.run(60.0)
    assert f.start.stage == adv.READY and f.io.held == held  # it waits for the pilot
    f.start.take_over()
    assert f.start.stage == adv.FLYING and not f.io.is_paused and not f.start.busy


def test_the_wave_is_waited_for_and_its_absence_told():
    f = Flight()
    f.wave = False
    f.start.ask(f.a, f.now)
    f.run(40.0)
    assert f.start.stage == adv.HOLDING
    f.run(10.0)
    assert f.start.stage == adv.FAILED and "wave not standing" in f.start.problem and "wind" not in f.start.problem
    assert not f.settings.lent and f.settings.wave_ms == DEFAULTS["wave_ms"]
    f.wave = True  # and it can be tried again
    assert f.start.ask(f.a, f.now)
    f.run(6.0)
    assert f.start.stage == adv.READY


@pytest.mark.parametrize("east, north, late, stage", [
    (0.0, 46.0, 20.0, adv.READY), (0.0, 46.0, 40.0, adv.READY), (30.0, 35.0, 40.0, adv.READY), (0.0, 15.0, 30.0, adv.READY)])
def test_a_wind_behind_does_not_carry_it_out_of_its_place_while_the_cumulus_are_waited_for(east, north, late, stage):
    """Astra's R2: with 30 kt behind the ASG 29 is 1500 m away at 33 s, and the cumulus were waited for up to 35."""
    f = Flight(BISHOP.parent / "bitterwasser-the-long-way-home")
    still, off = f.io.read, [0.0]

    def moving():
        s, t = still(), f.io.frames / 60.0
        s.lat += (off[0] + north * t) / 111195.0
        s.lon += east * t / (111195.0 * math.cos(math.radians(f.a.lat)))
        return s
    f.io.read, f.cumulus = moving, False
    f.start.ask(f.a, f.now)
    f.run(late)
    f.cumulus = True
    f.run(1.0)
    assert f.start.stage == stage and f.io.is_paused
    # One that X-Plane puts elsewhere is not as asked, clouds or none.
    off[0], f.io.is_paused = 3000.0, False
    f.start.ask(f.a, f.now)
    f.run(50.0)
    assert f.start.stage == adv.FAILED and "place" in f.start.problem


def test_the_cumulus_are_waited_for_in_the_air_but_not_for_ever():
    bitterwasser = BISHOP.parent / "bitterwasser-the-long-way-home"
    f = Flight(bitterwasser)
    f.cumulus = False
    f.start.ask(f.a, f.now)
    f.run(20.0)
    assert f.start.stage == adv.HOLDING and [c[0] for c in f.start.checks if not c[1]] == ["cumulus"]
    f.cumulus = True
    f.run(1.0)
    assert f.start.stage == adv.READY
    f = Flight(bitterwasser)
    f.cumulus = False
    f.start.ask(f.a, f.now)
    f.run(37.0)
    assert f.start.stage == adv.READY


def test_the_cloud_on_the_card_is_waited_for(data):
    f = Flight()
    f.cloud = False
    f.start.ask(f.a, f.now)
    f.run(20.0)
    assert f.start.stage == adv.HOLDING and [c[0] for c in f.start.checks if not c[1]] == ["cloud"]
    f.cloud = True
    f.run(1.0)
    assert f.start.stage == adv.READY
    data["sky"]["wave_lens"] = False  # an adventure without it does not wait
    f.cloud, f.a = False, adv.Adventure(data)
    f.start.ask(f.a, f.now)
    f.run(6.0)
    assert f.start.stage == adv.READY


def test_a_pause_while_it_is_held_is_no_failure():
    f = Flight()
    f.start.ask(f.a, f.now)
    f.run(1.0)
    f.io.is_paused = True
    f.run(120.0)
    assert f.start.stage == adv.HOLDING
    f.io.is_paused = False
    f.run(6.0)
    assert f.start.stage == adv.READY


def test_a_flight_refused_gives_the_settings_back():
    f = Flight()
    f.settings.update({"wave_ms": 1.0, "seed": 4})
    f.io.refuse = "Could not load the aircraft"
    f.start.ask(f.a, f.now)
    f.run(1.0)
    assert f.start.stage == adv.FAILED and "Could not load" in f.start.problem and not f.start.loading
    assert (f.settings.wave_ms, f.settings.seed) == (1.0, 4) and not f.settings.lent


def test_a_flight_refused_leaves_the_adventure_being_flown_as_it_was():
    for taken_over in (True, False):
        f = Flight()
        f.settings.update({"seed": 4})
        f.start.ask(f.a, f.now)
        f.run(6.0)
        if taken_over:
            f.start.take_over()
        stage, bishop = f.start.stage, f.a
        f.a, f.io.refuse = adv.read_adventure(SANTIAGO), "no such place"
        f.start.ask(f.a, f.now)
        f.run(1.0)
        assert (f.start.stage, f.start.adventure) == (stage, bishop) and f.io.is_paused != taken_over
        assert f.start.refused is f.a and "no such place" in f.start.problem and f.settings.seed == 7
        assert f.start.new_flight() and f.settings.seed == 4 and not f.settings.lent and f.start.refused is None


def test_a_flight_that_fails_after_it_began_gives_the_settings_back():
    f = Flight()
    f.settings.update({"seed": 4})
    f.start.ask(f.a, f.now)
    f.run(6.0)
    f.start.take_over()
    f.start.ask(f.a, f.now)
    f.io.inside, f.io.refuse = f.start.new_flight, "it stopped half way"
    f.run(1.0)
    assert f.start.stage == adv.FAILED and f.start.refused is None and f.settings.seed == 4 and not f.settings.lent


def test_an_adventure_that_ends_as_another_is_asked_for_gives_its_settings_back():
    f = Flight()
    f.settings.update({"seed": 4})
    f.start.ask(f.a, f.now)
    f.run(6.0)
    f.start.take_over()
    f.start.ask(f.a, f.now)
    f.start.new_flight()  # the pilot's own, in the moment before it loads
    assert f.settings.seed == 4 and f.start.stage == adv.ASKED
    f.io.refuse = "no such place"
    f.run(1.0)
    assert f.start.stage == adv.FAILED and not f.settings.lent


def test_its_own_new_flight_messages_do_not_end_it_and_anothers_do():
    f = Flight()
    f.settings.update({"seed": 4})
    f.io.inside = lambda: ended.append(f.start.new_flight())
    ended = []
    f.start.ask(f.a, f.now)
    assert not f.start.new_flight()  # another flight just before it: still wanted
    f.run(6.0)
    f.start.take_over()
    assert ended == [False] and f.settings.seed == 7
    assert f.start.ask(f.a, f.now)  # again, from the air
    f.run(6.0)
    assert ended == [False, False] and f.io.loads == 2 and f.start.stage == adv.READY
    assert f.settings.as_dict()["seed"] == 4  # lent twice, the pilot's is still what is saved
    assert f.start.new_flight() and f.start.stage == adv.IDLE and f.settings.seed == 4 and not f.settings.lent


def test_asked_again_while_paused_and_ready():
    f = Flight()
    f.start.ask(f.a, f.now)
    f.run(6.0)
    assert f.start.stage == adv.READY and f.start.ask(f.a, f.now)
    f.run(6.0)
    assert f.io.loads == 2 and f.start.stage == adv.READY


def test_the_trim_is_left_to_an_axis_that_has_it():
    f = Flight()
    f.io.axis = True
    f.start.ask(f.a, f.now)
    f.run(6.0)
    assert f.start.stage == adv.READY and f.io.trimmed is None and "left to its axis" in f.log[-1]


def test_the_plugin_going_off_leaves_nothing_half_done():
    f = Flight()
    f.start.ask(f.a, f.now)
    f.run(1.0)
    f.start.stop()
    assert f.start.stage == adv.IDLE and not f.settings.lent and not f.start.step(f.now)


def test_a_setting_the_pilot_changes_in_the_adventure_is_the_pilots():
    f = Flight()
    f.start.ask(f.a, f.now)
    f.run(6.0)
    f.settings.update({"wave_ms": 2.0})
    f.start.new_flight()
    assert f.settings.wave_ms == 2.0 and f.settings.thermals_enabled


def test_a_tow_is_neither_held_nor_paused():
    f = Flight(SANTIAGO)
    f.io.tug = False
    f.start.ask(f.a, f.now)
    f.run(5.0)
    assert f.start.stage == adv.HOLDING and [c[0] for c in f.start.checks if not c[1]] == ["tug"]
    f.io.tug, f.io.wind_after = True, 10 ** 6
    f.run(1.0)
    assert f.start.stage == adv.HOLDING and "wind" in [c[0] for c in f.start.checks if not c[1]]  # calm: it has not come yet
    f.io.wind_after = 2
    f.run(1.0)
    assert f.start.stage == adv.FLYING and not f.io.held and not f.io.is_paused and f.io.trimmed is None
    assert f.settings.tow_route == "left_circuit" and f.settings.as_dict()["tow_route"] == DEFAULTS["tow_route"]
    f.start.new_flight()
    assert not f.settings.lent


def test_a_glider_that_does_not_stand_braked_waits_in_a_pause():
    f = Flight(SANTIAGO)
    f.io.lets_go, f.io.tank = 2, 50.0  # and it fills itself with water, as the ASG29 does
    f.start.ask(f.a, f.now)
    f.run(5.0)
    assert f.start.stage == adv.READY and f.io.is_paused and f.io.wheel == 1.0 and not f.io.held and f.io.tank == 0.0
    assert "does not stand braked" in f.log[-1]
    f.start.take_over()
    assert f.start.stage == adv.FLYING and f.io.wheel == 0.0 and not f.io.is_paused


def test_the_water_asked_for(santiago):
    santiago["glider"]["water_kg"] = 100
    f = Flight(SANTIAGO)
    f.a = f.io.a = adv.Adventure(santiago)
    f.start.ask(f.a, f.now)
    f.run(5.0)
    assert f.start.stage == adv.FLYING and f.io.tank == 100.0
    santiago["glider"]["water_kg"] = -1
    with pytest.raises(adv.AdventureError, match="glider.water_kg"):
        adv.Adventure(santiago)


# --- the try at a task (adapter/attempt.py) -----------------------------------------------------

class Try:
    """A glider moved round the task by the test, looked at four times a second as the plugin does."""

    def __init__(self):
        self.a = adv.read_adventure(SANTIAGO)
        self.points = [(p.lat, p.lon) for p in self.a.task.points]
        self.attempt, self.progress = Attempt(self.a), Progress(self.a.task)
        self.t, self.landings = 1000.0, 0

    def at(self, place, msl=1500.0, seconds=60.0, towing=False, ground=False, speed=30.0, crashed=False):
        """There after `seconds`, and looked at, with the task closed to a start until released."""
        self.t += seconds
        if self.attempt.on_tow and not towing:  # released: the look before this one opened the start
            self.attempt.look(self.t, *place, msl, ground, speed, towing, crashed, self.progress)
        if self.attempt.start_open:
            self.progress.update(*place, self.t, msl)
        self.landings += self.attempt.look(self.t, *place, msl, ground, speed, towing, crashed, self.progress)
        return self.attempt.lines

    def round(self, heights=(1300.0, 1900.0, 1400.0, 1000.0)):
        south, north = (destination(*self.points[0], 344.0, d) for d in (-400.0, 400.0))
        self.at(south, 1250.0, towing=True)
        self.at(south, 1250.0)
        self.at(north, heights[0], 30.0)
        for i, msl in zip((1, 2, 3), heights[1:]):
            self.at(destination(*self.points[i], 0.0, 900.0), msl, 600.0)
            self.at(self.points[i], msl, 40.0)


def test_a_try_from_the_runway_to_home():
    f = Try()
    home = f.points[0]
    assert "Release the wheel brake" in f.at(home, 648.0, ground=True, speed=0.0)[0]
    assert "On the tow" in f.at(destination(*home, 344.0, -400.0), 700.0, towing=True)[0]
    f.at(destination(*home, 344.0, 400.0), 750.0, towing=True)  # the take-off over the line
    assert not f.progress.started
    f.round()
    assert f.attempt.completed and f.progress.finished
    lines = f.attempt.lines
    assert lines[0].startswith("Completed: 29.5 km in 32:") and "km/h" in lines[0]
    assert lines[1] == "You left Cerro Manquehue at 1900 m (6230 ft)."
    for _ in range(3):
        f.at(home, 648.0, 2.0, ground=True, speed=0.2)
    assert f.landings == 1 and f.attempt.lines[2] == "Landed at Tobalaba."


def test_oxygen_is_asked_for_on_the_runway_too():
    f = Try()
    home = f.points[0]
    assert len(f.at(home, 648.0, ground=True, speed=0.0)) == 1
    f.a.oxygen = True
    assert "Oxygen" in f.at(home, 648.0, ground=True, speed=0.0)[1]
    assert "Oxygen" not in " ".join(f.at(destination(*home, 344.0, -400.0), 700.0, towing=True))


def test_a_try_not_finished_says_how_far_it_came():
    f = Try()
    south, north = (destination(*f.points[0], 344.0, d) for d in (-400.0, 400.0))
    f.at(south, towing=True)
    assert f.at(south) == ("The start line at Tobalaba is not crossed yet.",)
    f.at(north, seconds=30.0)
    f.at(destination(*f.points[1], 180.0, 900.0), 1650.0, 600.0)
    f.at(f.points[1], 1640.0, 40.0)
    f.at(destination(*f.points[1], 212.0, 1400.0), 1580.0, 40.0)  # the last look within 1500 m of it
    field = destination(*f.points[1], 212.0, 5000.0)
    f.at(field, 700.0, 200.0)
    for _ in range(3):
        lines = f.at(field, 600.0, 2.0, ground=True, speed=0.0)
    assert lines[0].startswith("1 of 3 points, 13.") and lines[0].endswith("km left. Next: Cerro San Cristobal.")
    assert lines[1].startswith("You left Cerro Manquehue at 1580 m")
    assert lines[2].startswith("Landed ") and lines[2].endswith("km from Tobalaba.") and f.landings == 1


def test_a_point_passed_by_hand_is_not_told_as_flown():
    f = Try()
    f.at(f.points[0], towing=True)
    f.at(f.points[0])
    for _ in range(4):
        f.progress.step(1, f.t)
    assert f.progress.finished
    assert f.at(f.points[0])[0].startswith("Round, with a point passed by hand") and not f.attempt.completed


def test_a_start_left_on_the_runway_is_no_landing():
    f = Try()
    for _ in range(5):
        f.at(f.points[0], 648.0, 2.0, ground=True, speed=0.0)
    assert not f.landings and not f.attempt.landed


def test_another_task_loaded_leaves_the_try_as_it_was():
    f = Try()
    f.at(destination(*f.points[0], 344.0, -400.0), towing=True)
    f.at(destination(*f.points[0], 344.0, -400.0))
    f.at(destination(*f.points[0], 344.0, 400.0), seconds=30.0)
    f.at(destination(*f.points[0], 344.0, 1000.0), seconds=30.0)
    told = f.attempt.lines
    f.attempt.look(f.t + 60.0, *f.points[2], 900.0, False, 30.0, False, False, None)
    assert f.attempt.lines == told and "0 of 3" in told[0]


def test_up_without_the_tug_is_released_too_but_not_the_drop_on_the_runway():
    f = Try()
    f.at(f.points[0], 650.0, 0.25)
    f.at(f.points[0], 648.0, 0.25, ground=True, speed=0.0)
    assert not f.attempt.start_open
    f.at(f.points[0], 700.0, 5.0)
    f.at(f.points[0], 800.0, 9.0)
    assert not f.attempt.start_open
    f.at(f.points[0], 820.0, 2.0)
    assert f.attempt.start_open


def test_landed_and_towed_up_again():
    f = Try()
    home = f.points[0]
    f.at(home, towing=True)
    f.at(home)
    for _ in range(3):
        f.at(home, 648.0, 2.0, ground=True, speed=0.0)
    assert f.attempt.landed
    assert f.at(home, 700.0, towing=True)[0].startswith("On the tow") and not f.attempt.start_open
    f.at(home)
    assert f.attempt.start_open and not any("Landed" in line for line in f.attempt.lines)


def test_a_crash_is_no_landing():
    f = Try()
    f.round()
    for _ in range(4):
        lines = f.at(f.points[0], 648.0, 2.0, ground=True, speed=0.0, crashed=True)
    assert f.landings == 1 and not f.attempt.landed
    assert lines[0].startswith("Completed") and lines[-1] == "The flight ended in a crash."
    f = Try()  # on the tow
    f.at(f.points[0], towing=True)
    assert f.at(f.points[0], towing=True, crashed=True) == ("The flight ended in a crash.",)


def test_a_finish_named_finish_is_told_as_words():
    """As in PLN soaring tasks, whose points are called Start and Finish."""
    f = Try()
    points = f.attempt.task.points
    points[0], points[-1] = copy.copy(points[0]), copy.copy(points[-1])  # Tobalaba is both
    points[0].name, points[-1].name = "Start 6000", "Finish"
    home = f.points[0]
    f.at(home, towing=True)
    assert f.at(home) == ("The start line is not crossed yet.",)
    for _ in range(3):
        f.at(home, 648.0, 2.0, ground=True, speed=0.0)
    assert f.attempt.lines[-1] == "Landed at the finish."


@pytest.mark.parametrize("key, value", [("wave_ms", "3.0"), ("wave_ms", True), ("seed", True), ("seed", 2.5), ("seed", 10 ** 400),
                                        ("xpsky_level", 0.5), ("blue_day", "yes"), ("sky", 3)])
def test_a_setting_of_another_kind_is_refused_before_the_flight(key, value):
    data = json.loads((BISHOP / "flight.json").read_text(encoding="utf-8"))
    data["sky"][key] = value
    with pytest.raises(adv.AdventureError, match=f"sky.{key} cannot be"):
        adv.Adventure(data)


def test_a_setting_is_kept_in_its_own_kind():
    data = json.loads((BISHOP / "flight.json").read_text(encoding="utf-8"))
    data["sky"].update(wave_ms=3, seed=7.0, wave_terrain=1)
    sky = adv.Adventure(data).sky
    assert [(type(sky[key]), sky[key]) for key in ("wave_ms", "seed", "wave_terrain")] == [(float, 3.0), (int, 7), (bool, True)]


def test_a_file_saved_with_a_mark_first_is_read(tmp_path):
    (tmp_path / "flight.json").write_text((BISHOP / "flight.json").read_text(encoding="utf-8"), encoding="utf-8-sig")
    assert adv.read_adventure(tmp_path).name.startswith("Bishop")


def test_an_aircraft_ten_folders_under_aircraft_is_found(tmp_path):
    folder = tmp_path.joinpath("Aircraft", *"abcdefghij")
    folder.mkdir(parents=True)
    (folder / "deep.acf").write_text("")
    assert found_by_name(tmp_path, "deep.acf")[0] == "Aircraft/a/b/c/d/e/f/g/h/i/j/deep.acf"


def test_the_plain_window_tells_the_hour_and_the_calm(monkeypatch):
    monkeypatch.setitem(sys.modules, "xp", types.SimpleNamespace())
    from xp_gliding.adapter import adventure_card
    a = types.SimpleNamespace(hour=14.999, date=(1, 5), msl_m=0.0, wind_at=lambda msl: (0.0, 0.0))
    assert adventure_card.clock(a) == "15:00" and adventure_card.wind(a) == "calm" and "15:00" in adventure_card.day(a)
    a.hour = 23.999
    assert adventure_card.clock(a) == "00:00"
