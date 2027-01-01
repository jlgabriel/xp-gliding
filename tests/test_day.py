"""The depth of the day from the atmosphere's layers."""
import pytest

from xp_gliding.engine.day import at_height, cloud_base_above_ground_m, known_layers

HEIGHTS = [0.0, 540.0, 988.0]
TEMPS = [15.0, 11.5, 8.6]


def test_interpolates_between_layers():
    assert at_height(270.0, HEIGHTS, TEMPS) == pytest.approx(13.25)


def test_a_layer_gives_its_own_value():
    assert at_height(540.0, HEIGHTS, TEMPS) == pytest.approx(11.5)


def test_ends_hold():
    assert at_height(-10.0, HEIGHTS, TEMPS) == 15.0
    assert at_height(5000.0, HEIGHTS, TEMPS) == 8.6


def test_rising_table_with_a_repeat_does_not_divide_by_zero():
    assert at_height(100.0, [100.0, 100.0, 200.0], [1.0, 2.0, 3.0]) == 1.0


def test_espy_rule():
    assert cloud_base_above_ground_m(25.0, 13.0) == pytest.approx(1500.0)


def test_saturated_air_condenses_at_the_ground():
    assert cloud_base_above_ground_m(10.0, 10.0) == 0.0
    assert cloud_base_above_ground_m(10.0, 11.0) == 0.0


def test_layers_with_no_data_are_left_out():
    assert known_layers([0.0, 540.0, 988.0], [4.8, -100.0, -100.0]) == ([0.0], [4.8])
    assert known_layers([0.0], [-100.0]) == ([], [])


def test_layers_that_are_not_numbers_are_left_out():
    nan = float("nan")
    assert known_layers([0.0, nan, 988.0], [4.8, 3.0, nan]) == ([0.0], [4.8])


from xp_gliding.engine.day import BASE_MAX_M, BASE_MIN_M, weather_base_m  # noqa: E402

LAYERS = [0.0, 1000.0, 2000.0]


def test_weather_base_at_the_ground():
    # 7.8 C over -3.6 C at the ground: Hobbs with a cumulus set at 2500 m MSL (X-Plane 12.4.3).
    assert weather_base_m(1112.0, [1000.0, 1200.0], [7.8, 7.8], [-3.6, -3.6]) == pytest.approx(1425.0)


def test_weather_base_kept_within_limits():
    assert weather_base_m(0.0, LAYERS, [30.0, 20.0, 10.0], [-10.0, -15.0, -20.0]) == BASE_MAX_M
    assert weather_base_m(0.0, LAYERS, [10.0, 5.0, 0.0], [9.0, 4.0, -1.0]) == BASE_MIN_M


def test_no_weather_base_before_real_weather_arrives():
    # Seen at Santiago 40 s after loading: dew points -100 above sea level.
    assert weather_base_m(644.0, LAYERS, [15.0, 8.5, 2.0], [4.8, -100.0, -100.0]) is None
    assert weather_base_m(644.0, LAYERS, [-100.0, -100.0, -100.0], [4.8, 0.0, -5.0]) is None


def test_layers_with_no_data_are_skipped_in_a_weather_base():
    base = weather_base_m(500.0, [0.0, 1000.0, 2000.0, 3000.0], [15.0, 9.0, 3.0, -3.0], [4.0, -100.0, 2.0, -4.0])
    assert base == pytest.approx((12.0 - 3.5) * 125.0)


def test_a_base_over_a_ground_that_is_not_a_number_is_not_known():
    assert weather_base_m(float("nan"), [0, 1000, 5000], [25, 15, -15], [15, 5, -25]) is None
