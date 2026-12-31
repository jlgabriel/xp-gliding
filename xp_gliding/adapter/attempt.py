"""One try at an adventure with a task: how far the pilot came, told in the adventure's window.

It follows the task's own progress (`nav/task.py`, kept by the computer), so the window and the computer
never disagree, and adds what the progress does not know: when the glider left the tow, how high it was
as it left the point the adventure asks about, and where it landed. Nothing here is a score.

The start counts only once off the tow (`start_open`): the take-off run and the tug's circuit cross the
start line going the right way, and would start the task's clock.

Pure Python: no `xp`.
"""

from ..nav.geodesy import distance_m

FT_PER_M = 1.0 / 0.3048
STOPPED_MS = 1.0
STOPPED_S = 3.0  # on the ground and this slow for this long: landed
ALOFT_S = 10.0  # in the air this long with no rope: it went up without the tug
AT_HOME_M = 1500.0  # landed this near the finish: at its airfield


class Attempt:
    def __init__(self, adventure):
        self.adventure = adventure
        self.task = adventure.task
        self.progress = None  # the last seen of this task; it stays as it was if the pilot loads another
        self.on_tow = self.landed = False
        self.released = not adventure.on_tow  # started in the air, it is free from the first moment
        self.crashed = False  # and not in one piece
        self.landed_m = None  # from the finish
        self.left_msl = None  # at the last look near the point asked about, once that point was taken
        self.km_left = None  # along the task, before it is finished
        self._stopped = None  # since when it stands on the ground
        self._aloft = None  # since when it is off it
        self.lines = self._tell()

    @property
    def start_open(self):
        return self.released

    def look(self, t, lat, lon, msl, on_ground, speed_ms, towing, crashed, progress):
        """A few times a second, never in a pause or a replay. progress: this task's, or None while it is
        not the one in use. True when the flight has just ended,
        landed or crashed."""
        if progress is not None:
            self.progress = progress
        self._aloft = None if on_ground else t if self._aloft is None else self._aloft
        if towing:
            self.on_tow, self.released, self.landed = True, False, False
        elif self.on_tow or self._aloft is not None and t - self._aloft >= ALOFT_S:
            self.on_tow, self.released = False, True
        a, p = self.adventure, progress
        if p is not None and p.started and not p.finished:
            self.km_left = p.nav(lat, lon)["task_left_m"] / 1000.0
        if p is not None and a.left_point is not None and p.active > a.left_point and not on_ground:
            point = self.task.points[a.left_point]
            if distance_m(lat, lon, point.lat, point.lon) <= a.left_within_m:
                self.left_msl = msl
        ended = False
        if crashed:
            ended, self.crashed = not self.crashed, True
        elif not (on_ground and self.released and speed_ms < STOPPED_MS):
            self._stopped = None
        elif self._stopped is None:
            self._stopped = t
        elif not self.landed and t - self._stopped >= STOPPED_S:
            home = self.task.points[-1]
            self.landed, self.landed_m = True, distance_m(lat, lon, home.lat, home.lon)
            ended = True
        self.lines = self._tell()
        return ended

    @property
    def completed(self):
        """Flown round, each point taken by flying."""
        return self.progress is not None and self.progress.finished and not self._by_hand()

    def _by_hand(self):
        return any(how == "hand" for _, how in self.progress.taken)

    def _tell(self):
        """The lines for the window, the first the one that matters."""
        p, points = self.progress, self.task.points
        if self.crashed and not self.released:
            return ("The flight ended in a crash.",)
        if not self.released:
            if self.on_tow:
                return ("On the tow. The start counts once you have released.",)
            return ("Ready on the runway. Release the wheel brake when you are ready: the tug waits for you.",) + (
                ("First turn on Oxygen for the pilot, in the XP-Gliding menu.",) if self.adventure.oxygen else ())
        lines = []
        if p is None or not p.started:
            at = "" if points[0].name.lower().startswith("start") else f" at {points[0].name}"
            lines.append(f"The start line{at} is not crossed yet.")
        elif p.finished:
            took = p.finish_t - p.start_t if p.finish_t is not None and p.start_t is not None else None
            flown = f"{self.task.total_m / 1000.0:.1f} km"
            if took:
                flown += f" in {clock(took)}, {self.task.total_m / took * 3.6:.0f} km/h"
            lines.append(f"Completed: {flown}." if self.completed else
                         f"Round, with a point passed by hand: {flown}.")
        else:
            taken = p.active - 1
            left = "" if self.km_left is None else f", {self.km_left:.1f} km left"
            lines.append(f"{taken} of {len(points) - 1} points{left}. Next: {points[p.active].name}.")
        if self.left_msl is not None:
            lines.append(f"You left {points[self.adventure.left_point].name} at {self.left_msl:.0f} m "
                         f"({round(self.left_msl * FT_PER_M, -1):.0f} ft).")
        if self.crashed:
            lines.append("The flight ended in a crash.")
        elif self.landed:
            home = "the finish" if points[-1].name.lower().startswith("finish") else points[-1].name
            lines.append(f"Landed at {home}." if self.landed_m <= AT_HOME_M else
                         f"Landed {self.landed_m / 1000.0:.1f} km from {home}.")
        return tuple(lines)


def clock(seconds):
    m, s = divmod(int(seconds + 0.5), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
