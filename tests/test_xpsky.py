"""X-Plane's sky: the pilot's weather read, said back and checked against the first conditions.

The layers here are as X-Plane 12.4.4 gave them in experiment E1 (2026-11-29): a custom cumulus
layer at Hobbs, ground 1112 m, with unused layers at 0 cover and unused winds at -1 kt.
"""
import pytest

from xp_gliding.engine.xpsky import FPM, Day, Weather, kind_name, wind_at

GROUND = 1112.0
HEIGHTS = [0.0, 540.1, 988.5, 1948.3, 3010.8, 4206.5, 5572.0, 7182.3, 9160.2, 10362.9, 11887.2, 13594.1, 16179.4]
TEMPS = [15.0, 11.5, 8.6, 2.3, -4.6, -12.3, -21.2, -31.6, -44.5, -52.2, -56.5, -56.5, -56.5]
DEWS = [-1.7, -2.6, -3.4, -4.9, -6.7, -12.3, -21.2, -31.6, -44.5, -54.6, -56.5, -56.5, -56.5]
CALM = ([1264.0] + [0.0] * 12, [0.0] + [-1.0] * 12, [0.0] * 13)
WIND = ([1500.0, 3000.0, 5000.0] + [0.0] * 10, [15.0, 15.0, 15.0] + [-1.0] * 10, [250.0] * 3 + [0.0] * 10)


def clouds(*layers):
    """Three layers as X-Plane gives them: (type, cover, base, top), the rest unused."""
    layers = list(layers) + [(0.0, 0.0, 4876.8, 6096.0)] * (3 - len(layers))
    return tuple(list(v) for v in zip(*layers))


def weather(*layers, winds=CALM, rain=0.0, rate=0.0):
    return Weather(GROUND, clouds(*layers), (HEIGHTS, TEMPS, DEWS), winds, rain, rate)


CUMULUS = (2.0, 0.4, 2500.0, 3500.0)


def test_one_cumulus_layer_fits():
    day = Day(weather(CUMULUS))
    assert not day.blue
    assert day.base_agl_m == pytest.approx(1388.0)
    assert day.issues() == []


def test_says_the_layer_wind_and_rate_back():
    text = Day(weather(CUMULUS, winds=WIND, rate=400.0 * FPM)).describe()
    assert "Cumulus 40%, base 8202 ft MSL (1388 m above the ground), tops 11483 ft" in text
    assert "wind 15 kt from 250 at the base" in text
    assert "thermal rate 400 ft/min" in text
    assert text.isascii()


def test_a_rate_of_zero_leaves_the_strength_to_the_plugin():
    day = Day(weather(CUMULUS))
    assert day.thermal_rate_ms is None
    assert "thermal rate not set: XP-Gliding chooses" in day.describe()
    assert "calm" in day.describe()


def test_no_cumulus_is_a_blue_day_with_espys_base():
    day = Day(weather())
    assert day.blue and day.base_agl_m is None
    assert day.espy_agl_m == pytest.approx(1425.0, abs=30.0)  # E1: 2537 m MSL over 1112 m
    assert "a blue day" in day.describe()
    assert day.issues() == ["no cumulus layer: set one"]


def test_cover_outside_the_range_is_said():
    assert "set at least 10%" in Day(weather((2.0, 0.05, 2500.0, 3500.0))).issues()[0]
    assert "set at most 60%" in Day(weather((2.0, 0.8, 2500.0, 3500.0))).issues()[0]


def test_base_outside_the_range_is_said():
    issue = Day(weather((2.0, 0.4, 5000.0, 6000.0))).issues()
    assert issue == ["cumulus base 3888 m above the ground: set it 500-3500 m above it"]


def test_more_layers_rain_and_storms_are_said():
    day = Day(weather((1.0, 0.8, 4000.0, 4500.0), CUMULUS, (3.0, 0.3, 1800.0, 9000.0), rain=0.2))
    issues = day.issues()
    assert "rain: set none" in issues
    assert "cumulonimbus: leave storms out for now" in issues
    assert "1 more cloud layer (stratus): keep only the cumulus" in issues
    assert day.cumulus.base_m == 2500.0  # the cumulonimbus is not the cumulus layer


def test_the_lowest_cumulus_layer_is_the_one():
    day = Day(weather((2.0, 0.3, 4000.0, 5000.0), (1.8, 0.2, 2200.0, 3000.0)))
    assert day.cumulus.base_m == 2200.0


def test_unused_layers_are_no_layers():
    assert len(weather(CUMULUS).layers) == 1


def test_kind_names_follow_xplanes_blend():
    assert [kind_name(t) for t in (0.0, 0.49, 1.0, 1.5, 2.0, 2.04, 2.6, 3.0)] == [
        "cirrus", "cirrus", "stratus", "cumulus", "cumulus", "cumulus", "cumulonimbus", "cumulonimbus"]


def test_wind_between_layers_turns_the_short_way():
    winds = ([1000.0, 2000.0], [10.0, 20.0], [350.0, 10.0])
    speed, direction = wind_at(1500.0, winds)
    assert speed == pytest.approx(15.0)
    assert direction == pytest.approx(0.0, abs=1e-9) or direction == pytest.approx(360.0)
    assert wind_at(500.0, winds) == (10.0, 350.0)
    assert wind_at(9000.0, winds) == (20.0, 10.0)
    assert wind_at(1500.0, ([0.0], [-1.0], [0.0])) is None
