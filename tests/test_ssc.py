"""Sim Soaring Club packages made into adventures inside the plugin (xp_gliding/ssc, adapter/importer.py), with
packages, an X-Plane and a ground made up here: real ones stay out of the repository."""

import array
import json
import math
import pathlib
import struct
import types
import zipfile

import pytest

import test_ssc_to_adventure as made_up
from test_adventure_window import answer, call, click, command, only_two_adventures, prepare, windows
from test_plugin_smoke import run_adventure
from xp_gliding.adapter import adventure as adv
from xp_gliding.adapter import adventure_card
from xp_gliding.adapter.aircraft import DEFAULT_GEOMETRY
from xp_gliding.adapter.config import Settings
from xp_gliding.adapter.core import AircraftState, Injector, wind_layers
from xp_gliding.adapter.importer import Importer, has_task
from xp_gliding.engine import clouds as cloud_engine
from xp_gliding.engine import daycycle, geo, streets, sun, tug
from xp_gliding.engine import field as fields
from xp_gliding.nav.geodesy import distance_m
from xp_gliding.nav.task import Zone
from xp_gliding.ssc import package, places, run, weather
from xp_gliding.ssc.flight import BASE_ZZI, IMPORT_FILE, SKY, Import, air_start, carried, choose_seed, climbed, corridor, over, tow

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


def test_a_file_with_no_weather_in_it_is_no_day(tmp_path, xplane):
    sheet = {**SHEET, "WeatherSummary": ""}
    item = read(pack(tmp_path / "a.zip", sheet, {"day.wpr": "<Other/>"}), xplane)
    question, = item.questions
    assert not item.ready and "day.wpr" in question["text"] and [v for v, _ in question["options"]] == [":standard"]
    item = read(pack(tmp_path / "b.zip", sheet, {"day.wpr": "<Other/>", "two.wpr": made_up.wpr()}), xplane)
    assert not item.ready and [v for v, _ in item.questions[0]["options"]] == ["two.wpr", ":standard"]
    # One that says it all in its name is a weather, and one with no weather does not get in the way of the one named.
    only_a_name = f"<SimBase.Document><WeatherPreset.Preset><Name>{made_up.NAME}</Name></WeatherPreset.Preset></SimBase.Document>"
    item = read(pack(tmp_path / "c.zip", sheet, {"day.wpr": only_a_name, "two.wpr": "<Other/>"}), xplane)
    assert item.ready and item.adventure.wind[0][1:] == (15.0, 0.0) and item.sources["weather"] == "day.wpr"


@pytest.mark.parametrize("base", [250.0, 8000.0])
def test_clouds_that_are_not_made_here_are_no_clear_sky(tmp_path, xplane, base):
    day = weather.interpret(preset(base=base, cover=1.0), {})
    assert day.blue and day.blue_how == weather.INTERPRETED and f"{base:.0f} m (cover 100%)" in day.base_read
    assert any(f"{base:.0f} m" in note for note in day.notes)
    item = read(pack(tmp_path / "a.zip", weathers={"day.wpr": made_up.wpr(base=base, cover=1.0)}), xplane)
    assert item.ready and fact(item, "Clouds")["how"] == weather.INTERPRETED and any(f"{base:.0f} m" in note for note in item.notes)
    clear = weather.interpret(preset(cover=0.0), {})
    assert clear.blue and clear.blue_how == weather.READ and not clear.notes


# --- the place -----------------------------------------------------------------------------------------


def runways(*ends):
    """A field with a runway from (0, 0) toward each of these (name, degrees, metres), and back."""
    field = places.Airfield("X", "X", 0.0)
    for name, deg, m in ends:
        to = m * math.cos(math.radians(deg)) / 111132.0, m * math.sin(math.radians(deg)) / 111132.0
        field.ends += [places.End(name, 0.0, 0.0, *to), places.End(f"back of {name}", *to, 0.0, 0.0)]
    return field


@pytest.mark.parametrize("layers, name, why", [
    ([(0, 15, 0), (1312, 15, 180)], "18", "into the wind"),  # what it is up at the field, not at sea level
    ([(0, 10, 350), (2624, 10, 10)], "36", "into the wind"),  # half way it is from the north, not from the south
    ([(0, 0, 0)], "09", "longest"),
    ([(0, 15, 270)], "back of 09", "into the wind"),
])
def test_the_runway_is_the_one_into_the_wind_at_the_field(layers, name, why):
    field = runways(("36", 0.0, 600.0), ("18", 180.0, 600.0), ("09", 90.0, 900.0))
    end, asked_for, said = places.choose_runway(field, "", adv.wind_in(layers, 400.0))
    assert end.name in (name, {"18": "back of 36", "36": "back of 18"}.get(name)) and not asked_for and why in said


def test_with_the_wind_across_the_only_runway_either_end_does():
    end, _, why = places.choose_runway(runways(("36", 0.0, 600.0)), "", adv.wind_in([(0, 15, 90)], 0.0))
    assert end.name in ("36", "back of 36") and "does not decide" in why


SOUTHERLY_ALOFT = ((0, 15, 0), (300, 15, 180))


def real(winds, **kw):
    """A weather with layers of its own, to be kept."""
    return made_up.wpr(winds=winds, **kw).replace(made_up.NAME, "A local day").replace(">True<", ">False<").replace("<Name>", '<MSLTemperature Value="288.15"/><Name>')


def test_the_takeoff_is_into_the_wind_there_is_at_the_field(tmp_path, xplane):
    day = {"day.wpr": real(SOUTHERLY_ALOFT)}
    item = read(pack(tmp_path / "a.zip", {**SHEET, "DepartureExtra": "", "WeatherSummary": ""}, day), xplane)
    assert item.adventure.runway == "16" and "tailwind" not in fact(item, "Launch")["note"]
    # The one the package asks for is kept, and the wind behind it told.
    item = read(pack(tmp_path / "b.zip", {**SHEET, "WeatherSummary": ""}, day), xplane)
    assert item.adventure.runway == "34" and "15 kt of tailwind" in fact(item, "Launch")["note"]


def test_an_airfield_with_another_code_is_found_by_its_place(tmp_path, xplane):
    item = read(pack(tmp_path / "a.zip", {**SHEET, "DepartureICAO": "ZZZZ"}), xplane)
    assert item.ready and item.adventure.airport == "LSZX" and "ZZZZ" in fact(item, "Field")["note"]


def test_a_code_that_is_somewhere_else_is_not_the_airfield(tmp_path, xplane):
    item = read(pack(tmp_path / "a.zip", {**SHEET, "DepartureICAO": "XXXX"}), xplane)
    assert item.adventure.airport == "LSZX"


def no_field(xplane):
    """Another airfield 22 km away, and none where the task begins."""
    apt = xplane / "Global Scenery" / "Global Airports" / "Earth nav data" / "apt.dat"
    apt.write_text("1 900 0 0 YYYY Another\n" + RUNWAY.replace("47.0", "47.2"))


def test_a_task_from_where_x_plane_has_nothing_can_begin_in_the_air(tmp_path, xplane):
    no_field(xplane)
    xplane.joinpath(*PLANES[1].split("/")).unlink()  # no tug is needed
    path = pack(tmp_path / "a.zip")
    item = read(path, xplane)
    question, = item.questions
    assert not item.ready and not item.problems and question["key"] == "air" and "no airfield" in question["text"] and "YYYY" in question["text"]
    item.answer("air", "yes")
    run(item.steps())
    a, start = item.adventure, item.task.points[0]
    assert item.ready and not a.on_tow and distance_m(a.lat, a.lon, start.lat, start.lon) == pytest.approx(5000.0, abs=5.0)
    assert a.lat < start.lat and a.heading in (0.0, 360.0)  # the first leg goes north
    assert a.msl_m == 1000.0 and "600 m above the ground" in fact(item, "Launch")["text"] and a.ground_m == 400.0
    folder = item.save(str(tmp_path / "mine"))
    assert adv.read_adventure(folder).kind == "air"
    assert json.loads((pathlib.Path(folder) / IMPORT_FILE).read_text(encoding="utf-8"))["answers"] == {"air": "yes"}


def test_a_start_in_the_air_has_room_under_it_and_keeps_to_the_lines_limit():
    def line(**limits):
        return Zone(47.0, 9.0, 180.0, 2500.0, line=True, **limits)  # crossed northward
    begins = run(air_start(lambda lat, lon: 400.0, line()))
    assert (begins.msl_m, begins.clear_m, begins.too_high) == (1000.0, 600.0, False) and begins.lon == pytest.approx(9.0) and begins.heading % 360.0 == pytest.approx(0.0, abs=0.01)
    assert run(air_start(lambda lat, lon: 400.0, line(max_m=850.0))).msl_m == 800.0
    assert run(air_start(lambda lat, lon: 400.0, line(min_m=1500.0))).msl_m == 1750.0
    # A hill on the straight way to the line: from a side.
    aside = run(air_start(lambda lat, lon: 1500.0 if 46.965 < lat < 46.98 and abs(lon - 9.0) < 0.012 else 400.0, line()))
    assert abs(aside.lon - 9.0) > 0.02 and aside.clear_m >= 300.0 and not aside.too_high
    # A limit too near the ground: over the ground all the same, and said.
    low = run(air_start(lambda lat, lon: 400.0, line(max_m=520.0)))
    assert low.msl_m == 700.0 and low.too_high
    assert run(air_start(lambda lat, lon: None, line())) is None


def test_a_start_over_the_lines_limit_is_told(tmp_path, xplane):
    no_field(xplane)
    item = read(pack(tmp_path / "a.zip", plan=made_up.plan().replace("|6000x", "|1700x")), xplane, air="yes")
    assert item.ready and item.adventure.msl_m == 700.0 and any("come down before it" in note for note in item.notes)
    assert "you begin at 700 m" in item.adventure.tips[0]


def test_a_narrow_band_is_begun_inside_and_the_climb_to_it_told(tmp_path, xplane):
    def line(low, high):
        return Zone(47.0, 9.0, 180.0, 2500.0, line=True, min_m=low, max_m=high)
    wide, narrow = (run(air_start(lambda lat, lon: 400.0, line(900.0, high))) for high in (2000.0, 930.0))
    assert wide.msl_m == 1150.0 and (narrow.msl_m, narrow.too_high) == (915.0, False)
    no_field(xplane)
    item = read(pack(tmp_path / "a.zip", plan=made_up.plan().replace("|6000x", "|3000/2900x")), xplane, air="yes")
    a = item.adventure
    assert item.ready and item.task.zones[0].height(a.msl_m) is None
    assert any("climb on the way" in note for note in item.notes) and "climb on the way" in a.tips[0]


@pytest.mark.parametrize("named, low", [("N15", True), ("S15", False), ("N0", False)])
def test_a_wind_from_ahead_takes_more_than_the_margin_over_a_least_height(tmp_path, xplane, named, low):
    """Astra, 2026-12-30: 250 m are enough for the ASK 21 in calm air, not against 15 kt, where the 5 km take 315."""
    no_field(xplane)
    sheet = {**SHEET, "WeatherSummary": ""}
    path = pack(tmp_path / "a.zip", sheet, {"day.wpr": made_up.wpr().replace("N15", named)}, plan=made_up.plan().replace("|6000x", "|9000/5000x"))
    item = read(path, xplane, air="yes")
    a = item.adventure
    assert item.ready and a.msl_m == pytest.approx(5000 * 0.3048 + 250.0, abs=1.0) and a.heading in (0.0, 360.0)
    assert any("climb on the way" in note and "310 m" in note for note in item.notes) == low and ("climb on the way" in a.tips[0]) == low


def ground_is(xplane, height):
    for path in xplane.rglob("*.dsf"):
        dsf(path, height)


@pytest.mark.parametrize("field", [False, True])
def test_a_start_line_under_the_ground_from_end_to_end_is_asked_about(tmp_path, xplane, field):
    if not field:
        no_field(xplane)
    path = pack(tmp_path / "a.zip", plan=made_up.plan().replace("|6000x", "|700x"))  # 213 m, and the ground is at 400
    item = read(path, xplane, air="yes")
    question = item.questions[-1]
    assert not item.ready and question["key"] == "line" and "213 m" in question["text"] and "400 m" in question["text"]
    item.answer("line", "yes")
    run(item.steps())
    assert item.ready and any("may never count" in tip for tip in adv.read_adventure(item.save(str(tmp_path / "mine"))).tips)
    # Low, but with air over the ground: Rio Tejo's case, 120 m of it. Nothing more to say than to come down.
    ground_is(xplane, lambda row, col: 93)
    item = read(path, xplane, air="yes")
    assert item.ready and not item.line_note and len(item.adventure.tips) == 1


def test_where_a_start_line_can_be_crossed_is_told(tmp_path, xplane):
    item = read(pack(tmp_path / "a.zip"), xplane)
    line, notes = item.task.zones[0], []
    line.max_m = 500.0
    gate = [(off, 0.0, off) for off in (-1000.0, -500.0, 0.0, 500.0, 1000.0)]  # its longitude says where along it

    def said(*grounds):
        item.ground.at = lambda lat, lon: dict(zip((off for off, _, _ in gate), grounds))[lon]
        item.line_note, item.notes, item.questions = "", [], []
        item._look_at_the_line(gate)
        notes.append(item.line_note)
        return item.line_note, [q["key"] for q in item.questions]
    left = "west" if 90.0 < line.axis < 270.0 else "east"  # of who crosses it: the axis points back
    assert said(400.0, 400.0, 400.0, 470.0, 470.0) == ("", [])
    words, asked = said(600.0, 400.0, 400.0, 400.0, 470.0)  # a gorge
    assert "1000 m only, about its middle" in words and not asked
    assert "500 m only" in said(600.0, 600.0, 400.0, 600.0, 600.0)[0]
    words, asked = said(600.0, 600.0, 520.0, 600.0, 400.0)
    assert f"1.0 km to the {left}" in words and "over the 500 m" in words and not asked
    assert "only 20 m under" in said(400.0, 600.0, 480.0, 600.0, 600.0)[0]
    words, asked = said(600.0, 600.0, 520.0, 470.0, 600.0)
    assert "30 m at most" in words and f"0.5 km to the {left}" in words and not asked
    words, asked = said(600.0, None, 520.0, 600.0, 600.0)
    assert "not known" in words and not asked
    assert said(600.0, 510.0, 520.0, 600.0, 600.0)[1] == ["line"]
    line.min_m = 900.0
    assert said(0.0, 0.0, 0.0, 0.0, 0.0)[1] == ["line"]


def test_a_task_shorter_than_half_a_kilometre_begins_in_the_air_too(tmp_path, xplane):
    no_field(xplane)
    plan = made_up.plan()
    for far, near in ((47.061, 47.001), (47.251, 47.003)):
        plan = plan.replace(made_up.position(far, 9.0, 1312), made_up.position(near, 9.0, 1312))
    item = read(pack(tmp_path / "a.zip", plan=plan), xplane, air="yes")
    assert item.ready and "400 m" in dict((row[0], row[2]) for row in item.details)["Ground along the task"]


def test_a_start_in_the_air_is_on_the_map_with_the_task(tmp_path, xplane):
    no_field(xplane)
    item = read(pack(tmp_path / "a.zip"), xplane, air="yes")
    the_map = adventure_card.card(adv.read_adventure(item.save(str(tmp_path / "mine"))))["map"]
    assert the_map["points"][0]["line"] and the_map["start"]["at"][1] > the_map["points"][0]["at"][1]  # south of the line
    assert all(0.0 < v < 1.0 for place in (the_map["start"]["at"], the_map["start"]["ahead"]) for v in place)


def test_the_ground_is_read_from_the_scenery(tmp_path):
    dsf(tmp_path / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "-40-080" / "-34-071.dsf", lambda row, col: 100 * row + col)
    ground = places.Ground(str(tmp_path))
    run(ground.load([(-33.5, -70.5), (-33.2, -70.9), (-20.5, -70.5)]))
    assert ground.at(-33.5, -70.5) == pytest.approx(505.0) and ground.at(-33.95, -70.95) == pytest.approx(50.5)
    assert ground.at(-20.5, -70.5) is None


def test_the_open_sea_is_told_from_scenery_that_is_not_installed(tmp_path):
    here, sea, lacking, arctic = (47.5, 9.5), (47.5, 8.5), (46.5, 9.5), (75.5, 9.5)
    dsf(tmp_path / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "+40+000" / "+47+009.dsf", lambda row, col: 400)
    ground = places.Ground(str(tmp_path))
    run(ground.load([here, sea]))
    assert ground.at(*sea) is None  # with nothing to tell by
    for tile in ("+47+009", "+46+009"):
        path = tmp_path / "Resources" / "map data" / "water" / "+40+000" / f"{tile}.shp"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    ground = places.Ground(str(tmp_path))
    run(ground.load([here, sea, lacking, arctic]))
    assert [ground.at(*place) for place in (here, sea, lacking, arctic)] == [400.0, 0.0, None, None]
    assert [ground.has(*place) for place in (here, sea, lacking, arctic)] == [True, False, False, False]


def in_the_map(xplane, *names):
    """X-Plane's own map with these tiles, those with land."""
    for name in names:
        path = xplane / "Resources" / "map data" / "water" / "+40+000" / f"{name}.shp"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


def test_an_empty_map_does_not_make_everything_sea(tmp_path):
    (tmp_path / "Resources" / "map data" / "water" / "+40+000").mkdir(parents=True)
    ground = places.Ground(str(tmp_path))
    run(ground.load([(47.5, 9.5)]))
    assert ground.at(47.5, 9.5) is None


def tiles_left(xplane, *names):
    for path in xplane.rglob("*.dsf"):
        if path.name[:7] not in names:
            path.unlink()


def test_the_launch_over_ground_that_is_not_installed_is_asked_about(tmp_path, xplane):
    tiles_left(xplane, "+47+008")  # one end of the runway is on it, the other on +47+009
    path = pack(tmp_path / "a.zip")
    item = read(path, xplane)
    assert not item.ready and [q["key"] for q in item.questions] == ["ground"] and "LSZX" in item.questions[0]["text"]
    assert "400 m" in dict((row[0], row[2]) for row in item.details)["Ground along the task"]  # not less for what is not known
    assert any("not installed for" in note for note in item.notes)
    assert read(path, xplane, ground="yes").ready


def test_a_tile_with_the_airfield_on_it_is_not_the_sea(tmp_path, xplane):
    """Astra's R1: with the tile in X-Plane's map or not, the same ground, runway and tow."""
    tiles_left(xplane, "+47+008", "+46+008", "+46+009")
    day = real(((0, 15, 0), (100, 15, 0), (200, 15, 180))).replace(">False<", ">True<")  # over the ground
    path = pack(tmp_path / "a.zip", {**SHEET, "WeatherSummary": "", "DepartureExtra": ""}, {"day.wpr": day})
    in_the_map(xplane, "+47+008", "+47+009", "+46+008", "+46+009")
    known = read(path, xplane, ground="yes")
    (xplane / "Resources" / "map data" / "water" / "+40+000" / "+47+009.shp").unlink()
    item = read(path, xplane, ground="yes")
    assert item.ready and item.data == known.data and item.notes == known.notes and any("not installed for" in note for note in item.notes)
    assert item.ground.at(47.0, 9.0) is None and (item.adventure.runway, item.adventure.launch["tow_release_m"]) == ("34", 900.0)


def test_with_none_of_the_ground_installed_the_pilot_decides(tmp_path, xplane):
    tiles_left(xplane)
    path = pack(tmp_path / "a.zip")
    item = read(path, xplane)
    question, = item.questions
    assert not item.ready and not item.problems and question["key"] == "ground" and "airfield's height, 400 m" in question["text"]
    item.answer("ground", "yes")
    run(item.steps())
    assert item.ready and item.adventure.launch["tow_release_m"] == 900.0
    beside = json.loads((pathlib.Path(item.save(str(tmp_path / "mine"))) / IMPORT_FILE).read_text(encoding="utf-8"))
    row = next(row for row in beside["weather"] if row["what"] == "Ground along the task")
    assert "not installed" in row["read"] and row["used"].startswith("400 m") and row["how"] == weather.ESTIMATED and beside["answers"] == {"ground": "yes"}


def test_with_no_airfield_no_ground_is_asked_about(tmp_path, xplane):
    tiles_left(xplane)
    apt = next(xplane.rglob("apt.dat"))
    apt.write_text(apt.read_text().replace("47.0", "49.0"))
    item = read(pack(tmp_path / "a.zip"), xplane, ground="yes")
    assert not item.ready and len(item.problems) == 1 and "no airfield" in item.problems[0] and not item.questions


def test_ground_lacking_near_the_field_is_told(tmp_path, xplane):
    tiles_left(xplane, "+47+008", "+47+009")
    item = read(pack(tmp_path / "a.zip"), xplane)
    assert item.ready and any("tug's circuit" in note for note in item.notes) and item.adventure.launch["tow_release_m"] == 900.0


def test_the_sea_is_no_warning(tmp_path, xplane):
    tiles_left(xplane, "+47+008", "+47+009")
    in_the_map(xplane, "+47+008", "+47+009")
    item = read(pack(tmp_path / "a.zip"), xplane)
    assert item.ready and not item.notes and item.adventure.launch["tow_release_m"] == 600.0


def test_the_tug_does_not_choose_the_side_that_is_not_known():
    assert run(tow(lambda lat, lon: 700.0 if lon > 8.99 else None, 47.0, 9.0, 0.0, 400.0)) == ("right_circuit", 900.0)
    assert run(tow(lambda lat, lon: 700.0 if lon < 9.01 else None, 47.0, 9.0, 0.0, 400.0)) == ("left_circuit", 900.0)


def place(lat, lon):
    return types.SimpleNamespace(lat=lat, lon=lon)


def test_the_corridor_takes_the_short_way_across_180_degrees():
    line = list(corridor(place(-18.0, 179.95), [place(-18.0, -179.95)]))
    assert len(line) == 60 and all(179.9 < abs(lon) <= 180.0 for _, lon in line)
    there = list(corridor(place(47.0, 9.0), [place(47.0, 9.2)]))
    assert min(lon for _, lon in there) == pytest.approx(9.0) and max(lon for _, lon in there) == pytest.approx(9.2)


def test_the_card_has_no_map_across_180_degrees(tmp_path):
    points = [types.SimpleNamespace(name="", lat=-18.0, lon=lon) for lon in (179.95, -179.95)]
    a = types.SimpleNamespace(on_tow=True, task=types.SimpleNamespace(points=points, zones=[], legs_m=[]), wind_at=lambda msl: (0.0, 0.0), msl_m=0.0)
    assert adventure_card.the_map(a, str(tmp_path)) is None


@pytest.mark.parametrize("code, lat, lon, date, hours", [
    ("LSZX", 47.2, 9.0, (9, 29), 2), ("LSZX", 47.2, 9.0, (12, 1), 1), ("SCTB", -33.5, -70.5, (12, 15), -3), ("SCTB", -33.5, -70.5, (6, 15), -4),
    ("NZWC", -44.6, 169.3, (11, 18), 13), ("VNLK", 27.7, 86.7, (11, 21), 5.75), ("8U2", 47.9, -113.2, (7, 4), -6), ("KMEV", 39.0, -119.8, (1, 4), -8)])
def test_the_clock_of_the_place(code, lat, lon, date, hours):
    assert places.utc_offset(code, lat, lon, *date) == hours


@pytest.mark.parametrize("code, lon, knows", [
    ("LSZX", 9.0, True), ("ZZZZ", 9.0, False), ("ZWSH", 76.0, True), ("NZCI", -176.5, True), ("XX01", 9.0, False), ("LS1", 9.0, False)])
def test_a_code_tells_the_clock_only_where_it_can_be(code, lon, knows):
    assert (places.zone_of(code, lon) is not None) == knows


def test_the_clock_is_that_of_the_nearest_code_that_tells_it(tmp_path, xplane):
    """Astra's R3: a field with numbers in its code, nearer, hid it, and with a made-up code of the package's the sun was China's."""
    apt = xplane / "Global Scenery" / "Global Airports" / "Earth nav data" / "apt.dat"

    def field(code, lat):
        return f"1 1312 0 0 {code} Example\n" + RUNWAY.replace("47.0", lat)
    path, seen = pack(tmp_path / "a.zip", {**SHEET, "DepartureICAO": "ZZZZ"}), []
    for fields_there in (field("LSXX", "47.2"), field("XX01", "47.1") + field("LSXX", "47.2"), field("XX00", "47.0") + field("LSXX", "47.2")):
        apt.write_text(fields_there)
        item = read(path, xplane, air="yes")
        clock = fact(item, "Clock")
        seen.append((clock["text"], item.adventure.sky["zi_m"]))
        assert item.ready and "LSXX" in clock["note"]
    assert item.adventure.on_tow and item.adventure.airport == "XX00" and {text for text, _ in seen} == {"UTC+2"} and seen[0] == seen[1]
    apt.write_text(field("XX01", "47.1"))
    clock = fact(read(path, xplane, air="yes"), "Clock")
    assert clock["text"] == "UTC+1" and "longitude" in clock["note"]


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
    seed, clouds = run(choose_seed(way, 197, 12.5 * 3600.0, 2800.0, over([(0.0, 15.0, 0.0), (40000.0, 15.0, 0.0)], 400.0), 1800.0, range(100, 106)))
    assert 100 <= seed < 106 and min(clouds) >= 1


@pytest.mark.parametrize("hour", [9.0, 9.33, 9.5])  # all blue, some, and none
def test_a_thermal_too_early_for_a_cloud_is_not_counted_as_one(hour):
    """Astra's R3: in a calm morning, what is counted for the seed is what the clouds' own catalogue has."""
    times, t0, zi = (420.0, 600.0, 840.0), hour * 3600.0, 3000.0
    seed, counted = run(choose_seed([(s, 47.0, 9.0) for s in times], 197, t0, zi, ([0.0], [0.0], [0.0]), 1500.0, range(1, 9)))
    config = fields.FieldConfig(seed=seed, day=197, zi_m=zi, sky=fields.sky_named(SKY), sun_min_deg=sun.SUN_MIN_DEG, depth_cycle=True, range_m=4000.0)
    catalog = cloud_engine.CloudCatalog(config, geo.LocalFrame(47.0, 9.0), params=cloud_engine.CloudParams(keep_range_m=4000.0, range_m=4000.0))
    there = []
    for s in times:
        while catalog.update(t0 + s, 47.0, 9.0):
            pass
        there.append(sum(1 for th in catalog.thermals()
                         if math.hypot(th.e, th.n) <= 3000.0 and 0.15 <= (t0 + s - th.birth) / (th.death - th.birth) <= 0.75))
    assert counted == there and (any(there) or hour == 9.0)


def test_the_streets_are_those_the_flight_begins_with(tmp_path, xplane, monkeypatch):
    """Astra's R4: under the clouds' base as the flight begins, 1659 m here, and not that of half an hour later, 1801 m,
    where the wind is another."""
    plans, consider = [], streets.Streets.consider

    def noted(self, t, heights, east, north, base, *more):
        plan = consider(self, t, heights, east, north, base, *more)
        plans.append((t, round(base, 3), plan and plan.strength))
        return plan
    monkeypatch.setattr(streets.Streets, "consider", noted)
    day = real(((0, 20, 270), (1600, 20, 270), (1700, 20, 180), (4000, 20, 180))).replace(">False<", ">True<")  # over the ground
    path = pack(tmp_path / "a.zip", {**SHEET, "WeatherSummary": "", "SimTime": "2026-07-17T12:00:00"}, {"day.wpr": day})
    a, looked = read(path, xplane).adventure, plans[:]
    injector, s = Injector(Settings(a.settings()), DEFAULT_GEOMETRY), AircraftState()
    ft, kt, deg = zip(*a.wind)
    injector.read_streets_wind([h * 0.3048 for h in ft], kt, deg)
    s.lat, s.lon, s.day, s.sky_t_s, s.msl_m, s.agl_m = a.lat, a.lon, a.day_of_year, 10 * 3600.0, a.msl_m, 0.0
    injector._new_streets(s, daycycle.DayCycle(s.day))
    assert looked[0] == plans[-1] and looked[0][1:] == (pytest.approx(1659.0, abs=1.0), 1.0)


def test_the_sky_is_looked_for_in_the_wind_that_is_flown(tmp_path, xplane, monkeypatch):
    """A gale far above the clouds makes no streets under them, neither in flight nor in choosing the seed."""
    asked, consider = [], streets.Streets.consider

    def noted(self, t, heights, east, north, base, *more):
        asked.append(streets.wanted(heights, east, north, base)[0])
        return consider(self, t, heights, east, north, base, *more)
    monkeypatch.setattr(streets.Streets, "consider", noted)
    path = pack(tmp_path / "a.zip", {**SHEET, "WeatherSummary": ""}, {"day.wpr": real(((0, 0, 0), (4000, 0, 0), (9000, 50, 270)))})
    a = read(path, xplane).adventure
    ft, kt, deg = zip(*a.wind)
    flown = streets.wanted(*wind_layers([h * 0.3048 for h in ft], kt, deg, a.msl_m), 1800.0)[0]
    assert asked and set(asked) == {flown} == {0.0}


def test_the_wind_is_over_the_ground_the_glider_stands_on(tmp_path, xplane, monkeypatch):
    """Tobalaba's airfield is 648 m high and its runway 19 begins at 663: the plugin had streets that were not reckoned."""
    for lon in (8, 9):
        dsf(xplane / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "+40+000" / f"+47+{lon:03d}.dsf", lambda row, col: 430)
        dsf(xplane / "Global Scenery" / "X-Plane 12 Global Scenery" / "Earth nav data" / "+40+000" / f"+46+{lon:03d}.dsf", lambda row, col: 430)
    asked, consider = [], streets.Streets.consider

    def noted(self, t, heights, *more):
        asked.append(heights[-1])
        return consider(self, t, heights, *more)
    monkeypatch.setattr(streets.Streets, "consider", noted)
    a = read(pack(tmp_path / "a.zip"), xplane).adventure
    assert round(a.msl_m) == 400 and asked[0] == pytest.approx(a.wind[-1][0] * 0.3048 - 430.0, abs=0.5)


def test_the_sky_drifts_with_the_wind_the_glider_climbs_through():
    steady = over([(0.0, 10.0, 270.0), (40000.0, 10.0, 270.0)], 400.0)
    assert carried(steady, 1800.0, [0.0, 420.0, 3600.0]) == [
        (0.0, 0.0), (pytest.approx(2160.7, abs=0.1), pytest.approx(0.0, abs=1e-6)), (pytest.approx(18520.0, abs=1.0), pytest.approx(0.0, abs=1e-6))]
    # Calm at the field and 10 kt from the west at 1000 m over it: half of that on the way up, and none of what blows over the clouds.
    aloft = over([(1312.3, 0.0, 270.0), (4593.2, 10.0, 270.0), (7000.0, 90.0, 270.0)], 400.0)
    towed = 36.0 + 1000.0 / 2.5  # behind the tug all the way
    (up, _), (later, _) = carried(aloft, 1000.0, [towed, towed + 100.0], 1000.0)
    assert up == pytest.approx(400.0 * 5.0 * 0.514444, rel=0.01) and later - up == pytest.approx(514.0, abs=2.0)
    # Released at 300 m, the rest of the way takes longer.
    assert carried(aloft, 1000.0, [towed], 300.0)[0][0] < 0.85 * up


@pytest.mark.parametrize("release", [600.0, 900.0])
def test_the_glider_is_as_high_as_our_tug_takes_it(release):
    pilot, inputs, t = tug.TugPilot("left_circuit", (0.0, 0.0, 1.5), (0.0, 11.0, 0.0), 0.0, tow_kmh=110.0, release_m=release), tug.TugInputs(), 0.0
    inputs.ground_u, told = 0.0, []
    while tug.RELEASE_HEIGHT not in told and t < 600.0:
        t += 0.05
        inputs.started, inputs.taut = t > 2.0, pilot.phase == tug.SLACK and pilot.t_phase > 3.0
        if pilot.speed > 20.0 or pilot.flying:
            inputs.glider_agl_m = max(1.5, pilot.height_m - 3.0)
        told = pilot.step(0.05, inputs)
        if pilot.height_m > 50.0:
            assert climbed(t, release) == pytest.approx(pilot.height_m, abs=20.0)
    assert t < 600.0 and climbed(t + 100.0, release) == pytest.approx(release + 140.0, abs=10.0)


def test_the_sky_drifts_from_the_first_moment_of_a_start_in_the_air():
    assert climbed(0.0, 900.0, towed=False) == 900.0 and climbed(100.0, 900.0, towed=False) == pytest.approx(1040.0)
    aloft = over([(1312.3, 0.0, 270.0), (4265.0, 10.0, 270.0)], 400.0)  # 10 kt from 900 m over the ground
    assert carried(aloft, 1500.0, [100.0], 900.0, towed=False)[0][0] == pytest.approx(514.0, abs=2.0)
    assert carried(aloft, 1500.0, [100.0], 900.0)[0][0] < 100.0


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


def test_what_was_answered_about_a_weather_is_asked_again_about_another(tmp_path, xplane):
    it, downloads, _ = importer(tmp_path, xplane)
    pack(downloads / "a.zip", weathers={"a.wpr": made_up.wpr().replace("N15", "W10"), "b.wpr": made_up.wpr().replace("N15", "S25")})

    def then(*answer):
        it.answer(*answer)
        finish(it)
        return {q["key"]: q["chosen"] for q in it.item.questions}
    it.look()
    finish(it)
    it.pick(0)
    finish(it)
    assert then("wpr", "a.wpr") == {"wpr": "a.wpr", "names": None}
    assert then("names", "file") == {"wpr": "a.wpr", "names": "file"} and it.ready
    assert then("utc", fact(it.item, "Clock")["set"]["options"][0][0])["names"] == "file" and it.ready  # nothing to do with it
    assert then("wpr", "b.wpr") == {"wpr": "b.wpr", "names": None} and not it.ready
    assert then("names", "file")["names"] == "file" and it.item.adventure.wind[0][1:] == (25.0, 180.0)


@pytest.mark.parametrize("time", ["04:00", "02:30"])  # with the same rules it is another task all the same
def test_practice_is_accepted_for_one_task(tmp_path, xplane, time):
    ng = xplane / "Aircraft" / "ASG29_B21_NG.acf"
    ng.touch()
    it, downloads, _ = importer(tmp_path, xplane)
    plan = made_up.plan().replace("x5000", "x5000;AAT02:30;")
    pack(downloads / "a.zip", plan=plan, others={"b.pln": plan.replace("02:30", time)})
    it.look()
    finish(it)
    it.pick(0)
    finish(it)
    for answer in (("pln", "../../out.pln"), ("practice", "yes"), ("glider", "asg29ng")):
        it.answer(*answer)
        finish(it)
    assert it.ready  # the glider does not change the task
    it.answer("pln", "b.pln")
    finish(it)
    assert not it.ready and it.item.questions[-1]["key"] == "practice" and it.item.questions[-1]["chosen"] is None


def test_what_is_written_down_is_what_the_flight_was_made_with(tmp_path, xplane):
    """Astra's R5: an answer about a task or a weather left behind is not in the record."""
    it, downloads, _ = importer(tmp_path, xplane)
    plan, wpr = made_up.plan(), made_up.wpr(cover=0)
    pack(downloads / "a.zip", plan=plan.replace("x5000", "x5000;AAT02:30;"), others={"b.pln": plan},
         weathers={"a.wpr": wpr.replace("N15", "W10"), "b.wpr": wpr})
    it.look()
    finish(it)
    it.pick(0)
    finish(it)
    for answer in (("pln", "../../out.pln"), ("practice", "yes"), ("wpr", "a.wpr"), ("names", "file"), ("utc", 1.5), ("pln", "b.pln"), ("wpr", "b.wpr")):
        it.answer(*answer)
        finish(it)
    assert it.ready
    beside = json.loads((pathlib.Path(it.save()) / IMPORT_FILE).read_text(encoding="utf-8"))
    assert beside["answers"] == {"pln": "b.pln", "wpr": "b.wpr", "utc": 1.5}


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


def test_from_the_list_to_a_start_in_the_air(page, monkeypatch, tmp_path):
    pi, xp, data = page
    no_field(tmp_path)
    click(pi, xp, "import")
    until_done(pi, xp)
    click(pi, xp, "pick", n=0)
    state = until_done(pi, xp)
    assert [b[1] for b in state["buttons"]] == ["cancel"] and call(xp, "card")["questions"][0]["key"] == "air"
    click(pi, xp, "answer", key="air", value="yes")
    state = until_done(pi, xp)
    assert [b[1] for b in state["buttons"]] == ["cancel", "save", "import_fly"]
    click(pi, xp, "import_fly")
    run_adventure(pi, xp, data, monkeypatch, until=2)
    start = xp.flights[0]["lle_air_start"]
    assert start["elevation_in_meters"] == 1000.0 and "runway_start" not in xp.flights[0]
    c = pi.computer  # held, its start does not count yet; there is no tow to say so of, as there was in X-Plane (2026-12-30)
    assert c.start_closed and c.values()["nav"]["role"] == "start" and "waits" not in c.values()["nav"]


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


# --- found by the audit before 3.0 ---------------------------------------------------------------------------


def test_a_line_that_cannot_be_crossed_is_accepted_for_one_task(tmp_path, xplane):
    plan = made_up.plan().replace("|6000x", "|700x")
    it, downloads, _ = importer(tmp_path, xplane)
    pack(downloads / "a.zip", plan=plan, others={"b.pln": plan})
    it.look()
    finish(it)
    it.pick(0)
    finish(it)
    for answer in (("pln", "../../out.pln"), ("line", "yes")):
        it.answer(*answer)
        finish(it)
    assert it.ready
    it.answer("pln", "b.pln")
    finish(it)
    assert not it.ready and [(q["key"], q["chosen"]) for q in it.item.questions][-1] == ("line", None)


def test_a_task_half_round_the_world_is_refused_before_its_ground_is_read(tmp_path, xplane, monkeypatch):
    monkeypatch.setattr("xp_gliding.ssc.flight.LONGEST_KM", 5.0)
    with pytest.raises(package.PackageError, match="km long"):
        read(pack(tmp_path / "a.zip"), xplane)


def test_a_weather_that_says_nothing_of_clouds_has_them_and_says_so(tmp_path, xplane):
    text = made_up.wpr()
    text = text[:text.index("<CloudLayer>")] + text[text.index("<WindLayer>"):]
    item = read(pack(tmp_path / "a.zip", weathers={"day.wpr": text}), xplane)
    assert item.ready and not item.adventure.sky.get("blue_day") and any("says nothing of clouds" in note for note in item.notes)


def test_a_runway_across_180_degrees_is_found():
    field = places.Airfield("X", "X", 0.0)
    row = b"100 30 1 0 0 0 0 0 09 -18.0 179.995 0 0 0 0 0 0 27 -18.0 -179.995 0 0"
    assert places._add_runway(field, row, -18.0, 179.999)
    assert field.km < 1.0 and math.degrees(field.ends[0].heading) == pytest.approx(90.0)
    assert field.ends[0].length_m == pytest.approx(1057.0, rel=0.01)


@pytest.mark.parametrize("asked, name", [("Rwy 9", "09"), ("rwy 27l", "27L"), ("RWY 27L", "27L"), ("Parking 9", ""), ("Parking 45", ""), ("45", ""), ("", "")])
def test_the_runway_asked_for_is_read_and_a_parking_is_none(asked, name):
    field = runways(("09", 90.0, 900.0))
    field.ends[1].name = "27L"
    end, found, said = places.choose_runway(field, asked, (0.0, 0.0))
    assert (found and end.name == name) if name else (not found and "names no runway" in said)


def test_a_field_with_its_first_runway_too_far_is_found_by_the_next(tmp_path, xplane):
    apt = xplane / "Global Scenery" / "Global Airports" / "Earth nav data" / "apt.dat"
    far = RUNWAY.replace("47.0", "47.5")
    assert far != RUNWAY
    apt.write_text("I\n1200 Version\n\n1 1312 0 0 LSZX Field\n" + far + RUNWAY + "99\n")
    lat = next(float(row.split()[9]) for row in RUNWAY.splitlines() if row.startswith("100 "))
    lon = next(float(row.split()[10]) for row in RUNWAY.splitlines() if row.startswith("100 "))
    field, _, _ = run(places.find_airfield(str(xplane), "LSZX", lat - 0.06, lon))
    assert field is not None and field.code == "LSZX" and len(field.ends) == 4


def test_one_entry_that_cannot_be_read_hides_no_other(tmp_path, xplane, monkeypatch):
    import os
    it, downloads, _ = importer(tmp_path, xplane)
    pack(downloads / "a.zip")
    pack(downloads / "b.zip")
    scandir = os.scandir

    class Entry:
        def __init__(self, entry):
            self.entry, self.name, self.path = entry, entry.name, entry.path

        def is_file(self):
            return True

        def stat(self):
            if self.name == "a.zip":
                raise PermissionError
            return self.entry.stat()

    class Entries:
        def __init__(self, path):
            self.found = scandir(path)

        def __enter__(self):
            return map(Entry, self.found)

        def __exit__(self, *_):
            self.found.close()
    monkeypatch.setattr("xp_gliding.adapter.importer.os.scandir", Entries)
    it.look()
    finish(it)
    assert [f["name"] for f in it.files] == ["b.zip"]


def test_the_downloads_folder_of_linux_in_another_language(tmp_path, monkeypatch):
    from xp_gliding.adapter import importer as module
    monkeypatch.setattr(module.sys, "platform", "linux")
    monkeypatch.setattr(module.os.path, "expanduser", lambda path: str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "conf"))
    usual = str(pathlib.Path(tmp_path, "Downloads"))
    assert module.downloads() == usual
    (tmp_path / "conf").mkdir()
    (tmp_path / "conf" / "user-dirs.dirs").write_text('# made by xdg\nXDG_DOWNLOAD_DIR="$HOME/Descargas"\n', encoding="utf-8")
    assert module.downloads() == usual  # not there
    (tmp_path / "Descargas").mkdir()
    assert pathlib.Path(module.downloads()) == tmp_path / "Descargas"
