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


def test_the_wind_and_the_thermals_are_what_the_presets_name_says():
    wind, core, base, over_mean = ssc.read_weather(ssc.xml(wpr().encode()), NAME)
    assert (wind, core, base, over_mean) == ([(0.0, 15.0, 0.0)], 10.0, 1800.0, True)
    assert ssc.read_weather(ssc.xml(wpr().encode()), "032 Clear T1 NW20")[:2] == ([(0.0, 20.0, 315.0)], 1.0)


def test_a_preset_with_no_such_name():
    tuned = ssc.read_weather(ssc.xml(wpr(cover=0.0).encode()), "Rio Tejo")
    assert tuned[:3] == ([(0.0, 15.0, 90.0)], None, None)  # 0.6 of the 25 kt it is tuned with
    real = ((0, 14, 230), (1772, 16.5, 230), (2501, 19, 230))
    assert ssc.read_weather(ssc.xml(wpr(real).encode()), "")[0] == [tuple(map(float, layer)) for layer in real]


def test_a_file_with_definitions_of_its_own_is_not_read():
    with pytest.raises(SystemExit):
        ssc.xml(b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')


class Hill:
    """A plain at 400 m with a long ridge of 2000 m east of the field."""

    def __init__(self, xplane=None):
        pass

    def at(self, lat, lon):
        lat, lon = np.broadcast_arrays(np.atleast_1d(np.asarray(lat, float)), np.atleast_1d(np.asarray(lon, float)))
        return 400.0 + 1600.0 * np.exp(-((lon - 9.10) / 0.03) ** 2)


def test_the_tug_circles_over_the_lower_ground():
    assert ssc.tow(Hill(), 47.0, 9.04, 0.0, 400.0) == ("left_circuit", 900.0)
    assert ssc.tow(Hill(), 47.0, 9.16, 0.0, 400.0) == ("right_circuit", 900.0)
    assert ssc.tow(Hill(), 47.0, 8.0, 0.0, 400.0)[1] == 600.0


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
    retell(args, b"<DurationMax>60<", b"<DurationMax>0<")  # no such minutes
    with pytest.raises(adv.AdventureError):
        ssc.convert(args)
    assert written(folder) == before
    retell(args, b"<DurationMax>0<", b"<DurationMax>75<")
    with monkeypatch.context() as m:
        m.setattr(ssc.pictures, "write", lambda *a, **kw: 1 / 0)  # the last picture
        with pytest.raises(ZeroDivisionError):
            ssc.convert(args)
    assert written(folder) == before and [f.name for f in folder.parent.iterdir()] == [folder.name]
    (folder / "mine.jpg").write_bytes(b"mine")
    ssc.convert(args)
    assert adv.read_adventure(folder).minutes == 75 and (folder / "mine.jpg").read_bytes() == b"mine"


def test_an_adventure_there_is_not_written_over_unasked(made):
    args, folder = made
    (folder / "flight.json").write_text(json.dumps({"mine": 1}))
    with pytest.raises(SystemExit, match="--again"):
        ssc.convert(args)
    assert json.loads((folder / "flight.json").read_text()) == {"mine": 1}
    args.again = True
    ssc.convert(args)
    assert adv.read_adventure(folder).author == "Somebody"
