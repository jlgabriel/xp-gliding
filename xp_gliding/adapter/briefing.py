"""The adventure's plain window: its card, and the buttons that start it and start it again.

X-Plane's own window, font and boxes, one adventure's card at a time, and how far the last try at it
came (`attempt.py`). It is the one behind the page (`adventure_window.py`), for where X-Plane has no browser
windows or the page fails, and its words for each stage are the page's too. Opening and closing it
changes nothing in the flight. A click only asks: the flight is loaded by `adventure.Start` before the
flight model, never while the window is drawn.

The text is laid out when something changes, not every frame. An error here closes the window and
never reaches X-Plane.
"""

import traceback

import xp

from . import adventure as adv

TITLE = "XP-Gliding: Soaring Adventures"
WIDTH, MARGIN, LINE, GAP = 480, 18, 16, 8
BUTTON_HEIGHT, BUTTON_PAD = 26, 14
# X-Plane shows a grey much darker than its number: 0.75 could hardly be read.
WHITE, GREY, AMBER, GREEN = (1.0, 1.0, 1.0), (0.9, 0.9, 0.9), (1.0, 0.75, 0.1), (0.4, 1.0, 0.5)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def wrap(text, width, measure):
    """The text in lines no wider than width; a word wider than that has a line of its own."""
    lines, line = [], ""
    for word in text.split():
        longer = f"{line} {word}" if line else word
        if line and measure(longer) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return lines + [line] if line else lines


def facts(a):
    """The card's lines of plain facts."""
    wind = a.wind_at(a.msl_m)
    if a.on_tow:
        up = a.launch["tow_release_m"]
        begins = f"tow from runway {a.runway} to {up:.0f} m ({round(up * adv.FT_PER_M, -1):.0f} ft) above the field"
    else:
        begins = f"start at {a.msl_m:.0f} m ({round(a.msl_m * adv.FT_PER_M, -1):.0f} ft)"
    lines = [f"{a.lift}  |  {a.level}  |  about {a.minutes} min  |  {a.glider}",
             f"{a.date[1]} {MONTHS[a.date[0] - 1]}, {int(a.hour):02d}:{int(a.hour % 1 * 60 + 0.5):02d} local  |  wind "
             f"{adv._wind(*wind)}  |  {begins}"]
    if a.task is not None:
        lines.append(f"{a.task.total_m / 1000.0:.1f} km: " + ", ".join(point.name for point in a.task.points))
    return lines


def state_lines(start, a, lacking, tried=()):
    """(text, colour) of what is going on, and [(label, action)] of the buttons. tried: the lines of the
    last try at this adventure (`attempt.Attempt`), the one being flown or the one before."""
    close = ("Close", "close")
    # Another adventure's card, looked at while one is flown or after one that did not start
    other = a is not None and start.adventure is not None and not a.same(start.adventure)
    if a is None:
        return [(lacking, AMBER)], [close]
    if start.stage == adv.ASKED:
        return [("Loading the flight. X-Plane stops for a while: seconds, or some minutes with much scenery.", AMBER)], []
    if start.stage == adv.HOLDING:
        if start.io.paused():
            return [("X-Plane is paused. Unpause it to go on.", AMBER)], []
        if start.adventure.on_tow:
            return [("Loaded. Waiting for the tug and the day's wind.", AMBER)], []
        sky = start.adventure.sky
        waited = ("the wind, the thermals and their clouds" if sky.get("wave_ms", 0.0) <= 0.0
                  else "the wind, the wave and its cloud" if sky.get("wave_lens") else "the wind and the wave")
        return [(f"Loaded. The glider is held in flight while {waited} come up.", AMBER)], []
    # One that X-Plane refused, while the flight there was goes on
    not_loaded = [(f"It did not start: {start.problem}. The flight you are in goes on.", AMBER)] if start.refused is not None else []
    if start.stage == adv.READY and start.adventure.oxygen:  # off as every flight begins, and its tip may be out of sight
        not_loaded = not_loaded + [("First turn on Oxygen for the pilot, in the XP-Gliding menu.", AMBER)]
    if start.stage == adv.READY and start.adventure.on_tow:
        return (not_loaded + [("Ready, and paused for you. This glider's wheel brake is off, so the tug goes as soon as you take over.", GREEN)],
                [("Take over", "take_over"), close])
    if start.stage == adv.READY:
        return (not_loaded + [("Ready, and paused for you. Take the stick: at this speed the nose drops if nobody holds it.", GREEN)],
                [("Take over", "take_over"), close])
    if lacking:
        return [(f"This adventure cannot start: {lacking}.", AMBER)], [close]
    if not_loaded and a.same(start.refused):
        return not_loaded + [(line, WHITE) for line in tried], [("Try again", "fly"), close]
    if start.stage == adv.FLYING and not other:
        if tried:
            return ([(tried[0], GREEN)] + [(line, WHITE) for line in tried[1:]]
                    + [("Fly again puts everything back to the start.", GREY)], [("Fly again", "fly"), close])
        return [("You are flying it. Fly again puts everything back to the start.", GREY)], [("Fly again", "fly"), close]
    if start.stage == adv.FAILED and not other:
        return [(f"It did not start: {start.problem}.", AMBER)], [("Try again", "fly"), close]
    before = [("Your last try: " + " ".join(tried), WHITE)] if tried else []
    return (before + [("The flight you are in will end. Your XP-Gliding settings come back with your next flight.", GREY)],
            [("Fly Adventure", "fly"), close])


def tried_lines(start, a, attempt):
    """The lines of the last try, if it was at this adventure."""
    if attempt is None or a is None or not a.same(attempt.adventure):
        return ()
    # One given up on the tow or before it is nothing to tell once it is over.
    return attempt.lines if attempt.released or start.stage == adv.FLYING else ()


class Briefing:
    """start: `adventure.Start`; adventure: the one on the card, or None with what is wrong in
    lacking; act(action): "fly", "take_over" or "next"; more: there is more than one adventure."""

    def __init__(self, start, act, log, more=False):
        self.start, self.act, self.log, self.more = start, act, log, more
        self.chosen = 0  # the adventure on the card, its place in the plugin's list
        self.adventure, self.lacking = None, ""
        self.attempt = None  # the last try at any adventure, or None
        self.window = None
        self.failed = False
        self._shown = None  # what the layout was made for
        self._lines, self._buttons = [], []  # (text, colour, x, down), (label, action, left, top, right, bottom)
        self._height = 0
        self._vr = xp.findDataRef("sim/graphics/VR/enabled")

    @property
    def visible(self):
        return self.window is not None and bool(xp.getWindowIsVisible(self.window))

    def show(self, adventure, lacking, attempt=None, view=None):  # view: the page's, no use here
        self.adventure, self.lacking, self.attempt = adventure, lacking, attempt
        self._shown = None
        if self.visible or self.failed:
            return
        self.close()  # one closed with its own button is hidden, not gone
        self._lay_out()
        left, top, right, bottom = xp.getScreenBoundsGlobal()
        x, y = (left + right - WIDTH) // 2, (top + bottom + self._height) // 2
        self.window = xp.createWindowEx(x, y, x + WIDTH, y - self._height, visible=1, draw=self.on_draw,
                                        click=self.on_click, decoration=xp.WindowDecorationRoundRectangle,
                                        layer=xp.WindowLayerFloatingWindows)
        xp.setWindowTitle(self.window, TITLE)
        if xp.getDatai(self._vr):
            xp.setWindowPositioningMode(self.window, xp.WindowVR, -1)

    def close_later(self):
        """From a button or a command: hidden now, destroyed when next shown or at the end."""
        if self.window is not None:
            xp.setWindowIsVisible(self.window, 0)

    def close(self):
        window, self.window = self.window, None
        if window is not None:
            xp.destroyWindow(window)

    @property
    def shown(self):
        """The adventure the buttons are for."""
        return self.adventure

    alive = 0  # no page here (`adventure_window.py`)
    stop = close  # nothing else to leave behind when the plugin ends

    def _measure(self, text):
        return xp.measureString(xp.Font_Proportional, text)

    def _lay_out(self):
        """The lines and buttons for the state now, down from the window's top left corner."""
        a, inner = self.adventure, WIDTH - 2 * MARGIN
        self._lines, self._buttons = [], []
        down = MARGIN

        def say(text, colour, indent=0):
            nonlocal down
            for line in wrap(text, inner - indent, self._measure):
                self._lines.append((line, colour, MARGIN + indent, down))
                down += LINE

        if a is not None:
            say(a.name, WHITE)
            say(a.place, GREY)
            down += GAP
            for line in facts(a):
                say(line, GREY)
            down += GAP
            say(a.about, WHITE)
            down += GAP
            say("Goal: " + a.goal, WHITE)
            down += GAP
            if a.question:
                say(f"{a.question} {a.hint}", WHITE)
                down += GAP
            for tip in a.tips:
                self._lines.append(("-", GREY, MARGIN, down))
                say(tip, GREY, 12)
            down += GAP
        said, buttons = state_lines(self.start, a, self.lacking, self._tried())
        if self.more and buttons and self.start.stage != adv.READY:
            buttons = buttons + [("Next adventure", "next")]
        for text, colour in said:
            say(text, colour)
        down += GAP
        left = MARGIN
        for label, action in buttons:
            right = left + int(self._measure(label)) + 2 * BUTTON_PAD
            self._buttons.append((label, action, left, down, right, down + BUTTON_HEIGHT))
            left = right + GAP
        self._height = down + BUTTON_HEIGHT + MARGIN
        self._shown = self._state()

    def _tried(self):
        return tried_lines(self.start, self.adventure, self.attempt)

    def _state(self):
        start = self.start
        return start.stage, start.problem, start.refused, start.stage == adv.HOLDING and start.io.paused(), self._tried()

    def on_draw(self, window, refcon):
        try:
            left, top, right, bottom = xp.getWindowGeometry(window)
            if self._shown != self._state():
                self._lay_out()
                xp.setWindowGeometry(window, left, top, left + WIDTH, top - self._height)
            for label, _, x0, y0, x1, y1 in self._buttons:
                xp.drawTranslucentDarkBox(left + x0, top - y0, left + x1, top - y1)
                xp.drawString(WHITE, left + x0 + BUTTON_PAD, top - y1 + 9, label, None, xp.Font_Proportional)
            for text, colour, x, down in self._lines:
                xp.drawString(colour, left + x, top - down - 10, text, None, xp.Font_Proportional)
        except Exception:
            self._fail("drawing it")

    def on_click(self, window, x, y, mouse, refcon):
        try:
            if mouse == xp.MouseDown:
                left, top, _, _ = xp.getWindowGeometry(window)
                for _, action, x0, y0, x1, y1 in self._buttons:
                    if x0 <= x - left <= x1 and y0 <= top - y <= y1:
                        if action == "close":
                            self.close_later()
                        else:
                            self.act(action)
                        break
        except Exception:
            self._fail("a click")
        return 1

    def _fail(self, where):
        """Hidden for good; destroyed later, not from inside its own callback."""
        self.failed = True
        self.log(f"the adventure's window stopped, error {where}:\n" + traceback.format_exc())
        try:
            xp.setWindowIsVisible(self.window, 0)
        except Exception:
            self.log("and hiding it failed too:\n" + traceback.format_exc())
