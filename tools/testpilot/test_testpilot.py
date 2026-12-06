"""The test pilot's control laws flying the offline glider model.

The controller runs at 10 Hz on values one sample old, like the web API's
WebSocket pushes, while the model integrates at 200 Hz.
"""

import math
import statistics

from control import Circle, Gains, HeadingHold, LineHold, OrbitHold, SpeedHold, wrap180
from glider_model import GliderModel
import pilot

DT_MODEL = 0.005
DT_CTRL = 0.1


def fly(target_kmh, seconds, model=None, gains=None, disturb=None, guidance=None):
    """Trace rows: t, IAS, bank, pitch yoke, roll yoke, vs, track, east, north."""
    m = model or GliderModel()
    ctrl = SpeedHold(target_kmh, m.theta_deg(), gains, start_kmh=m.ias_kmh())
    trace = []

    def sample():
        return (m.ias_kmh(), m.theta_deg(), m.q_dps(), m.phi_deg(), m.p_dps(),
                m.track_deg(), m.east, m.north)

    stale = sample()
    steps_per_ctrl = round(DT_CTRL / DT_MODEL)
    for k in range(round(seconds / DT_CTRL)):
        if guidance:
            ctrl.phi_cmd = guidance.bank(*stale[5:])
        pitch, roll, _ = ctrl.step(DT_CTRL, *stale[:5])
        m.yoke_pitch, m.yoke_roll = pitch, roll
        stale = sample()
        for _ in range(steps_per_ctrl):
            if disturb:
                disturb(m, k * DT_CTRL)
            m.step(DT_MODEL)
        trace.append((k * DT_CTRL, m.ias_kmh(), m.phi_deg(), pitch, roll, m.vs_ms(),
                      m.track_deg(), m.east, m.north))
    return trace


def window(trace, t0, t1, col):
    return [row[col] for row in trace if t0 <= row[0] < t1]


def test_model_is_trimmed_and_glides_like_an_ask21():
    m = GliderModel()
    for _ in range(round(20 / DT_MODEL)):
        m.step(DT_MODEL)
    assert abs(m.ias_kmh() - 85.0) < 0.5
    glide = m.v * math.cos(m.gamma) / -m.vs_ms()
    assert 28 < glide < 34


def test_holds_90_kmh_from_trim():
    trace = fly(90.0, 90.0)
    ias = window(trace, 50, 90, 1)
    assert abs(statistics.fmean(ias) - 90.0) < 0.5
    assert max(abs(v - 90.0) for v in ias) < 1.5
    assert max(abs(v) for v in window(trace, 0, 90, 2)) < 1.0


def test_reaches_120_and_70_kmh():
    for target in (120.0, 70.0):
        ias = window(fly(target, 120.0), 80, 120, 1)
        assert abs(statistics.fmean(ias) - target) < 0.5, target
        assert statistics.pstdev(ias) < 0.5, target


def test_levels_the_wings():
    m = GliderModel()
    m.phi = math.radians(15.0)
    trace = fly(85.0, 30.0, model=m)
    assert max(abs(v) for v in window(trace, 15, 30, 2)) < 0.5


def test_rejects_a_gust():
    def gust(m, t):
        if 40.0 <= t < 41.0:
            m.q += math.radians(4.0) * DT_MODEL  # sharp nose-up pitch disturbance

    ias = window(fly(90.0, 120.0, disturb=gust), 90, 120, 1)
    assert abs(statistics.fmean(ias) - 90.0) < 0.5


def test_yoke_stays_inside_limits():
    g = Gains()
    trace = fly(140.0, 60.0, gains=g)
    assert max(abs(row[3]) for row in trace) <= g.pitch_limit
    assert max(abs(row[4]) for row in trace) <= g.roll_limit


def test_turns_to_a_heading_and_holds_it():
    trace = fly(90.0, 90.0, guidance=HeadingHold(120.0))
    assert max(abs(v) for v in window(trace, 0, 90, 2)) < 25.0
    assert max(abs(wrap180(v - 120.0)) for v in window(trace, 50, 90, 6)) < 1.0


def test_follows_a_line_in_a_crosswind():
    m = GliderModel()
    m.wind_en = (0.0, -8.0)  # 8 m/s from the north, across an eastbound line
    line = LineHold((0.0, 300.0), (5000.0, 300.0))
    trace = fly(90.0, 150.0, model=m, guidance=line)
    cross = [line.along_cross(e, n)[1] for e, n in zip(window(trace, 90, 150, 7),
                                                        window(trace, 90, 150, 8))]
    assert max(abs(c) for c in cross) < 15.0


def test_circles_at_a_steady_bank_and_speed():
    trace = fly(90.0, 120.0, guidance=Circle(-35.0))
    bank = window(trace, 60, 120, 2)
    assert abs(statistics.fmean(bank) + 35.0) < 1.0
    assert abs(statistics.fmean(window(trace, 60, 120, 1)) - 90.0) < 1.0


def test_orbits_a_point_at_the_set_radius():
    # Start 300 m south of the centre, flying north: the orbit has to be found first.
    m = GliderModel()
    centre = (m.east - 80.0, m.north + 300.0)
    orbit = OrbitHold(centre, 60.0, 80.0 / 3.6, direction=-1)
    trace = fly(80.0, 150.0, model=m, guidance=orbit)
    d = [orbit.distance(e, n) for e, n in zip(window(trace, 90, 150, 7),
                                              window(trace, 90, 150, 8))]
    assert abs(statistics.fmean(d) - 60.0) < 5.0
    assert max(d) - min(d) < 15.0
    assert statistics.fmean(window(trace, 90, 150, 2)) < -30.0  # turning left


class FakeApi:
    def __init__(self):
        self.auto = 1

    def set(self, name, value):
        assert name == pilot.LOGGER_AUTO
        self.auto = value

    def get(self, name):
        return 0


def test_a_mission_gives_the_logger_back(monkeypatch):
    registered = []
    monkeypatch.setattr(pilot.atexit, "register", lambda f, *args: registered.append((f, args)))
    monkeypatch.setattr(pilot.atexit, "unregister", lambda f: None)
    api = FakeApi()
    pilot.take_over_logger(api)
    assert api.auto == 0
    for f, args in registered:
        f(*args)
    assert api.auto == 1


def test_the_tow_check_passes_a_circle_round_the_tugs_thermal_only():
    """check_xpsky_tow passed a tug parked near a thermal (ChatGPT's review, 2026-12-05): now the
    tug has to go round the thermal it flies to, flying, within `CIRCLING_M`."""
    from check_xpsky_tow import Sweep

    def circle(target, flying=True, radius=350.0):
        sweep = Sweep()
        sweep.place({"a": (0.0, 0.0), "b": (400.0, 0.0)}, 0.0)  # b as near on part of it
        sweep.lose(0)
        sweep.aim(target, 0)
        for k in range(80):
            a = math.radians(5.0 * k)
            r = radius(k) if callable(radius) else radius
            sweep.add(r * math.sin(a), r * math.cos(a), flying)
        return sweep

    sweep = circle("a")
    assert sweep.best >= 360.0 and sweep.which == "a"
    assert circle("b").best < 360.0  # round a, flying to b
    assert circle(None).best == 0.0  # flying to none
    assert circle("a", flying=False).best == 0.0  # on the ground
    assert circle("a", radius=lambda k: 350.0 if k % 20 else 1500.0).best < 100.0  # out of reach now and then
    past = Sweep()
    past.place({"a": (0.0, 0.0)}, 0.0)
    past.lose(0)
    past.aim("a", 0)
    for k in range(200):
        past.add(-2000.0 + 20.0 * k, 100.0, True)
    assert past.best < 180.0  # a straight line by it


def test_the_tow_check_starts_again_round_a_new_thermal():
    """Degrees round two thermals never add up (ChatGPT, 2026-12-05): half round a, then half round
    b once the tug takes it, is half a circle."""
    from check_xpsky_tow import Sweep
    sweep = Sweep()
    sweep.place({"a": (0.0, 0.0), "b": (0.0, 0.0)}, 0.0)  # the same place: only the target tells
    sweep.lose(0)
    sweep.aim("a", 0)
    for k in range(80):
        if k == 40:
            sweep.lose(1)
            sweep.aim("b", 1)
        a = math.radians(5.0 * k)
        sweep.add(350.0 * math.sin(a), 350.0 * math.cos(a), True)
    assert 180.0 <= sweep.best < 200.0 and sweep.targets == ["a", "b"]


def test_the_tow_check_follows_a_thermal_born_later_as_it_drifts():
    """Asked once before the tow, a thermal of a later cloud map was never one the check knew, and
    in a wind the circle was measured round where a thermal had been (ChatGPT's review of 3675a6a,
    2026-12-05). Asked again every 10 s, each moving on between asks as it moved since the last."""
    from check_xpsky_tow import REFRESH_S, Sweep
    drift = 5.0  # m/s east, 10 kt

    def fly(asks):
        sweep = Sweep()
        sweep.place({"old": (-5000.0, 0.0)}, 0.0)
        sweep.lose(1)
        t, asked = 0.0, -REFRESH_S
        while t < 250.0:  # there at 150 s, as the tug reaches a cloud 2-4 km off
            if asks and t >= asked + REFRESH_S:  # the second map's thermal, drifting
                asked = t
                sweep.place({"new": (drift * t, 2000.0)}, t)
                sweep.aim("new", 1)
            elif not asks and t == 0.0:
                sweep.place({"new": (0.0, 2000.0)}, t)  # seen once, where it was
                sweep.aim("new", 1)
            a = math.radians(4.5 * t)  # a circle in 80 s round the drifting thermal
            sweep.add(drift * t + 350.0 * math.sin(a), 2000.0 + 350.0 * math.cos(a), t >= 150.0, t)
            t += 0.5
        return sweep

    sweep = fly(asks=True)
    assert sweep.which == "new" and sweep.best >= 360.0
    assert sweep.first == {"old"} and set(sweep.places) == {"old", "new"}
    assert fly(asks=False).best < 360.0  # 750 m from where it was seen before the tow


def test_the_tow_check_counts_nothing_once_the_tug_takes_another_until_told_which():
    """Asked every 10 s alone, the check went on round the thermal the tug had left and passed
    335 degrees as 360 (ChatGPT's review of 09e4d53, 2026-12-06). The tug's count of changes,
    read every frame, stops the circle at once; an answer of an older count is not taken."""
    from check_xpsky_tow import Sweep
    sweep = Sweep()
    sweep.place({"a": (0.0, 0.0), "b": (300.0, 0.0)}, 0.0)
    sweep.lose(0)
    assert sweep.aim("a", 0)
    assert not sweep.aim("a", 0)  # the same answer again is no news
    for k in range(88):  # 5 degrees a step: 335 round a, then 10 s more round where a is
        if k == 68:
            sweep.lose(1)  # the tug took b: the counter moved
            assert not sweep.aim("a", 0)  # an ask written before it
        a = math.radians(5.0 * k)
        sweep.add(350.0 * math.sin(a), 350.0 * math.cos(a), True)
    assert 330.0 <= sweep.best < 360.0 and sweep.target is None
    assert sweep.aim("b", 1) and sweep.target == "b" and sweep.targets == ["a", "b"]


def test_the_tow_check_starts_again_round_a_thermal_left_and_taken_again_between_asks():
    """A, then B, then A again between two asks: the same key on both, but the count of changes
    tells, and the circle starts again (ChatGPT's review of 09e4d53, 2026-12-06)."""
    from check_xpsky_tow import Sweep
    sweep = Sweep()
    sweep.place({"a": (0.0, 0.0)}, 0.0)
    sweep.lose(0)
    sweep.aim("a", 0)
    for k in range(108):  # 270 then 270 again round a
        if k == 54:
            sweep.lose(2)
            sweep.aim("a", 2)
        a = math.radians(5.0 * k)
        sweep.add(350.0 * math.sin(a), 350.0 * math.cos(a), True)
    assert sweep.best < 300.0 and sweep.targets == ["a", "a"]


def test_the_tow_check_passes_only_round_a_thermal_of_xplanes_cloud_map():
    """Round a thermal X-Plane's cloud map did not fire said nothing of X-Plane's sky, yet passed
    (ChatGPT's review of 09e4d53, 2026-12-06)."""
    from check_xpsky_tow import Sweep, verdict
    sweep = Sweep()
    sweep.place({"a": (0.0, 0.0)}, 0.0)
    sweep.lose(0)
    sweep.aim("a", 0)
    for k in range(80):
        a = math.radians(5.0 * k)
        sweep.add(350.0 * math.sin(a), 350.0 * math.cos(a), True)
    assert verdict(True, sweep, 360.0, {"a"}) == (True, "")
    ok, why = verdict(True, sweep, 360.0, {"b"})
    assert not ok and "not of X-Plane's cloud map" in why
    assert verdict(False, sweep, 360.0, {"a"}) == (False, "never flew")
    assert not verdict(True, sweep, 400.0, {"a"})[0]
