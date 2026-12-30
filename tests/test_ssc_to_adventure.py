"""The converter of Sim Soaring Club packages (tools/ssc_to_adventure.py), with a package, an X-Plane and
a ground made up here: real ones stay out of the repository."""

import io
import json
import pathlib
import sys
import types
import zipfile

import numpy as np
import pytest
from PIL import Image

from test_pln import FT, position
from xp_gliding.adapter import adventure as adv
from xp_gliding.adapter import adventure_card as ac

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "tools"))
import ssc_to_adventure as ssc  # noqa: E402

NAME = "SSC 131 Low Cu T8-12 N15 - 24v2"
TUNED = ((0, 25, 90), (500, 4, 90), (1800, 4, 90), (1900, 1, 90))


def wpr(winds=TUNED, base=1800.0, cover=0.2):
    layers = "".join(f'<WindLayer><WindLayerAltitude Value="{m}"/><WindLayerAngle Value="{deg}"/><WindLayerSpeed Value="{kt}"/>'
                     "</WindLayer>" for m, kt, deg in winds)
    clouds = "".join(f'<CloudLayer><CloudLayerCoverage Value="{c}"/><CloudLayerAltitudeBot Value="{b}"/></CloudLayer>'
                     for c, b in ((cover, base), (0.0, 15000.0)))
    return (f'<SimBase.Document><WeatherPreset.Preset><Name>{NAME}</Name><IsAltitudeAMGL>True</IsAltitudeAMGL>{clouds}{layers}'
            "</WeatherPreset.Preset></SimBase.Document>")


class Hill:
    """A plain at 400 m with a long ridge of 2000 m east of the field."""

    def __init__(self, xplane=None):
        pass

    def at(self, lat, lon):
        lat, lon = np.broadcast_arrays(np.atleast_1d(np.asarray(lat, float)), np.atleast_1d(np.asarray(lon, float)))
        return 400.0 + 1600.0 * np.exp(-((lon - 9.10) / 0.03) ** 2)


def plan():
    def point(name, lat, lon, ft):
        return f'<ATCWaypoint id="{name}"><ATCWaypointType>User</ATCWaypointType><WorldPosition>{position(lat, lon, ft)}</WorldPosition></ATCWaypoint>'
    points = (("Field", 47.0, 9.0, 1312), ("*Start 6000+1312|6000x5000", 47.061, 9.0, 1312), ("TP 1 Church+1312x2000", 47.251, 9.0, 1312),
              ("*Finish+1312/3000x4000", 47.0, 9.0, 1312), ("Field", 47.0, 9.0, 1312))
    return ("<SimBase.Document><FlightPlan.FlightPlan><Title>A Task</Title>" + "".join(point(*p) for p in points)
            + "</FlightPlan.FlightPlan></SimBase.Document>")


SHEET = {"Title": "Åre & back / 45", "Credits": "All credits to @Somebody for this task.", "RecommendedGliders": "15m flapped",
         "DurationMax": "60", "SimDate": "2026-07-17T00:00:00", "SimTime": "2026-07-17T14:30:00", "SoaringRidge": "true",
         "SoaringThermals": "true", "WeatherSummary": "131 Low Cu T8-12 N15", "DifficultyRating": "0. None / Custom",
         "DepartureICAO": "LSZX", "DepartureName": "Field", "DepartureExtra": "Rwy 34", "Countries": "Switzerland",
         "WeatherFilename": "day.wpr", "CoverImageSelected": "cover.jpg"}


@pytest.fixture
def made(tmp_path, monkeypatch):
    xplane = tmp_path / "X-Plane"
    airports = xplane / "Global Scenery" / "Global Airports" / "Earth nav data"
    airports.mkdir(parents=True)
    runway = "100 14.94 23 0 0.00 0 0 0  16 47.0045 8.9985 0 0 2 0 0 0 34 47.0 9.0 52 0 2 0 0 0\n"
    (airports / "apt.dat").write_text("1 900 0 0 XXXX Other\n" + runway.replace("34", "33") + "1 1312 0 0 LSZX Field\n" + runway
                                      + "1 900 0 0 YYYY Other\n" + runway.replace("34", "35"))
    glider = xplane / "Aircraft" / "Mine" / "ASG29_B21_NG" / "ASG29_B21_NG.acf"
    glider.parent.mkdir(parents=True)
    glider.write_text("")
    image = io.BytesIO()
    Image.new("RGB", (320, 180), "green").save(image, "JPEG")
    package = tmp_path / "task.zip"
    with zipfile.ZipFile(package, "w") as z:
        z.writestr("../../out.pln", plan())  # its names lead nowhere
        z.writestr("task.dph", "<AllData>" + "".join(f"<{k}>{v.replace('&', '&amp;')}</{k}>" for k, v in SHEET.items()) + "</AllData>")
        z.writestr("other.wpr", wpr(base=900.0))
        z.writestr("day.wpr", wpr())
        z.writestr("cover.jpg", image.getvalue())
    monkeypatch.setattr(ssc.pictures, "Ground", Hill)
    monkeypatch.setattr(ssc.pictures, "MAP_PX", 200)
    args = types.SimpleNamespace(package=str(package), xplane=str(xplane), out=None, utc_offset=2.0, glider=None, seed=None, seeds=3, again=False)
    ssc.convert(args)
    return args, xplane / "Output" / "xp-gliding" / "adventures" / "are-back-45"


def test_a_package_becomes_an_adventure_the_plugin_reads(made):
    args, folder = made
    a = adv.read_adventure(folder)
    assert (a.name, a.author, a.minutes, a.kind) == ("Åre & back / 45", "Somebody", 60, "aerotow")
    assert (a.airport, a.runway, a.lat, a.lon, a.msl_m) == ("LSZX", "34", 47.0, 9.0, 400.0)
    assert a.acf == "Aircraft/Mine/ASG29_B21_NG/ASG29_B21_NG.acf" and a.payload_kg == (0.0,)
    assert a.date == (7, 17) and a.hour == 14.5 and ac.wind(a) == "15 kt from 360"
    assert a.sky["wstar_ms"] == 4.0 and a.sky["seed"] in (1, 2, 3)
    assert [p.name for p in a.task.points] == ["Start 6000", "TP 1 Church", "Finish"]
    assert a.task.zones[0].max_m == pytest.approx(6000 * FT) and a.task.zones[-1].min_m == pytest.approx(3000 * FT)
    assert "round Church" in a.goal and "914 m (3000 ft) or higher" in a.goal
    assert any("1829 m (6000 ft) or lower" in tip for tip in a.tips)
    assert not list(folder.parent.parent.parent.rglob("out.pln"))


def test_its_card_has_a_map_and_a_profile(made):
    _, folder = made
    card = ac.card(adv.read_adventure(folder))
    assert card["banner"].endswith("banner.jpg") and card["map"]["picture"].endswith("map.jpg")
    assert len(card["map"]["points"]) == 3 and all(0.0 < v < 1.0 for p in card["map"]["points"] for v in p["at"])
    said = [label["text"] for label in card["map"]["profile"]["labels"]]
    assert "At most 1829 m" in said and "At least 914 m" in said


def written(folder):
    return {f.name: f.read_bytes() for f in folder.iterdir()}


def retell(args, old, new):
    """The package again, with other words in its sheet."""
    with zipfile.ZipFile(args.package) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    assert old in parts["task.dph"]
    parts["task.dph"] = parts["task.dph"].replace(old, new)
    with zipfile.ZipFile(args.package, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)


def test_one_that_cannot_be_made_leaves_the_one_there_whole(made, monkeypatch):
    args, folder = made
    before, args.again = written(folder), True
    with monkeypatch.context() as m:
        m.setattr(ssc, "minutes", lambda sheet: 0)  # no such minutes
        with pytest.raises(adv.AdventureError):
            ssc.convert(args)
    assert written(folder) == before
    retell(args, b"<DurationMax>60<", b"<DurationMax>75<")
    with monkeypatch.context() as m:
        m.setattr(ssc.pictures, "write", lambda *a, **kw: 1 / 0)  # the last picture
        with pytest.raises(ZeroDivisionError):
            ssc.convert(args)
    assert written(folder) == before and [f.name for f in folder.parent.iterdir()] == [folder.name]
    (folder / "mine.jpg").write_bytes(b"mine")
    ssc.convert(args)
    assert adv.read_adventure(folder).minutes == 75 and (folder / "mine.jpg").read_bytes() == b"mine"


def on_a_day(args, folder, weather, sheet=()):
    """The card of the package made again with another weather."""
    with zipfile.ZipFile(args.package) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    parts["day.wpr"] = weather
    for old, new in sheet:
        assert old in parts["task.dph"]
        parts["task.dph"] = parts["task.dph"].replace(old, new)
    with zipfile.ZipFile(args.package, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    args.again = True
    ssc.convert(args)
    a = adv.read_adventure(folder)
    profile = ac.card(a)["map"]["profile"]
    return a, [label["text"] for label in profile["labels"]], [line["kind"] for line in profile["lines"]]


def test_a_day_with_no_cumulus_promises_none(made, monkeypatch):
    """Astra's R6. The day has thermals all the same, and the card says how high."""
    monkeypatch.setattr(ssc, "choose_seed", None)  # there are no clouds to look for
    a, labels, lines = on_a_day(*made, wpr(base=250.0, cover=1.0))
    assert a.sky["blue_day"] and a.sky["thermals_enabled"] and "no cumulus" in a.about and "their base" not in a.about
    assert not any("loud" in text for text in (a.hint, *labels)) and any(text.startswith("Thermals up to about") for text in labels) and "base" in lines


def test_a_day_with_no_thermals_says_nothing_of_their_height(made, monkeypatch):
    monkeypatch.setattr(ssc, "choose_seed", None)
    a, labels, lines = on_a_day(*made, wpr(cover=0.0).replace(NAME, "Ridge day"),
                                [(b"<SoaringThermals>true<", b"<SoaringThermals>false<"), (b"131 Low Cu T8-12 N15", b"")])
    assert not a.sky["thermals_enabled"] and "no thermals" in a.about and "cumulus" not in a.about
    assert not any(word in text for word in ("loud", "hermal") for text in (a.hint, *labels)) and lines == ["way"]


def test_a_task_across_180_degrees_is_refused_before_anything_is_made(made):
    args, folder = made
    before, args.again = written(folder), True
    with zipfile.ZipFile(args.package) as z:
        parts = {name: z.read(name) for name in z.namelist()}
    east, west = position(47.251, 9.0, 1312), position(47.251, -179.5, 1312)
    text = parts["../../out.pln"].decode()
    assert east in text
    parts["../../out.pln"] = text.replace(east, west).replace(position(47.0, 9.0, 1312), position(47.0, 179.5, 1312)).encode()
    with zipfile.ZipFile(args.package, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    with pytest.raises(SystemExit, match="180 degrees"):
        ssc.convert(args)
    assert written(folder) == before


def test_an_adventure_there_is_not_written_over_unasked(made):
    args, folder = made
    (folder / "flight.json").write_text(json.dumps({"mine": 1}))
    with pytest.raises(SystemExit, match="--again"):
        ssc.convert(args)
    assert json.loads((folder / "flight.json").read_text()) == {"mine": 1}
    args.again = True
    ssc.convert(args)
    assert adv.read_adventure(folder).author == "Somebody"
