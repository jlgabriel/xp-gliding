import json
import math

import pytest

from xp_gliding.adapter import aircraft, config
from xp_gliding.adapter.clouds import MAX_BASES, CloudHeights
from xp_gliding.adapter.core import (AircraftState, Injection, Injector, NativeThermalGuard)
from xp_gliding.engine import injection as inj
from xp_gliding.engine.clouds import CloudParams, carries_cloud
from xp_gliding.engine.field import FieldConfig, SKY_NAMES, SkyProfile, Thermal, sky_named
from xp_gliding.engine.wind import AirDrift

# The wing parts of Laminar's ASK 21 (XP 12.4.3 ASK21.acf), lengths in feet.
ASK21_ACF = """\
P acf/_name Schleicher ASK 21
P _wing/0/_Croot 4.860000134
P _wing/0/_Ctip 1.799999952
P _wing/0/_part_x -1.200000048
P _wing/0/_part_z 9.699999809
P _wing/0/_semilen_SEG 26.700000763
P _wing/1/_Croot 4.860000134
P _wing/1/_Ctip 1.799999952
P _wing/1/_part_x 1.200000048
P _wing/1/_part_z 9.699999809
P _wing/1/_semilen_SEG 26.700000763
P _wing/2/_Croot 1.799999952
P _wing/2/_Ctip 1.340000033
P _wing/2/_part_x -27.778099060
P _wing/2/_part_z 8.768182755
P _wing/2/_semilen_SEG 0.500000000
P _wing/3/_Croot 1.799999952
P _wing/3/_Ctip 1.340000033
P _wing/3/_part_x 27.778099060
P _wing/3/_part_z 8.768182755
P _wing/3/_semilen_SEG 0.500000000
P _wing/8/_Croot 2.500000000
P _wing/8/_Ctip 1.399999976
P _wing/8/_part_x -0.000000000
P _wing/8/_part_z 24.649999619
P _wing/8/_semilen_SEG 5.099999905
P _wing/10/_Croot 4.050000191
P _wing/10/_part_x 0.000000000
P _wing/10/_part_z 24.350000381
P _wing/10/_semilen_SEG 5.099999905
"""

KHOB = (32.6875, -103.2170)


# --- aircraft geometry ----------------------------------------------------------

def test_ask21_geometry_from_its_acf_matches_the_real_glider():
    g = aircraft.geometry_from_parts(aircraft.parse_wing_parts(ASK21_ACF.splitlines()))
    assert g.span_m == pytest.approx(17.24, abs=0.01)  # real ASK 21: 17.0 m
    assert g.area_m2 == pytest.approx(17.75, abs=0.05)  # real: 17.95 m2
    assert g.taper == pytest.approx(0.37, abs=0.01)
    assert g.tail_arm_m == pytest.approx(4.56, abs=0.01)
    assert 16.0 < g.aspect_ratio < 17.5


def test_unreadable_acf_gives_none(tmp_path):
    assert aircraft.read_acf_geometry(str(tmp_path / "missing.acf")) is None
    empty = tmp_path / "empty.acf"
    empty.write_text("I\n1200 Version\nACF\n")
    assert aircraft.read_acf_geometry(str(empty)) is None


# --- settings ----------------------------------------------------------------------

def test_settings_coerce_types_and_ignore_unknown_keys():
    s = config.Settings({"wstar_ms": "2.5", "seed": 7.0, "enabled": 0, "bogus": 1,
                         "zi_m": "not a number"})
    assert s.wstar_ms == 2.5 and s.seed == 7 and s.enabled is False
    assert s.zi_m == config.DEFAULTS["zi_m"]


def test_settings_leave_out_what_is_not_a_finite_value_of_their_kind():
    s = config.Settings()
    notes = s.update({"zi_m": math.nan, "wstar_ms": math.inf, "seed": math.inf, "range_m": "nan",
                      "enabled": "false", "clouds_enabled": 2, "sky": "wide", "hud_units": "imperial"})
    assert s.as_dict() == config.DEFAULTS
    assert len(notes) == 8 and all("left out" in note for note in notes)
    assert s.update({"markers_enabled": 1, "hud_enabled": False}) == []
    assert s.markers_enabled is True and s.hud_enabled is False


def test_settings_take_numbers_out_of_range_to_the_nearest_end():
    s = config.Settings()
    notes = s.update({"wstar_ms": -3, "zi_m": 6000, "range_m": 1e9, "recentre_m": 10, "seed": 2**40})
    assert (s.wstar_ms, s.zi_m, s.range_m, s.recentre_m, s.seed) == (0.0, 5000.0, 30000.0, 5000.0, 2**31 - 1)
    assert len(notes) == 5 and all("taken to" in note for note in notes)
    # What the menu offers is all within the limits.
    for _, attr, options in config.MENU_CHOICES:
        for _, value in options:
            assert config.Settings().update({attr: value}) == []


def test_settings_lent_are_in_use_and_the_pilots_are_saved():
    s = config.Settings({"seed": 2, "zi_m": 1500.0})
    assert s.lend({"seed": 7, "zi_m": 9000.0, "tow_route": "nowhere", "bogus": 1}) == [
        "zi_m 9000.0 taken to 5000.0", "tow_route 'nowhere' left out"]
    s.lend({"seed": 8})  # lent twice: still the pilot's under it
    assert (s.seed, s.zi_m) == (8, 5000.0)
    assert (s.as_dict()["seed"], s.as_dict()["zi_m"]) == (2, 1500.0)
    assert s.as_dict().keys() == config.DEFAULTS.keys()
    s.lend({"seed": s.pilots("seed")})  # given back
    assert s.seed == 2 and "seed" not in s.lent
    s.update({"zi_m": 5000.0})  # chosen by the pilot, though it is the value lent
    assert s.as_dict()["zi_m"] == 5000.0 and not s.lent


def test_a_lent_setting_changed_by_an_instruments_window_is_the_pilots():
    s = config.Settings({"computer_enabled": False})
    s.lend({"computer_enabled": True, "maccready_ms": 3.0})
    s.maccready_ms = 3.5  # set in place, as the MacCready commands and the windows do
    assert s.as_dict()["maccready_ms"] == 3.5 and s.as_dict()["computer_enabled"] is False
    s.lend({"maccready_ms": 1.0})
    assert s.as_dict()["maccready_ms"] == 3.5


def test_a_hand_edited_settings_file_says_what_it_left_out(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"wstar_ms": NaN, "zi_m": 9000, "sky": "default"}')
    s, how = config.load_settings(str(path))
    assert s.wstar_ms == config.DEFAULTS["wstar_ms"] and s.zi_m == 5000.0 and s.sky == "default"
    assert "wstar_ms nan left out" in how and "zi_m 9000 taken to 5000.0" in how


def test_the_maps_tiles_must_be_a_web_address_with_the_tiles_place_and_an_attribution():
    other = "https://tile.example.org/{z}/{x}/{y}.png?key=abc"
    assert config.Settings({"map_tiles": other}).map_tiles == other
    for bad in ("file:///C:/{z}/{x}/{y}.png", "https://tile.example.org/{z}/{x}.png", 3,
                'https://a"onload=x/{z}/{x}/{y}', "https://a b/{z}/{x}/{y}"):
        assert config.Settings({"map_tiles": bad}).map_tiles == config.DEFAULTS["map_tiles"]
    assert config.Settings({"map_attribution": " "}).map_attribution == config.DEFAULTS["map_attribution"]
    assert config.Settings({"map_attribution": "Tiles: someone"}).map_attribution == "Tiles: someone"
    assert config.Settings({"computer_view": "map"}).computer_view == "map"
    assert config.Settings({"computer_view": "thermal"}).computer_view == config.DEFAULTS["computer_view"]


def test_aircraft_treated_as_gliders_are_kept_by_file_name_in_any_case():
    s = config.Settings({"also_gliders": "VSL SF-25C.acf"})  # not a list: ignored
    assert s.also_gliders == [] and config.DEFAULTS["also_gliders"] == []
    s = config.Settings({"also_gliders": ["VSL SF-25C.acf", 3]})  # not all names: ignored
    assert s.also_gliders == []
    s.treat_as_glider("VSL SF-25C.acf", True)
    s.treat_as_glider("vsl sf-25c.ACF", True)  # once, whatever the case
    assert s.also_gliders == ["vsl sf-25c.ACF"] and s.treated_as_glider("VSL SF-25C.acf")
    assert config.DEFAULTS["also_gliders"] == []  # the default is not shared
    s.treat_as_glider("VSL SF-25C.acf", False)
    assert s.also_gliders == [] and not s.treated_as_glider("VSL SF-25C.acf")
    assert config.Settings({"also_gliders": ["A.acf"]}).as_dict()["also_gliders"] == ["A.acf"]


def test_missing_settings_file_is_created_with_defaults(tmp_path):
    path = tmp_path / "config.json"
    s, how = config.load_settings(str(path))
    assert path.exists() and "written" in how
    assert s.as_dict() == config.DEFAULTS
    path.write_text('{"wstar_ms": 2.0}')
    s, how = config.load_settings(str(path))
    assert s.wstar_ms == 2.0 and s.zi_m == config.DEFAULTS["zi_m"]
    path.write_text("[1, 2")
    s, how = config.load_settings(str(path))
    assert s.as_dict() == config.DEFAULTS and "unreadable" in how


# --- injector ----------------------------------------------------------------------

def state(lat=KHOB[0], lon=KHOB[1], agl=800.0, tas=28.0, alpha=0.0, beta=0.0, psi=90.0,
          phi=0.0, mass=541.0, t=19 * 3600.0, day=305):  # about solar noon at Hobbs, UTC
    s = AircraftState()
    s.lat, s.lon, s.agl_m, s.tas_ms = lat, lon, agl, tas
    s.alpha_deg, s.beta_deg, s.psi_deg, s.phi_deg = alpha, beta, psi, phi
    s.mass_kg, s.rho, s.sky_t_s, s.day = mass, 1.0, t, day
    return s


def injector(**settings):
    inj_ = Injector(config.Settings(settings), aircraft.DEFAULT_GEOMETRY)
    return inj_


def run(inj_, s):
    inj_.slow_update(s)
    return inj_.step(s, Injection())


def settled(inj_, s):
    """A slow update, and the new sky it began loaded and in use, as the plugin's frames do it."""
    inj_.slow_update(s)
    if inj_.pending is not None:
        while not inj_.build(math.inf):
            pass
        inj_.slow_update(s)


def test_the_sky_is_carried_by_the_wind_at_the_clouds_only_when_asked():
    def flown(**settings):
        inj_ = injector(**settings)
        inj_.sky_wind = (9.0, 0.0)  # at the clouds: it must not matter with the setting off
        s = state()
        s.wind_x_ms = 5.0
        for k in range(11):
            s.sky_t_s = 1000.0 + k
            inj_.carry(s)
        return inj_.drift.dlon_deg

    glider, clouds = flown(), flown(wind_at_clouds=True)
    assert clouds / glider == pytest.approx(9.0 / 5.0)


def test_with_no_wind_at_the_clouds_read_yet_the_wind_at_the_glider_carries_the_sky():
    inj_ = injector(wind_at_clouds=True)
    s = state()
    s.wind_x_ms = 5.0
    s.sky_t_s = 1000.0
    inj_.carry(s)
    assert inj_.drift.wind_e_ms == 5.0


def test_the_wind_at_the_clouds_does_not_depend_on_the_glider_when_they_have_a_level():
    def wind(agl, msl):
        inj_ = injector(wind_at_clouds=True)
        s = state(agl=agl)
        inj_.sky_wind_update(s, [1000.0, 3000.0], [10.0, 30.0], [270.0, 270.0], msl, 2000.0)
        return inj_.sky_wind

    low, high = wind(300.0, 1400.0), wind(1400.0, 2500.0)
    assert low == high
    assert low[0] == pytest.approx(20.0 * 0.514444)
    assert low[1] == pytest.approx(0.0, abs=1e-9)


def test_uniform_lift_delivers_the_power_of_rising_air_forward():
    inj_ = injector()
    inj_.uniform_ms = 1.5
    s = state(tas=33.0)
    out = run(inj_, s)
    # Along the path at alpha = beta = 0: all forward, i.e. negative faxil.
    assert out.faxil_n == pytest.approx(-541.0 * inj.G * 1.5 / 33.0)
    assert out.fside_n == pytest.approx(0.0) and out.fnrml_n == pytest.approx(0.0)
    assert out.w_span == 1.5 and out.roll_nm == 0.0


def test_force_follows_the_air_relative_velocity():
    inj_ = injector()
    inj_.uniform_ms = 1.0
    out = run(inj_, state(alpha=6.0))
    # Nose above the velocity: the velocity points below the nose.
    assert out.fnrml_n < 0.0 and out.faxil_n < 0.0
    out = run(inj_, state(beta=4.0))
    # X-Plane's beta > 0: nose right of the path, so the velocity is to the left.
    assert out.fside_n < 0.0
    assert math.hypot(out.faxil_n, out.fside_n, out.fnrml_n) == pytest.approx(out.force_n)


def test_no_force_on_the_ground_or_with_thermals_off():
    inj_ = injector()
    inj_.uniform_ms = 1.0
    out = run(inj_, state(tas=5.0))
    assert out.force_n == 0.0 and out.faxil_n == 0.0
    inj_ = injector(thermals_enabled=False)
    out = run(inj_, state())
    assert out.force_n == 0.0 and out.roll_nm == 0.0


def test_a_lift_that_is_not_a_number_or_far_too_strong_gives_no_force():
    for w in (math.nan, math.inf, -math.inf, 60.0):
        inj_ = injector()
        inj_.uniform_ms = w
        out = run(inj_, state())
        assert out.force_n == 0.0 and out.faxil_n == 0.0 and out.roll_nm == 0.0
    inj_ = injector()
    inj_.uniform_ms = 30.0  # the strongest core offline: still applied
    assert run(inj_, state()).force_n > 0.0


def test_more_lift_under_the_right_wing_rolls_left():
    inj_ = injector()
    inj_.debug_dwdy = 0.02
    out = run(inj_, state())
    assert out.roll_nm < 0.0  # X-Plane's L_plug_acf: positive rolls right
    inj_ = injector(roll_enabled=False)
    inj_.debug_dwdy = 0.02
    assert run(inj_, state()).roll_nm == 0.0


class SlopedLift:
    """A field whose lift rises northward, 0.02 m/s a metre: across the span of a glider flying east."""

    config = FieldConfig()

    def lift_at(self, e, n, z, t, wstar, zi, ground_m=None):
        return 1.0 + 0.02 * n


def test_the_wing_feel_multiplies_the_thermals_roll_and_not_the_turns_correction():
    def roll(gain, helix, r_rad):
        inj_ = injector(roll_gain=gain, helix_enabled=helix)
        s = state()  # heading east: the left wing is north, in more lift
        s.r_rad = r_rad
        settled(inj_, s)
        inj_.field = SlopedLift()
        return inj_.step(s, Injection()).roll_nm

    real = roll(1.0, False, 0.0)
    assert real > 0.0  # more lift under the left wing rolls right
    assert roll(3.0, False, 0.0) == pytest.approx(3.0 * real)
    assert injector().settings.roll_gain == 2.0  # noticeable by default
    # In a turn the correction is added once whatever the gain: it undoes the force's artifact.
    turn = roll(1.0, True, -0.25) - real
    assert turn != 0.0
    assert roll(3.0, True, -0.25) == pytest.approx(3.0 * real + turn)
    assert roll(0.0, True, -0.25) == pytest.approx(turn)


def test_a_wing_feel_out_of_bounds_is_brought_within_them():
    assert config.Settings({"roll_gain": 50.0}).roll_gain == 10.0
    assert config.Settings({"roll_gain": -1.0}).roll_gain == 0.0


def find_thermal_state(inj_, s):
    """Put the aircraft over the core of the nearest thermal."""
    inj_.slow_update(s)
    near = inj_.nearest
    assert near.distance_m >= 0.0
    b = math.radians(near.bearing_deg)
    e, n = inj_.frame.to_enu(s.lat, s.lon)
    lat, lon = inj_.frame.to_latlon(e + near.distance_m * math.sin(b),
                                    n + near.distance_m * math.cos(b))
    return state(lat=lat, lon=lon, agl=s.agl_m, t=s.sky_t_s, day=s.day)


def test_thermal_field_gives_lift_in_a_core_and_is_deterministic():
    a = injector(seed=3)
    s = find_thermal_state(a, state())
    out_a = run(a, s)
    assert out_a.w_centre == pytest.approx(a.nearest.core_ms, abs=1e-9)
    b = injector(seed=3)
    out_b = run(b, s)
    assert out_b.w_span == out_a.w_span and out_b.faxil_n == out_a.faxil_n
    c = injector(seed=4)
    assert run(c, s).w_span != out_a.w_span


def test_the_sky_comes_from_the_settings_by_name():
    plain = injector()  # the settings' default is the wide sky
    plain.slow_update(state())
    assert plain.field.config.sky is sky_named("wide_carriers")
    wide = injector(sky="wide_carriers")
    wide.slow_update(state())
    assert wide.field.config.sky is sky_named("wide_carriers")
    # Changing it in flight rebuilds the field, as the seed does.
    wide.settings.sky = "default"
    settled(wide, state())
    assert wide.field.config.sky is sky_named("default")
    assert wide.sky_index == SKY_NAMES.index("default")
    assert injector(sky="medium_carriers").sky_index == SKY_NAMES.index("medium_carriers")
    # config.json cannot give a name it does not know; set any other way, it is the default sky,
    # not a failure.
    other = injector(sky="nope")
    assert other.settings.sky == "wide_carriers"
    other.settings.sky = "nope"
    settled(other, state())
    assert other.field.config.sky is sky_named("default")


def test_x_planes_sky_widens_its_thermals_by_the_levels_stretch():
    """The level's stretch replaces its profile's for the field; the profile itself, shared with
    the other mode's Sky menu, is left as it was."""
    from types import SimpleNamespace
    from xp_gliding.engine.xpsky import LEVEL_KNOBS
    inj_ = injector()
    for sky, stretch, *_ in LEVEL_KNOBS.values():
        inj_.plan = SimpleNamespace(sky=sky, stretch=stretch)  # what _new_field reads of a SkyPlan
        field = inj_._new_field(state(), KHOB[0], KHOB[1], False, None, None)
        assert field.config.sky.carrier_stretch == stretch
        assert field.config.sky.cloud_base_zzi == sky_named(sky).cloud_base_zzi
    assert (sky_named("wide_carriers").carrier_stretch, sky_named("medium_carriers").carrier_stretch) == (2.0, 1.5)
    inj_.plan = None
    assert inj_._new_field(state(), KHOB[0], KHOB[1], False, None, None).config.sky is sky_named("wide_carriers")


def test_a_level_changed_in_flight_changes_the_width_and_normal_flight_takes_its_own_back():
    """Two levels share a profile and differ in width: a change of level in flight makes a new
    field all the same, and Normal flight after X-Plane's sky has its profile's width and the
    daily cycle's depth again (Gemini's and ChatGPT's audits, 2026-12-05)."""
    from types import SimpleNamespace
    from xp_gliding.engine.xpsky import LEVEL_KNOBS

    def plan(level):
        sky, stretch, wstar, areas, edges = LEVEL_KNOBS[level]
        return SimpleNamespace(sky=sky, stretch=stretch, areas=areas, edges=edges,
                               wstar_for=lambda zi_m, w=wstar: w)

    inj_ = injector(blue_day=True, sky="wide_carriers", areas_enabled=False)
    s = state()
    for level in ("low", "medium", "high", "medium", None, "low", None):
        inj_.plan = None if level is None else plan(level)
        settled(inj_, s)
        config = inj_.field.config
        if level is None:
            assert config.sky is sky_named("wide_carriers") and config.depth_cycle
        else:
            assert config.sky.carrier_stretch == LEVEL_KNOBS[level][1] and not config.depth_cycle
            assert config.sky.blue_stretch == LEVEL_KNOBS[level][1]  # between the clouds too
        s.sky_t_s += 1.0


@pytest.mark.parametrize("level", ["low", "medium", "high"])
def test_wider_blue_thermals_are_fewer_and_lift_as_much_air(level):
    """2026-12-06: a blue thermal at 0.75 gave nothing 75 m from its core 400 m above the ground,
    inside any glider's circle. As wide as the level's, fewer by the square, the sink the same."""
    from xp_gliding.engine.field import FieldConfig, mean_flux_gain
    from xp_gliding.engine.xpsky import LEVEL_KNOBS
    stretch = LEVEL_KNOBS[level][1]
    # The level's sky as it was before its blue thermals were widened, at 0.75 (2026-12-06)
    narrow = SkyProfile(carrier_stretch=sky_named(LEVEL_KNOBS[level][0]).carrier_stretch, blue_keep=0.15,
                        blue_gain=0.6, blue_stretch=0.75, cloud_base_zzi=0.75)
    before = narrow.with_carrier_stretch(stretch).without_carriers()
    after = before.with_blue_stretch(stretch)
    assert after.blue_stretch == stretch and after.blue_keep < before.blue_keep
    # The other mode's skies widened theirs too; X-Plane's sky gets the same from them.
    from_named = sky_named(LEVEL_KNOBS[level][0]).with_carrier_stretch(stretch).without_carriers()
    assert from_named.with_blue_stretch(stretch).blue_keep == pytest.approx(after.blue_keep)
    assert (after.carrier_stretch, after.carrier_keep) == (before.carrier_stretch, before.carrier_keep)
    flux = [mean_flux_gain(FieldConfig(seed=1, day=305, zi_m=1571.0, sky=sky)) for sky in (before, after)]
    assert flux[1] == pytest.approx(flux[0])
    with pytest.raises(ValueError):
        before.with_blue_stretch(0.0)


def test_sky_profiles_refuse_a_width_of_zero_or_not_a_number():
    for bad in (0.0, -1.0, math.nan, math.inf):
        with pytest.raises(ValueError):
            sky_named("medium_carriers").with_carrier_stretch(bad)
        with pytest.raises(ValueError):
            SkyProfile(blue_stretch=bad)


def test_lift_does_not_change_when_the_origin_moves():
    inj_ = injector()
    inj_.settings.recentre_m = 1000.0  # below what config.json may give, as a tool's dataref can
    s0 = state()
    inj_.slow_update(s0)
    origin = (inj_.frame.lat0, inj_.frame.lon0)
    far = state(lat=KHOB[0] + 0.03)  # ~3.3 km north
    s = find_thermal_state(inj_, far)
    assert (inj_.frame.lat0, inj_.frame.lon0) != origin
    moved = run(inj_, s).w_span
    fresh = injector()
    assert run(fresh, s).w_span == pytest.approx(moved, abs=1e-6)


def test_native_thermals_are_held_at_zero_and_restored():
    store = {"v": 0.62}
    guard = NativeThermalGuard(lambda: store["v"], lambda v: store.update(v=v), period_s=5.0)
    guard.want(True, 0.0)
    assert store["v"] == 0.0 and guard.saved == 0.62
    store["v"] = 1.0  # real weather rewrites it
    guard.want(True, 2.0)
    assert store["v"] == 1.0  # not checked every frame
    guard.want(True, 5.0)
    assert store["v"] == 0.0 and guard.saved == 1.0
    guard.want(False, 6.0)
    assert store["v"] == 1.0 and not guard.engaged


def real_drift(before, after):
    """Real weather changing by itself, in the fake fingerprints of these tests."""
    return before.startswith("real") and after.startswith("real")


def same_source(before, after):
    """Two fake fingerprints from the same source: "custom ..." both or "real ..." both."""
    return before.split()[0] == after.split()[0]


def guarded(rate, weather="custom A"):
    """A guard over a fake X-Plane rate and a fake weather fingerprint, engaged at t=0."""
    store = {"v": rate, "weather": weather}
    guard = NativeThermalGuard(lambda: store["v"], lambda v: store.update(v=v), period_s=5.0,
                               weather_key=lambda: store["weather"], drifts=real_drift, settle_s=120.0,
                               same_source=same_source)
    guard.want(True, 0.0)
    assert guard.saved == pytest.approx(rate) and store["v"] == 0.0
    return guard, store


def test_a_new_flight_with_a_new_weather_takes_its_rate_even_zero():
    # Found in X-Plane 12.4.4 (2026-11-29): a flight set to 0 after one set to 400 ft/min kept
    # 2.032 m/s, since a 0 read was taken for the guard's own write.
    guard, store = guarded(2.032)
    guard.renew()
    store["weather"] = "custom B"  # X-Plane put the new flight's weather, rate 0
    guard.want(True, 1.0)
    assert guard.saved == 2.032  # settled at the next look, not at once
    guard.want(True, 5.0)
    assert guard.engaged and guard.saved == 0.0
    guard.want(False, 6.0)
    assert store["v"] == 0.0  # nothing of the last flight written back


@pytest.mark.parametrize("why", ["another airport, same weather", "a new aircraft, same weather",
                                 "the plugin put the glider near a cloud"])
def test_a_new_flight_with_the_same_weather_keeps_the_rate(why):
    # Audit 2026-11-29: forgetting on every new-flight message lost 2.032 m/s to the guard's own 0.
    guard, store = guarded(2.032)
    guard.renew()
    guard.want(True, 5.0)
    assert guard.saved == 2.032 and store["v"] == 0.0
    guard.want(False, 6.0)
    assert store["v"] == 2.032


def test_a_new_flight_settles_on_release_too():
    guard, store = guarded(2.032)
    guard.renew()
    store["weather"] = "custom B"
    guard.want(False, 1.0)  # a powered aircraft loaded: given back before the next look
    assert store["v"] == 0.0 and not guard.engaged
    guard, store = guarded(2.032)
    guard.renew()
    guard.want(False, 1.0)
    assert store["v"] == 2.032


def test_a_new_flight_with_its_own_positive_rate_takes_it():
    guard, store = guarded(2.032)
    guard.renew()
    store["v"], store["weather"] = 0.52, "real"
    guard.want(True, 5.0)
    assert guard.saved == 0.52 and store["v"] == 0.0


def test_a_rate_set_a_moment_ago_is_neither_reported_stale_nor_overwritten():
    # Audit 2026-11-29: 0.8 set with 2.032 saved and the next look 5 s away read 2.032 and
    # wrote it back over 0.8 on release.
    guard, store = guarded(2.032)
    store["v"] = 0.8
    assert guard.rate() == 0.8 and store["v"] == 0.0  # the read command looks
    store["v"] = 1.2
    guard.want(False, 1.0)  # and the release
    assert store["v"] == 1.2 and not guard.engaged
    store["v"] = 0.7
    assert guard.rate() == 0.7  # not engaged: X-Plane's own


def test_a_zero_the_guard_wrote_keeps_the_rate_and_real_weather_drift_is_followed():
    guard, store = guarded(0.62, weather="real 1")
    store["weather"] = "real 2"  # real weather changes slowly between looks, no new flight
    guard.want(True, 5.0)
    assert guard.saved == 0.62 and guard.rate() == 0.62
    guard.renew()  # a new flight soon after, same weather as at the last look
    guard.want(True, 10.0)
    assert guard.saved == 0.62


def test_a_new_weather_after_real_weather_moved_brings_its_own_zero():
    # Gemini's audit, 2026-12-03: real weather updated itself, then the pilot chose a weather with
    # no rate; the rate had been kept under the first real fingerprint and was not taken for the
    # old weather's, and 0.62 m/s stayed.
    guard, store = guarded(0.62, weather="real 1")
    store["weather"] = "real 2"
    guard.want(True, 5.0)
    assert guard.saved == 0.62 and not guard.waiting
    store["weather"] = "custom B"  # the pilot's, rate 0
    guard.want(True, 10.0)
    assert guard.saved == 0.62 and guard.waiting  # X-Plane may still write its rate
    guard.weather_settled()
    assert guard.saved == 0.0 and not guard.waiting


def test_the_weather_windows_zero_given_back_keeps_the_rate():
    # Juan Luis's flight, 2026-12-06: the window shows the guard's 0 and writes it back with the
    # rest; changing only the wind lost 400 ft/min (2.032 m/s), and the level's default came.
    guard, store = guarded(2.032)
    store["weather"] = "custom B"  # the wind changed, the rate field left at the 0 it showed
    guard.want(True, 5.0)
    assert guard.saved == 2.032 and not guard.waiting
    guard.weather_settled()
    guard.want(True, 200.0)
    assert guard.saved == 2.032 and guard.rate() == 2.032
    store["weather"], store["v"] = "custom C", 1.0  # a rate typed in the window is taken
    guard.want(True, 205.0)
    assert guard.saved == 1.0 and store["v"] == 0.0
    guard.want(False, 206.0)
    assert store["v"] == 1.0


def test_a_new_weather_seen_by_the_guard_alone_settles_to_zero_after_a_while():
    # Gemini's audit, 2026-12-03: a weather changed in a normal flight, or while X-Plane's sky was
    # interrupted (a level changed, a jump), was never settled, and kept the last weather's rate.
    # Since 2026-12-06 only a change of source waits (real weather turned on or off).
    guard, store = guarded(2.032)
    store["weather"] = "real 1"
    guard.want(True, 5.0)
    assert guard.saved == 2.032 and guard.waiting
    guard.want(True, 120.0)
    assert guard.saved == 2.032  # 115 s since it was seen
    guard.want(True, 125.0)
    assert guard.saved == 0.0 and not guard.waiting
    guard.want(False, 126.0)
    assert store["v"] == 0.0


def test_a_rate_that_comes_after_the_new_weather_is_taken():
    guard, store = guarded(2.032)
    store["weather"] = "custom B"
    guard.want(True, 5.0)
    store["v"] = 1.5  # X-Plane writes the new weather's rate at its next update
    guard.want(True, 40.0)
    assert guard.saved == 1.5 and store["v"] == 0.0 and not guard.waiting
    guard.weather_settled()
    assert guard.saved == 1.5


def test_given_back_while_a_new_weather_waits_for_its_rate_gives_zero():
    # Gemini's audit, 2026-12-03: Enabled unticked during the change wrote the old weather's rate
    # over the new one's.
    guard, store = guarded(0.62)
    store["weather"] = "real 1"
    guard.want(True, 5.0)
    guard.want(False, 6.0)
    assert store["v"] == 0.0 and not guard.engaged
    guard.want(True, 7.0)  # ticked again: X-Plane's value for the new weather
    assert guard.saved == 0.0


def test_a_second_change_before_the_first_settled_brings_its_own_rate():
    # Gemini's audit, 2026-12-03: W1 -> W2 (1.5) -> W3 (0) kept 1.5 on W3; W1 -> W2 -> W1 with a
    # new 3.0 lost it to 0, its fingerprint being the one before the first change.
    guard, store = guarded(0.62, weather="custom 1")
    store["weather"], store["v"] = "real 2", 1.5
    guard.want(True, 5.0)
    assert guard.saved == 1.5
    store["weather"] = "custom 3"
    guard.want(True, 10.0)
    guard.weather_settled()
    assert guard.saved == 0.0
    guard, store = guarded(0.62, weather="custom 1")
    store["weather"] = "custom 2"
    guard.want(True, 5.0)
    store["weather"], store["v"] = "custom 1", 3.0
    guard.want(True, 10.0)
    guard.weather_settled()
    assert guard.saved == 3.0


def test_turning_real_weather_on_is_a_new_weather():
    guard, store = guarded(2.032, weather="custom A")
    store["weather"] = "real 1"
    guard.want(True, 5.0)
    assert guard.waiting
    guard.weather_settled()
    assert guard.saved == 0.0


@pytest.mark.parametrize("bad", [math.nan, -1.0, math.inf])
def test_a_rate_that_is_not_a_rate_is_not_saved(bad):
    guard, store = guarded(2.032)
    store["v"] = bad
    guard.want(True, 5.0)
    assert guard.saved == 2.032
    store2 = {"v": bad}
    other = NativeThermalGuard(lambda: store2["v"], lambda v: store2.update(v=v))
    other.want(True, 0.0)
    assert other.saved == 0.0 and other.rate() == 0.0


@pytest.mark.parametrize("field, bad", [("mass_kg", math.nan), ("tas_ms", math.nan), ("alpha_deg", math.nan),
                                        ("beta_deg", math.inf), ("mass_kg", math.inf)])
def test_a_reading_that_is_not_a_number_gives_no_force_that_frame(field, bad):
    # With the edges and the roll off, nothing else would catch it: X-Plane would get NaN.
    inj_ = injector(edge_enabled=False, roll_enabled=False, helix_enabled=False)
    inj_.uniform_ms = 2.0
    s = state()
    setattr(s, field, bad)
    out = run(inj_, s)
    assert (out.faxil_n, out.fside_n, out.fnrml_n, out.roll_nm) == (0.0, 0.0, 0.0, 0.0)
    assert inj_.bad_frames == 1
    setattr(s, field, getattr(state(), field))  # good again: the force comes back
    assert run(inj_, s).faxil_n < 0.0 and inj_.bad_frames == 1  # pushed forward, along the path


def test_a_force_that_overflows_is_not_handed_to_x_plane():
    # Every reading finite, but m * g is not: nothing reaches X-Plane, and the frame is counted.
    inj_ = injector(edge_enabled=False, roll_enabled=False, helix_enabled=False)
    inj_.uniform_ms = 2.0
    out = run(inj_, state(mass=1e308))
    assert (out.faxil_n, out.fside_n, out.fnrml_n, out.roll_nm) == (0.0, 0.0, 0.0, 0.0)
    assert inj_.bad_frames == 1


@pytest.mark.parametrize("field", ["lat", "lon", "agl_m", "msl_m", "psi_deg", "phi_deg", "r_rad", "rho",
                                   "t_zulu_s", "t_local_s", "wind_x_ms", "wind_z_ms"])
def test_every_reading_is_checked_before_it_is_used(field):
    inj_ = injector()
    s = state()
    assert inj_.readings_ok(s) and inj_.bad_frames == 0
    setattr(s, field, math.nan)
    assert not inj_.readings_ok(s) and inj_.bad_frames == 1


def test_helix_correction_rolls_out_of_a_climbing_turn():
    # Uniform lift in a left turn (yaw rate < 0): the energy force makes the glider
    # climb relative to the air, which would overbank it; the correction rolls right.
    inj_ = injector()
    inj_.uniform_ms = 2.0
    s = state(phi=-35.0)
    s.r_rad = -0.25
    out = run(inj_, s)
    assert out.dw_dy_helix == pytest.approx(2.0 * -0.25 / 28.0)
    assert out.roll_nm > 0.0
    s.r_rad = 0.25  # right turn: rolls left
    assert run(inj_, s).roll_nm < 0.0
    off = injector(helix_enabled=False)
    off.uniform_ms = 2.0
    assert run(off, s).roll_nm == 0.0


# --- how high each cloud is --------------------------------------------------------------------


class Ground:
    """A ground that counts its readings."""

    def __init__(self, height=1000.0):
        self.height = height
        self.reads = 0

    def __call__(self, lat, lon):
        self.reads += 1
        return self.height


def cloud_thermal(lat=-33.4, lon=-70.5, birth=1000.0):
    return Thermal(lat, lon, birth, birth + 1800.0, 2.0, 1.2)


def heights_over(ground, level=2000.0):
    heights = CloudHeights(ground, CloudParams())
    heights.level_m = level
    return heights


def test_a_cloud_stands_at_the_level_or_clear_of_the_ground():
    assert heights_over(Ground(1000.0)).base_m(cloud_thermal(), 1500.0, AirDrift()) == 2000.0
    assert heights_over(Ground(2500.0)).base_m(cloud_thermal(), 1500.0, AirDrift()) == 2800.0


def test_the_field_and_the_catalog_get_the_same_height_for_the_same_thermal():
    ground = Ground(2500.0)
    heights = heights_over(ground)
    first = heights.base_m(cloud_thermal(), 1500.0, AirDrift())
    reads = ground.reads
    assert reads >= 5
    ground.height = 900.0  # had it read again, the answer would change
    assert heights.base_m(cloud_thermal(), 1900.0, AirDrift()) == first
    assert ground.reads == reads
    assert heights.base_m(cloud_thermal(birth=1001.0), 1900.0, AirDrift()) == 2000.0  # another one


def test_a_thermal_with_no_cloud_goes_by_the_level_and_reads_no_ground():
    ground = Ground(2500.0)
    heights = heights_over(ground)
    blue = Thermal(-33.4, -70.5, 1000.0, 1100.0, 0.5, 0.6)  # weak, and short-lived
    assert not carries_cloud(blue, CloudParams())
    assert heights.base_m(blue, 1050.0, AirDrift()) == 2000.0
    assert heights.floor_m(blue, 1050.0, AirDrift(), 0.75, 2000.0) == 500.0
    assert ground.reads == 0


def test_a_floor_puts_the_cloud_at_the_skys_share_of_zi():
    heights = heights_over(Ground(2500.0))
    assert heights.floor_m(cloud_thermal(), 1500.0, AirDrift(), 0.75, 2000.0) == 2800.0 - 1500.0


def test_a_thermal_born_shallower_has_its_cloud_and_floor_lower():
    heights = heights_over(Ground(1000.0), level=2500.0)
    heights.span_m = 1500.0  # 0.75 of zi 2000 over ground at 1000 m
    th = cloud_thermal()
    th.depth = 0.8
    assert heights.level_of(th) == pytest.approx(2200.0)
    assert heights.base_m(th, 1500.0, AirDrift()) == pytest.approx(2200.0)
    # The floor still puts the cloud at the sky's share of the thermal's own zi: on the ground.
    assert heights.floor_m(th, 1500.0, AirDrift(), 0.75, 2000.0) == pytest.approx(1000.0)


def test_a_thermal_born_shallower_still_clears_high_ground():
    heights = heights_over(Ground(2500.0), level=2500.0)
    heights.span_m = 1500.0
    th = cloud_thermal()
    th.depth = 0.8
    assert heights.base_m(th, 1500.0, AirDrift()) == 2800.0
    assert heights.floor_m(th, 1500.0, AirDrift(), 0.75, 2000.0) == pytest.approx(2800.0 - 1200.0)


def test_a_new_sky_forgets_every_height_and_says_so():
    ground = Ground(2500.0)
    heights = heights_over(ground)
    heights.base_m(cloud_thermal(), 1500.0, AirDrift())
    resets = heights.resets
    heights.reset()
    assert heights.level_m is None and heights.resets == resets + 1
    heights.level_m = 3000.0
    ground.height = 900.0
    assert heights.base_m(cloud_thermal(), 1500.0, AirDrift()) == 3000.0


def test_the_heights_do_not_grow_without_end():
    heights = heights_over(Ground(1000.0))
    drift = AirDrift()
    for k in range(MAX_BASES + 10):
        heights.base_m(cloud_thermal(birth=1000.0 + k), 1500.0, drift)
    assert len(heights._bases) <= MAX_BASES


def drift_until(t, wind_e_ms=10.0, lat=-33.4):
    """A sky carried by a steady wind from t 1000 (the thermal's birth) to t."""
    drift = AirDrift()
    k = 1000.0
    while k <= t:
        drift.advance(wind_e_ms, 0.0, lat, k)
        k += 5.0
    return drift


def test_a_clouds_height_does_not_depend_on_when_it_is_first_asked_for():
    # A ridge the cloud drifts over early in its life, between t 1300 and 1500: asked for later,
    # once past it, the cloud must still clear it, or the same sky would differ by when it loaded.
    th = cloud_thermal()
    west = drift_until(1300.0).to_ground(th.lat, th.lon)[1]
    east = drift_until(1500.0).to_ground(th.lat, th.lon)[1]
    ridge = lambda lat, lon: 3000.0 if west <= lon <= east else 1000.0  # noqa: E731
    early = heights_over(ridge).base_m(th, 1200.0, drift_until(1200.0))
    late = heights_over(ridge).base_m(th, 2000.0, drift_until(2000.0))
    assert early == late == pytest.approx(3300.0)


def test_a_full_list_of_heights_forgets_the_clouds_gone_and_keeps_those_in_the_sky():
    ground = Ground(2500.0)
    heights = heights_over(ground)
    live = cloud_thermal(birth=10000.0)
    assert heights.base_m(live, 10500.0, AirDrift()) == 2800.0
    for k in range(MAX_BASES):  # all gone from the sky by t 10500
        heights.base_m(cloud_thermal(birth=-float(k)), 10500.0, AirDrift())
    assert len(heights._bases) < MAX_BASES
    ground.height = 900.0  # had it been worked out again, the answer would change
    assert heights.base_m(live, 10500.0, AirDrift()) == 2800.0


def test_a_ground_not_loaded_is_counted_and_the_cloud_stays_at_the_level():
    heights = heights_over(lambda lat, lon: None)
    assert heights.base_m(cloud_thermal(), 1500.0, AirDrift()) == 2000.0
    assert heights.misses >= 5


def test_with_no_heights_the_injector_gives_no_floors_and_nothing_changes():
    injector = Injector(config.Settings(), aircraft.DEFAULT_GEOMETRY)
    s = AircraftState()
    s.lat, s.lon, s.agl_m, s.msl_m, s.tas_ms, s.mass_kg, s.t_zulu_s, s.t_local_s, s.sky_t_s, s.day = (
        -33.4, -70.5, 1400.0, 5000.0, 28.0, 541.0, 43200.0, 43200.0, 43200.0, 305)
    injector.slow_update(s)
    assert all(th.floor_m is None for th in injector.field.thermals())
    assert injector.nearest.floor_m == -1.0
    assert injector._ground(s) is None


def test_weather_base_reads_twice_then_keeps():
    from xp_gliding.adapter.core import WEATHER_REREAD_S, WeatherBase
    w = WeatherBase()
    w.reset(10.0)
    assert not w.due(9.0) and w.due(10.0)
    assert w.take(1200.0, 10.0) and w.base_m == 1200.0
    assert not w.due(10.0 + WEATHER_REREAD_S - 1.0) and w.due(10.0 + WEATHER_REREAD_S)
    assert not w.take(1250.0, 100.0) and w.base_m == 1200.0  # too close to be worth a new sky
    assert not w.due(1e6)


def test_weather_base_keeps_asking_until_it_has_data():
    from xp_gliding.adapter.core import WEATHER_REREAD_S, WEATHER_RETRY_S, WeatherBase
    w = WeatherBase()
    w.reset(0.0)
    for k in range(3):
        assert w.due(k * WEATHER_RETRY_S)
        assert not w.take(None, k * WEATHER_RETRY_S)
        assert not w.due(k * WEATHER_RETRY_S + WEATHER_RETRY_S - 1.0)
    assert w.published_m == -1.0
    assert w.take(900.0, 30.0) and not w.due(30.0 + WEATHER_REREAD_S - 1.0)
    assert w.due(30.0 + WEATHER_REREAD_S)  # the one more reading, as after a first base
    assert not w.take(950.0, 30.0 + WEATHER_REREAD_S) and not w.due(1e6)


def test_zi_follows_the_weather_only_when_it_is_on():
    st = config.Settings()
    injector = Injector(st, aircraft.DEFAULT_GEOMETRY)
    injector.weather.take(1500.0, 0.0)
    assert injector.zi_m == st.zi_m
    st.weather_base_enabled = True
    assert injector.zi_m == pytest.approx(1500.0 / sky_named(st.sky).cloud_base_zzi)


def test_the_field_is_made_for_the_zi_in_use_and_made_again_when_it_changes():
    st = config.Settings({"weather_base_enabled": True})
    inj_ = Injector(st, aircraft.DEFAULT_GEOMETRY)
    inj_.slow_update(state())
    assert inj_.field.config.zi_m == st.zi_m == 2000.0
    inj_.weather.take(3000.0, 0.0)
    settled(inj_, state())
    assert inj_.field.config.zi_m == pytest.approx(inj_.zi_m) == pytest.approx(4000.0)
    assert inj_.field.config.density_per_km2 == pytest.approx(4.5 / 4.0, rel=0.03)


def test_a_new_zi_loads_over_several_frames_while_the_old_sky_flies_on():
    st = config.Settings({"weather_base_enabled": True, "seed": 3})
    inj_ = Injector(st, aircraft.DEFAULT_GEOMETRY)
    s = find_thermal_state(inj_, state())
    s.msl_m = s.agl_m  # over the sea
    inj_.heights = heights_over(Ground(0.0), level=None)
    old = inj_.field
    lift = run(inj_, s).w_centre
    assert lift > 1.0
    inj_.weather.take(3000.0, 0.0)  # a new zi: another sky, at the same place and time
    inj_.slow_update(s)
    assert inj_.field is old and inj_.building and inj_.pending.config.zi_m == pytest.approx(4000.0)
    # The same thermal, read at the new zi while the new sky loads: its core 18 % stronger
    # stretched shape and all, 25 % with its core kept (updraft.stretch_core, 2026-12-08).
    flying = inj_.step(s, Injection()).w_centre
    assert flying == pytest.approx(lift, rel=0.3)
    frames = 0
    while not inj_.build(0.0):  # a tile or slot a frame
        frames += 1
        assert inj_.field is old
        assert inj_.step(s, Injection()).w_centre == flying
    assert frames > 10 and inj_.field is old and not inj_.building
    new = inj_.pending
    inj_.slow_update(s)  # the next slow update puts it in use, the floors near the glider set
    assert inj_.field is new and inj_.pending is None and inj_.builds == 1
    assert inj_.frame is new.frame
    assert inj_.heights.level_m == pytest.approx(3000.0)
    e, n = inj_.sky_position(s)
    assert all(t.floor_m is not None for t in new.thermals() if math.hypot(t.e - e, t.n - n) < 3000.0)
    while inj_.loading_ahead:  # and the rest in the frames after
        inj_.load_ahead(0.0005)
    assert all(t.floor_m is not None for t in new.thermals())


def test_a_sky_that_changes_back_while_it_loads_is_forgotten_and_a_jump_loads_at_once():
    st = config.Settings({"weather_base_enabled": True})
    inj_ = Injector(st, aircraft.DEFAULT_GEOMETRY)
    s = state()
    inj_.slow_update(s)
    old = inj_.field
    st.zi_m = 2500.0
    inj_.slow_update(s)
    assert inj_.building
    st.zi_m = 2000.0  # back to the sky in use
    inj_.slow_update(s)
    assert inj_.pending is None and inj_.field is old
    st.zi_m = 2500.0
    inj_.slow_update(s)
    assert inj_.building
    inj_.slow_update(state(lat=KHOB[0] + 0.2))  # 22 km away: a jump, its sky at once
    assert inj_.pending is None and inj_.field is not old and inj_.field.config.zi_m == 2500.0
    assert inj_.builds == 2


def test_the_second_weather_reading_is_over_the_first_ones_ground():
    from xp_gliding.adapter.core import WEATHER_REREAD_S, WeatherBase
    w = WeatherBase()
    w.reset(0.0)
    heights, temps = [0.0, 1000.0, 2000.0], [20.0, 13.5, 7.0]
    dews = [10.0, 8.0, 6.0]
    assert w.read(500.0, heights, temps, dews, 0.0)
    first = w.base_m
    # The glider flew over 600 m of rising ground: the weather is the same, so the base is too.
    assert not w.read(1100.0, heights, temps, dews, WEATHER_REREAD_S)
    assert w.base_m == first and w.ground_m == 500.0


def test_a_second_weather_reading_over_higher_ground_does_not_lift_the_sky_by_it():
    # Started over the sea; 90 s later over ground 600 m higher, the air moister: the new base is
    # over the first reading's ground, and the sky's level stands on that ground, not the new one.
    from xp_gliding.adapter.core import WEATHER_REREAD_S
    st = config.Settings({"weather_base_enabled": True})
    inj_ = Injector(st, aircraft.DEFAULT_GEOMETRY)
    inj_.heights = heights_over(Ground(0.0), level=None)
    heights = [0.0, 1000.0, 2000.0, 3000.0]
    temps = [20.0, 13.5, 7.0, 0.5]
    s = state(agl=500.0)
    s.msl_m = 500.0
    assert inj_.weather.read(0.0, heights, temps, [6.0, 4.0, 2.0, 0.0], 0.0)
    inj_.slow_update(s)
    first = inj_.weather.base_m
    assert inj_.heights.level_m == pytest.approx(first)
    s.agl_m, s.msl_m = 500.0, 1100.0  # 600 m of ground climbed
    assert inj_.weather.read(600.0, heights, temps, [12.0, 9.0, 6.0, 3.0], WEATHER_REREAD_S)
    second = inj_.weather.base_m
    assert second < first - 100.0
    settled(inj_, s)
    assert inj_.heights.level_m == pytest.approx(second)  # 0 m MSL + the new base


def test_without_the_weather_a_new_sky_stands_on_the_ground_under_the_aircraft():
    inj_ = injector()
    inj_.heights = heights_over(Ground(0.0), level=None)
    s = state(agl=500.0)
    s.msl_m = 1100.0
    inj_.slow_update(s)
    assert inj_.heights.level_m == pytest.approx(600.0 + inj_.heights.span_m)


# --- the kick's clock -----------------------------------------------------------

class _Steps:
    """Stands in for the kick's filter and the edge's bumps: keeps the dt of each step."""

    def __init__(self):
        self.dts = []

    def step(self, *args):
        self.dts.append(args[-2] if len(args) == 3 else args[-1])  # kick: (w, dt, tau)
        return 0.0

    def reset(self):
        pass


def _kick_dts(monkeypatch, sim_per_wall, frames=150, frame_s=1.0 / 60.0, quantum=0.0):
    """The kick's and the bumps' dt over `frames` frames at `sim_per_wall` time acceleration."""
    import types

    from xp_gliding.adapter import core
    wall = [100.0]
    monkeypatch.setattr(core, "time", types.SimpleNamespace(perf_counter=lambda: wall[0]))
    inj_ = injector()
    inj_.kick, inj_.turbulence = _Steps(), _Steps()
    s = state()
    t0 = s.sky_t_s
    for k in range(frames):
        wall[0] = 100.0 + k * frame_s
        t = t0 + k * frame_s * sim_per_wall
        s.sky_t_s = round(t / quantum) * quantum if quantum else t
        inj_._kick(s, 1.0, 1.0, 1.0, 1.0)
    return inj_, inj_.kick.dts, inj_.turbulence.dts


def test_at_1x_the_kick_steps_on_the_wall_clock(monkeypatch):
    # The sky's clock in single precision's 3.9 ms steps at 19:00 UTC: still read as 1x.
    _, kick, bumps = _kick_dts(monkeypatch, 1.0, quantum=2.0 ** -8)
    assert kick[0] == 0.0
    assert all(dt == pytest.approx(1.0 / 60.0) for dt in kick[1:])
    assert bumps == kick


def test_at_2x_the_kick_steps_on_simulated_time_after_a_second(monkeypatch):
    inj_, kick, bumps = _kick_dts(monkeypatch, 2.0, quantum=2.0 ** -8)
    assert inj_.sim_rate.rate == pytest.approx(2.0, rel=0.01)
    assert all(dt == pytest.approx(1.0 / 60.0) for dt in kick[1:60])  # measuring
    assert all(dt == pytest.approx(2.0 / 60.0, rel=0.01) for dt in kick[61:])
    assert bumps == kick


def test_a_clock_set_by_hand_or_a_pause_leaves_the_rate_alone():
    from xp_gliding.adapter.core import SimRate
    r = SimRate()
    r.update(0.0, 1000.0)
    assert r.update(1.0, 1004.0) == 4.0
    r.update(2.0, 1004.0 + 3600.0)  # the pilot set the clock an hour on
    assert r.rate == 4.0
    r.update(3.0, 1004.0 + 3600.0 - 7200.0)  # and back
    assert r.rate == 4.0
    r.update(4.0, math.nan)
    assert r.rate == 4.0
    # A pause: the restart after the gap measures from after it, not across it.
    r.restart()
    r.update(30.0, 9000.0)
    assert r.update(31.0, 9001.0) == 1.0


# --- a settings file with a mistake in it -------------------------------------------------------

OWN = {"wstar_ms": 4.0, "also_gliders": ["avión.acf"]}


def test_settings_saved_with_a_mark_first_are_read(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(OWN, ensure_ascii=False), encoding="utf-8-sig")
    s, how = config.load_settings(str(path))
    assert (s.wstar_ms, s.also_gliders) == (4.0, ["avión.acf"]) and not (tmp_path / "config.json.bad").exists()


@pytest.mark.parametrize("raw", [(json.dumps(OWN)[:-1] + ",}").encode(), json.dumps(OWN, ensure_ascii=False).encode("latin-1"),
                                 b"[" * 100_000, b"[1, 2]"])
def test_a_settings_file_not_understood_is_kept_before_it_is_written_over(tmp_path, raw):
    path = tmp_path / "config.json"
    path.write_bytes(raw)
    s, how = config.load_settings(str(path))
    assert s.as_dict() == config.Settings().as_dict() and "config.json.bad" in how
    assert config.save_settings(s, str(path)) is None
    assert (tmp_path / "config.json.bad").read_bytes() == raw and json.loads(path.read_text(encoding="utf-8"))["wstar_ms"] == 3.0


def test_an_empty_settings_file_does_not_take_the_place_of_the_one_kept(tmp_path):
    (tmp_path / "config.json").write_bytes(b"")
    (tmp_path / "config.json.bad").write_bytes(b"{the pilot's}")
    assert config.load_settings(str(tmp_path / "config.json"))[0].wstar_ms == 3.0
    assert (tmp_path / "config.json.bad").read_bytes() == b"{the pilot's}"


@pytest.mark.parametrize("values", [{"seed": 10 ** 400}, {"wstar_ms": 10 ** 400}, {"computer_window": [10 ** 400, 0, 1, 1]},
                                    {"computer_window": [float("nan"), 5, 9, 1]}])
def test_a_number_without_measure_is_left_out(tmp_path, values):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    assert config.load_settings(str(path))[0].as_dict() == config.Settings().as_dict()


def test_numbers_that_are_not_numbers_in_an_aircraft_file_give_no_geometry():
    parts = aircraft.parse_wing_parts(ASK21_ACF.splitlines())
    for name in ("_semilen_SEG", "_Croot", "_Ctip", "_part_x"):
        wrong = {i: dict(p) for i, p in parts.items()}
        wrong[0][name] = math.nan
        geometry = aircraft.geometry_from_parts(wrong)
        assert geometry is None or math.isfinite(geometry.span_m + geometry.area_m2 + geometry.taper), name


def test_while_another_sky_is_built_the_old_one_is_read_with_its_own_depth():
    """With the new depth the sink between the old thermals reached 1 m/s for half a second."""
    inj_ = injector(zi_m=1333.0)
    s = state(agl=600.0)
    settled(inj_, s)
    before = inj_.step(s, Injection()).w_centre
    inj_.settings.zi_m = 3500.0
    inj_.slow_update(s)
    assert inj_.pending is not None and inj_.zi_m == 3500.0 and inj_.field_zi_m == 1333.0
    assert inj_.step(s, Injection()).w_centre == pytest.approx(before)
    settled(inj_, s)
    assert inj_.field_zi_m == 3500.0


def test_unticking_the_thermals_inside_one_gives_no_kick():
    """The lift gone from one frame to the next was taken for an edge: a kick of 1 g, and a roll that
    lasted seconds (Gemini's audit before 3.0)."""
    inj_ = injector(edge_enabled=True)
    s = state()
    settled(inj_, s)
    out = Injection()
    inj_.step(s, out)
    inj_.kick.low = 2.0
    inj_.turbulence.gradient = 0.05
    inj_.settings.thermals_enabled = False
    s.sky_t_s += 1 / 60
    inj_.step(s, out)
    assert out.kick_n == 0.0 and out.roll_nm == 0.0


def test_a_second_settings_file_not_understood_does_not_take_the_place_of_the_first(tmp_path):
    path = tmp_path / "config.json"
    names = []
    for raw in (b'{"seed": 17,}', b'{"seed": 17,}', b"{", b'{"seed": 17,}', b"{"):  # the same one is not kept twice
        path.write_bytes(raw)
        names.append(config.load_settings(str(path))[1].rsplit("config.json", 1)[1])
    assert names == [".bad", ".bad", ".bad2", ".bad", ".bad2"]
    assert (tmp_path / "config.json.bad").read_bytes() == b'{"seed": 17,}' and (tmp_path / "config.json.bad2").read_bytes() == b"{"
    assert len(list(tmp_path.iterdir())) == 3
