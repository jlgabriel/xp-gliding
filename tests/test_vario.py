"""The soaring instruments, against known energy and against the engine's own profile."""

import math
import random

import pytest

from xp_gliding.adapter.vario import (ASG29_B21, ASG29_B21_NG, ASK21_LAMINAR, G, SAMPLE_PERIOD_S, CentringAid,
                                      ThermalAverage, Vario, acf_version, height_to_top, polar_for)
from xp_gliding.engine import updraft

DT = SAMPLE_PERIOD_S


def fly(vario, seconds, climb_ms, tas_ms=25.0, ias_kmh=90.0, bank_deg=0.0, mass_kg=541.0,
        t0=100.0, z0=1000.0, tas_of_t=None):
    t = t0
    for i in range(int(seconds / DT)):
        t = t0 + i * DT
        tas = tas_of_t(t - t0) if tas_of_t else tas_ms
        # The aircraft's total energy rises at climb_ms; the height is what is left of it.
        z = z0 + climb_ms * (t - t0) - tas * tas / (2 * G)
        vario.update(t, z, tas, ias_kmh, bank_deg, mass_kg)
    return t


def test_polar_reproduces_the_measured_sinks():
    sink = ASK21_LAMINAR.sink
    assert sink(90.0, 25.0, 0.0, 541.0) == pytest.approx(0.86)
    assert sink(120.0, 120.0 / 3.6, 0.0, 541.0) == pytest.approx(1.11)
    # The reference circle of the orbits: 46 degrees, 93 km/h, TAS 11% over IAS (2026-11-03).
    assert sink(93.0, 93.0 / 3.6 * 1.11, 46.0, 541.0) == pytest.approx(2.02, abs=0.1)
    # 35 degrees at 90 km/h and 2700 m MSL sinks 1.54 m/s (test pilot, 2026-11-03).
    assert sink(90.0, 25.0 * 1.15, 35.0, 541.0) == pytest.approx(1.54, abs=0.1)


def test_polar_scales_with_mass():
    # Heavier by 1.21: same polar shape, speed and sink both 1.1 times.
    light = ASK21_LAMINAR.sink(100.0, 100.0 / 3.6, 0.0, 541.0)
    heavy = ASK21_LAMINAR.sink(110.0, 110.0 / 3.6, 0.0, 541.0 * 1.21)
    assert heavy == pytest.approx(1.1 * light)


def test_polar_is_only_known_for_the_laminar_ask21_and_the_asg29():
    assert polar_for(r"D:\X-Plane 12/Aircraft/Laminar Research/Schleicher ASK 21/ASK21.acf")
    assert polar_for("D:/X-Plane 12/Aircraft/Other/ASK21/ASK21.acf") is None
    assert polar_for("D:/X-Plane 12/Aircraft/Other/Glider/Glider.acf") is None
    assert polar_for("") is None


def write_acf(folder, name, version, eol="\n"):
    path = folder / name
    path.write_bytes(eol.join(["I", f"{version} Version", "ACF", "", "PROPERTIES_BEGIN", ""]).encode())
    return str(path)


def test_the_asg29_is_known_by_its_file_name_in_xp12_format_only(tmp_path):
    assert polar_for(write_acf(tmp_path, "ASG29_B21.acf", 1200)) is ASG29_B21
    assert polar_for(write_acf(tmp_path, "ASG29_B21_NG.acf", 1200)) is ASG29_B21_NG
    # The X-Plane 11 original: same name, the flight model before our drag tuning.
    assert polar_for(write_acf(tmp_path, "ASG29_B21.acf", 1100, "\r\n")) is None
    assert polar_for(str(tmp_path / "missing" / "ASG29_B21.acf")) is None
    assert acf_version(write_acf(tmp_path, "ASG29_B21.acf", 1100, "\r\n")) == 1100


def test_asg29_polar_reproduces_the_test_pilot():
    sink = ASG29_B21.sink
    assert sink(95.1, 95.1 / 3.6, 0.0, 399.2) == pytest.approx(0.548)
    # Between two points of the table, flown with the rudder centred on 2026-11-24.
    assert sink(161.6, 161.6 / 3.6, 0.0, 399.2) == pytest.approx(1.390, abs=0.02)
    # 200 kg of water (599.2 kg), measured: within 0.06 m/s of the dry table scaled by the mass.
    for ias, measured in ((130.8, 0.716), (149.8, 0.883), (110.6, 0.674), (194.2, 1.625)):
        assert sink(ias, ias / 3.6, 0.0, 599.2) == pytest.approx(measured, abs=0.06)
    # Calm circles at flap 5T, TE at ~2230 m (2026-12-07) and ~2600 m MSL (2026-12-06), TAS in m/s.
    for ias, tas, bank, mass, measured in ((98.1, 30.41, 40.0, 549.0, 1.37),
                                           (83.7, 25.95, 39.6, 399.0, 1.16),
                                           (103.0, 32.54, 45.0, 549.0, 1.59)):
        assert sink(ias, tas, bank, mass) == pytest.approx(measured, abs=0.05)


def test_the_ng_has_its_own_polar():
    sink = ASG29_B21_NG.sink
    # Flown on 2026-12-15 with the same flight model, not in the table.
    for ias, measured in ((115.2, 0.669), (135.5, 0.895), (170.1, 1.534)):
        assert sink(ias, ias / 3.6, 0.0, 399.2) == pytest.approx(measured, abs=0.02)
    for ias, measured in ((127.4, 0.688), (162.5, 1.011), (195.8, 1.562)):  # with 200 kg of water
        assert sink(ias, ias / 3.6, 0.0, 599.2) == pytest.approx(measured, abs=0.06)
    # Calm circles at flap 5T (2026-12-16), as sink at sea level.
    for ias, bank, measured in ((90.0, 28.0, 0.651), (89.8, 47.4, 1.063)):
        assert sink(ias, ias / 3.6, bank, 399.2) == pytest.approx(measured, abs=0.03)


def test_te_reads_the_energy_rate_and_ignores_stick_thermals():
    vario = Vario(ASK21_LAMINAR)
    # A speed change trades height for speed: total energy does not see it.
    fly(vario, 40.0, 1.5, tas_of_t=lambda s: 25.0 + 4.0 * math.sin(s / 3.0))
    assert vario.te_ms == pytest.approx(1.5, abs=0.02)


def test_netto_is_the_air_when_the_climb_is_air_minus_sink():
    vario = Vario(ASK21_LAMINAR)
    sink = ASK21_LAMINAR.sink(90.0, 25.0, 40.0, 541.0)
    fly(vario, 40.0, 2.0 - sink, bank_deg=40.0)
    assert vario.te_ms == pytest.approx(2.0 - sink, abs=0.01)
    assert vario.netto_ms == pytest.approx(2.0, abs=0.01)


def test_no_polar_no_netto():
    vario = Vario(None)
    fly(vario, 5.0, -1.0)
    assert not vario.has_netto
    assert vario.netto_ms == pytest.approx(vario.te_ms)


def test_average_is_the_energy_difference_over_the_window():
    vario = Vario(None, average_s=30.0)
    t = fly(vario, 60.0, -1.0)
    fly(vario, 15.0, 3.0, t0=t + DT, z0=1000.0 - 60.0)
    # Half the window at +3, half at -1 (the sixty seconds before).
    assert vario.average_ms == pytest.approx(1.0, abs=0.15)


def test_a_teleport_resets_instead_of_reading_as_lift():
    vario = Vario(ASK21_LAMINAR)
    t = fly(vario, 10.0, -1.0)
    assert vario.update(t + DT, 5000.0, 25.0, 90.0, 0.0, 541.0) is False
    assert not vario.valid
    assert vario.te_ms == 0.0
    fly(vario, 5.0, -1.0, t0=t + 2 * DT, z0=5000.0)
    assert vario.te_ms == pytest.approx(-1.0, abs=0.05)


def test_a_jump_straight_down_is_counted_and_a_gap_is_not():
    vario = Vario(None)
    t = fly(vario, 10.0, -1.0)
    assert vario.update(t + DT, 700.0 - 25.0 ** 2 / (2 * G), 25.0, 90.0, 0.0, 541.0) is False  # 250 m down at once
    assert vario.jumps == 1 and not vario.valid
    t = fly(vario, 5.0, -1.0, t0=t + 2 * DT, z0=700.0)
    assert vario.update(t + 3.0, 660.0, 25.0, 90.0, 0.0, 541.0) is False  # 3 s unsampled, about -1 m/s
    assert vario.jumps == 1 and not vario.valid


def fly_in_gusts(vario, seconds, climb_ms, gust_ms=0.0, wind=(0.0, 0.0, 0.0), turn_dps=0.0, tas_ms=28.0, t0=100.0,
                 z0=1000.0, seed=1):
    """As X-Plane gives it: the wind's datarefs steady, the gusts in the true airspeed alone, the glider's
    velocity what it flies through the air plus the wind. A steady speed, so the height is the climb."""
    draw = random.Random(seed)
    te, t, z = [], t0, z0
    for i in range(int(seconds / DT)):
        t, z = t0 + i * DT, z0 + climb_ms * i * DT
        way = math.radians(turn_dps * i * DT)
        level = math.sqrt(tas_ms ** 2 - climb_ms ** 2)
        air = (level * math.sin(way), climb_ms, -level * math.cos(way))
        vario.update(t, z, tas_ms + draw.gauss(0.0, gust_ms), 95.0, 0.0, 541.0,
                     tuple(a + w for a, w in zip(air, wind)), wind)
        if vario.valid:
            te.append(vario.te_ms)
    return t, z, te


def test_gusts_in_the_airspeed_are_neither_climb_nor_a_jump():
    vario = Vario(ASK21_LAMINAR)
    t, _, te = fly_in_gusts(vario, 120.0, 1.5, gust_ms=3.0)
    assert vario.jumps == 0 and vario.valid
    assert min(te) == pytest.approx(1.5, abs=0.01) and max(te) == pytest.approx(1.5, abs=0.01)
    assert vario.average_ms == pytest.approx(1.5, abs=0.01)
    assert vario.netto_ms == pytest.approx(1.5 + ASK21_LAMINAR.sink(95.0, 28.0, 0.0, 541.0), abs=0.3)
    assert vario.energy_at(t) is not None


def test_circles_in_a_steady_wind_are_no_climb():
    vario = Vario(None)
    _, _, te = fly_in_gusts(vario, 60.0, -1.0, wind=(8.0, 0.0, 3.0), turn_dps=18.0)  # the ground speed swings by 17 m/s
    assert vario.jumps == 0
    assert min(te) == pytest.approx(-1.0, abs=0.01) and max(te) == pytest.approx(-1.0, abs=0.01)


def test_given_another_speed_or_height_is_a_jump_and_another_wind_only_starts_over():
    ground, calm = (0.0, 0.0, -28.0), (0.0, 0.0, 0.0)
    for height, velocity, wind, jumps in ((1000.0, (0.0, 0.0, -45.0), calm, 1), (1300.0, ground, calm, 1),
                                          (1000.0, ground, (12.0, 0.0, 0.0), 0)):
        vario = Vario(None)
        for i in range(20):
            vario.update(100.0 + i * DT, 1000.0, 28.0, 95.0, 0.0, 541.0, ground, calm)
        assert vario.valid
        assert not vario.update(102.0, height, 28.0, 95.0, 0.0, 541.0, velocity, wind)
        assert vario.jumps == jumps and not vario.valid
        for i in range(1, 20):
            vario.update(102.0 + i * DT, height, 28.0, 95.0, 0.0, 541.0, velocity, wind)
        assert vario.jumps == jumps and vario.te_ms == pytest.approx(0.0, abs=1e-6)


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
@pytest.mark.parametrize("which", range(12))
def test_one_reading_that_is_not_a_number_is_ignored(bad, which):
    vario = Vario(ASK21_LAMINAR)
    t, z, _ = fly_in_gusts(vario, 20.0, 1.5)
    way = (0.0, 1.5, -math.sqrt(28.0 ** 2 - 1.5 ** 2))
    sample = [t + DT, z + 0.15, 28.0, 95.0, 0.0, 541.0, *way, 0.0, 0.0, 0.0]
    sample[which] = bad
    netto = vario.netto_ms
    assert vario.update(*sample[:6], tuple(sample[6:9]), tuple(sample[9:])) is False
    assert vario.valid and vario.te_ms == pytest.approx(1.5, abs=0.01)
    assert vario.update(t + 2 * DT, z + 0.3, 28.0, 95.0, 0.0, 541.0, way, (0.0, 0.0, 0.0))
    assert vario.jumps == 0 and vario.te_ms == pytest.approx(1.5, abs=0.01)
    assert vario.netto_ms == pytest.approx(netto, abs=0.01)


def test_readings_that_stay_bad_are_not_shown_for_long():
    vario = Vario(ASK21_LAMINAR)
    t, z, _ = fly_in_gusts(vario, 20.0, 1.5)
    for i in range(1, 15):
        vario.update(t + i * DT, z, float("nan"), 95.0, 0.0, 541.0, (0.0, 0.0, -28.0), (0.0, 0.0, 0.0))
    assert not vario.valid and vario.jumps == 0


def test_a_paused_clock_is_ignored():
    vario = Vario(None)
    t = fly(vario, 5.0, -1.0)
    te = vario.te_ms
    assert vario.update(t, 900.0, 25.0, 90.0, 0.0, 541.0) is False
    assert vario.te_ms == te


def circle_lift(offset_m, az_deg, radius_m, right, seconds=90.0, z=800.0, zi=2000.0, wstar=3.0,
                tau=1.0):
    """Fly a circle whose centre is offset_m from the core towards az_deg's opposite.

    The core is at azimuth az_deg from the circle's centre. Returns the aid after
    being fed the engine's own profile through a vario-like filter.
    """
    east = offset_m * math.sin(math.radians(az_deg))
    north = offset_m * math.cos(math.radians(az_deg))
    we = updraft.environment_sink(z, zi, wstar, 4.5e-6)
    speed, aid = 25.0, CentringAid(lag_s=tau)
    rate = (speed / radius_m) * (1 if right else -1)
    lift = None
    for i in range(int(seconds / DT)):
        t = i * DT
        psi = rate * t  # heading, radians, clockwise from north
        # Turning right the centre is 90 degrees right of the heading.
        side = psi + (-math.pi / 2 if right else math.pi / 2)
        e, n = radius_m * math.sin(side), radius_m * math.cos(side)
        w = updraft.updraft_velocity(math.hypot(e - east, n - north), z, zi, wstar, 1.0, 1.0, we)
        lift = w if lift is None else lift + (1 - math.exp(-DT / tau)) * (w - lift)
        aid.update(t, math.degrees(psi) % 360.0, 40.0 if right else -40.0, lift)
    aid.solve()
    return aid


@pytest.mark.parametrize("right", [True, False])
@pytest.mark.parametrize("az_deg", [0.0, 77.0, 200.0, 310.0])
def test_centring_aid_points_at_the_core(az_deg, right):
    aid = circle_lift(60.0, az_deg, 90.0, right)
    assert aid.valid
    assert aid.turning == (1 if right else -1)
    error = (aid.core_az_deg - az_deg + 180.0) % 360.0 - 180.0
    assert abs(error) < 15.0
    assert aid.amp_ms > 0.3


def test_centring_aid_says_little_when_centred():
    centred = circle_lift(0.0, 0.0, 90.0, True)
    off = circle_lift(60.0, 0.0, 90.0, True)
    assert centred.valid
    assert centred.amp_ms < 0.05
    assert off.amp_ms > 10 * centred.amp_ms


def test_centring_aid_needs_a_whole_turn_and_a_turn():
    aid = CentringAid()
    for i in range(100):  # ten seconds of a 25-second turn
        aid.update(i * DT, (14.4 * i * DT) % 360.0, 40.0, 1.0)
    aid.solve()
    assert aid.turning == 1
    assert not aid.valid
    level = CentringAid()
    for i in range(600):
        level.update(i * DT, 90.0, 2.0, 1.0)
    level.solve()
    assert level.turning == 0
    assert not level.valid


class Flight:
    """Total energy as a height, flown in stretches of a given climb, circling or straight."""

    def __init__(self, t=0.0, energy=1000.0):
        self.t, self.energy = t, energy
        self.thermal = ThermalAverage()

    def fly(self, seconds, climb_ms, circling):
        for _ in range(round(seconds / DT)):
            self.t += DT
            self.energy += climb_ms * DT
            self.thermal.update(self.t, self.energy, 1 if circling else 0)
        return self.thermal


def test_the_thermal_average_is_the_climb_since_circling_began():
    flight = Flight()
    flight.fly(30.0, -1.0, False)  # the glide in: not counted
    thermal = flight.fly(5.0, 2.0, True)
    assert not thermal.valid  # too early to say
    thermal = flight.fly(55.0, 2.0, True)
    assert thermal.valid and thermal.active
    assert thermal.average_ms == pytest.approx(2.0, abs=0.01)
    assert thermal.gain_m == pytest.approx(120.0, abs=0.5)
    assert thermal.seconds == pytest.approx(60.0, abs=0.2)


def test_a_few_straight_seconds_to_move_the_circle_stay_in_the_thermal():
    flight = Flight()
    flight.fly(60.0, 2.0, True)
    flight.fly(10.0, -1.0, False)  # straightened to move the circle
    thermal = flight.fly(30.0, 2.0, True)
    assert thermal.active
    assert thermal.average_ms == pytest.approx((120.0 - 10.0 + 60.0) / 100.0, abs=0.01)


def test_leaving_keeps_the_last_average_until_the_next_thermal_has_one():
    flight = Flight()
    flight.fly(60.0, 2.0, True)
    thermal = flight.fly(60.0, -1.0, False)  # the glide out
    assert not thermal.active and thermal.valid
    assert thermal.average_ms == pytest.approx(2.0, abs=0.01)  # as at the last circle
    thermal = flight.fly(5.0, 1.0, True)  # the next thermal: nothing yet
    assert thermal.active and not thermal.valid
    thermal = flight.fly(25.0, 1.0, True)
    assert thermal.valid and thermal.average_ms == pytest.approx(1.0, abs=0.01)


def test_the_recent_climb_counts_the_last_four_thermals_left():
    flight = Flight()
    flight.fly(60.0, 2.0, True)
    thermal = flight.fly(5.0, 1.0, True)
    assert thermal.recent_ms is None and thermal.recent_n == 0  # the one being circled does not count
    for climb, seconds in ((1.0, 100.0), (3.0, 50.0), (2.0, 40.0), (0.5, 80.0), (4.0, 30.0)):
        flight.fly(seconds, climb, True)
        thermal = flight.fly(30.0, -1.0, False)  # left: straight for longer than LEAVE_S
    assert not thermal.active and thermal.recent_n == 4
    # The last four: their gain over their time, each measured from its first circle to its last.
    kept = [(3.0, 50.0), (2.0, 40.0), (0.5, 80.0), (4.0, 30.0)]
    assert thermal.recent_ms == pytest.approx(sum(c * s for c, s in kept) / sum(s for _, s in kept), abs=0.01)


def test_a_new_thermal_after_a_long_straight_while_circling_ends_the_last():
    thermal = ThermalAverage()
    for i in range(1, 401):
        thermal.update(i * DT, 1000.0 + 2.0 * i * DT, 1)
    thermal.update(70.0, 1080.0, 1)  # 30 s later, circling again: another thermal
    assert thermal.recent_n == 1 and thermal.recent_ms == pytest.approx(2.0, abs=0.01)


def test_a_thermal_too_short_to_show_is_not_counted():
    flight = Flight()
    flight.fly(5.0, 2.0, True)
    thermal = flight.fly(30.0, -1.0, False)
    assert thermal.recent_n == 0 and thermal.recent_ms is None
    thermal.reset()
    assert thermal.recent_ms is None


def test_turning_the_other_way_is_the_same_thermal():
    thermal = ThermalAverage()
    for i in range(1, 301):
        thermal.update(i * DT, 1000.0 + 1.5 * i * DT, 1 if i < 150 else -1)
    assert thermal.average_ms == pytest.approx(1.5, abs=0.01)
    assert thermal.seconds == pytest.approx(29.9, abs=0.01)


def test_height_to_top_matches_where_the_engine_stops_the_mean_updraft():
    assert height_to_top(2000.0, 1000.0) == pytest.approx(2000.0 / 1.1 - 1000.0)
    assert updraft.mean_updraft(1.0 / 1.1, 3.0) == pytest.approx(0.0, abs=0.01)
    assert height_to_top(2000.0, 1900.0) < 0.0
    assert height_to_top(2000.0, 1000.0, 0.75) == pytest.approx(500.0)


def test_energy_at_only_while_the_vario_is_sampled():
    vario = Vario()
    assert vario.energy_at(10.0) is None
    vario.update(10.0, 1000.0, 25.0, 90.0, 0.0, 600.0)
    vario.update(10.1, 1000.1, 25.0, 90.0, 0.0, 600.0)
    assert vario.energy_at(10.1) == pytest.approx(1000.1 + 25.0 ** 2 / (2.0 * 9.80665), abs=0.01)
    assert vario.energy_at(12.0) is None  # not sampled since: the plugin off, or not a glider
