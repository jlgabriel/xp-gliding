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


def test_the_tow_check_passes_a_circle_round_one_thermal_only():
    """check_xpsky_tow passed a tug parked near a thermal (ChatGPT's review, 2026-12-05): now the
    tug has to go round one thermal, flying, within `CIRCLING_M`."""
    from check_xpsky_tow import Sweep
    circle = Sweep([(0.0, 0.0), (400.0, 0.0)])  # a second thermal 400 m off, as near on part of it
    for k in range(80):
        a = math.radians(5.0 * k)
        circle.add(350.0 * math.sin(a), 350.0 * math.cos(a), True)
    assert circle.best >= 360.0 and circle.which == 0
    past = Sweep([(0.0, 0.0)])
    for k in range(200):
        past.add(-2000.0 + 20.0 * k, 100.0, True)
    assert past.best < 180.0  # a straight line by it
    parked = Sweep([(0.0, 0.0)])
    for _ in range(200):
        parked.add(50.0, 50.0, False)
    assert parked.best == 0.0
    away = Sweep([(0.0, 0.0)])
    for k in range(80):
        a = math.radians(5.0 * k)
        r = 350.0 if k % 20 else 1500.0  # out of reach now and then: from nothing again
        away.add(r * math.sin(a), r * math.cos(a), True)
    assert away.best < 100.0
