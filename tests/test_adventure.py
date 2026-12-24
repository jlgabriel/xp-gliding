"""Prepared flights: the file, checked before anything is touched, and the way to a glider flying."""

import copy
import json
import math
import pathlib
import types

import pytest

from xp_gliding.adapter import adventure as adv
from xp_gliding.adapter.config import DEFAULTS, Settings

FOLDERS = sorted((pathlib.Path(adv.__file__).parent.parent / "assets" / "adventures").iterdir())
BISHOP = next(f for f in FOLDERS if f.name == "bishop-first-wave")


@pytest.fixture
def data():
    return json.loads((BISHOP / adv.FILE).read_text(encoding="utf-8"))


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
        for key in data[section]:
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


class FakeIO:
    """X-Plane as seen on 2026-12-24: the wind and the load a frame after loading, the airspeed later."""

    def __init__(self, a):
        self.a, self.frames, self.held, self.refuse = a, 0, 0, None
        self.is_paused, self.axis, self.trimmed, self.inside = False, False, None, None
        self.wind_after, self.ias_after, self.loads = 2, 240, 0

    def init_flight(self, init):
        if self.inside:
            self.inside()  # X-Plane's messages come from inside the call
        if self.refuse:
            raise RuntimeError(self.refuse)
        self.loads, self.frames = self.loads + 1, 0
        return 16.7

    def read(self):
        a, there = self.a, self.frames > self.wind_after
        wind_e, wind_n = a.wind_at(a.msl_m) if there else (0.0, 0.0)
        return types.SimpleNamespace(
            acf="D:\\X-Plane 12/" + a.acf, lat=a.lat, lon=a.lon, msl_m=a.msl_m - 4.0, load_kg=180.4 if there else 79.0,
            day=a.day_of_year, local_s=3600.0 * a.hour + self.frames / 60.0, wind_e=wind_e, wind_n=wind_n,
            ias_ms=a.ias_ms if self.frames > self.ias_after else 0.0)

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
    def __init__(self):
        self.a = adv.read_adventure(BISHOP)
        self.io, self.settings, self.log = FakeIO(self.a), Settings(), []
        self.wave = self.cloud = True
        self.start = adv.Start(self.io, self.settings.lend, self.back, lambda: self.wave, lambda: self.cloud,
                               self.log.append)
        self.now = 100.0

    def back(self):
        self.settings.update(self.settings.give_back(adv.SKY_KEYS))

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
