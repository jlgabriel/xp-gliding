"""Our tug pilot and winch driver in the plugin (adapter/tug.py, adapter/winch.py), with a stand-in
for `xpio.LaunchIO`: when they take over from X-Plane, what they write, and when they give back."""

import math

import pytest

from xp_gliding.adapter import config
from xp_gliding.adapter.tug import ROUTE_CHOICES, TugControl
from xp_gliding.adapter.wake import WakeControl
from xp_gliding.adapter.winch import WinchControl
from xp_gliding.engine import tug as T
from xp_gliding.engine import winch as W

DT = 1 / 60


class Reading:
    """As `xpio.LaunchReading`: X-Plane's local (x, y, z)."""

    def __init__(self):
        self.paused = self.replay = self.towing = False
        self.glider = [0.0, 101.0, 0.0]
        self.tug = [0.0, 101.5, -60.0]  # 60 m north of the glider
        self.aircraft = [0.0, 101.0, -3.0]
        self.payload = [0.0, 101.5, -57.0]
        self.force = [0.0, 0.0, 0.0]
        self.agl_m = 0.5
        self.ias_kmh = 0.0
        self.wind_x = self.wind_z = 0.0
        self.rho = 1.2
        self.brake = 1.0
        self.tug_psi, self.tug_theta, self.tug_phi = 0.0, 11.0, 0.0


class FakeIO:
    def __init__(self):
        self.override = 0
        self.tug_poses = []
        self.tow_releases = 0
        self.winch = [55.0, 300.0, 10.0]
        self.winch_writes = []
        self.winch_releases = 0
        self.ai_taken = False

    def glider_numbers(self):
        return 541.0, 65.0

    def ai_planes_taken(self):
        return self.ai_taken

    def fly_tug(self, own):
        self.override = 1 if own else 0

    def place_tug(self, *pose):
        self.tug_poses.append(pose)

    def release_tow(self):
        self.tow_releases += 1

    def ground_y(self, x, y, z):
        return 100.0

    def winch_settings(self):
        return tuple(self.winch)

    def set_winch(self, speed_kt, bhp, ramp_s=None):
        self.winch[0], self.winch[1] = speed_kt, bhp
        if ramp_s is not None:
            self.winch[2] = ramp_s
        self.winch_writes.append((speed_kt, bhp))

    def release_winch(self):
        self.winch_releases += 1


def control(kind):
    io, said, logged = FakeIO(), [], []
    return kind(io, said.append, logged.append), io, said, logged


def test_the_menu_offers_every_route():
    assert config.TOW_ROUTES == ROUTE_CHOICES
    assert [value for _, value in dict((t, o) for t, _, o in config.MENU_CHOICES)["Tow route"]] == list(ROUTE_CHOICES)


def test_the_tug_is_ours_once_an_aerotow_is_set_up():
    tug, io, said, logged = control(TugControl)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    assert io.override == 1 and tug.pilot is not None and tug.status.route == ROUTE_CHOICES.index("straight")
    assert io.tug_poses  # it holds the tug where X-Plane put it
    x, y, z = io.tug_poses[-1][:3]
    assert (x, y, z) == (0.0, 101.5, -60.0)


def test_xplanes_route_leaves_the_tug_to_xplane():
    tug, io, said, logged = control(TugControl)
    tug.update(DT, Reading(), "xplane", 600.0)
    assert io.override == 0 and tug.pilot is None and not io.tug_poses


def test_no_tow_no_tug_of_ours():
    tug, io, said, logged = control(TugControl)
    r = Reading()
    r.aircraft, r.payload = [], []  # no line
    tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is None
    r = Reading()
    r.payload = [0.0, 101.5, -1300.0]  # a winch, far down the runway
    tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is None


def test_the_tug_rolls_once_the_brake_is_off_and_flies_north():
    tug, io, said, logged = control(TugControl)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    r.towing = True
    r.force = [0.0, 0.0, -1500.0]
    for _ in range(60 * 30):
        tug.update(DT, r, "straight", 600.0)
    assert tug.pilot.phase in (T.ROLL, T.TOWING)
    assert io.tug_poses[-1][2] < -200.0  # north is -z
    assert all(math.isfinite(v) for v in io.tug_poses[-1])


def test_the_tug_goes_back_to_xplane_with_a_replay_a_jump_or_a_new_flight():
    for why in ("replay", "jump", "new flight", "off"):
        tug, io, said, logged = control(TugControl)
        r = Reading()
        tug.update(DT, r, "straight", 600.0)
        assert io.override == 1
        enabled = True
        if why == "replay":
            r.replay = True
        elif why == "jump":
            r.glider = [5000.0, 900.0, 0.0]
        elif why == "off":
            enabled = False
        if why == "new flight":
            tug.new_flight()
        else:
            tug.update(DT, r, "straight", 600.0, enabled=enabled)
        assert io.override == 0 and tug.status.phase == -1, why


def test_the_tug_says_the_release_height_and_releases_a_glider_that_does_not():
    tug, io, said, logged = control(TugControl)
    r = Reading()
    tug.update(DT, r, "straight", 300.0)
    r.towing = True
    r.force = [0.0, 0.0, -1500.0]
    t = 0.0
    while t < 400.0 and not io.tow_releases:
        t += DT
        r.agl_m = max(0.5, tug.pilot.height_m - 3.0) if tug.pilot.speed > 20.0 else 0.5
        tug.update(DT, r, "straight", 300.0)
    assert io.tow_releases == 1
    assert said[0].startswith("Tug: release height, 300 metres")
    assert said[1] == "Tug: rocking wings, release now"
    assert said[2] == "Tug: the tug pilot released you"


def test_a_random_route_is_one_of_ours():
    tug, io, said, logged = control(TugControl)
    tug.update(DT, Reading(), "random", 600.0)
    assert tug.pilot.route in T.ROUTES


def winch_reading():
    r = Reading()
    r.towing = False
    r.aircraft = [0.0, 101.0, -1.0]
    r.payload = [0.0, 101.0, -1201.0]  # the winch 1200 m north
    return r


def settle(winch, r, practice=False):
    """X-Plane's line seen still for long enough to be a winch launch's."""
    for _ in range(int(0.6 / DT)):
        winch.update(DT, r, practice=practice)
    assert winch.driver is not None


def test_the_winch_is_held_until_the_brake_is_released_then_driven():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    settle(winch, r)
    assert winch.driver is not None and io.winch[2] == W.XP_RAMP_S
    assert said == ["Winch: release the wheel brake when ready"]
    for _ in range(120):
        winch.update(DT, r)
    assert io.winch[:2] == [0.0, 0.0]
    r.brake = 0.0
    winch.update(DT, r)
    assert said[-1] == "Take up slack" and io.winch[:2] == [W.SLACK_KT, W.SLACK_BHP]
    r.force = [0.0, 0.0, -800.0]
    winch.update(DT, r)
    assert said[-1] == "All out!"
    for _ in range(60):
        winch.update(DT, r)
    assert io.winch[1] > W.SLACK_BHP


def test_xplanes_winch_values_come_back_after_the_launch():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    settle(winch, r)
    r.brake = 0.0
    winch.update(DT, r)
    r.force = [0.0, 0.0, -800.0]
    winch.update(DT, r)
    r.aircraft = [0.0, 300.0, -800.0]  # the pilot released: the line's end left behind
    r.glider = [0.0, 302.0, -820.0]
    r.agl_m = 200.0
    for _ in range(int(60 * (6.0))):
        winch.update(DT, r)
    assert winch.driver is None and io.winch == [55.0, 300.0, 10.0]


def test_the_weak_link_lets_go_of_the_cable():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    settle(winch, r)
    r.brake = 0.0
    winch.update(DT, r)
    r.force = [0.0, 0.0, -800.0]
    winch.update(DT, r)
    r.force = [0.0, 0.0, -20000.0]
    for _ in range(30):
        winch.update(DT, r)
    assert io.winch_releases == 1 and "Weak link broken" in said


def test_a_practice_break_comes_in_the_climb():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    settle(winch, r, practice=True)
    b = winch.driver.break_at_m
    assert 50.0 <= b <= 0.22 * 1200.0  # about two-thirds of the way to the top
    r.brake = 0.0
    winch.update(DT, r, practice=True)
    r.force = [0.0, 0.0, -800.0]
    winch.update(DT, r, practice=True)
    winch.update(DT, r, practice=True)
    assert winch.driver.phase == W.LAUNCH
    for k in range(1, 21):  # up in steps: a glider that leaps 200 m in a frame was moved elsewhere
        r.agl_m = (b + 1.0) * k / 20
        r.aircraft[1] = r.glider[1] = 101.0 + r.agl_m
        winch.update(DT, r, practice=True)
    assert io.winch_releases == 1 and said[-1] == "Cable break!"


def test_the_driver_off_leaves_xplanes_winch_alone():
    winch, io, said, logged = control(WinchControl)
    winch.update(DT, winch_reading(), enabled=False)
    assert winch.driver is None and not io.winch_writes


def test_an_aerotow_is_not_a_winch_launch():
    winch, io, said, logged = control(WinchControl)
    winch.update(DT, Reading())
    assert winch.driver is None


def test_a_line_left_behind_is_off_the_glider():
    """X-Plane lets go of the cable by itself too: its line then stays where it was, with its last
    pull, which is no pull on the glider (seen 2026-12-03)."""
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    settle(winch, r)
    r.brake = 0.0
    winch.update(DT, r)
    r.force = [0.0, 0.0, -800.0]
    for _ in range(3):
        winch.update(DT, r)
    for k in range(30):  # climbing, the line's end with the glider
        r.glider = [0.0, 101.0 + k, -10.0 * k]
        r.aircraft = [0.0, 101.0 + k, -10.0 * k - 1.0]
        winch.update(DT, r)
    assert winch.driver.phase == W.LAUNCH
    r.force = [0.0, 0.0, -11778.0]  # the end stops, with a pull it no longer gives
    for k in range(30, 40):
        r.glider = [0.0, 101.0 + k, -10.0 * k]
        winch.update(DT, r)
    assert winch.driver.phase == W.DONE
    assert "Weak link broken" not in said and io.winch_releases == 0


def test_the_glider_is_weighed_again_as_the_launch_starts():
    winch, io, said, logged = control(WinchControl)
    io.glider_numbers = lambda: (361.0, 80.0)  # the payload not added yet
    r = winch_reading()
    settle(winch, r)
    io.glider_numbers = lambda: (541.0, 80.0)
    r.brake = 0.0
    winch.update(DT, r)
    assert winch.driver.mass_kg == 541.0 and winch.driver.weak_link_n == W.weak_link_n(541.0)


def test_the_route_and_height_can_be_chosen_while_the_tug_waits():
    """The pilot loads the flight, then picks the route in the menu: the tug is ours from the first
    frame, so a new choice while it waits on the runway must still count."""
    tug, io, said, logged = control(TugControl)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    tug.update(DT, r, "left_circuit", 300.0)
    assert tug.pilot.route == "left_circuit" and tug.pilot.release_m == 300.0 and io.override == 1
    assert io.tug_poses[-1][:3] == (0.0, 101.5, -60.0)
    tug.update(DT, r, "xplane", 300.0)
    assert tug.pilot is None and io.override == 0
    tug.update(DT, r, "out_right", 300.0)
    r.towing = True
    r.force = [0.0, 0.0, -1500.0]
    for _ in range(60 * 5):
        tug.update(DT, r, "straight", 900.0)  # rolling: the route stays, the height follows the menu
    assert tug.pilot.route == "out_right" and tug.pilot.release_m == 900.0


def test_an_aerotow_whose_line_has_not_settled_is_not_a_winch_launch():
    """On an aerotow's first frames the line's far end was not yet at the tug, and the winch driver
    took over the tow (X-Plane 12.4.4, 2026-12-03)."""
    winch, io, said, logged = control(WinchControl)
    r = Reading()
    tow_end = list(r.payload)
    r.payload = [0.0, 101.0, -3000.0]  # far off, for a few frames
    for _ in range(3):
        winch.update(DT, r)
    r.payload = tow_end
    for _ in range(120):
        winch.update(DT, r)
    assert winch.driver is None and not said


class WakeIO:
    def __init__(self, own=0.8):
        self.effect = own

    def wake_effect(self):
        return self.effect

    def set_wake_effect(self, share):
        self.effect = share


def test_the_tugs_wake_is_softened_on_tow_and_the_pilots_comes_back_after():
    io, logged = WakeIO(own=0.8), []
    wake = WakeControl(io, logged.append)
    r = Reading()
    wake.update(DT, r, 0.25)
    assert io.effect == 0.8  # not on tow yet: the pilot's
    r.towing = True
    wake.update(DT, r, 0.25)
    assert io.effect == 0.25
    wake.update(DT, r, 0.0)  # the menu changed on tow
    assert io.effect == 0.0
    r.towing = False  # released
    wake.update(0.1, r, 0.0)
    assert 0.0 < io.effect < 0.8
    for _ in range(60):
        wake.update(0.1, r, 0.0)
    assert io.effect == 0.8 and wake.saved is None
    io.effect = 0.25  # a frame of a second, a hitch: not a fifth of the way back at once
    wake.saved, wake._back_s = 0.8, None
    wake.update(1.0, r, 0.25)
    assert io.effect < 0.25 + 0.55 * 0.1 / 5.0 + 1e-9


def test_the_tugs_wake_never_above_the_pilots():
    io = WakeIO(own=0.1)
    wake = WakeControl(io, lambda text: None)
    r = Reading()
    r.towing = True
    wake.update(DT, r, 0.25)
    assert io.effect == 0.1


@pytest.mark.parametrize("why", ["full", "replay", "off", "new flight"])
def test_the_pilots_wake_back_at_once(why):
    io = WakeIO(own=1.0)
    wake = WakeControl(io, lambda text: None)
    r = Reading()
    r.towing = True
    wake.update(DT, r, 0.25)
    assert io.effect == 0.25
    if why == "full":
        wake.update(DT, r, 1.0)
    elif why == "replay":
        r.replay = True
        wake.update(DT, r, 0.25)
    elif why == "off":
        wake.update(DT, r, 0.25, enabled=False)
    else:
        wake.restore("a new flight")
    assert io.effect == 1.0 and wake.saved is None


def test_on_the_ground_the_tug_follows_the_runway_every_frame():
    """Probed once a second, a tug on a sloping runway hopped each second (seen 2026-12-03)."""
    tug, io, said, logged = control(TugControl)
    probes = []
    io.ground_y = lambda x, y, z: probes.append(z) or 100.0 - 0.01 * z  # rising to the north (-z)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    r.towing = True
    r.force = [0.0, 0.0, -1500.0]
    for _ in range(60 * 10):
        tug.update(DT, r, "straight", 600.0)
    assert tug.pilot.phase == T.ROLL and len(probes) > 500
    heights = [pose[1] for pose in io.tug_poses[-120:]]
    steps = [b - a for a, b in zip(heights, heights[1:])]
    assert max(steps) < 0.05  # no hop


def test_low_over_a_sloping_runway_the_tug_does_not_hop():
    """Just off the ground, with the glider still down, the tug held 5 m over the field's height while
    the runway rose under it, and hopped up to its floor once a second (seen by hand 2026-12-03)."""
    tug, io, said, logged = control(TugControl)
    io.ground_y = lambda x, y, z: 100.0 - 0.01 * z  # rising 1 % to the north (-z)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    r.towing = True
    r.force = [0.0, 0.0, -1500.0]
    for _ in range(60 * 60):  # r.agl_m stays 0.5: the glider still on the runway
        tug.update(DT, r, "straight", 600.0)
    assert tug.pilot.phase == T.TOWING
    heights = [pose[1] for pose in io.tug_poses[60:]]
    steps = [b - a for a, b in zip(heights, heights[1:])]
    assert max(abs(s) for s in steps) < 0.05  # no hop
    x, y, z = io.tug_poses[-1][:3]
    assert y - io.ground_y(x, y, z) < T.GROUND_HOLD_M + 3.0  # low over the ground under it


def start_winch(winch, r):
    settle(winch, r)
    r.brake = 0.0
    winch.update(DT, r)
    r.force = [0.0, 0.0, -800.0]
    winch.update(DT, r)
    assert winch.driver.phase == W.LAUNCH


def test_a_spent_line_is_not_a_new_launch():
    """The weak link broken on the ground run, the glider stopped by the line's end: once X-Plane's
    values were back, the same line was taken for a new launch, again and again (both audits of 2.6)."""
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    start_winch(winch, r)
    r.force = [0.0, 0.0, -20000.0]
    for _ in range(30):
        winch.update(DT, r)
    assert "Weak link broken" in said
    r.force = [0.0, 0.0, 0.0]
    for _ in range(int(10.0 / DT)):  # the glider stays by the line's end
        winch.update(DT, r)
    assert winch.driver is None and io.winch == [55.0, 300.0, 10.0]
    assert said.count("Winch: release the wheel brake when ready") == 1
    winch.new_flight()  # a new launch from X-Plane's menu, at the same place
    settle(winch, r)


def test_a_line_left_behind_is_seen_at_any_frame_rate():
    """At 120 frames a second the glider moves less than 0.3 m a frame, and a line left behind with
    a pull over the weak link's broke it (Gemini's audit of 2.6)."""
    winch, io, said, logged = control(WinchControl)
    dt = 1 / 120
    r = winch_reading()
    start_winch(winch, r)
    r.agl_m = 50.0
    for k in range(10):  # climbing at 108 km/h, the line's end with the glider
        r.glider = [0.0, 151.0, -0.25 * k]
        r.aircraft = [0.0, 151.0, -0.25 * k - 1.0]
        winch.update(dt, r)
    r.force = [0.0, 0.0, -11778.0]  # X-Plane lets go: its end stops, with a pull it no longer gives
    for k in range(10, 60):
        r.glider = [0.0, 151.0, -0.25 * k]
        winch.update(dt, r)
    assert winch.driver.phase == W.DONE
    assert "Weak link broken" not in said and io.winch_releases == 0


def test_no_line_at_all_is_a_released_cable():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    start_winch(winch, r)
    r.aircraft = []
    winch.update(DT, r)
    assert winch.driver.phase == W.DONE


def test_the_brake_already_off_is_not_asked_for():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    r.brake = 0.0
    settle(winch, r)
    assert said == ["Take up slack"]


def test_a_frame_without_numbers_is_skipped():
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    start_winch(winch, r)
    writes = len(io.winch_writes)
    r.ias_kmh = float("nan")
    winch.update(DT, r)
    assert len(io.winch_writes) == writes
    tug, io, said, logged = control(TugControl)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    poses = len(io.tug_poses)
    r.wind_x = float("nan")
    tug.update(DT, r, "straight", 600.0)
    assert len(io.tug_poses) == poses


def test_a_new_tow_starts_from_nothing_of_the_last():
    """A second flight's tug took the first field's ground when the first probe found none, and a tug
    taken over without its ground sank by its height on its wheels (Gemini's audit of 2.6)."""
    tug, io, said, logged = control(TugControl)
    io.ground_y = lambda x, y, z: 650.0
    r = Reading()
    r.glider, r.tug = [0.0, 651.0, 0.0], [0.0, 651.5, -60.0]
    r.aircraft, r.payload = [0.0, 651.0, -3.0], [0.0, 651.5, -57.0]
    for _ in range(90):  # probed once a second while it waits
        tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is not None and tug.inputs.ground_u == 650.0
    tug.new_flight()
    io.ground_y = lambda x, y, z: None  # not known yet
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is None
    io.ground_y = lambda x, y, z: 100.0
    tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is not None and tug.pilot.gear_m == pytest.approx(1.5)
    io.ground_y = lambda x, y, z: None
    tug.update(DT, r, "straight", 600.0)
    assert io.tug_poses[-1][1] == pytest.approx(101.5)


def test_another_plugins_ai_aircraft_are_left_alone():
    tug, io, said, logged = control(TugControl)
    io.ai_taken = True
    for _ in range(3):
        tug.update(DT, Reading(), "straight", 600.0)
    assert tug.pilot is None and io.override == 0 and not io.tug_poses
    assert len([line for line in logged if "another plugin" in line]) == 1


def test_parked_the_tug_is_not_probed_every_frame():
    tug, io, said, logged = control(TugControl)
    probes = []
    io.ground_y = lambda x, y, z: probes.append(z) or 100.0
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    tug.pilot.phase = T.PARKED
    del probes[:]
    for _ in range(120):
        tug.update(DT, r, "straight", 600.0)
    assert len(probes) <= 3 and len(io.tug_poses) > 120


def test_another_plugin_taking_the_ai_aircraft_later_gets_the_tug():
    """Taken by a traffic plugin while the tug was ours, the tug went on being written where we put
    it (both audits of 2.6.1)."""
    tug, io, said, logged = control(TugControl)
    r = Reading()
    tug.update(DT, r, "straight", 600.0)
    assert tug.owned and io.override == 1
    io.ai_taken = True
    for _ in range(int(1.5 / DT)):  # looked at once a second
        tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is None and not tug.owned and io.override == 0
    poses = len(io.tug_poses)
    for _ in range(120):
        tug.update(DT, r, "straight", 600.0)
    assert len(io.tug_poses) == poses
    io.ai_taken = False
    tug.new_flight()
    io.ai_taken = True
    tug.update(DT, r, "straight", 600.0)
    assert len([line for line in logged if "controls the AI aircraft" in line]) == 1  # said again


def test_a_tug_attitude_without_numbers_is_not_taken():
    tug, io, said, logged = control(TugControl)
    r = Reading()
    r.tug_psi = float("nan")
    tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is None and not io.tug_poses
    r.tug_psi = 0.0
    tug.update(DT, r, "straight", 600.0)
    assert tug.pilot is not None and all(math.isfinite(v) for v in io.tug_poses[-1])


@pytest.mark.parametrize("kind", [TugControl, WinchControl])
def test_a_glider_without_numbers_does_not_hide_a_jump(kind):
    """A NaN position kept as the last one, and the jump after it was never seen (Gemini)."""
    ctl, io, said, logged = control(kind)
    if kind is TugControl:
        r = Reading()
        ctl.update(DT, r, "straight", 600.0)
        ours = lambda: ctl.pilot is not None
        step = lambda: ctl.update(DT, r, "straight", 600.0)
    else:
        r = winch_reading()
        settle(ctl, r)
        ours = lambda: ctl.driver is not None
        step = lambda: ctl.update(DT, r)
    assert ours()
    r.glider = [float("nan")] * 3
    step()
    r.glider = [5000.0, 101.0, 0.0]  # put elsewhere
    step()
    assert any("moved" in line for line in logged)


def test_practice_ticked_or_unticked_on_the_brake_is_for_this_launch():
    """Changed in the menu while the glider waited on the brake, it was ignored until the next
    launch (Gemini's audit of 2.6.1)."""
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    settle(winch, r, practice=False)
    assert winch.driver.break_at_m is None
    winch.update(DT, r, practice=True)
    b = winch.driver.break_at_m
    assert b is not None and 50.0 <= b <= 0.22 * 1200.0
    winch.update(DT, r, practice=True)
    assert winch.driver.break_at_m == b  # drawn once
    winch.update(DT, r, practice=False)
    assert winch.driver.break_at_m is None
    winch.update(DT, r, practice=True)
    r.brake = 0.0
    winch.update(DT, r, practice=True)
    b = winch.driver.break_at_m
    winch.update(DT, r, practice=False)  # once rolling, the launch keeps what it had
    assert winch.driver.break_at_m == b


@pytest.mark.parametrize("why", ["off", "replay"])
def test_a_line_spent_on_the_ground_stays_spent_if_stopped_early(why):
    """Turned off and on, or a replay, within the 5 s after a weak link broke on the ground run: the
    same line was taken up again as a new launch (both audits of 2.6.1)."""
    winch, io, said, logged = control(WinchControl)
    r = winch_reading()
    start_winch(winch, r)
    r.force = [0.0, 0.0, -20000.0]
    for _ in range(30):
        winch.update(DT, r)
    assert winch.driver.phase == W.DONE
    r.force = [0.0, 0.0, 0.0]
    if why == "off":
        winch.update(DT, r, enabled=False)
    else:
        r.replay = True
        winch.update(DT, r)
        r.replay = False
    assert winch.driver is None
    for _ in range(int(3.0 / DT)):
        winch.update(DT, r)
    assert winch.driver is None and said.count("Winch: release the wheel brake when ready") == 1


def test_a_wake_setting_without_a_number_is_not_kept():
    io = WakeIO(own=float("nan"))
    wake = WakeControl(io, lambda text: None)
    r = Reading()
    r.towing = True
    wake.update(DT, r, 0.25)
    assert io.effect == 0.25
    wake.restore("a new flight")
    assert io.effect == 1.0


def test_the_tug_asks_for_the_cloud_it_flies_to_and_says_every_change():
    """The tug keeps the thermal it flies to (`Plugin.tug_cloud` is given its key) and says when it
    takes another: the nearest alone swapped thermals in mid-circle unseen (ChatGPT's review,
    2026-12-05). A new tow starts with none. Each change is counted (`status.target_changes`), for
    a check that reads the key only now and then (ChatGPT's review of 09e4d53, 2026-12-06)."""
    asked, answers = [], iter([(0.0, -3000.0, "A"), (0.0, -3000.0, "A"), (400.0, -3000.0, "B"), None,
                               (0.0, -2000.0, "C")])
    io, said, logged = FakeIO(), [], []
    tug = TugControl(io, said.append, logged.append, cloud=lambda kept: asked.append(kept) or next(answers))
    r = Reading()
    tug.update(DT, r, "clouds", 600.0)
    tug.pilot.phase = T.TOWING
    for _ in range(5):
        tug._next_target = 0.0  # looked at again now
        tug.update(DT, r, "clouds", 600.0)
    assert asked == [None, "A", "A", "B", None]
    lines = [line for line in logged if "cloud" in line and "route" not in line]
    assert lines == ["tug pilot: to a cloud 2.9 km away", "tug pilot: to another cloud 3.0 km away",
                     "tug pilot: no cloud to fly to, out along the runway", "tug pilot: to a cloud 1.9 km away"]
    assert tug.target_key == "C" and tug.status.target_changes == 4  # A, B, none, C
    tug.new_flight()
    tug.update(DT, Reading(), "clouds", 600.0)
    assert tug.pilot is not None and tug.target_key is None and tug.status.target_changes == 5
