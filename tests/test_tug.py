"""Our tug pilot (engine/tug.py): a whole tow flown offline, every route, calm and windy."""

import math

import pytest

from xp_gliding.engine import tug as T


def fly(route="straight", wind=(0.0, 0.0), release_after_s=10.0, release_m=600.0, heading=13.0,
        glider_flies=True, never_release=False, seconds=1500.0, dt=1 / 60):
    """A tow with a stand-in glider: on the runway until the tug passes 20 m/s, then flying 1.5 m
    over it; released release_after_s after the release height. Returns (pilot, trace, events)."""
    p = T.TugPilot(route, (0.0, 0.0, 101.5), (heading, 11.0, 0.0), 100.0, tow_kmh=110.0, release_m=release_m)
    inp = T.TugInputs()
    inp.wind_e, inp.wind_n = wind
    inp.ground_u = 100.0
    trace, events = [], []
    t = 0.0
    top_at = None
    while t < seconds:
        t += dt
        inp.started = t > 2.0
        inp.taut = p.phase == T.SLACK and p.t_phase > 3.0
        if glider_flies and p.phase in (T.ROLL, T.TOWING) and (p.speed > 20.0 or p.flying):
            inp.glider_agl_m = max(1.5, p.height_m - 3.0)
        if T.RELEASE_HEIGHT in events and top_at is None:
            top_at = t
        if not never_release and top_at is not None and t - top_at > release_after_s:
            inp.released = True
        if T.TUG_RELEASES in events:
            inp.released = True
        for ev in p.step(dt, inp):
            events.append(ev)
        trace.append((t, p.phase, p.e, p.n, p.u, p.psi, p.theta, p.phi, p.speed, p.vz))
        if p.phase == T.PARKED:
            break
    return p, trace, events


def test_tow_speed_follows_the_glider():
    assert T.tow_speed_kmh(80.0) == pytest.approx(116.0)
    assert T.tow_speed_kmh(40.0) == 100.0
    assert T.tow_speed_kmh(120.0) == 140.0
    assert T.tow_speed_kmh(None) == T.DEFAULT_TOW_KMH
    assert T.tow_speed_kmh(float("nan")) == T.DEFAULT_TOW_KMH


def test_unknown_route():
    with pytest.raises(ValueError):
        T.TugPilot("loop the loop", (0, 0, 0), (0, 0, 0), 0.0)


def test_waits_for_the_brake():
    p = T.TugPilot("straight", (5.0, 7.0, 101.5), (13.0, 11.0, 0.0), 100.0)
    inp = T.TugInputs()
    for _ in range(600):
        p.step(1 / 60, inp)
    assert p.phase == T.WAITING and (p.e, p.n, p.u) == (5.0, 7.0, 101.5)


@pytest.mark.parametrize("route", T.ROUTE_NAMES)
@pytest.mark.parametrize("wind", [(0.0, 0.0), (6.0, -3.0)])
def test_a_whole_tow(route, wind):
    p, trace, events = fly(route, wind)
    assert p.phase == T.PARKED, T.PHASE_NAMES[p.phase]
    assert events == [T.RELEASE_HEIGHT, T.LANDED]
    for row in trace:
        assert all(math.isfinite(x) for x in row)
    phases = [row[1] for row in trace]
    # The tug lifts off after the glider and only once flying fast enough.
    first_air = phases.index(T.TOWING)
    assert trace[first_air][8] >= T.LIFTOFF_SHARE * 110.0 / 3.6 * 0.99
    # It climbs gently and never above the release height on the tow.
    towing = [row for row in trace if row[1] == T.TOWING]
    assert max(row[9] for row in towing) <= T.CLIMB_MS + 1e-6
    assert max(row[4] for row in towing) <= 101.5 + 600.0 + 1.0
    # Its bank stays within a tug pilot's, and it stays clear of the ground in the air.
    assert max(abs(row[7]) for row in trace) <= T.DEPART_BANK_DEG + 0.5
    for row in trace:
        if row[1] in (T.TOWING, T.DEPART, T.RETURN):
            assert row[4] >= 101.5 - 0.01
    # It lands on its runway, near where it touches down, heading along it.
    along, right = p.runway_coords(p.e, p.n)
    assert -200.0 < along < 1500.0 and abs(right) < 60.0
    assert abs(T.wrap180(p.psi - 13.0)) < 15.0
    assert p.u == pytest.approx(101.5)


def test_no_turn_low_down():
    p, trace, _ = fly("left_circuit")
    for row in trace:
        if row[1] == T.TOWING and row[4] - 101.5 < T.ROUTE_MIN_M - 1.0:
            assert abs(row[7]) < 3.0  # wings level below the routes' height


def test_circuit_stays_over_the_field():
    p, trace, _ = fly("left_circuit", wind=(8.0, 0.0), release_after_s=200.0)
    pts = [p.runway_coords(row[2], row[3]) for row in trace if row[1] == T.TOWING and row[4] > 300.0]
    assert pts
    assert max(a for a, _ in pts) < 3200.0 and min(a for a, _ in pts) > -2300.0
    assert max(r for _, r in pts) < 600.0 and min(r for _, r in pts) > -2300.0
    assert min(r for _, r in pts) < -1000.0  # it did go left


def test_right_and_left_turn_their_way():
    pl, tl, _ = fly("out_left", release_after_s=60.0)
    pr, tr, _ = fly("out_right", release_after_s=60.0)
    left_end = [pl.runway_coords(r[2], r[3]) for r in tl if r[1] == T.TOWING][-1]
    right_end = [pr.runway_coords(r[2], r[3]) for r in tr if r[1] == T.TOWING][-1]
    assert left_end[1] < -500.0 and right_end[1] > 500.0


def test_lifts_off_at_its_own_speed_with_the_glider_still_down():
    p, trace, _ = fly(glider_flies=False, seconds=60.0)
    lift = next(row for row in trace if row[1] == T.TOWING)
    assert lift[8] < 110.0 / 3.6  # at its lift-off speed, not waiting at tow speed


def test_rocks_then_releases_the_glider():
    p, trace, events = fly(never_release=True)
    assert events[:3] == [T.RELEASE_HEIGHT, T.ROCKING, T.TUG_RELEASES]
    top = next(k for k, row in enumerate(trace) if row[1] == T.TOWING and row[4] >= 701.4)
    rocking = [row[7] for row in trace[top:] if row[1] == T.TOWING]
    assert max(rocking) > 8.0 and min(rocking) < -8.0
    assert p.phase == T.PARKED


def test_abandoned_take_off_stops_on_the_runway():
    p = T.TugPilot("straight", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0)
    inp = T.TugInputs()
    inp.started = True
    inp.taut = True
    for _ in range(400):
        p.step(1 / 60, inp)
    assert p.phase == T.ROLL and p.speed > 3.0
    inp.released = True
    for _ in range(600):
        p.step(1 / 60, inp)
    assert p.phase == T.PARKED and p.speed == 0.0


def test_terrain_rising_under_the_tug():
    # Raise the ground under it high in the climb: held HARD_CLEAR_M over it at once, it climbs back
    # to MIN_CLEAR_M.
    p2 = T.TugPilot("straight", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0)
    inp = T.TugInputs()
    inp.started = inp.taut = True
    inp.glider_agl_m = 5.0
    inp.ground_u = 100.0
    for _ in range(60 * 120):
        p2.step(1 / 60, inp)
    assert p2.height_m > 150.0
    inp.ground_u = p2.u + 50.0
    p2.step(1 / 60, inp)
    assert p2.u - p2.gear_m - inp.ground_u >= T.HARD_CLEAR_M - 1e-6
    for _ in range(60 * 30):
        p2.step(1 / 60, inp)
        assert p2.u - p2.gear_m - inp.ground_u >= T.HARD_CLEAR_M - 1e-6
    assert p2.u - p2.gear_m - inp.ground_u >= T.MIN_CLEAR_M - 0.5


def test_taildragger_raises_its_tail():
    p = T.TugPilot("straight", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0)
    inp = T.TugInputs()
    inp.started = inp.taut = True
    for _ in range(60 * 20):
        p.step(1 / 60, inp)
    assert p.phase == T.ROLL and p.speed > T.TAIL_UP_MS and abs(p.theta) < 0.5


def test_stays_low_while_the_glider_is_on_the_runway():
    """Lifting off before the glider, the tug holds a few metres up until the glider flies:
    in X-Plane it climbed to 46 m with the glider still rolling (2026-12-03)."""
    p, trace, _ = fly(glider_flies=False, seconds=90.0)
    towing = [row for row in trace if row[1] == T.TOWING]
    assert towing and max(row[4] for row in towing) - 101.5 <= T.GROUND_HOLD_M + 0.5


@pytest.mark.parametrize("route", ["left_circuit", "right_circuit"])
def test_lands_soon_after_a_release_over_the_field(route):
    p, trace, _ = fly(route, release_m=400.0)
    released = next(row[0] for row in trace if row[1] == T.DEPART)
    assert p.phase == T.PARKED and trace[-1][0] - released < 300.0
    downwind = [p.runway_coords(row[2], row[3])[1] for row in trace if row[1] == T.RETURN]
    side = 1.0 if route == "right_circuit" else -1.0
    assert side * sum(downwind) / len(downwind) > 300.0  # its circuit on the side it flew


@pytest.mark.parametrize("route,side", [("left_circuit", -1.0), ("right_circuit", 1.0)])
def test_leaves_the_runway_after_landing(route, side):
    """Parked on the centreline, the tug sat where the glider lands (seen 2026-12-03): it now
    leaves the runway to the side of its circuit and parks beside it, parallel to it."""
    p, trace, events = fly(route, release_m=400.0)
    assert p.phase == T.PARKED and events == [T.RELEASE_HEIGHT, T.LANDED]
    assert T.CLEARING in [row[1] for row in trace]
    along, right = p.runway_coords(p.e, p.n)
    assert side * right >= T.CLEAR_M and side * right < T.CLEAR_M + 25.0
    assert abs(T.wrap180(p.psi - p.runway_psi)) < 3.0


def test_an_abandoned_take_off_does_not_leave_the_runway():
    p = T.TugPilot("straight", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0)
    inp = T.TugInputs()
    inp.started = inp.taut = True
    for _ in range(400):
        p.step(1 / 60, inp)
    inp.released = True
    for _ in range(600):
        p.step(1 / 60, inp)
    assert p.phase == T.PARKED and abs(p.runway_coords(p.e, p.n)[1]) < 1.0


def test_back_over_high_ground_it_still_comes_down_to_land():
    """Over a hill higher than its circuit, the tug circled for good, held above the hill (Gemini's
    audit of 2.6)."""
    p = T.TugPilot("right_circuit", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0, tow_kmh=110.0, release_m=600.0)
    inp = T.TugInputs()
    inp.ground_u = 100.0
    inp.started = True
    p.phase, p.u, p.speed, p.max_agl = T.RETURN, 101.5 + 400.0, 30.0, 400.0
    p.e, p.n = 700.0, 300.0
    p.final_points = p._circuit()
    inp.ground_u = 250.0  # the hill: 150 m above the field
    for _ in range(int(600 / (1 / 60))):
        p.step(1 / 60, inp)
        if p.phase != T.RETURN:
            break
    assert p.phase == T.FINAL


def test_well_past_the_runway_on_final_it_goes_round_again():
    p = T.TugPilot("straight", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0, tow_kmh=110.0)
    inp = T.TugInputs()
    inp.ground_u = 100.0
    p.phase, p.u, p.speed, p.max_agl = T.FINAL, 101.5 + 200.0, 30.0, 400.0
    p.e, p.n = 0.0, 2500.0
    u = p.u
    p.step(1 / 60, inp)
    assert p.phase == T.RETURN and p.u > u - 1.0  # not put on the ground


def test_its_velocity_is_how_it_flies():
    p = T.TugPilot("straight", (0.0, 0.0, 101.5), (90.0, 11.0, 0.0), 100.0)
    inp = T.TugInputs()
    inp.wind_e, inp.wind_n = -5.0, 2.0
    p.speed = 10.0
    ve, vn, vu = p.velocity(inp)
    assert (ve, vn, vu) == (pytest.approx(10.0), pytest.approx(0.0, abs=1e-9), 0.0)  # on the ground: no wind
    p.phase, p.speed, p.vz = T.TOWING, 32.0, 2.5
    ve, vn, vu = p.velocity(inp)
    assert (ve, vn, vu) == (pytest.approx(27.0), pytest.approx(2.0), 2.5)


def test_a_frame_without_numbers_leaves_the_tug_where_it_is():
    p, _, _ = fly(seconds=60.0)
    inp = T.TugInputs()
    inp.ground_u = 100.0
    inp.started = True
    inp.wind_e = float("nan")
    where = (p.e, p.n, p.u, p.psi)
    assert p.step(1 / 60, inp) == () and (p.e, p.n, p.u, p.psi) == where


def fly_over(ground, release_at_m=None, route="left_circuit", release_m=400.0, seconds=900.0, dt=1 / 60):
    """A tow over ground_u = ground(along, right). Returns (pilot, trace of (t, phase, agl, du))."""
    p = T.TugPilot(route, (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0, tow_kmh=110.0, release_m=release_m)
    inp = T.TugInputs()
    t, top_at, events, trace = 0.0, None, [], []
    while t < seconds:
        t += dt
        inp.ground_u = ground(*p.runway_coords(p.e, p.n))
        inp.started = t > 2.0
        inp.taut = p.phase == T.SLACK and p.t_phase > 3.0
        if p.phase in (T.ROLL, T.TOWING) and (p.speed > 20.0 or p.flying):
            inp.glider_agl_m = max(1.5, p.height_m - 3.0)
        if release_at_m is not None and p.phase == T.TOWING and p.u - p.gear_m - inp.ground_u >= release_at_m:
            inp.released = True
        if T.RELEASE_HEIGHT in events and top_at is None:
            top_at = t
        if top_at is not None and t - top_at > 10.0:
            inp.released = True
        u = p.u
        events += p.step(dt, inp)
        trace.append((t, p.phase, p.u - p.gear_m - inp.ground_u, p.u - u))
        if p.phase == T.PARKED:
            break
    return p, trace


@pytest.mark.parametrize("release_at_m", [5.0, 15.0])
def test_released_low_it_climbs_before_turning_and_flies_its_circuit_up(release_at_m):
    """Released at 5 m, the tug turned away at 30 degrees of bank 6 m over the ground and flew its
    whole circuit there, never allowed to climb on the way back (Gemini's audit of 2.6.1)."""
    p, trace = fly_over(lambda along, right: 100.0, release_at_m=release_at_m)
    assert p.phase == T.PARKED
    depart = [row for row in trace if row[1] == T.DEPART]
    assert min(row[2] for row in depart) >= release_at_m - 0.5
    assert max(row[2] for row in trace if row[1] == T.RETURN) >= T.CIRCUIT_M - 1.0
    in_air = [row[3] for row in trace if row[1] in (T.TOWING, T.DEPART, T.RETURN, T.FINAL)]
    assert max(abs(du) for du in in_air) < 0.2  # no jumps


def test_low_down_it_does_not_bank_hard():
    p = T.TugPilot("left_circuit", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0, tow_kmh=110.0)
    inp = T.TugInputs()
    inp.ground_u = 100.0
    p.phase, p.u, p.speed, p.max_agl = T.TOWING, 101.5 + 8.0, 31.0, 8.0
    inp.released = True
    for _ in range(60 * 10):
        p.step(1 / 60, inp)
        if p.height_m < T.ROUTE_MIN_M - 1.0:
            assert abs(p.phi) < 1.0


@pytest.mark.parametrize("slope", [-0.015, -0.02, -0.03])
def test_lands_on_a_runway_sloping_down(slope):
    """Held at the height of the touchdown point, the tug floated over a runway sloping down, went
    round and round and never landed (Gemini's audit of 2.6.1)."""
    p, trace = fly_over(lambda along, right: 100.0 + slope * along)
    assert p.phase == T.PARKED
    assert T.RETURN not in [row[1] for row in trace if row[0] > next(r[0] for r in trace if r[1] == T.FINAL)]


def test_going_round_again_low_it_does_not_jump():
    """From final 15 m over the ground, its floor put it 45 m up in one frame (Gemini)."""
    p = T.TugPilot("straight", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0, tow_kmh=110.0)
    inp = T.TugInputs()
    inp.ground_u = 100.0
    p.phase, p.u, p.speed, p.max_agl = T.FINAL, 101.5 + 15.0, 25.0, 300.0
    p.e, p.n = 0.0, 2500.0
    us = [p.u]
    for _ in range(60 * 60):
        p.step(1 / 60, inp)
        us.append(p.u)
    assert p.phase in (T.RETURN, T.FINAL)
    assert max(abs(b - a) for a, b in zip(us, us[1:])) < 0.2
    assert max(us) - 101.5 > 100.0  # and climbs back to its circuit


def test_over_a_steep_slope_it_climbs_without_jumping():
    """Ground rising faster than the tug climbs: it climbs as fast as it can, and is held at
    HARD_CLEAR_M only once that is not enough, not put MIN_CLEAR_M up at once."""
    hill = lambda along, right: 100.0 + max(0.0, along - 3000.0) * 0.12
    p, trace = fly_over(hill, route="straight", release_m=300.0, seconds=200.0)
    flying = [row for row in trace if row[1] == T.TOWING and row[0] > 60.0]
    assert min(row[2] for row in flying) >= T.HARD_CLEAR_M - 1e-6
    climbs = [row[3] for row in flying]
    assert max(climbs) * 60.0 < 0.12 * 33.0 + 0.5  # never faster than the slope itself


@pytest.mark.parametrize("wind_right", [-4.0, 4.0])
def test_released_just_off_the_ground_in_a_cross_wind_it_still_climbs_before_turning(wind_right):
    """Levelling its wings after the take-off, in a wind from the left, it turns left a little: taken
    for its turn away begun, it banked 30 degrees 3 m up (Gemini's audit before 3.0)."""
    p = T.TugPilot("left_circuit", (0.0, 0.0, 101.5), (0.0, 11.0, 0.0), 100.0, tow_kmh=110.0, release_m=400.0)
    inp = T.TugInputs()
    inp.ground_u, inp.wind_e = 100.0, wind_right
    t, turned_at = 0.0, None
    while t < 200.0 and turned_at is None:
        t += 1 / 60
        inp.started = t > 2.0
        inp.taut = p.phase == T.SLACK and p.t_phase > 3.0
        if p.phase in (T.ROLL, T.TOWING) and p.speed > 20.0:
            inp.glider_agl_m = 1.5
        inp.released = inp.released or p.phase == T.TOWING and p.height_m >= 3.0
        p.step(1 / 60, inp)
        if p.phase == T.DEPART and p.height_m < T.ROUTE_MIN_M:
            assert abs(p.phi) < 10.0 and p.vz > 0.0
        if p.phase == T.DEPART and abs(p.phi) > 15.0:
            turned_at = p.height_m
    assert turned_at is not None and turned_at >= T.ROUTE_MIN_M - 1.0
