"""The adventures' page (adapter/adventure_window.py, adapter/adventure_card.py), with a fake browser, and the
folder of the pilot's own adventures."""
import json
import pathlib
import re
import shutil
import time

import pytest

from test_computer import add_browser, start
from test_plugin_smoke import add_flights, command, dataref, fly_to, only_two_adventures, run_adventure
from xp_gliding.adapter import adventure as adv
from xp_gliding.adapter import adventure_card as ac
from xp_gliding.nav.snapshot import snapshot_json

PACKAGE = pathlib.Path(adv.__file__).parent.parent
SHIPPED = PACKAGE / "assets" / "adventures"
SANTIAGO, BISHOP = SHIPPED / "santiago-first-triangle", SHIPPED / "bishop-first-wave"
PLANES = ("Schleicher ASK 21/ASK21.acf", "Piper PA-18 Super Cub/PA-18-150.acf")


def prepare(tmp_path, monkeypatch, **kw):
    pi, xp, data = start(tmp_path, monkeypatch, **kw)
    add_flights(pi, xp, data, tmp_path)
    tug = tmp_path / "Aircraft" / "Laminar Research" / PLANES[1]
    tug.parent.mkdir(parents=True)
    tug.write_text("")
    return pi, xp, data


@pytest.fixture
def page(tmp_path, monkeypatch):
    pi, xp, data = prepare(tmp_path, monkeypatch)
    only_two_adventures(pi, monkeypatch)
    yield pi, xp, data
    pi.XPluginDisable()
    pi.XPluginStop()
    assert not [w for w in xp.windows.values() if "adventures" in str(w["url"])]


def windows(xp):
    return {wid: w for wid, w in xp.windows.items() if "adventures.html" in str(w["url"])}


def call(xp, name, request=None):
    (wid, w), = windows(xp).items()
    return json.loads(dict(w["functions"])["xpg_" + name](wid, json.dumps(request), None))


def answer(xp):
    """The page loaded, and asking."""
    (wid, w), = windows(xp).items()
    w["kw"]["browserLoadFinished"](wid, w["url"], None)
    return call(xp, "adventures")


def click(pi, xp, cmd, **more):
    call(xp, "do", {"cmd": cmd, **more})
    pi.briefing.tick()
    return call(xp, "adventures") if windows(xp) else None


def size(xp):
    (_, w), = windows(xp).items()
    left, top, right, bottom = w["geometry"]
    return right - left, top - bottom


def test_from_the_cover_to_the_strip_and_the_pilots_hands(page, monkeypatch):
    pi, xp, data = page
    command(xp, "toggle")
    assert dataref(xp, "adventures/page") == 0
    state = answer(xp)
    assert state["mode"] == "cover" and size(xp) == (1100, 720) and dataref(xp, "adventures/page") == 1
    assert [c["name"] for c in call(xp, "cards")["cards"]] == ["Bishop: First Wave", "Santiago: First Triangle"]
    before = state["card_rev"]
    state = click(pi, xp, "open", n=1)
    assert state["mode"] == "card" and state["card_rev"] > before and dataref(xp, "adventures/chosen") == 1
    card = call(xp, "card")
    assert card["name"] == "Santiago: First Triangle" and len(card["map"]["points"]) == 4
    assert click(pi, xp, "back")["mode"] == "cover" and click(pi, xp, "open", n=0)["mode"] == "card"
    assert not xp.flights and not pi.settings.lent  # looking changes nothing
    call(xp, "do", {"cmd": "fly"})
    assert pi.adventure_start.stage == adv.IDLE  # never from inside the page's call
    pi.briefing.tick()
    state = call(xp, "adventures")
    assert state["mode"] == "card" and state["waits"] and "Loading" in state["said"][0][0] and not state["buttons"]
    run_adventure(pi, xp, data, monkeypatch)
    pi.briefing.tick()
    state = call(xp, "adventures")
    assert state["mode"] == "strip" and size(xp) == (400, 250) and [b[1] for b in state["buttons"]] == ["take_over", "close"]
    click(pi, xp, "take_over")
    pi.briefing.tick()
    assert not windows(xp) and not pi.briefing.visible and pi.adventure_start.stage == adv.FLYING
    # Opened in flight it is the card of the one flown, to be read again.
    command(xp, "toggle")
    state = answer(xp)
    assert state["mode"] == "card" and state["flying"] and state["in_flight"] and size(xp) == (1100, 720)
    assert state["name"] == "Bishop: First Wave" and call(xp, "card")["name"] == "Bishop: First Wave"


def test_opened_in_flight_it_is_the_card_of_the_one_flown(page, monkeypatch):
    pi, xp, data = page
    begin_santiago(page, monkeypatch)
    look_at_bishop(pi, xp)
    click(pi, xp, "close")
    command(xp, "toggle")
    state = answer(xp)
    assert state["mode"] == "card" and state["name"] == "Santiago: First Triangle" and dataref(xp, "adventures/chosen") == 1
    assert state["in_flight"] and pi.adventure_start.stage == adv.FLYING and len(xp.flights) == 1  # nothing begun again
    # Its folder taken away meanwhile: the strip, which needs no file.
    command(xp, "toggle")
    pi.briefing.tick()
    monkeypatch.setattr(pi, "adventure_place", lambda adventure: None)
    command(xp, "toggle")
    assert answer(xp)["mode"] == "strip"


def test_the_result_is_on_the_card_when_the_flight_ends(page, monkeypatch):
    pi, xp, data = page
    command(xp, "next")
    answer(xp)
    click(pi, xp, "fly")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    pi.briefing.tick()
    assert call(xp, "adventures")["mode"] == "strip"
    pi.attempt.released, pi.attempt.landed, pi.attempt.landed_m, pi.attempt.left_msl = True, True, 100.0, 1610.4
    pi.attempt.lines = pi.attempt._tell()
    pi.briefing.show(pi.attempt.adventure, "", pi.attempt)
    state = call(xp, "adventures")
    assert state["mode"] == "card" and state["result"]["left_m"] == 1610 and state["result"]["points"] == 0
    assert "Landed at Tobalaba." in state["result"]["lines"] and not state["result"]["completed"]
    # Bishop's card, looked at then, tells nothing of it; and flown, it is not over before it began.
    state = click(pi, xp, "open", n=0)
    assert state["mode"] == "card" and state["result"] is None and state["buttons"][0][0] == "Fly Adventure"
    click(pi, xp, "fly")
    data["sim/flightmodel/failures/onground_any"] = 0
    run_adventure(pi, xp, data, monkeypatch)
    data["sim/time/paused"] = 0
    pi.adventure_flight_loop(0, 0, 0, None)
    pi.briefing.tick()
    assert pi.adventure_start.stage == adv.FLYING and call(xp, "adventures")["mode"] == "strip"


def begin_santiago(page, monkeypatch, towing=True):
    """On the tow, or released near the field."""
    pi, xp, data = page
    command(xp, "next")
    answer(xp)
    click(pi, xp, "fly")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    pi.briefing.tick()
    fly_to(pi, xp, data, -33.4600, -70.5470, flightmodel__failures__onground_any=0, flightmodel2__misc__tow_in_progress=1)
    if not towing:
        fly_to(pi, xp, data, -33.4600, -70.5470, flightmodel2__misc__tow_in_progress=0)


def land(pi, xp, data):
    for _ in range(3):
        fly_to(pi, xp, data, -33.4547, -70.5469, 2.0, flightmodel__failures__onground_any=1,
               flightmodel__position__groundspeed=0.0)


def look_at_bishop(pi, xp):
    command(xp, "toggle")
    answer(xp)
    click(pi, xp, "card")
    click(pi, xp, "back")
    assert click(pi, xp, "open", n=0)["name"].startswith("Bishop")


def refuse(init):
    raise RuntimeError("no such place")


def test_a_flight_refused_leaves_the_pilots_task_and_pause(page, monkeypatch):
    pi, xp, data = page
    c = pi.computer
    shutil.copyfile(SANTIAGO / "task.cup", c.tasks_folder + "/mine.cup")
    assert c._load_task("mine.cup", 0, "")
    c.progress.update(-33.4600, -70.5470, 1, 1500)
    c.progress.update(-33.4500, -70.5490, 46, 1500)
    progress = c.progress
    assert progress.started
    before = c.task, progress.active, progress.start_t
    data["sim/time/paused"], xp.initFlight = 1, refuse
    xp.commands_run.clear()
    command(xp, "fly")
    run_adventure(pi, xp, data, monkeypatch, until=5)
    assert c.progress is progress and (c.task, progress.active, progress.start_t) == before
    assert xp.commands_run[-1] == "sim/operation/pause_on"
    pi.briefing.tick()
    assert "It did not start" in call(xp, "adventures")["said"][0][0]


def test_another_adventure_refused_while_one_is_flown(page, monkeypatch):
    pi, xp, data = page
    begin_santiago(page, monkeypatch, towing=False)
    attempt, progress, seed = pi.attempt, pi.computer.progress, pi.settings.seed
    look_at_bishop(pi, xp)
    xp.initFlight, good = refuse, xp.initFlight
    click(pi, xp, "fly")
    run_adventure(pi, xp, data, monkeypatch, until=4)
    pi.briefing.tick()
    state = call(xp, "adventures")
    assert state["mode"] == "card" and state["name"].startswith("Bishop") and state["buttons"][0][0] == "Try again"
    assert "no such place" in state["said"][0][0] and "goes on" in state["said"][0][0]
    assert pi.attempt is attempt and pi.computer.progress is progress and pi.settings.seed == seed
    assert pi.computer.task is pi.computer.lent_task and pi.adventure_start.adventure is attempt.adventure
    # It is still followed to its end, and then its own result is told.
    click(pi, xp, "close")
    land(pi, xp, data)
    state = answer(xp)
    assert state["name"].startswith("Santiago") and state["buttons"][0][0] == "Fly again" and state["result"]
    xp.initFlight = good
    pi.XPluginReceiveMessage(0, xp.MSG_AIRPORT_LOADED, 0)
    assert not pi.settings.lent and pi.computer.lent_task is None


def test_fly_again_flies_the_one_whose_result_is_shown(page, monkeypatch):
    pi, xp, data = page
    begin_santiago(page, monkeypatch, towing=False)
    look_at_bishop(pi, xp)
    click(pi, xp, "close")
    land(pi, xp, data)
    state = answer(xp)
    assert state["name"].startswith("Santiago") and state["chosen"] == 1 and state["buttons"][0][0] == "Fly again"
    click(pi, xp, "fly")
    assert pi.adventure_start.stage == adv.ASKED and pi.adventure_start.adventure.name.startswith("Santiago")


def test_fly_again_with_its_folder_gone_starts_no_other(page, monkeypatch):
    pi, xp, data = page
    begin_santiago(page, monkeypatch, towing=False)
    flown = pi.adventure_start.adventure
    pi.adventures = [folder for folder in pi.adventures if folder != flown.folder]
    pi.briefing.chosen = 0
    land(pi, xp, data)
    answer(xp)
    state = click(pi, xp, "fly")
    assert "its folder is no longer there" in state["said"][0][0] and state["name"].startswith("Santiago")
    assert pi.adventure_start.stage == adv.FLYING and pi.adventure_start.adventure is flown and len(xp.flights) == 1


@pytest.mark.parametrize("by_link", [False, True])
def test_no_start_by_hand_on_the_tow_and_the_target_can_be_moved(page, monkeypatch, by_link):
    pi, xp, data = page
    begin_santiago(page, monkeypatch)
    c = pi.computer

    def step():
        if by_link:
            c._actions.append({"cmd": "next_point", "only_at": [c.task_rev, c.progress.at()]})
        else:
            c.on_do(c.window, '{"cmd":"next_point"}', None)
        c.tick(time.monotonic())

    assert c.start_closed
    step()
    assert not c.progress.started and c.progress.start_t is None and not c.progress.taken
    c._actions.append({"cmd": "target", "delta": 1})
    c.tick(time.monotonic())
    assert c.progress.target_index() == 1 and not c.progress.started
    c._actions.append({"cmd": "follow"})
    fly_to(pi, xp, data, -33.4600, -70.5470, flightmodel2__misc__tow_in_progress=0)
    step()  # off the tow it is the pilot's to do, and told as by hand
    assert c.progress.started and c.progress.taken == [(1, "hand")]


def test_the_computer_says_the_start_waits_for_the_release(page, monkeypatch):
    pi, xp, data = page
    begin_santiago(page, monkeypatch)
    c = pi.computer
    nav = c.values()["nav"]
    assert nav["waits"] and nav["role"] == "start"
    assert json.loads(snapshot_json(c.values()))["nav"]["waits"] is True
    fly_to(pi, xp, data, -33.4600, -70.5470, flightmodel2__misc__tow_in_progress=0)
    assert "waits" not in c.values()["nav"]
    c.start_closed, c.lent_task = True, None  # a task of the pilot's own: its start counts on the tow too
    assert "waits" not in c.values()["nav"]


def test_its_close_box_destroys_it_and_its_place_is_kept(page):
    pi, xp, _ = page
    command(xp, "toggle")
    answer(xp)
    (wid, w), = windows(xp).items()
    w["geometry"] = [200, 1000, 1200, 300]
    w["visible"] = 0
    assert not pi.briefing.visible and not pi.briefing.tick() and not windows(xp)
    command(xp, "toggle")
    assert size(xp) == (1000, 700)
    command(xp, "toggle")
    assert not windows(xp)


def test_a_page_that_does_not_answer_is_loaded_again_and_then_the_plain_window_comes(page, capsys):
    pi, xp, _ = page
    shown = []
    pi.briefing.plain.show = lambda *a: shown.append(a)
    command(xp, "toggle")
    (wid, w), = windows(xp).items()
    for _ in range(149):
        assert pi.briefing.tick()
    w["kw"]["browserLoadFinished"](wid, w["url"], None)
    for _ in range(40):
        assert pi.briefing.tick()
    assert w["refreshed"] == 1 and not shown
    for _ in range(150):
        pi.briefing.tick()
    assert shown and not windows(xp) and "the plain window is" in capsys.readouterr().out
    pi.briefing.plain.show = lambda *a: shown.append(a)
    pi.show_adventure()
    assert len(shown) == 2 and not windows(xp)  # for the rest of the session


def test_a_window_that_does_not_open_is_tried_again_the_next_time(page):
    pi, xp, _ = page
    shown, limits = [], xp.setWindowResizingLimits

    def refuse(*a):
        raise RuntimeError("not under the main menu")

    pi.briefing.plain.show = lambda *a: shown.append(a)
    xp.setWindowResizingLimits = refuse
    command(xp, "toggle")
    assert len(shown) == 1 and not windows(xp) and not [w for w in xp.windows.values() if w["url"] is None]
    xp.setWindowResizingLimits = limits
    pi.show_adventure()
    assert len(shown) == 1 and answer(xp)["mode"] == "cover"


def test_into_the_headset_and_back(page):
    pi, xp, data = page
    command(xp, "toggle")
    answer(xp)
    (wid, w), = windows(xp).items()
    place = list(w["geometry"])
    for on in (1, 0):
        data["sim/graphics/VR/enabled"] = on
        for _ in range(5):
            pi.briefing.tick()
        assert bool(w["vr"]) == bool(on)
    assert w["geometry"] == place


def test_without_browser_windows_the_plain_one_is_used_alone(tmp_path, monkeypatch):
    pi, xp, _ = start(tmp_path, monkeypatch, browser=False)
    assert type(pi.briefing).__name__ == "Briefing"


# --- the pilot's own folder ------------------------------------------------------------------------


def test_a_folder_put_there_is_seen_when_the_window_opens(page, tmp_path):
    pi, xp, _ = page
    own = tmp_path / "Output" / "xp-gliding" / "adventures"
    assert own.is_dir()  # made at start
    pi.briefing.chosen = 1
    shutil.copytree(SANTIAGO, own / "mine")  # the same id as the plugin's: it is still another one
    (own / "broken").mkdir()
    (own / "broken" / "flight.json").write_text("{", encoding="utf-8")
    command(xp, "toggle")
    answer(xp)
    assert dataref(xp, "adventures/chosen") == 1
    cards = call(xp, "cards")["cards"]
    assert [c["name"] for c in cards] == ["Bishop: First Wave", "Santiago: First Triangle", "broken", "Santiago: First Triangle"]
    assert "not good JSON" in cards[2]["lacking"] and not cards[3]["lacking"] and "mine" in cards[3]["cover"]
    click(pi, xp, "open", n=3)
    click(pi, xp, "fly")
    assert pi.adventure_start.adventure.folder == str(own / "mine")
    pi.adventure_start.stage = adv.FLYING
    assert click(pi, xp, "open", n=1)["buttons"][0][0] == "Fly Adventure"  # not the one being flown
    assert click(pi, xp, "card")["buttons"][0][0] == "Fly again" and pi.briefing.chosen == 3
    pi.adventure_start.stage = adv.IDLE
    shutil.rmtree(own / "mine")
    pi.briefing.close()
    command(xp, "toggle")
    answer(xp)
    assert dataref(xp, "adventures/chosen") == 0 and len(call(xp, "cards")["cards"]) == 3


# --- the card and its map ---------------------------------------------------------------------------


@pytest.mark.parametrize("folder", [SANTIAGO, BISHOP], ids=lambda f: f.name)
def test_the_shipped_cards_have_all_their_pictures_and_what_is_drawn_is_on_the_map(folder):
    a = adv.read_adventure(folder)
    card, first = ac.card(a), ac.poster(a, "", folder)
    assert card["banner"].endswith("banner.jpg") and first["cover"].endswith("cover.jpg") and card["question"]
    m = card["map"]
    assert m["picture"].endswith("map.jpg") and m["profile"] and m["wind"]
    places = [p["at"] for p in m["points"]] + [n["at"] for n in m["names"]] + [p for b in m["bands"] for p in b]
    assert places and all(0.0 < v < 1.0 for p in places for v in p)
    from PIL import Image
    with Image.open(folder / "map.jpg") as im:
        assert im.width / im.height == pytest.approx(m["ratio"], rel=0.01)


def test_an_adventure_with_no_pictures_has_its_task_drawn_alone(tmp_path):
    for name in ("flight.json", "task.cup"):
        shutil.copy(SANTIAGO / name, tmp_path)
    card = ac.card(adv.read_adventure(tmp_path))
    m = card["map"]
    assert m["picture"] is None and "profile" not in m and card["banner"] is None
    assert all(0.1 < v < 0.9 for p in m["points"] for v in p["at"])


@pytest.mark.parametrize("wrong", ["{", "[]", '{"west": 1, "east": 0, "south": 0, "north": 1}', "[" * 5000,
                                   '{"west": -71, "east": -70, "south": -34, "north": -33, "profile": {"ground": [[0, 1]]}}',
                                   '{"west": -71, "east": -70, "south": -34, "north": -33, "bands": [[["a", 1], [2, 3]]]}'])
def test_a_map_file_with_a_mistake_never_keeps_the_card_from_showing(tmp_path, wrong):
    for name in ("flight.json", "task.cup", "map.jpg"):
        shutil.copy(SANTIAGO / name, tmp_path)
    (tmp_path / "map.json").write_text(wrong, encoding="utf-8")
    assert ac.card(adv.read_adventure(tmp_path))["map"]["picture"] is None


def test_the_page_puts_an_adventures_words_in_as_text_only():
    script = (PACKAGE / "web" / "adventures.js").read_text(encoding="utf-8")
    assert not re.search(r"innerHTML|insertAdjacent|document\.write|eval\(", script)
    page = "".join((PACKAGE / "web" / name).read_text(encoding="utf-8") for name in ("adventures.html", "adventures.css"))
    assert "http" not in page  # nothing from the network
    for name in re.findall(r"url\(([^)]+)\)", page):
        assert (PACKAGE / "web" / name).is_file()


def test_on_a_second_tow_nothing_of_a_task_begun_counts(page, monkeypatch):
    pi, xp, data = page
    begin_santiago(page, monkeypatch, towing=False)
    c = pi.computer
    fly_to(pi, xp, data, -33.4500, -70.5490, 45)
    began = c.progress.start_t
    assert c.progress.taken == [(0, "line")]
    land(pi, xp, data)
    fly_to(pi, xp, data, -33.4600, -70.5470, 30, flightmodel__failures__onground_any=0, flightmodel2__misc__tow_in_progress=1)
    fly_to(pi, xp, data, -33.4500, -70.5490, 45)  # the tug over the line, which would start the clock again
    c.on_do(c.window, '{"cmd":"next_point"}', None)
    c.tick(time.monotonic())
    assert c.start_closed and c.progress.taken == [(0, "line")] and c.progress.start_t == began
    assert c.values()["nav"]["waits"]
    fly_to(pi, xp, data, -33.4600, -70.5470, 45, flightmodel2__misc__tow_in_progress=0)
    fly_to(pi, xp, data, -33.4500, -70.5490, 45)  # released, a start is a start again
    assert c.progress.taken == [(0, "line"), (0, "line")] and c.progress.start_t > began


def test_a_folder_with_another_adventure_in_it_shows_its_card_and_waits_for_a_click(page, tmp_path, monkeypatch):
    pi, xp, data = page
    own = tmp_path / "Output" / "xp-gliding" / "adventures" / "mine"
    shutil.copytree(SANTIAGO, own)
    command(xp, "toggle")
    answer(xp)
    n = pi.adventures.index(str(own))
    assert click(pi, xp, "open", n=n)["name"] == "Santiago: First Triangle"
    shutil.copyfile(BISHOP / "flight.json", own / "flight.json")
    click(pi, xp, "fly")
    assert not pi.adventure_start.busy and not xp.flights and pi.briefing.shown.name.startswith("Bishop")
    click(pi, xp, "fly")
    assert pi.adventure_start.busy and pi.adventure_start.adventure.name.startswith("Bishop")


def test_a_new_revision_of_the_card_shown_is_flown(page, tmp_path):
    pi, xp, data = page
    own = tmp_path / "Output" / "xp-gliding" / "adventures" / "mine"
    shutil.copytree(SANTIAGO, own)
    command(xp, "toggle")
    answer(xp)
    click(pi, xp, "open", n=pi.adventures.index(str(own)))
    told = json.loads((own / "flight.json").read_text(encoding="utf-8"))
    told["revision"] += 1
    (own / "flight.json").write_text(json.dumps(told), encoding="utf-8")
    click(pi, xp, "fly")
    assert pi.adventure_start.busy and pi.adventure_start.adventure.revision == told["revision"]


@pytest.mark.parametrize("breaks", [False, True])
def test_one_bad_adventure_does_not_take_the_others_cards(page, tmp_path, monkeypatch, breaks):
    pi, xp, data = page
    own = tmp_path / "Output" / "xp-gliding" / "adventures" / "mine"
    own.mkdir(parents=True)
    told = json.loads((BISHOP / "flight.json").read_text(encoding="utf-8"))
    told["sky"]["seed"] = 10 ** 400
    (own / "flight.json").write_text(json.dumps(told), encoding="utf-8")
    if breaks:
        from xp_gliding.adapter import plugin as plugin_module
        real = plugin_module.read_adventure
        monkeypatch.setattr(plugin_module, "read_adventure", lambda folder: 1 / 0 if folder == str(own) else real(folder))
    pi.find_adventures()
    posters = pi.adventure_posters()
    assert len(posters) == len(pi.adventures) >= 2
    bad = posters[pi.adventures.index(str(own))]
    assert "cannot be used" in bad["lacking"] and len(bad["lacking"]) < 200
    assert all("cannot be used" not in p["lacking"] for p in posters if p is not bad)


def test_a_task_beside_180_degrees_has_its_map(tmp_path):
    from types import SimpleNamespace

    from xp_gliding.adapter import adventure_card
    places = [SimpleNamespace(name="", lat=-18.0 + k / 10, lon=179.9 + k / 20) for k in range(2)]
    a = SimpleNamespace(on_tow=True, task=SimpleNamespace(points=places, zones=[], legs_m=[]), wind_at=lambda msl: (0.0, 0.0), msl_m=0.0)
    assert adventure_card.the_map(a, str(tmp_path)) is not None


def test_a_profile_with_lines_of_nothing_is_drawn_without_them():
    from xp_gliding.adapter.adventure import _Part
    from xp_gliding.adapter.adventure_card import _profile
    said = {"low_m": 0, "high_m": 3000, "ground": [[0, 100], [10, 200]], "lines": [{"kind": "way", "points": []}, {"kind": "base", "points": [[0, 1], [1, 2]]}],
            "wave": {"m": 2000, "points": []}}
    out = _profile(_Part(said, "profile"))
    assert [line["kind"] for line in out["lines"]] == ["base"] and "wave" not in out


def test_in_an_adventures_flight_an_aircraft_not_there_is_not_looked_for_again(page, monkeypatch):
    """To walk all of Aircraft/ took 0.2 s, each time the window opened."""
    import sys
    pi = page[0]
    pi.aircraft_found = {"gone.acf": None, "moved.acf": "Aircraft/nowhere/moved.acf"}
    module = sys.modules["xp_gliding.adapter.plugin"]
    monkeypatch.setattr(pi.adventure_start, "stage", module.FLYING)
    pi.find_adventures()
    assert "gone.acf" in pi.aircraft_found
    monkeypatch.setattr(pi.adventure_start, "stage", "")
    pi.find_adventures()
    assert pi.aircraft_found == {}
