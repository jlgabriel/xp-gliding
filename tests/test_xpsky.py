"""X-Plane's sky: the pilot's weather read, said back and checked against the first conditions.

The layers here are as X-Plane 12.4.4 gave them in experiment E1 (2026-11-29): a custom cumulus
layer at Hobbs, ground 1112 m, with unused layers at 0 cover and unused winds at -1 kt.
"""
import math
import struct

import pytest

from xp_gliding.engine.xpsky import FPM, LEVELS, WSTAR_RANGE, Day, SkyPlan, Weather, kind_name, wind_at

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
    assert day.normal_issues() == []  # a normal flight draws its own clouds


def test_a_normal_flight_asks_for_no_cumulus_and_no_rain():
    assert Day(weather(CUMULUS)).normal_issues() == ["leave out X-Plane's cumulus (they mark no thermal)"]
    assert Day(weather((1.0, 0.8, 4000.0, 4500.0))).normal_issues() == []  # other layers only shade
    assert Day(weather(rain=0.2)).normal_issues() == ["rain 20%: set none (thermals stop above 5%)"]


def test_cover_outside_the_range_is_said():
    assert "set at least 10%" in Day(weather((2.0, 0.05, 2500.0, 3500.0))).issues()[0]
    assert "set at most 60%" in Day(weather((2.0, 0.8, 2500.0, 3500.0))).issues()[0]


def test_base_outside_the_range_is_said():
    issue = Day(weather((2.0, 0.4, 5000.0, 6000.0))).issues()
    assert issue == ["cumulus base 3888 m above the ground: set it 500-3500 m above it"]


def test_more_layers_rain_and_storms_are_said():
    day = Day(weather((1.0, 0.8, 4000.0, 4500.0), CUMULUS, (3.0, 0.3, 1800.0, 9000.0), rain=0.2))
    issues = day.issues()
    assert "rain 20%: set none (thermals stop above 5%)" in issues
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
    w = Weather(GROUND, clouds(), (HEIGHTS, TEMPS, DEWS), ([1000.0, 2000.0], [10.0, 20.0], [350.0, 10.0]))
    speed, direction = wind_at(1500.0, w.wind_layers)
    assert speed == pytest.approx(14.8, abs=0.05)  # as vectors: a little less than 15
    assert direction == pytest.approx(3.4, abs=0.1)  # through north, nearer the stronger
    assert wind_at(500.0, w.wind_layers) == (10.0, 350.0)
    assert wind_at(9000.0, w.wind_layers) == (20.0, 10.0)
    assert wind_at(1500.0, Weather(GROUND, clouds(), (HEIGHTS, TEMPS, DEWS), CALM_UNUSED).wind_layers) is None


CALM_UNUSED = ([0.0] * 13, [-1.0] * 13, [0.0] * 13)


def test_opposite_winds_are_calm_halfway_not_a_crosswind():
    layers = Weather(GROUND, clouds(), (HEIGHTS, TEMPS, DEWS), ([1000.0, 2000.0], [15.0, 15.0], [90.0, 270.0])).wind_layers
    assert wind_at(1500.0, layers)[0] == pytest.approx(0.0, abs=1e-9)


# Audit of 2026-11-29: incomplete or impossible data is said, never read as blue, calm or fitting.

def test_a_short_or_empty_tops_array_is_said_not_dropped():
    types, covers, bases, tops = clouds(CUMULUS)
    day = Day(Weather(GROUND, (types, covers, bases, []), (HEIGHTS, TEMPS, DEWS), CALM))
    assert day.issues()[0].startswith("could not read cloud layers")
    day = Day(Weather(GROUND, (types, covers, bases, tops[:1]), (HEIGHTS, TEMPS, DEWS), CALM))
    assert not day.blue and day.cumulus.top_m == 3500.0
    assert "cloud layers (values missing)" in day.issues()[0]


def test_a_top_below_the_base_or_a_sentinel_is_no_layer():
    day = Day(weather((2.0, 0.4, 2000.0, -100.0)))
    assert day.blue and "cloud layer 1 top" in day.issues()[0]
    assert "tops -328 ft" not in day.describe()


@pytest.mark.parametrize("bad_type", [-100.0, math.nan, 4.0])
def test_a_type_outside_xplanes_scale_is_unknown_not_cirrus(bad_type):
    assert kind_name(bad_type) == "unknown"
    day = Day(weather((bad_type, 0.4, 2500.0, 3500.0)))  # NaN used to raise in the storm check
    assert day.blue and not day.storm
    assert "cloud layer 1 type" in day.issues()[0]


def test_float32_covers_on_the_limits_are_inside():
    f32 = lambda x: struct.unpack("f", struct.pack("f", x))[0]  # noqa: E731
    assert f32(0.02) < 0.02 and f32(0.6) > 0.6
    assert Day(weather((2.0, f32(0.6), 2500.0, 3500.0))).issues() == []
    assert Day(weather((2.0, f32(0.1), 2500.0, 3500.0))).issues() == []
    thin = Day(weather((2.0, f32(0.02), 2500.0, 3500.0)))
    assert not thin.blue and thin.cumulus.cover == f32(0.02)


def test_a_trace_of_cumulus_is_too_little_cover_not_none():
    day = Day(weather((2.0, 0.01, 2500.0, 3500.0)))
    assert day.blue
    assert day.issues() == ["cumulus cover 1%: set at least 10%"]
    assert "a trace of cumulus (1%)" in day.describe()


def test_missing_winds_are_not_calm():
    day = Day(Weather(GROUND, clouds(CUMULUS), (HEIGHTS, TEMPS, DEWS), ([], [], [])))
    assert "wind not read" in day.describe() and "calm" not in day.describe()
    assert "wind layers" in day.issues()[0]


def test_a_wind_direction_outside_the_compass_is_left_out_and_said():
    winds = ([1500.0, 3000.0], [15.0, 15.0], [-100.0, 250.0])
    day = Day(Weather(GROUND, clouds(CUMULUS), (HEIGHTS, TEMPS, DEWS), winds))
    assert day.weather.wind_layers == [(3000.0, 15.0, 250.0)]
    assert "1 wind layer" in day.issues()[0]


def test_light_rain_under_the_threshold_fits_and_is_said():
    day = Day(weather(CUMULUS, rain=0.03))
    assert day.issues() == [] and "light rain 3%" in day.describe()
    assert Day(weather(CUMULUS, rain=0.2)).issues() == ["rain 20%: set none (thermals stop above 5%)"]


def test_espy_unavailable_with_a_valid_cumulus_layer():
    no_air = ([0.0] * 13, [-100.0] * 13, [-100.0] * 13)
    day = Day(Weather(GROUND, clouds(CUMULUS), no_air, CALM))
    assert day.espy_agl_m is None and not day.blue and day.issues() == []


def test_a_base_below_sea_level_is_a_base():
    day = Day(Weather(-400.0, clouds((2.0, 0.3, 600.0, 1800.0)), (HEIGHTS, TEMPS, DEWS), CALM))
    assert day.base_agl_m == pytest.approx(1000.0) and day.issues() == []


# --- Stage 2: the sky laid out in the weather ----------------------------------------------------

def test_a_pilots_rate_is_the_core_of_a_mature_thermal_halfway_up():
    plan = SkyPlan(Day(weather(CUMULUS, rate=400.0 * FPM)), "medium")
    zi = 1388.0 / 0.75
    wstar = plan.wstar_for(zi)
    assert wstar * plan.core_per_wstar(zi) == pytest.approx(400.0 * FPM)
    assert 2.0 < wstar < 2.4


def test_a_rate_too_weak_or_too_strong_is_kept_flyable():
    assert SkyPlan(Day(weather(CUMULUS, rate=0.5)), "low").wstar_for(2000.0) == WSTAR_RANGE[0]
    assert SkyPlan(Day(weather(CUMULUS, rate=9.0)), "low").wstar_for(2000.0) == WSTAR_RANGE[1]


def test_with_no_rate_the_level_chooses_and_a_deeper_day_is_stronger():
    day = Day(weather(CUMULUS))
    low, medium, high = (SkyPlan(day, level) for level in LEVELS)
    assert low.wstar_for(2000.0) > medium.wstar_for(2000.0) > high.wstar_for(2000.0)
    assert medium.wstar_for(2000.0) == pytest.approx(3.0)
    assert medium.wstar_for(4000.0) > medium.wstar_for(2000.0) > medium.wstar_for(1400.0)


def test_the_levels_lay_the_sky_out_wider_to_narrower_and_rougher():
    day = Day(weather(CUMULUS))
    low, medium, high = (SkyPlan(day, level) for level in LEVELS)
    assert (low.sky, medium.sky, high.sky) == ("wide_carriers", "medium_carriers", "medium_carriers")
    assert (low.stretch, medium.stretch, high.stretch) == (2.5, 2.0, 1.5)  # wider than the other mode's
    assert (low.areas, low.edges) == (False, False)
    assert (high.areas, high.edges) == (True, True)
    assert SkyPlan(day, "nonsense").level == "medium"


def test_the_plan_takes_the_cumulus_base_or_none_on_a_blue_day():
    assert SkyPlan(Day(weather(CUMULUS)), "low").base_msl_m == 2500.0
    assert SkyPlan(Day(weather()), "low").base_msl_m is None
    text = SkyPlan(Day(weather(CUMULUS, rate=400.0 * FPM)), "medium").describe(1388.0, 1388.0 / 0.75)
    assert text.startswith("X-Plane's sky, medium: thermals up to the base, 1388 m above the ground; cores near 2.0 m/s")
    assert "the pilot's rate" in text and text.isascii()
    # The core a pilot meets, once measured on the field, replaces the plan's in both lines.
    plan = SkyPlan(Day(weather(CUMULUS, rate=400.0 * FPM)), "medium")
    assert "cores near 1.5 m/s (w* " in plan.describe(1388.0, 1388.0 / 0.75, 1.5)
    assert plan.brief(1388.0, 1388.0 / 0.75, core_ms=1.5) == "Medium: thermals up to the base, cores near 1.5 m/s"
    assert plan.brief(1388.0, 1388.0 / 0.75).endswith("cores near 2.0 m/s")


# Gemini's audit of 2026-12-02: NaN where the first audit did not look.

def test_a_layer_all_not_a_number_is_a_problem_not_a_blue_day():
    nan = math.nan
    day = Day(Weather(GROUND, ([nan] * 3, [nan] * 3, [nan] * 3, [nan] * 3), (HEIGHTS, TEMPS, DEWS), CALM))
    assert day.weather.problems == ["cloud layer 1 cover", "cloud layer 2 cover", "cloud layer 3 cover"]
    assert day.issues()[0].startswith("could not read cloud layer 1 cover")
    # A shorter list's padding is said as values missing, and the layers read stay read.
    types, covers, bases, tops = clouds(CUMULUS)
    day = Day(Weather(GROUND, (types, covers[:1], bases, tops), (HEIGHTS, TEMPS, DEWS), CALM))
    assert day.weather.problems[0] == "cloud layers (values missing)" and not day.blue


@pytest.mark.parametrize("ground", [math.nan, math.inf, -5000.0])
def test_a_ground_not_read_is_a_problem_and_no_height_over_it(ground):
    day = Day(Weather(ground, clouds(CUMULUS), (HEIGHTS, TEMPS, DEWS), WIND))
    assert "ground" in day.weather.problems and day.weather.ground_m is None
    assert not day.blue and day.base_agl_m is None and day.wind_low is None and day.espy_agl_m is None
    assert day.issues() == ["could not read ground: check the weather window"]
    text = day.describe()
    assert "nan" not in text and "(ground not read)" in text and "base 8202 ft MSL," in text


def test_no_wind_at_a_height_not_a_number():
    layers = [(1500.0, 15.0, 250.0), (3000.0, 25.0, 270.0)]
    assert wind_at(math.nan, layers) is None and wind_at(math.inf, layers) is None
    assert wind_at(3500.0, layers) == (25.0, 270.0)


@pytest.mark.parametrize("ground, base", [(math.nan, 2500.0), (1000.0, math.nan), (1000.0, math.inf),
                                          (-math.inf, 2500.0)])
def test_the_weathers_base_takes_nothing_from_numbers_that_are_not(ground, base):
    from xp_gliding.adapter.core import WEATHER_RETRY_S, WeatherBase
    w = WeatherBase()
    assert not w.read_layer(ground, base, 0.0)
    assert w.base_m is None and w.ground_m is None and w.with_data == 0 and w.next_s == WEATHER_RETRY_S
    assert w.read_layer(1000.0, 2500.0, WEATHER_RETRY_S) and w.base_m == 1500.0 and w.ground_m == 1000.0
    if not math.isfinite(ground):  # the other mode's reading of the layers, over that ground
        w = WeatherBase()
        assert not w.read(ground, HEIGHTS, TEMPS, DEWS, 0.0) and w.base_m is None and w.with_data == 0
