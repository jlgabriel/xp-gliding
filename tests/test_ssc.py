"""Sim Soaring Club packages made into adventures inside the plugin (xp_gliding/ssc, adapter/importer.py), with
packages, an X-Plane and a ground made up here: real ones stay out of the repository."""

import array
import json
import math
import struct
import zipfile

import pytest

import test_ssc_to_adventure as made_up
from test_adventure_window import answer, call, click, command, only_two_adventures, prepare, windows
from test_plugin_smoke import run_adventure
from xp_gliding.adapter import adventure as adv
from xp_gliding.adapter.importer import Importer, has_task
from xp_gliding.ssc import package, places, run, weather
from xp_gliding.ssc.flight import IMPORT_FILE, Import, choose_seed, tow

RUNWAY = "100 14.94 23 0 0.00 0 0 0  16 47.0045 8.9985 0 0 2 0 0 0 34 47.0 9.0 52 0 2 0 0 0\n"
PLANES = ("Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf", "Aircraft/Laminar Research/Piper PA-18 Super Cub/PA-18-150.acf")
SHEET = {**made_up.SHEET, "RecommendedGliders": "Club class, unflapped"}


def dsf(path, height):
    """A tile with nothing but its elevation, 11 by 11 of height(row, column) from the south-west."""
    def atom(name, data):
        return name[::-1].encode() + struct.pack("<I", 8 + len(data)) + data
    z = array.array("h", [height(row, col) for row in range(11) for col in range(11)]).tobytes()
    body = (atom("DEFN", atom("DEMN", b"sea_level\0elevation\0"))
            + atom("DEMS", atom("DEMI", bytes(20)) + atom("DEMD", b"") + atom("DEMI", struct.pack("<BBHIIff", 1, 2, 1, 11, 11, 1.0, 0.0)) + atom("DEMD", z)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"XPLNEDSF" + struct.pack("<I", 1) + body + bytes(16))


@pytest.fixture
def xplane(tmp_path):
    return an_xplane(tmp_path / "X-Plane")


def an_xplane(root):
    apt = root / "Global Scenery" / "Global Airports" / "Earth nav data" / "apt.dat"
    apt.parent.mkdir(parents=True)
    apt.write_text("I\n1200 Version\n\n1 900 0 0 XXXX Far away\n" + RUNWAY.replace("47.0", "49.0") + "1 1312 0 0 LSZX Field\n" + RUNWAY + "99\n")
    for lon in (8, 9):
        dsf(root / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "+40+000" / f"+47+{lon:03d}.dsf", lambda row, col: 400)
        dsf(root / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "+40+000" / f"+46+{lon:03d}.dsf", lambda row, col: 400)
    for acf in PLANES:
        path = root.joinpath(*acf.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return root


def pack(path, sheet=SHEET, weathers=None, **more):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("../../out.pln", more.get("plan", made_up.plan()))
        if sheet is not None:
            z.writestr("task.dph", "<AllData>" + "".join(f"<{k}>{v.replace('&', '&amp;')}</{k}>" for k, v in sheet.items()) + "</AllData>")
        for name, text in ({"day.wpr": made_up.wpr()} if weathers is None else weathers).items():
            z.writestr(name, text)
        for name, data in more.get("others", {}).items():
            z.writestr(name, data)
    return path


def read(path, xplane, **answers):
    item = Import(str(path), str(xplane))
    item.answers.update(answers)
    run(item.steps())
    return item


def fact(item, name):
    return next(f for f in item.facts if f["name"] == name)


# --- the package -----------------------------------------------------------------------------------


@pytest.mark.parametrize("sheet, weathers, more, why", [
    (None, None, {}, "no sheet"),
    ({**SHEET, "SimTime": ""}, None, {}, "the day and the hour"),
    (SHEET, {"day.wpr": '<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'}, {}, "definitions"),
    (SHEET, None, {"plan": "<x/>"}, "cannot be flown"),
])
def test_what_cannot_be_used_says_why(tmp_path, xplane, sheet, weathers, more, why):
    with pytest.raises(package.PackageError, match=why):
        read(pack(tmp_path / "a.zip", sheet, weathers, **more), xplane)


def test_a_file_that_is_no_package(tmp_path):
    (tmp_path / "a.zip").write_bytes(b"PK nothing of the kind")
    with pytest.raises(package.PackageError):
        package.Package(str(tmp_path / "a.zip"))
    assert not has_task(str(tmp_path / "a.zip"))


def test_the_weather_is_found_by_its_name_whatever_folder_the_author_had_it_in(tmp_path, xplane):
    sheet = {**SHEET, "WeatherFilename": r"D:\Someone\MSFS\Day.WPR"}
    item = read(pack(tmp_path / "a.zip", sheet, {"other.wpr": made_up.wpr(base=900.0), "in/day.wpr": made_up.wpr()}), xplane)
    assert item.ready and item.sources["weather"] == "in/day.wpr" and not item.questions


# --- the weather -----------------------------------------------------------------------------------


def preset(winds=made_up.TUNED, name=made_up.NAME, sea_level=None, **kw):
    text = made_up.wpr(winds, **kw).replace(made_up.NAME, name)
    if sea_level is not None:
        text = text.replace("<IsAltitudeAMGL>", f'<MSLTemperature Value="{sea_level}"/><IsAltitudeAMGL>')
    return weather.Preset(text.encode(), "day.wpr")


REAL = ((0, 14, 230), (1772, 16.5, 230), (2501, 19, 230))


def test_the_wind_and_the_thermals_are_what_the_presets_name_says():
    day = weather.interpret(preset(), {})
    assert day.layers == [(0.0, 15.0, 0.0)] and day.wind_how == weather.INTERPRETED
    assert (day.core, day.wstar, day.base_m, day.base_over_mean) == ((8.0, 12.0), 4.0, 1800.0, True)


def test_a_real_atmosphere_keeps_its_layers():
    day = weather.interpret(preset(REAL, "Someone's own day", sea_level=288.15), {})
    assert day.layers == [tuple(map(float, layer)) for layer in REAL] and day.wind_how == weather.READ


def test_a_tuned_preset_with_no_such_name_has_a_share_of_its_lowest_wind():
    day = weather.interpret(preset(name="Rio Tejo", sea_level=333.15), {})
    assert day.layers == [(0.0, 15.0, 90.0)] and day.wind_how == weather.ESTIMATED


def test_no_thermals_marked_and_none_named_is_none():
    day = weather.interpret(preset(REAL, "Ridge", sea_level=288.15, cover=0.0), {"SoaringThermals": "false"})
    assert day.wstar == 0.0 and day.blue


def test_the_layers_for_x_plane_stand_on_the_mean_ground_and_end_in_a_high_one():
    day = weather.interpret(preset(REAL, "Mine", sea_level=288.15), {})
    rows = weather.for_x_plane(day, 1000.0)
    assert rows[0][0] == pytest.approx(3281, abs=1) and rows[-1] == (40000.0, 19.0, 230.0) and len(rows) == 4


# --- the place -----------------------------------------------------------------------------------------


def test_an_airfield_with_another_code_is_found_by_its_place(tmp_path, xplane):
    item = read(pack(tmp_path / "a.zip", {**SHEET, "DepartureICAO": "ZZZZ"}), xplane)
    assert item.ready and item.adventure.airport == "LSZX" and "ZZZZ" in fact(item, "Field")["note"]


def test_a_code_that_is_somewhere_else_is_not_the_airfield(tmp_path, xplane):
    item = read(pack(tmp_path / "a.zip", {**SHEET, "DepartureICAO": "XXXX"}), xplane)
    assert item.adventure.airport == "LSZX"


def test_a_task_from_where_x_plane_has_nothing_says_so(tmp_path, xplane):
    apt = xplane / "Global Scenery" / "Global Airports" / "Earth nav data" / "apt.dat"
    apt.write_text("1 900 0 0 YYYY Another\n" + RUNWAY.replace("47.0", "47.2"))
    item = read(pack(tmp_path / "a.zip"), xplane)
    assert not item.ready and "no airfield" in item.problems[0] and "YYYY" in item.problems[0]


def test_the_ground_is_read_from_the_scenery(tmp_path):
    dsf(tmp_path / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "-40-080" / "-34-071.dsf", lambda row, col: 100 * row + col)
    ground = places.Ground(str(tmp_path))
    run(ground.load([(-33.5, -70.5), (-33.2, -70.9), (-20.5, -70.5)]))
    assert ground.at(-33.5, -70.5) == pytest.approx(505.0) and ground.at(-33.95, -70.95) == pytest.approx(50.5)
    assert ground.at(-20.5, -70.5) is None


@pytest.mark.parametrize("code, lat, lon, date, hours", [
    ("LSZX", 47.2, 9.0, (9, 29), 2), ("LSZX", 47.2, 9.0, (12, 1), 1), ("SCTB", -33.5, -70.5, (12, 15), -3), ("SCTB", -33.5, -70.5, (6, 15), -4),
    ("NZWC", -44.6, 169.3, (11, 18), 13), ("VNLK", 27.7, 86.7, (11, 21), 5.75), ("8U2", 47.9, -113.2, (7, 4), -6), ("KMEV", 39.0, -119.8, (1, 4), -8)])
def test_the_clock_of_the_place(code, lat, lon, date, hours):
    assert places.utc_offset(code, lat, lon, *date) == hours


def hill(lat, lon):
    """A plain at 400 m with a long ridge of 2000 m."""
    return 400.0 + 1600.0 * math.exp(-((lon - 9.10) / 0.03) ** 2)


def test_the_tug_circles_over_the_lower_ground():
    assert run(tow(hill, 47.0, 9.04, 0.0, 400.0)) == ("left_circuit", 900.0)
    assert run(tow(hill, 47.0, 9.16, 0.0, 400.0)) == ("right_circuit", 900.0)
    assert run(tow(hill, 47.0, 8.0, 0.0, 400.0))[1] == 600.0


# --- the flight -----------------------------------------------------------------------------------------


def test_a_package_becomes_an_adventure_the_plugin_reads(tmp_path, xplane):
    path = pack(tmp_path / "a.zip")
    item = read(path, xplane)
    assert item.ready and not item.questions
    folder = item.save(str(tmp_path / "mine"))
    a = adv.read_adventure(folder)
    assert (a.name, a.author, a.minutes, a.kind) == ("Åre & back / 45", "Somebody", 60, "aerotow")
    assert (a.airport, a.runway, a.lat, a.lon, a.msl_m) == ("LSZX", "34", 47.0, 9.0, 400.0)
    assert a.acf == PLANES[0] and a.date == (7, 17) and a.hour == 14.5 and a.wind[0][1:] == (15.0, 0.0)
    assert a.sky["wstar_ms"] == 4.0 and a.sky["thermals_enabled"] and not a.sky["blue_day"]
    assert [p.name for p in a.task.points] == ["Start 6000", "TP 1 Church", "Finish"]
    # The base is the package's 1800 m over the ground, half an hour after the start.
    assert "2200 m" in fact(item, "Cloud base")["text"] or abs(float(fact(item, "Cloud base")["text"].split()[1]) - 2200.0) < 10.0
    names = sorted(p.name for p in (tmp_path / "mine").iterdir())
    assert names == ["are-back-45"] and not list(tmp_path.rglob("out.pln"))
    with zipfile.ZipFile(path) as z:
        assert (tmp_path / "mine" / "are-back-45" / "task.pln").read_bytes() == z.read("../../out.pln")
    beside = json.loads((tmp_path / "mine" / "are-back-45" / IMPORT_FILE).read_text(encoding="utf-8"))
    assert beside["package"] == "a.zip" and beside["digest"] == item.digest and beside["files"]["weather"] == "day.wpr"


def test_the_same_package_makes_the_same_flight(tmp_path, xplane):
    path = pack(tmp_path / "a.zip")
    assert read(path, xplane).data == read(path, xplane).data


def test_it_is_known_when_it_comes_again_and_a_copy_writes_over_nothing(tmp_path, xplane):
    path, mine = pack(tmp_path / "a.zip"), str(tmp_path / "mine")
    item = read(path, xplane)
    assert item.twin(mine) is None
    first = item.save(mine)
    assert read(path, xplane).twin(mine) == first
    second = read(path, xplane).save(mine)
    assert second == first + "-2" and adv.read_adventure(second).id == "are-back-45-2"
    other = read(pack(tmp_path / "b.zip", {**SHEET, "DurationMax": "75"}), xplane)
    assert other.twin(mine) is None  # the same title, another package


def test_what_is_not_there_is_asked_for(tmp_path, xplane):
    two = {"one.wpr": made_up.wpr(), "two.wpr": made_up.wpr(base=900.0)}
    path = pack(tmp_path / "a.zip", weathers=two)  # the sheet names day.wpr
    item = read(path, xplane)
    question, = item.questions
    assert not item.ready and [v for v, _ in question["options"]] == ["one.wpr", "two.wpr", ":standard"]
    assert read(path, xplane, wpr="two.wpr").sources["weather"] == "two.wpr"
    standard = read(path, xplane, wpr=":standard")
    assert standard.ready and "a standard day" in standard.adventure.about


def test_a_sheet_and_a_weather_that_differ_are_asked_about(tmp_path, xplane):
    path = pack(tmp_path / "a.zip", {**SHEET, "WeatherSummary": "T8-12 NW20"})
    assert [q["key"] for q in read(path, xplane).questions] == ["names"]
    assert read(path, xplane, names="sheet").adventure.wind[0][1:] == (20.0, 315.0)
    assert read(path, xplane, names="file").adventure.wind[0][1:] == (15.0, 0.0)


def test_the_tug_and_the_glider_have_to_be_there(tmp_path, xplane):
    path = pack(tmp_path / "a.zip")
    xplane.joinpath(*PLANES[1].split("/")).unlink()
    assert "tug" in read(path, xplane).problems[0]
    xplane.joinpath(*PLANES[0].split("/")).unlink()
    assert any("glider" in problem for problem in read(path, xplane).problems)


def test_the_glider_can_be_chosen_when_there_are_two(tmp_path, xplane):
    ng = xplane / "Aircraft" / "Mine" / "ASG29_B21_NG" / "ASG29_B21_NG.acf"
    ng.parent.mkdir(parents=True)
    ng.touch()
    path = pack(tmp_path / "a.zip")
    assert read(path, xplane).adventure.acf == PLANES[0]
    assert read(path, xplane, glider="asg29ng").adventure.acf == "Aircraft/Mine/ASG29_B21_NG/ASG29_B21_NG.acf"
    flapped = pack(tmp_path / "b.zip", {**SHEET, "RecommendedGliders": "15m flapped"})
    assert read(flapped, xplane).adventure.glider == "Schleicher ASG 29 (B21 NG)"


def test_the_sky_has_clouds_at_the_release():
    way = [(420.0 + extra, 47.0, 9.0) for extra in (0.0, 180.0, 420.0)]
    seed, clouds = run(choose_seed(way, 197, 12.5 * 3600.0, 2800.0, (0.0, 15.0, 0.0), 1800.0, range(100, 106)))
    assert 100 <= seed < 106 and min(clouds) >= 1


def test_no_step_takes_long(tmp_path, xplane):
    """The work is done within the simulator's frames. Counted, not timed: the seed's search alone is hundreds of steps."""
    assert sum(1 for _ in Import(str(pack(tmp_path / "a.zip")), str(xplane)).steps()) > 300


# --- the list and the page ----------------------------------------------------------------------------------


def importer(tmp_path, xplane):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    said = []
    it = Importer(str(xplane), str(tmp_path / "mine"), [("Downloads", str(downloads)), ("import", str(tmp_path / "not there"))], said.append)
    return it, downloads, said


def finish(it):
    while it.step(1.0):
        pass


def test_the_list_has_the_packages_and_nothing_else(tmp_path, xplane):
    it, downloads, _ = importer(tmp_path, xplane)
    pack(downloads / "a task.zip")
    pack(downloads / "b.DPHX")
    with zipfile.ZipFile(downloads / "photos.zip", "w") as z:
        z.writestr("me.jpg", b"")
    (downloads / "broken.zip").write_bytes(b"PK")
    (downloads / "letter.txt").write_text("")
    it.look()
    finish(it)
    assert sorted(f["name"] for f in it.files) == ["a task.zip", "b.DPHX"] and not it.busy
    it.pick(99)
    it.pick("0")
    assert it.item is None


def test_an_error_is_told_and_the_list_comes_back(tmp_path, xplane, monkeypatch):
    it, downloads, said = importer(tmp_path, xplane)
    pack(downloads / "a.zip")
    it.look()
    finish(it)
    monkeypatch.setattr(places, "find_airfield", lambda *a: 1 / 0)
    it.pick(0)
    finish(it)
    assert "XPPython3Log" in it.problem and "ZeroDivisionError" in said[-1] and not it.ready
    it.look()
    finish(it)
    assert it.item is None and len(it.files) == 1


def test_an_answer_that_was_not_offered_is_not_taken(tmp_path, xplane):
    it, downloads, _ = importer(tmp_path, xplane)
    pack(downloads / "a.zip")
    it.look()
    finish(it)
    it.pick(0)
    finish(it)
    it.answer("utc", 99.0)
    it.answer("nothing", 1)
    assert not it.busy and it.item.answers == {}
    zone = fact(it.item, "Clock")["set"]["options"][1][0]
    it.answer("utc", zone)
    finish(it)
    assert it.ready and "UTC+2:30" in fact(it.item, "Clock")["text"]


@pytest.fixture
def page(tmp_path, monkeypatch):
    pi, xp, data = prepare(tmp_path, monkeypatch)
    only_two_adventures(pi, monkeypatch)
    an_xplane(tmp_path)
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    pack(downloads / "a.zip")
    pi.briefing.importer.folders = [("Downloads", str(downloads))]
    command(xp, "toggle")
    answer(xp)
    yield pi, xp, data
    pi.XPluginDisable()
    pi.XPluginStop()


def until_done(pi, xp):
    for _ in range(5000):
        again = pi.briefing.on_loop(0, 0, 0, None)
        if not pi.briefing.importer.busy:
            pi.briefing.tick()
            return call(xp, "adventures")
        assert again == -1  # every frame, while there is work
    raise AssertionError("it does not end")


def test_from_the_list_to_the_runway_behind_the_tug(page, monkeypatch, tmp_path):
    pi, xp, data = page
    assert not any(c["own"] for c in call(xp, "cards")["cards"])
    assert click(pi, xp, "import")["mode"] == "import"
    until_done(pi, xp)
    assert [f["name"] for f in call(xp, "import")["files"]] == ["a.zip"]
    state = click(pi, xp, "pick", n=0)
    assert state["mode"] == "draft" and state["buttons"] == [["Cancel", "cancel"]]
    state = until_done(pi, xp)
    assert [b[1] for b in state["buttons"]] == ["cancel", "save", "import_fly"]
    card = call(xp, "card")
    assert card["draft"] and card["name"] == "Åre & back / 45" and len(card["map"]["points"]) == 3 and card["details"]
    assert xp.flights == []
    click(pi, xp, "import_fly")
    run_adventure(pi, xp, data, monkeypatch, until=2)
    flight, = xp.flights
    assert flight["runway_start"]["airport_id"] == "LSZX" and flight["runway_start"]["runway"] == "34"
    (tmp_path / "Downloads" / "a.zip").unlink()  # it is not needed again
    own = [f for f in pi.adventures if "Output" in str(f)]
    assert len(own) == 1 and adv.read_adventure(own[0]).task is not None


def test_saved_for_later_it_is_among_the_pilots_own(page):
    pi, xp, data = page
    click(pi, xp, "import")
    until_done(pi, xp)
    click(pi, xp, "pick", n=0)
    until_done(pi, xp)
    state = click(pi, xp, "save")
    assert state["mode"] == "card" and call(xp, "card")["name"] == "Åre & back / 45" and xp.flights == []
    own = [c for c in call(xp, "cards")["cards"] if c["own"]]
    assert [c["name"] for c in own] == ["Åre & back / 45"] and "By Somebody" in own[0]["short"]
    assert click(pi, xp, "back")["mode"] == "cover"
    click(pi, xp, "import")
    until_done(pi, xp)
    click(pi, xp, "pick", n=0)
    state = until_done(pi, xp)
    assert [b[1] for b in state["buttons"]] == ["cancel", "save", "open_twin"]
    assert click(pi, xp, "open_twin")["mode"] == "card" and len(pi.adventures) == 3


def test_closed_while_it_reads_it_stops_and_leaves_nothing(page, tmp_path):
    pi, xp, data = page
    click(pi, xp, "import")
    until_done(pi, xp)
    click(pi, xp, "pick", n=0)
    pi.briefing.on_loop(0, 0, 0, None)
    pi.briefing.close()
    assert not windows(xp) and not pi.briefing.importer.busy and pi.briefing.importer.item is None
    assert list((tmp_path / "Output" / "xp-gliding" / "adventures").iterdir()) == []
