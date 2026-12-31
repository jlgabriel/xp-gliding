"""The adventures' window as a page: a first page with every adventure, each one's card with its map, a
page to import others from the pilot's own packages (`importer.py`), and a small strip beside the pilot's view while
the flight waits for the pilot or is flown.

It is a browser window of X-Plane 12.4.4, as the computers' is (`computer.py`, which says what was
found out about them), showing `web/adventures.html`. It takes the place of the plain window
(`briefing.Briefing`) with the same calls, the same words (`briefing.state_lines`) and the same buttons, and
keeps that one behind it: where there are no browser windows the plugin uses the plain one alone, and
if this one does not open, or its page does not load or answer, the plain one is shown instead for the rest
of the session.

The page asks for four things and says one:

  xplane.xpg_cards()       every adventure for the first page (`adventure_card.poster`)
  xplane.xpg_card()        the whole card of the one chosen (`adventure_card.card`); both are asked for again
                           when the number of theirs in the next one changes
  xplane.xpg_import()      the packages there are to import from, asked for again in the same way
  xplane.xpg_adventures()  what is going on, a few times a second: which of them it is (`mode`), the
                           card chosen, the words and buttons, and the last try's result
  xplane.xpg_do({cmd})     a click: "open" a card (n), "back", "card" (from the strip), "fly", "take_over",
                           "close"; to import: "import" (its page), "pick" (n), "answer" (key, value), "cancel",
                           "save", "import_fly", "open_twin"; "release_keys" after every click, as the computers' page does

A click only asks: it is done at the next tick of this window's own loop, never inside the page's call,
and the flight itself is loaded by `adventure.Start` before the flight model. The page draws again only when
something changes, since each time costs X-Plane some milliseconds. The window is destroyed when it closes,
not hidden: a hidden page keeps running.

Ticks are counted, not seconds, where the page is waited for: X-Plane stands still while a flight loads,
and a page that could not answer then is not a page that does not answer.

A package chosen is read by the same loop, which then runs every frame with IMPORT_S for it, and the rest at its
own pace. Its card is the mode "draft": the same card, made of what `importer.draft` says.
"""

import json
import os
import pathlib
import time
import traceback

import xp

from . import adventure as adv
from .adventure_card import card
from .briefing import AMBER, GREEN, TITLE, state_lines, tried_lines

PERIOD_S = 0.1
IMPORT_S = 0.005  # of each frame, while a package is read: some 3 s of work in all
LOAD_TICKS = 150  # for the page to load
ANSWER_TICKS = 40  # and to ask for something after it: reloaded once, then given up
LOOK_EVERY = 5
OPEN_TRIES = 3
BIG, BIG_MIN, BIG_MAX = (1100, 720), (860, 560), (1600, 1100)
STRIP, STRIP_MIN, STRIP_MAX = (400, 250), (340, 200), (700, 500)
EDGE = 40  # kept free round the window on a small screen, and left of the strip
STRIP_DOWN = 120  # from the screen's top
PAGE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "adventures.html")
TONES = {GREEN: "good", AMBER: "wait"}


class AdventureWindow:
    """start, act, log: as `Briefing`'s; act("open", n) too, for a card. cards(): every adventure's `poster`,
    read again. place(adventure): its place in that list, or None. plain: the `Briefing` behind this one.
    importer: `importer.Importer`."""

    def __init__(self, start, act, log, cards, place, plain, importer):
        self.importer = importer
        self._import = "{}"
        self._import_rev = self._import_seen = 0
        self._ticked = 0.0
        self.start, self.act, self.log, self.cards, self.place, self.plain = start, act, log, cards, place, plain
        self.chosen = 0
        self.adventure, self.lacking, self.attempt = None, "", None
        self.window = None
        self.broken = False  # the plain window is used: for this session, or until it is closed
        self._tries = 0  # windows that did not open
        self.mode = "cover"  # "cover", "card", "import", "draft" or "strip", the last drawn
        self.view = None  # the one the pilot asked for, None for the one that fits the moment
        self.requests = 0  # calls the page made, for the test pilot to see that it is alive
        self.url = pathlib.Path(PAGE).as_uri()
        self._cards = self._card = self._state = "{}"
        self._card_of = None  # the adventure it is of
        self._cards_rev = self._card_rev = 0
        self._asked = []  # the page's clicks, done by the next tick
        self._closing = False
        self._error = None  # why the page did not load
        self._loaded = self._answered = self._refreshed = False
        self._ticks = self._since = 0
        self._places = {}  # where the pilot left it, by "big" and "strip"
        self._put = None  # where it was put last
        self._in_vr = False
        self._vr = xp.findDataRef("sim/graphics/VR/enabled")
        self.loop = xp.createFlightLoop(self.on_loop, xp.FlightLoop_Phase_AfterFlightModel, None)

    @property
    def more(self):
        return self.plain.more

    @more.setter
    def more(self, more):
        self.plain.more = more

    @property
    def visible(self):
        if self.broken:
            return self.plain.visible
        return self.window is not None and not self._closing and bool(xp.getWindowIsVisible(self.window))

    @property
    def shown(self):
        """The adventure the words and buttons are for. The strip is of the flight there is, whatever card was
        looked at last."""
        flown = self.start.adventure
        return flown if self.mode == "strip" and flown is not None and not self.broken else self.adventure

    @property
    def alive(self):
        """For the test pilot: 1 with the page up and answering."""
        return int(self.window is not None and self._answered)

    def show(self, adventure, lacking, attempt=None, view=None):
        """The window opened, or its card changed. view: "cover", "card" or "import", or None for the one that fits."""
        if view != "import":
            self.importer.drop()
        self.adventure, self.lacking, self.attempt, self.view = adventure, lacking, attempt, view
        if self.broken and self._tries and self._tries < OPEN_TRIES and not self.plain.visible:
            self.broken = False  # it could not open then (X-Plane refuses under its main menu)
        if self.broken:
            self.plain.show(adventure, lacking, attempt)
            return
        if self.window is not None and (self._closing or not xp.getWindowIsVisible(self.window)):
            self.close()
        try:
            if adventure is not self._card_of:
                self._card = "{}" if adventure is None else json.dumps(card(adventure), ensure_ascii=False)
                self._card_of, self._card_rev = adventure, self._card_rev + 1
            if self.window is None:
                self._open()
            self._update()
            self._tries = 0
        except Exception:
            self._tries += 1
            self._give_up("the window did not open:\n" + traceback.format_exc())

    def close_later(self):
        """From a button or a command: hidden now, destroyed by the next tick."""
        if self.broken:
            self.plain.close_later()
        elif self.window is not None:
            self._closing = True
            xp.setWindowIsVisible(self.window, 0)

    def close(self):
        self.plain.close()
        window, self.window = self.window, None
        self._closing = False
        self._asked = []
        self.importer.drop()
        if window is not None:
            try:
                self._keep_place(window)
            finally:
                xp.destroyWindow(window)

    def stop(self):
        self.close()
        xp.destroyFlightLoop(self.loop)

    # --- the window ---------------------------------------------------------------------------

    def renew_cards(self):
        """The first page's adventures read again."""
        self._cards = json.dumps({"cards": self.cards()}, ensure_ascii=False)
        self._cards_rev += 1

    def _open(self):
        self.renew_cards()
        self.mode = self._mode()
        self._in_vr = False
        self._put = self._rect()
        self.window = window = xp.createWindowEx(
            *self._put, visible=1, decoration=xp.WindowDecorationRoundRectangle, layer=xp.WindowLayerFloatingWindows,
            contentType=xp.WindowContentTypeBrowser, browserLoadFinished=self.on_load, browserLoadError=self.on_load_error)
        xp.setWindowTitle(window, TITLE)
        self._limit(window)
        # Before the first URL: functions added after it are ignored.
        xp.windowAddBrowserFunction(window, "xpg_cards", self.on_cards)
        xp.windowAddBrowserFunction(window, "xpg_card", self.on_card)
        xp.windowAddBrowserFunction(window, "xpg_import", self.on_import)
        xp.windowAddBrowserFunction(window, "xpg_adventures", self.on_state)
        xp.windowAddBrowserFunction(window, "xpg_do", self.on_do)
        self._loaded = self._answered = self._refreshed = self._closing = False
        self._error, self._asked = None, []
        self._ticks = self._since = 0
        self._follow_vr(window)
        self._state = self._tell()
        xp.windowSetURL(window, self.url)
        xp.scheduleFlightLoop(self.loop, PERIOD_S, 1)

    def _size(self):
        return "strip" if self.mode == "strip" else "big"

    def _rect(self):
        """Where the window goes on the monitor now: where the pilot left it, or its own place."""
        left, top, right, bottom = xp.getScreenBoundsGlobal()
        kept = self._places.get(self._size())
        if kept is not None and min(kept[2], right) - max(kept[0], left) >= 80 and min(kept[1], top) - max(kept[3], bottom) >= 80:
            return kept
        if self.mode == "strip":
            x, y, (wide, high) = left + EDGE, top - STRIP_DOWN, STRIP
        else:
            wide, high = min(BIG[0], right - left - 2 * EDGE), min(BIG[1], top - bottom - 3 * EDGE)
            x, y = (left + right - wide) // 2, (top + bottom + high) // 2
        return [x, y, x + wide, y - high]

    def _limit(self, window):
        low, high = (STRIP_MIN, STRIP_MAX) if self.mode == "strip" else (BIG_MIN, BIG_MAX)
        xp.setWindowResizingLimits(window, *low, *high)

    def _keep_place(self, window):
        """Where the pilot moved it to; not kept in VR, where a window has no place on the monitor."""
        if self._in_vr or xp.windowIsPoppedOut(window):
            return
        rect = list(xp.getWindowGeometry(window))
        if rect != self._put:
            self._places[self._size()], self._put = rect, rect

    def _resize(self, window, mode):
        """From a card to the strip, or back: each has its own place and size."""
        before = self._size()
        if self._size() != ("strip" if mode == "strip" else "big"):
            self._keep_place(window)
        self.mode = mode
        if self._size() == before:
            return
        self._limit(window)
        if self._in_vr:
            xp.setWindowGeometryVR(window, *(STRIP if mode == "strip" else BIG))
        else:
            self._put = self._rect()
            xp.setWindowGeometry(window, *self._put)

    def _follow_vr(self, window):
        """Into the headset with VR, and back to the monitor after it."""
        on = bool(xp.getDatai(self._vr))
        if on == self._in_vr:
            return
        if on:
            self._keep_place(window)
        self._in_vr = on
        if on:
            xp.setWindowPositioningMode(window, xp.WindowVR, -1)
        else:
            xp.setWindowPositioningMode(window, xp.WindowPositionFree, -1)
            self._put = self._rect()
            xp.setWindowGeometry(window, *self._put)

    # --- what is going on ----------------------------------------------------------------------

    def _mode(self):
        stage = self.start.stage
        if stage in (adv.HOLDING, adv.READY):
            return "strip"
        if self.view == "import":
            return "import" if self.importer.item is None else "draft"
        if self.view is not None:
            return self.view
        if stage == adv.ASKED:
            return self.mode if self.window is not None and self.mode != "cover" else "strip"
        if stage == adv.FAILED:
            return "card"
        if stage == adv.FLYING:
            refused = self.start.refused
            if refused is not None and refused.same(self.adventure) and not refused.same(self.start.adventure):
                return "card"  # it says why
            return "strip" if self._in_flight() else "card"
        return "cover"

    def _in_flight(self):
        """An adventure is being flown, and is not over that we know: its task's try has not landed or crashed."""
        attempt = self.attempt
        return self.start.stage == adv.FLYING and not (
            attempt is not None and attempt.adventure.same(self.start.adventure) and (attempt.landed or attempt.crashed))

    def _tell(self):
        if self.mode in ("import", "draft"):
            return self._tell_import()
        start, a = self.start, self.shown
        tried = tried_lines(start, a, self.attempt)
        said, buttons = state_lines(start, a, self.lacking if a is self.adventure else "", tried)
        out = {"mode": self.mode, "chosen": self.chosen, "cards_rev": self._cards_rev, "card_rev": self._card_rev, "name": a.name if a is not None else "",
               "said": [[text, TONES.get(colour, "")] for text, colour in said],
               "buttons": [[label, action] for label, action in buttons],
               "waits": start.stage in (adv.ASKED, adv.HOLDING), "flying": start.stage == adv.FLYING, "in_flight": self._in_flight(), "result": None}
        if tried and self.attempt.released and not (self.mode == "strip"):
            out["result"] = self._result(tried)
        return json.dumps(out, ensure_ascii=False)

    def _tell_import(self):
        """The importer's page or card; what it shows is made again only when it changes."""
        importer = self.importer
        if self._import_seen != importer.rev or self.mode == "draft" and self._card_of is not importer.item:
            self._import_seen = importer.rev
            if self.mode == "import":
                self._import, self._import_rev = json.dumps(importer.listing(), ensure_ascii=False), self._import_rev + 1
            else:
                self._card, self._card_of, self._card_rev = json.dumps(importer.draft(), ensure_ascii=False), importer.item, self._card_rev + 1
        said, buttons = importer.words() if self.mode == "draft" else ([], [])
        return json.dumps({"mode": self.mode, "cards_rev": self._cards_rev, "card_rev": self._card_rev, "import_rev": self._import_rev, "name": importer.name,
                           "said": [list(line) for line in said], "buttons": [list(button) for button in buttons],
                           "waits": importer.busy, "flying": False, "result": None}, ensure_ascii=False)

    def _result(self, tried):
        attempt = self.attempt
        p = attempt.progress
        done = 0 if p is None or not p.started else len(attempt.task.points) if p.finished else p.active
        return {"lines": list(tried), "points": done, "completed": attempt.completed,
                "left_m": None if attempt.left_msl is None else round(attempt.left_msl)}

    def _update(self):
        mode = self._mode()
        if mode != self.mode:
            self._resize(self.window, mode)
        self._state = self._tell()

    # --- its loop ------------------------------------------------------------------------------

    def on_loop(self, sinceLast, elapsedTime, counter, refCon):
        try:
            busy = self.window is not None and self.importer.step(IMPORT_S)
            now = time.monotonic()
            if busy and now - self._ticked < PERIOD_S:
                return -1
            self._ticked = now
            if not self.tick():
                return 0
            return -1 if self.importer.busy else PERIOD_S
        except Exception:
            try:
                self._give_up(traceback.format_exc())
            except Exception:
                self.log("the adventures' plain window failed too:\n" + traceback.format_exc())
            return 0

    def tick(self):
        """True while there is a window to look after."""
        window = self.window
        if window is None:
            return False
        if self._closing or not xp.getWindowIsVisible(window):  # its close box only hides it
            self.close()
            return False
        if self._error is not None:
            self._give_up(f"the page did not load: {self._error}")
            return False
        asked, self._asked = self._asked, []
        for request in asked:
            self._do(request)
            if self.window is not window or self._closing:
                return self.window is not None
        self._ticks += 1
        if self._ticks % LOOK_EVERY == 0:
            self._follow_vr(window)
            if not self._in_vr and xp.windowIsPoppedOut(window):
                # Popped out, X-Plane 12.4.4 draws a corner of the page, enlarged (`computer._keep_in`).
                xp.setWindowPositioningMode(window, xp.WindowPositionFree, -1)
                xp.setWindowGeometry(window, *self._put)
        self._update()
        return self._watch(window)

    def _watch(self, window):
        """The page has to load, and then to ask: reloaded once if it does not, then the plain window."""
        if self._answered:
            return True
        self._since += 1
        if self._since < (ANSWER_TICKS if self._loaded else LOAD_TICKS):
            return True
        if self._refreshed:
            self._give_up("the page did not answer")
            return False
        self.log("the adventures' page did not answer; loading it once more")
        self._refreshed, self._loaded, self._since = True, False, 0
        xp.windowRefresh(window, 0)
        return True

    def _give_up(self, why):
        """The plain window from now on, with what this one was showing."""
        self.log(f"the adventures' page is not used, the plain window is: {why}")
        self.broken = True
        try:
            self.close()
        except Exception:
            self.window = None
            self.log("and closing its window failed too:\n" + traceback.format_exc())
        self.plain.show(self.adventure, self.lacking, self.attempt)

    def _do(self, request):
        cmd = request.get("cmd")
        if cmd == "release_keys":
            # After a click the page keeps the keys although X-Plane says it has no focus (`computer.py`).
            xp.takeKeyboardFocus(self.window)
            xp.takeKeyboardFocus(0)
        elif cmd == "open":
            n = request.get("n")
            if isinstance(n, int) and not isinstance(n, bool):
                self.act("open", n)
        elif cmd == "back":
            self.importer.drop()
            self.view = "cover"
        elif cmd == "import":
            if not self.start.busy:
                self.view = "import"
                self.importer.look()
        elif cmd in ("pick", "answer", "cancel", "save", "import_fly", "open_twin"):
            if self.view == "import" and not self.start.busy:
                self._do_import(cmd, request)
        elif cmd == "card":
            here = self.place(self.start.adventure)
            if here is not None:
                self.act("open", here)
        elif cmd == "close":
            self.close_later()
        elif cmd == "take_over":
            self.act("take_over")
        elif cmd == "fly":
            self.act("fly")

    def _do_import(self, cmd, request):
        importer = self.importer
        if cmd == "pick":
            importer.pick(request.get("n"))
        elif cmd == "answer":
            importer.answer(request.get("key"), request.get("value"))
        elif cmd == "cancel":
            importer.look()
        elif importer.ready:
            folder = importer.twin if cmd == "open_twin" else importer.save()
            if folder is not None:
                self.act("imported", folder)
                self.renew_cards()
                if cmd == "import_fly":
                    self.act("fly")

    # --- the page's calls -------------------------------------------------------------------------

    def on_load(self, window, url, refCon=None):
        if not url.startswith("about:"):  # the browser's own blank page, before ours
            self._loaded, self._since = True, 0

    def on_load_error(self, window, url, error, refCon=None):
        self._error = f"{error} ({url})"[:300]

    def on_cards(self, window, argument, refCon=None):
        self.requests += 1
        return self._cards

    def on_card(self, window, argument, refCon=None):
        self.requests += 1
        return self._card

    def on_import(self, window, argument, refCon=None):
        self.requests += 1
        return self._import

    def on_state(self, window, argument, refCon=None):
        self.requests += 1
        self._answered = True
        return self._state

    def on_do(self, window, argument, refCon=None):
        self.requests += 1
        try:
            request = json.loads(argument)
        except (TypeError, ValueError):
            return "{}"
        if isinstance(request, dict):
            if request.get("cmd") == "log":
                self.log(f"the adventures' page: {str(request.get('text'))[:300]}")
            elif len(self._asked) < 20:
                self._asked.append(request)
        return "{}"
