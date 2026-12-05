"""Our winch driver (engine/winch.py), flown offline in a launch model.

The model: an ASK 21 as a point mass in the vertical plane through the cable, its pitch following a
pilot's (a gentle rotation to a climb attitude, the nose lowered when slow), lift and drag from a
plain polar; X-Plane's winch as a cable reeled in at a speed held under the driver's power and speed
cap; the cable elastic, as X-Plane's (600 N/m, from the 6 s surge seen with the ASK 21 on
2026-12-03). Enough to show whether a driver is steady, not a measurement of a real launch."""

import math

import pytest

from xp_gliding.engine import winch as W

RHO = 1.225
MASS = 541.0
S, AR, E, CD0 = 17.95, 16.1, 0.85, 0.013
CL_A, CL_0, CL_MAX = 5.0, 0.17, 1.35
K_CABLE = 600.0
CABLE_M = 1425.0
DRUM_TAU = 0.3


XP_VS_KMH = 43.0 * 1.852  # X-Plane's stall speed for its ASK 21 (`acf_Vs`, 43 kt)


def stall_kmh(mass=MASS):
    return math.sqrt(2 * mass * 9.81 / (RHO * S * CL_MAX)) * 3.6


def xp_stall_kmh(mass=MASS):
    """The stall speed X-Plane gives the driver, scaled with the mass."""
    return XP_VS_KMH * math.sqrt(mass / MASS)


def launch(mass=MASS, cable_m=CABLE_M, headwind=0.0, break_at_m=None, climb_deg=32.0, seconds=90.0,
           dt=1 / 60, k_cable=K_CABLE, driver=True):
    vw = W.winch_speed_kmh(xp_stall_kmh(mass))
    d = W.WinchDriver(mass, vw, break_at_m=break_at_m)
    inp = W.WinchInputs()
    x, h, vx, vh = 0.0, 0.0, 0.0, 0.0
    theta = 0.0
    paid = cable_m  # cable paid out
    vc = 0.0
    cap_now = 0.0
    airborne = False
    released = False
    rows, events = [], []
    t = 0.0
    up_t = None
    while t < seconds:
        t += dt
        ax_, ah_ = x - cable_m, h  # glider relative to the winch at (cable_m, 0)
        dist = math.hypot(ax_, ah_)
        stretch = dist - paid
        force = 0.0 if released else K_CABLE * max(0.0, stretch) * (k_cable / K_CABLE)
        angle = math.degrees(math.atan2(h, cable_m - x))
        vax, vah = vx + headwind, vh
        v = math.hypot(vax, vah)
        ias = v * 3.6
        inp.started = t > 1.0
        inp.airborne = airborne
        inp.ias_kmh, inp.force_n, inp.angle_deg, inp.height_m = ias, force, angle, h
        inp.released = released
        if driver:
            for ev in d.step(dt, inp):
                events.append((round(t, 2), ev))
                if ev in W.BREAKS:
                    released = True
            speed_cap, power = d.speed_kt * W.KT / 3.6, d.bhp * W.WATT_PER_BHP
        else:
            speed_cap, power = (55 * W.KT / 3.6 if t > 1.0 else 0.0), 300 * W.WATT_PER_BHP
        # The pilot: releases at 70 degrees, else climbs once flying, easing the nose when slow.
        if not released and airborne and angle >= 70.0:
            released = True
            events.append((round(t, 2), "pilot release"))
        if not airborne:
            theta_cmd = 0.0 if ias < 0.85 * vw else 8.0
        else:
            ramp = min(climb_deg, 8.0 + 4.0 * (t - up_t))
            theta_cmd = ramp - max(0.0, 1.2 * (vw - 10.0 - ias))
            if released:
                theta_cmd = 0.0
        theta += (theta_cmd - theta) * min(1.0, dt / 0.8)
        # The winch.
        # X-Plane's winch ramps to its speed (driver set: XP_RAMP_S), and holds under its power.
        ramp = W.XP_RAMP_S if driver else 10.0
        cap_now = min(speed_cap, cap_now + 55 * W.KT / 3.6 / ramp * dt)
        target_vc = 0.0 if released else min(cap_now, power / max(force, 50.0))
        vc += (target_vc - vc) * min(1.0, dt / DRUM_TAU)
        paid = max(1.0, paid - vc * dt)
        # Aerodynamics.
        gamma = math.atan2(vah, vax) if v > 1.0 else 0.0
        alpha = math.radians(theta) - gamma
        cl = max(-0.5, min(CL_MAX, CL_A * alpha + CL_0))
        cd = CD0 + cl * cl / (math.pi * AR * E)
        q = 0.5 * RHO * v * v * S
        lift, drag = q * cl, q * cd
        if v > 1.0:
            ux, uh = vax / v, vah / v
        else:
            ux, uh = 1.0, 0.0
        fx = -drag * ux - lift * uh
        fh = -drag * uh + lift * ux - mass * 9.81
        if dist > 1e-6 and not released:
            fx += force * (cable_m - x) / dist
            fh += force * (0.0 - h) / dist
        if h <= 0.0 and fh <= 0.0:
            fh = 0.0
            fx -= 0.03 * mass * 9.81 * (1 if vx > 0 else 0)
            vh = 0.0
        vx += fx / mass * dt
        vh += fh / mass * dt
        x += vx * dt
        h = max(0.0, h + vh * dt)
        if not airborne and h > 0.5:
            airborne, up_t = True, t
        rows.append((t, x, h, ias, force, angle, theta, d.bhp, d.phase))
        if released and h > 50 and t - [e for e in events if e[1] in ("pilot release",) + W.BREAKS][0][0] > 3:
            break
        if not released and x > cable_m:
            break
    return rows, events, vw, d


def climb_part(rows, events):
    """The launch from 30 m up to the release."""
    end = min([e[0] for e in events if e[1] in ("pilot release",) + W.BREAKS] or [rows[-1][0]])
    return [r for r in rows if r[2] > 30.0 and r[0] < end]


def test_numbers_for_the_ask21():
    assert 60.0 < stall_kmh() < 75.0
    assert 100.0 < W.winch_speed_kmh(xp_stall_kmh()) < 115.0  # an ASK 21's, about 1.6 times its real stall
    assert W.winch_speed_kmh(None) == W.DEFAULT_WINCH_KMH
    assert W.weak_link_n(541.0) == pytest.approx(1.5 * 541 * 9.81)
    assert W.weak_link_n(200.0) == 5000.0 and W.weak_link_n(900.0) == 10000.0


def test_the_native_winch_overspeeds():
    """Without a driver the model does what X-Plane did: far past the winch speed."""
    rows, events, vw, _ = launch(driver=False)
    assert max(r[3] for r in climb_part(rows, events)) > vw + 40.0


def test_held_until_the_brake():
    d = W.WinchDriver(MASS)
    inp = W.WinchInputs()
    for _ in range(300):
        assert d.step(1 / 60, inp) == ()
    assert (d.speed_kt, d.bhp, d.phase) == (0.0, 0.0, W.HOLD)


@pytest.mark.parametrize("mass,headwind", [(541.0, 0.0), (541.0, 6.0), (420.0, 0.0), (600.0, 3.0)])
def test_a_steady_launch(mass, headwind):
    rows, events, vw, d = launch(mass=mass, headwind=headwind)
    names = [e[1] for e in events]
    assert names[:2] == [W.TAKE_UP_SLACK, W.ALL_OUT]
    assert "pilot release" in names, names
    assert W.WEAK_LINK not in names
    climb = climb_part(rows, events)
    ias = [r[3] for r in climb if r[5] < W.TOP_FROM_DEG]
    assert min(ias) > vw - 15.0 and max(ias) < vw + 25.0, (min(ias), max(ias), vw)
    assert min(r[3] for r in climb) > 1.2 * stall_kmh(mass)  # slower over the top, never near a stall
    force = [r[4] for r in climb]
    assert max(force) < d.weak_link_n
    # No surges: the cable keeps pulling through the climb.
    assert min(force) > 500.0
    top = max(r[2] for r in rows)
    assert top > 0.28 * CABLE_M, top


@pytest.mark.parametrize("mass,headwind", [(541.0, 0.0), (541.0, 6.0), (420.0, 0.0), (600.0, 3.0)])
def test_no_overspeed_after_lift_off(mass, headwind):
    """The glider gathers speed fast as it leaves the ground: the driver throttles back ahead of it.
    Waiting for the airspeed, an ASK 21 went 34 km/h past its winch speed in X-Plane (2026-12-03)."""
    rows, events, vw, _ = launch(mass=mass, headwind=headwind)
    t_up = next(r[0] for r in rows if r[2] > 0.5)
    assert max(r[3] for r in rows if t_up <= r[0] < t_up + 10.0) < vw + 15.0


def test_ground_run_is_brisk():
    rows, events, vw, _ = launch()
    t_all_out = next(t for t, e in events if e == W.ALL_OUT)
    t_up = next(r[0] for r in rows if r[2] > 0.5)
    assert t_up - t_all_out < 12.0  # X-Plane's own took ~10 s to 90 km/h, its cable is elastic


def test_practice_break():
    rows, events, vw, _ = launch(break_at_m=120.0)
    assert [e for _, e in events][-1] == W.PRACTICE_BREAK
    t_break = events[-1][0]
    assert 110.0 < next(r[2] for r in rows if r[0] >= t_break) < 140.0


def test_weak_link_breaks():
    d = W.WinchDriver(MASS)
    inp = W.WinchInputs()
    inp.started = True
    d.step(0.1, inp)
    inp.force_n = 1000.0
    d.step(0.1, inp)
    assert d.phase == W.LAUNCH
    inp.force_n = d.weak_link_n + 100.0
    assert d.step(0.1, inp) == ()
    assert d.step(0.15, inp) == (W.WEAK_LINK,)
    assert d.phase == W.DONE and d.bhp == 0.0


def test_back_release():
    d = W.WinchDriver(MASS)
    inp = W.WinchInputs()
    inp.started = True
    d.step(0.1, inp)
    inp.force_n = 1000.0
    d.step(0.1, inp)
    inp.airborne = True
    inp.angle_deg = 76.0
    assert d.step(0.1, inp) == (W.BACK_RELEASE,)


def test_eases_off_near_the_top():
    rows, events, vw, _ = launch()
    mid = [r[7] for r in rows if 30.0 < r[5] < 45.0]
    top = [r[7] for r in rows if 66.0 < r[5] < 70.0]
    assert top and mid and max(top) < 0.8 * max(mid)


@pytest.mark.parametrize("k", [300.0, 1500.0])
def test_steady_with_another_cable(k):
    """X-Plane's cable stiffness is a guess from one surge: the driver must not depend on it."""
    rows, events, vw, d = launch(k_cable=k)
    climb = climb_part(rows, events)
    ias = [r[3] for r in climb if r[5] < W.TOP_FROM_DEG]
    assert min(ias) > vw - 15.0 and max(ias) < vw + 25.0
    assert max(r[4] for r in climb) < d.weak_link_n


def driven(d, steps, started=True, force=800.0, ias=0.0, dt=1 / 60):
    inp = W.WinchInputs()
    inp.started, inp.force_n, inp.ias_kmh = started, force, ias
    events = []
    for _ in range(steps):
        events += d.step(dt, inp)
    return inp, events


def test_the_brake_on_again_while_taking_up_slack_holds_the_winch():
    """Released and put on again before the cable pulled: no "all out" 10 s later (ChatGPT's
    audit of 2.6)."""
    d = W.WinchDriver(MASS, 107.0)
    _, events = driven(d, 30, started=True, force=0.0)
    assert d.phase == W.SLACK and events == [W.TAKE_UP_SLACK]
    _, events = driven(d, 60 * 15, started=False, force=0.0)
    assert d.phase == W.HOLD and d.bhp == 0.0 and not events
    _, events = driven(d, 1, started=True, force=0.0)
    assert d.phase == W.SLACK and events == [W.TAKE_UP_SLACK]  # said again


def test_a_cable_released_before_the_brake_ends_the_launch():
    d = W.WinchDriver(MASS, 107.0)
    inp = W.WinchInputs()
    inp.released = True
    d.step(1 / 60, inp)
    assert d.phase == W.DONE and d.bhp == 0.0


def test_all_out_starts_from_the_slacks_power():
    """It fell from 40 bhp to 2 at "all out", then climbed back (Gemini's audit of 2.6)."""
    d = W.WinchDriver(MASS, 107.0)
    driven(d, 10, force=0.0)
    driven(d, 1, force=800.0)
    assert d.phase == W.LAUNCH
    bhps = []
    for _ in range(120):
        driven(d, 1, force=800.0)
        bhps.append(d.bhp)
    assert bhps[0] >= W.SLACK_BHP - 1e-9 and all(b >= a - 1e-9 for a, b in zip(bhps, bhps[1:]))


def test_a_frame_without_numbers_changes_nothing():
    """One NaN airspeed left the smoothed acceleration NaN for good, and the power at its floor
    (Gemini's audit of 2.6)."""
    rows, _, _, d = launch(seconds=20.0)
    bhp = d.bhp
    inp = W.WinchInputs()
    inp.started = inp.airborne = True
    inp.ias_kmh, inp.force_n, inp.angle_deg, inp.height_m = float("nan"), 6000.0, 30.0, 100.0
    assert d.step(1 / 60, inp) == () and d.bhp == bhp
    assert math.isfinite(d.accel) and math.isfinite(d.trim)


@pytest.mark.parametrize("fps", [20, 60, 120])
def test_the_ground_runs_pull_held_the_same_at_any_frame_rate(fps):
    """Held under the pull, the power fell faster at a higher frame rate, then went back to full
    in one frame once the pull eased: 0.5 bhp to 207 at 120 fps (Gemini's audit of 2.6.1)."""
    dt = 1 / fps
    d = W.WinchDriver(MASS, 107.0)
    driven(d, 1, force=0.0, dt=dt)
    driven(d, round(2.0 * fps), force=800.0, dt=dt)  # "all out" and up to the ground run's power
    full = W.GROUND_POWER_SHARE * d.climb_w / W.WATT_PER_BHP
    assert d.bhp == pytest.approx(full)
    over = 0.8 * d.weak_link_n  # over TENSION_SHARE for 0.3 s
    driven(d, round(0.3 * fps), force=over, dt=dt)
    expected = full * (W.TENSION_SHARE / 0.8) ** (0.3 / W.TENSION_CUT_S)
    assert d.bhp == pytest.approx(expected, rel=0.02)
    bhps = [d.bhp]
    for _ in range(round(2.0 * fps)):
        driven(d, 1, force=800.0, dt=dt)
        bhps.append(d.bhp)
    ramp = (full - W.SLACK_BHP) / W.ALL_OUT_S  # bhp a second
    assert max(b - a for a, b in zip(bhps, bhps[1:])) <= ramp * dt + 1e-6
    assert bhps[-1] == pytest.approx(full)  # back up in under ALL_OUT_S


@pytest.mark.parametrize("fps", [20, 60, 120])
@pytest.mark.parametrize("mass,k", [(541.0, 2500.0), (750.0, 600.0), (750.0, 2500.0)])
def test_no_weak_link_on_the_ground_run_at_any_frame_rate(fps, mass, k):
    rows, events, vw, d = launch(mass=mass, k_cable=k, dt=1 / fps)
    assert W.WEAK_LINK not in [e for _, e in events]
