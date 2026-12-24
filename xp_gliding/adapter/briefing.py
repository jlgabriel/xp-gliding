"""The adventure's window: its card, and the buttons that start it and start it again.

A first, plain one (the vision for 3.0, first assignment): X-Plane's own window, font and boxes, one
adventure. Opening and closing it changes nothing in the flight. A click only asks: the flight is
loaded by `adventure.Start` before the flight model, never while the window is drawn.

The text is laid out when something changes, not every frame. An error here closes the window and
never reaches X-Plane.
"""

import traceback

import xp

from . import adventure as adv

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
    return (f"{a.lift}  |  {a.level}  |  about {a.minutes} min  |  {a.glider}",
            f"{a.date[1]} {MONTHS[a.date[0] - 1]}, {int(a.hour):02d}:{int(a.hour % 1 * 60 + 0.5):02d} local  |  wind "
            f"{adv._wind(*wind)}  |  start at {a.msl_m:.0f} m ({round(a.msl_m * adv.FT_PER_M, -1):.0f} ft)")


def state_lines(start, a, lacking):
    """(text, colour) of what is going on, and [(label, action)] of the buttons."""
    close = ("Close", "close")
    if a is None:
        return [(lacking, AMBER)], [close]
    if start.stage == adv.ASKED:
        return [("Loading the flight. X-Plane stops for a while: seconds, or some minutes with much scenery.", AMBER)], []
    if start.stage == adv.HOLDING:
        if start.io.paused():
            return [("X-Plane is paused. Unpause it to go on.", AMBER)], []
        return [("Loaded. The glider is held in flight while the wind, the wave and its cloud come up.", AMBER)], []
    if start.stage == adv.READY:
        return ([("Ready, and paused for you. Take the stick: at this speed the nose drops if nobody holds it.", GREEN)],
                [("Take over", "take_over"), close])
    if lacking:
        return [(f"This adventure cannot start: {lacking}.", AMBER)], [close]
    if start.stage == adv.FLYING:
        return [("You are flying it. Fly again puts everything back to the start.", GREY)], [("Fly again", "fly"), close]
    if start.stage == adv.FAILED:
        return [(f"It did not start: {start.problem}.", AMBER)], [("Try again", "fly"), close]
    return ([("The flight you are in will end. Your XP-Gliding settings come back with your next flight.", GREY)],
            [("Fly Adventure", "fly"), close])


class Briefing:
    """start: `adventure.Start`; adventure: the one on the card, or None with what is wrong in
    lacking; act(action): "fly" or "take_over"."""

    def __init__(self, start, act, log):
        self.start, self.act, self.log = start, act, log
        self.adventure, self.lacking = None, ""
        self.window = None
        self.failed = False
        self._shown = None  # what the layout was made for
        self._lines, self._buttons = [], []  # (text, colour, x, down), (label, action, left, top, right, bottom)
        self._height = 0
        self._vr = xp.findDataRef("sim/graphics/VR/enabled")

    @property
    def visible(self):
        return self.window is not None and bool(xp.getWindowIsVisible(self.window))

    def show(self, adventure, lacking):
        self.adventure, self.lacking = adventure, lacking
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
        xp.setWindowTitle(self.window, "XP-Gliding: Soaring Adventures (trial)")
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
            for tip in a.tips:
                self._lines.append(("-", GREY, MARGIN, down))
                say(tip, GREY, 12)
            down += GAP
        said, buttons = state_lines(self.start, a, self.lacking)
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

    def _state(self):
        start = self.start
        return start.stage, start.problem, start.stage == adv.HOLDING and start.io.paused()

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
