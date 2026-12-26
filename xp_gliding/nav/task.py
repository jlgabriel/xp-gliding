"""The task flown: its points with their observation zones, the zone tests, and the progress along it.

A `Task` is made from a CUP file's task (`cup.TaskDef`): its task points, start first and finish
last, each with a zone. A zone the file gives is used as given, its missing values filled in; a
point the file gives no zone gets ours (DEFAULT_*: SeeYou uses each pilot's own defaults, so there
is nothing to match): a start line 2 km long across the first leg, a 500 m cylinder at each turn
point and at the finish, as XCSoar's racing defaults.

A zone is built around a centre line through its point (Naviter's description of `ObsZone`): the
outer sector lies between R2 and R1 of the point, within A1 of the centre line on each side; the
inner sector inside R2, within A2. `Style` sets where the centre line points, kept here as `axis`,
the bearing from the point into the zone:

  0  fixed: A12 is the bearing from the zone towards the point, so the zone lies at A12 + 180
  1  symmetrical: on the bisector of the two legs, on the outside of the turn; at the start as 2,
     at the finish as 3
  2  to the next point: the zone lies on the far side from the next point (a start sector behind
     the start)
  3  to the previous point: the zone lies on the far side from the previous point (a finish sector
     beyond the finish)
  4  to the start point: on the far side from the start

A line (`Line=1`) goes through the point at right angles to the centre line, R1 on each side, and
the zone is the half-plane on the axis side: behind a start line, beyond a finish line. So every
point is taken the same way: the start on leaving its zone (a line by crossing it within R1 of
the point), each turn point and the finish on entering theirs. Only the point being flown to is
looked at, and the start as long as the first turn point is not reached: crossing the start again
restarts the task. Once a point is taken, being in the next one's zone already takes it (zones may
overlap); after a jump or a step by hand, only an entry seen afterwards does, so a placement on the
map takes nothing, and a point stepped back to stays so until its zone is left and entered again.

A zone may have height limits, above sea level (PLN soaring tasks, `pln.py`): a maximum, a minimum
or both. It counts only within them, as MSFS's soaring tools count it (B21 Task Planner's checks,
read in its code): a start line
crossed too high (or too low) is no start, and a turn point or finish zone is taken once the
glider is inside it and within its limits, so a glider over a turn point's maximum takes it by
descending into the allowed band while still inside. A line's height is the one where it was
crossed, between the two places either side of it, and a line's start or finish time likewise.
Each refusal is kept for the log.

Zone tests use the distance and bearing from the point on the sphere (`geodesy`); a line uses the
along- and across-track parts of them, fine within the few kilometres of a line.

This shows a task and guides along it: no scoring, no start time rules, no AAT optimisation. The
pilot can step back and forward by hand, which always wins.

Beside the point flown to, the progress keeps a *target*: the point the Glide Computer's readings
are worked out for. It is the point flown to unless the pilot browses ahead to a later point (the
route then runs through the points between) or back to the takeoff; browsing never changes the
progress, and a target the flying reaches or passes goes back to following the point flown to.
The start's and the finish's simulator times are kept for the task's time and speed.

Pure Python: no `xp`, nothing of the engine.
"""

import hashlib
import json
import math

from .geodesy import bearing_deg, destination, distance_m
from .track import JUMP_SPEED_MS

DEFAULT_START = {"style": 2, "r1_m": 1000.0, "a1_deg": 180.0, "line": True}
DEFAULT_POINT = {"style": 1, "r1_m": 500.0, "a1_deg": 180.0, "line": False}
DEFAULT_FINISH = {"style": 3, "r1_m": 500.0, "a1_deg": 180.0, "line": False}
ARC_STEP_DEG = 5.0  # a sector's arc is drawn with a point at least this often
MAX_RADIUS_M = 1000e3  # a zone's radius is held to this: a file's absurd one is no geometry
TAKEOFF = -1  # the target's index when it is the task's takeoff, which is not a task point
TASK_SPEED_AFTER_S = 10.0  # the task's speed is shown from this long after the start


def _wrap180(deg):
    return (deg + 180.0) % 360.0 - 180.0


class Zone:
    """An observation zone around a task point, with its centre line worked out."""

    __slots__ = ("lat", "lon", "axis", "r1", "a1", "r2", "a2", "line", "given", "max_m", "min_m")

    def __init__(self, lat, lon, axis, r1, a1=180.0, r2=0.0, a2=0.0, line=False, given=False,
                 max_m=None, min_m=None):
        self.lat, self.lon = lat, lon
        self.axis = axis % 360.0  # bearing from the point into the zone
        self.r1 = min(max(r1, 1.0), MAX_RADIUS_M)
        self.a1 = min(max(a1, 0.0), 180.0)
        self.r2 = min(max(r2, 0.0), self.r1)
        self.a2 = min(max(a2, 0.0), 180.0)
        self.line = line
        self.given = given  # from the file, not our default
        # Height limits, metres above sea level, or None: the glider must be at or under max_m and
        # at or over min_m for the zone to count (PLN soaring tasks; a CUP file gives none).
        self.max_m = max_m
        self.min_m = min_m

    def height(self, msl):
        """Where a height stands against the limits: "high", "low", or None when within them (or
        when there are none, or the height is not known)."""
        if msl is None or not math.isfinite(msl):
            return None
        if self.max_m is not None and msl > self.max_m:
            return "high"
        if self.min_m is not None and msl < self.min_m:
            return "low"
        return None

    @property
    def is_cylinder(self):
        return not self.line and self.a1 >= 180.0 and (self.r2 <= 0.0 or self.a2 >= 180.0)

    def polar(self, lat, lon):
        """(distance from the point, angle off the centre line, 0 to 180)."""
        d = distance_m(self.lat, self.lon, lat, lon)
        off = abs(_wrap180(bearing_deg(self.lat, self.lon, lat, lon) - self.axis)) if d > 0.0 else 0.0
        return d, off

    def along_across(self, lat, lon):
        """For a line: (metres along the axis, into the zone positive; metres across it)."""
        d = distance_m(self.lat, self.lon, lat, lon)
        if d == 0.0:
            return 0.0, 0.0
        rel = math.radians(bearing_deg(self.lat, self.lon, lat, lon) - self.axis)
        return d * math.cos(rel), d * math.sin(rel)

    def contains(self, lat, lon):
        if self.line:
            along, across = self.along_across(lat, lon)
            return along > 0.0 and abs(across) <= self.r1
        d, off = self.polar(lat, lon)
        if d <= self.r2 and self.r2 > 0.0:
            return self.a2 > 0.0 and off <= self.a2
        return d <= self.r1 and off <= self.a1

    def crossed(self, before, after):
        """For a line: +1 if going from `before` to `after` crossed it into the zone, -1 out of it,
        0 if not crossed within R1 of the point. Points are (lat, lon)."""
        return self.crossing(self.along_across(*before), self.along_across(*after))

    def crossing(self, before, after):
        """`crossed` from the two places' (along, across), as `along_across` gives them."""
        return self.crossing_share(before, after)[0]

    def crossing_share(self, before, after):
        """`crossing`, and how far from `before` to `after` the line was crossed (0 to 1)."""
        (a0, c0), (a1, c1) = before, after
        if (a0 > 0.0) == (a1 > 0.0):
            return 0, 0.0
        f = a0 / (a0 - a1) if a0 != a1 else 0.0
        if abs(c0 + f * (c1 - c0)) > self.r1:
            return 0, f
        return (1 if a1 > 0.0 else -1), f

    def shape(self):
        """What the page draws, in degrees: a circle, a line's two ends, or polygons (the outer
        sector, and the inner one where there is one), each a ring of [lat, lon]."""
        if self.line:
            ends = [destination(self.lat, self.lon, self.axis + side, self.r1) for side in (-90.0, 90.0)]
            return {"kind": "line", "ends": [_ll(p) for p in ends]}
        if self.is_cylinder:
            return {"kind": "circle", "lat": round(self.lat, 6), "lon": round(self.lon, 6), "r_m": round(self.r1, 1)}
        rings = [self._sector(self.r1, self.a1, self.r2)]
        if self.r2 > 0.0 and self.a2 > 0.0:
            rings.append(self._sector(self.r2, self.a2, 0.0))
        return {"kind": "polygons", "rings": [[_ll(p) for p in ring] for ring in rings]}

    def _sector(self, outer, half, inner):
        """The ring of a sector between `inner` and `outer`, `half` each side of the axis."""
        ring = self._arc(outer, half)
        if inner > 0.0:
            ring += self._arc(inner, half)[::-1]
        elif half < 180.0:
            ring.append((self.lat, self.lon))
        return ring

    def _arc(self, radius, half):
        steps = max(2, int(math.ceil(2.0 * half / ARC_STEP_DEG)))
        return [destination(self.lat, self.lon, self.axis - half + 2.0 * half * i / steps, radius)
                for i in range(steps + 1)]


def _ll(p):
    return [round(p[0], 6), round(p[1], 6)]


def task_key(taskdef):
    """What a task is, short: its name, its task points' names and places, and the zones the file
    gives them. A file's tasks may be reordered or edited between the pilot's choice and its
    loading, so a task is kept by its file, its number and this, and the number is trusted only
    while this still matches."""
    # The height limits only when there are some, so a CUP task's key is the same as before them.
    zones = [[i, z.style, z.r1_m, z.a1_deg, z.r2_m, z.a2_deg, z.a12_deg, bool(z.line)]
             + ([z.max_alt_m, z.min_alt_m] if z.max_alt_m is not None or z.min_alt_m is not None else [])
             for i, z in sorted(taskdef.zones.items())]
    text = json.dumps([taskdef.label(), [[p.name, round(p.lat, 6), round(p.lon, 6)] for p in taskdef.points],
                       zones], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def find_task(tasks, index, key):
    """The number of the task in `tasks` (TaskDefs) that `index` and `key` name, or None: `index`
    if its key still matches, else the first task with that key. An empty key trusts the index."""
    if 0 <= index < len(tasks) and (not key or task_key(tasks[index]) == key):
        return index
    if key:
        for i, taskdef in enumerate(tasks):
            if task_key(taskdef) == key:
                return i
    return None


def _axis(style, index, points):
    """The centre line's bearing from point `index` into its zone (see the module's table)."""
    last = len(points) - 1
    p = points[index]

    def away_from(other):
        if distance_m(p.lat, p.lon, other.lat, other.lon) < 1.0:
            return None  # the same place: no direction
        return (bearing_deg(p.lat, p.lon, other.lat, other.lon) + 180.0) % 360.0

    def neighbour():
        """Away from the previous point, or from the next for the start."""
        return away_from(points[index - 1]) if index > 0 else away_from(points[index + 1])

    if style == 1:
        if index == 0:
            style = 2
        elif index == last:
            style = 3
        else:
            b_in = math.radians(bearing_deg(p.lat, p.lon, points[index - 1].lat, points[index - 1].lon))
            b_out = math.radians(bearing_deg(p.lat, p.lon, points[index + 1].lat, points[index + 1].lon))
            x, y = math.sin(b_in) + math.sin(b_out), math.cos(b_in) + math.cos(b_out)
            if math.hypot(x, y) < 1e-9:  # straight through: the bisector is across the course
                return (math.degrees(b_in) + 90.0) % 360.0
            return (math.degrees(math.atan2(x, y)) + 180.0) % 360.0  # the outside of the turn
    if style in (2, 3, 4):
        if style == 2 and index < last:
            axis = away_from(points[index + 1])
        elif style == 3 and index > 0:
            axis = away_from(points[index - 1])
        elif style == 4 and index > 0:
            axis = away_from(points[0])
        else:
            axis = None
        if axis is None:  # no such point, or it is at the same place: a neighbour, else north
            axis = neighbour()
        return 0.0 if axis is None else axis
    return None  # style 0: A12


def make_zone(spec, index, points):
    """The Zone of task point `index`, from the file's ZoneSpec (or None) and our defaults."""
    last = len(points) - 1
    default = DEFAULT_START if index == 0 else DEFAULT_FINISH if index == last else DEFAULT_POINT
    given = spec is not None

    def value(name, fallback):
        v = getattr(spec, name) if given else None
        return fallback if v is None else v

    style = value("style", default["style"])
    line = spec.line if given else default["line"]
    axis = _axis(style, index, points)
    if axis is None:
        axis = (value("a12_deg", 0.0) + 180.0) % 360.0
    p = points[index]
    return Zone(p.lat, p.lon, axis, value("r1_m", default["r1_m"]), value("a1_deg", default["a1_deg"]),
                value("r2_m", 0.0), value("a2_deg", 0.0), line, given,
                value("max_alt_m", None), value("min_alt_m", None))


class Task:
    """A task ready to fly: its points, zones and legs."""

    def __init__(self, taskdef, source=""):
        self.name = taskdef.label()
        self.key = task_key(taskdef)
        self.source = source  # the file it came from, for the page
        self.points = list(taskdef.points)
        self.takeoff, self.landing = taskdef.takeoff, taskdef.landing
        self.zones = [make_zone(taskdef.zones.get(i), i, self.points) for i in range(len(self.points))]
        self.legs_m = [distance_m(a.lat, a.lon, b.lat, b.lon) for a, b in zip(self.points, self.points[1:])]
        self.total_m = sum(self.legs_m)
        self.remarks = list(taskdef.remarks)

    def role(self, index):
        return "start" if index == 0 else "finish" if index == len(self.points) - 1 else "point"

    def to_json(self, rev):
        """The whole task for the page (`xpg_task`), drawn once and kept until `rev` changes."""
        def wp(w):
            if w is None:
                return None
            return {"name": w.name, "code": w.code, "lat": round(w.lat, 6), "lon": round(w.lon, 6),
                    "elev_m": None if w.elev_m is None else round(w.elev_m, 1)}

        points = []
        for i, p in enumerate(self.points):
            entry = wp(p)
            entry["role"] = self.role(i)
            entry["zone"] = self.zones[i].shape()
            entry["zone_given"] = self.zones[i].given
            entry["max_m"] = _rounded(self.zones[i].max_m)
            entry["min_m"] = _rounded(self.zones[i].min_m)
            points.append(entry)
        return json.dumps({"rev": rev, "name": self.name, "source": self.source, "points": points,
                           "legs_m": [round(m, 1) for m in self.legs_m], "total_m": round(self.total_m, 1),
                           "takeoff": wp(self.takeoff), "landing": wp(self.landing),
                           "remarks": self.remarks},
                          separators=(",", ":"), allow_nan=False)


def _between(v0, v1, f):
    """v0 to v1 a share f of the way, or v1 if either is not known."""
    return v1 if v0 is None or v1 is None else v0 + f * (v1 - v0)


def _rounded(v):
    return None if v is None else round(v, 1)


class Progress:
    """Where the pilot is along a task: the point flown to, and whether started and finished.

    `update` is given the glider's place a few times a second; a line is crossed between the last
    place given and this one (each line's along and across of the last place are kept), so a jump
    must be followed by `forget_place`: a line is never crossed by a jump, and a zone is entered
    only from a place seen outside it after the jump."""

    def __init__(self, task):
        self.task = task
        self.active = 0  # the point flown to: 0 until started
        self.started = False
        self.finished = False
        self.taken = []  # (index, how): "zone", "line" or "hand", the latest last, for the log
        # (index, "high" or "low", height): a zone reached, or a line crossed, outside its height
        # limits, which does not take the point; the latest last, for the log.
        self.refused = []
        self._msl = None  # the last height given, metres above sea level, or None
        self._geo_in = False  # was the last place in the zone flown to, whatever its height
        # zone index -> ((along, across), height, time) of the last place, for its line
        self._lines = {}
        self._in = None  # was the last place in the start's zone
        # Was the last place in the zone of the point flown to: None not known (after a jump or a
        # step by hand: the next place only sets it); False after a point taken, so being inside
        # the next zone already takes it.
        self._point_in = False
        self._last = None  # (t, lat, lon) of the last place given with its time
        self._t = None  # the last simulator time given, for the start's and the finish's times
        self.start_t = None  # simulator time (s) the start was taken, None before
        self.finish_t = None  # and the finish
        self._target = None  # None: the point flown to; TAKEOFF; or the index of a later point

    def at(self):
        """Where the task stands, for a request that holds only there: the point flown to, or the
        number of points once finished."""
        return len(self.task.points) if self.finished else self.active

    def forget_place(self):
        self._lines = {}
        self._in = None
        self._point_in = None
        self._geo_in = False

    def update(self, lat, lon, t=None, msl=None):
        """Look at a new place, at simulator time `t` (seconds) and `msl` metres above sea level;
        True if a point was taken. A zone with height limits counts only within them: a line
        crossed, or a zone entered, above its maximum or below its minimum takes nothing, and the
        point is taken once the glider is inside the zone and within the limits. A height not
        given (None) meets every limit. A place
        reached from the last faster than a glider flies (`track.JUMP_SPEED_MS`), or with the clock
        gone back, is a jump the adapter did not see (a short move on X-Plane's map): the last place
        is forgotten first. A place, time or height that is not a number is skipped, and the last
        place forgotten with it: compared with it, every line test and zone test is false, which
        reads as a start's zone left or a line crossed; and a height not known is no height within
        the limits."""
        if not (math.isfinite(lat) and math.isfinite(lon) and (t is None or math.isfinite(t))
                and (msl is None or math.isfinite(msl))):
            self._last = None
            self.forget_place()
            return False
        self._msl = msl
        if t is not None:
            self._t = t
            last, self._last = self._last, (t, lat, lon)
            if last is not None:
                dt = t - last[0]
                d = distance_m(last[1], last[2], lat, lon)
                if dt < 0.0 or d > JUMP_SPEED_MS * max(dt, 0.0) + 1.0:
                    self.forget_place()
        here = (lat, lon)
        changed = False
        if self.active <= 1 and not self.finished:
            changed = self._watch_start(here)
        if self.active >= 1 and not self.finished and not changed:
            changed = self._watch_point(here)
        return changed

    def _crossing(self, index, here):
        """How the line of zone `index` was crossed since the last place: +1 in, -1 out, 0 not;
        and the height and time where it was, between the last place's and this one's (this
        one's when either is not known)."""
        zone = self.task.zones[index]
        now = (zone.along_across(*here), self._msl, self._t)
        before = self._lines.get(index)
        self._lines[index] = now
        if before is None:
            return 0, self._msl, self._t
        way, f = zone.crossing_share(before[0], now[0])
        return way, _between(before[1], now[1], f), _between(before[2], now[2], f)

    def _watch_start(self, here):
        zone = self.task.zones[0]
        msl, t = self._msl, self._t
        if zone.line:
            way, msl, t = self._crossing(0, here)
            left = way == -1
        else:
            inside = zone.contains(*here)
            was, self._in = self._in, inside
            left = was is True and not inside
        if not left:
            return False
        height = zone.height(msl)
        if height is not None:
            self.refused.append((0, height, msl))
            return False
        self.started = True
        self.start_t = t
        self.active = 1
        self._drop_target()
        self._in = None
        self._point_in = False
        self._geo_in = False
        self._line_from(1, here)
        self.taken.append((0, "line" if zone.line else "zone"))
        return True

    def _line_from(self, index, here):
        """Point `index` is now flown to, from `here`, the place that took the one before: its line
        is crossed from this place on, so a crossing before the next place is not lost."""
        zone = self.task.zones[index]
        if zone.line:
            self._lines[index] = (zone.along_across(*here), self._msl, self._t)
        else:
            self._lines.pop(index, None)

    def _watch_point(self, here):
        index = self.active
        zone = self.task.zones[index]
        height = zone.height(self._msl)
        t = self._t
        if zone.line:
            way, msl, t = self._crossing(index, here)
            height = zone.height(msl)
            entered = way == 1
            if entered and height is not None:
                self.refused.append((index, height, msl))
                entered = False
        else:
            geo_in = zone.contains(*here)
            inside = geo_in and height is None
            if geo_in and height is not None and not self._geo_in:
                self.refused.append((index, height, self._msl))  # once each time the zone is reached
            self._geo_in = geo_in
            was, self._point_in = self._point_in, inside
            entered = inside and was is False
        if not entered:
            return False
        self._point_in = False
        self._geo_in = False
        self.taken.append((index, "line" if zone.line else "zone"))
        if index == len(self.task.points) - 1:
            self.finished = True
            self.finish_t = t
        else:
            self.active = index + 1
            self._line_from(self.active, here)
        self._drop_target()
        return True

    def step(self, delta, t=None):
        """The pilot moves the point flown to by hand, +1 or -1, at simulator time `t`: a start or a finish
        by hand is timed with it. Paused since the task was loaded, `update` has given no time yet."""
        if t is not None and math.isfinite(t):
            self._t = t
        count = len(self.task.points)
        if delta > 0:
            if self.finished:
                return
            if self.active == count - 1:
                self.finished = True
            else:
                self.active += 1
            self.started = True
        elif delta < 0:
            if self.finished:
                self.finished = False
            elif self.active > 0:
                self.active -= 1
            self.started = self.active > 0
        if not self.started:
            self.start_t = None
        elif self.start_t is None:
            self.start_t = self._t
        self.finish_t = (self.finish_t if self.finish_t is not None else self._t) if self.finished else None
        self._drop_target()
        self._in = None
        self._point_in = None
        self._geo_in = False
        self._lines = {}  # a line's last place may be from before the step: it crosses nothing
        self.taken.append((self.active, "hand"))

    # --- the target ---------------------------------------------------------------------------

    def _drop_target(self):
        if self._target is not None and self._target != TAKEOFF and self._target <= self.active:
            self._target = None

    def target_index(self):
        """The target: TAKEOFF, or a task point's index, never behind the point flown to."""
        if self._target == TAKEOFF and self.task.takeoff is not None:
            return TAKEOFF
        if self._target is not None and self._target > self.active:
            return self._target
        return self.active

    def browse(self, delta):
        """Move the target by `delta` along the takeoff (if the task has one) and the points from the
        one flown to on. Never changes the progress."""
        choices = ([TAKEOFF] if self.task.takeoff is not None else []) + list(range(self.active, len(self.task.points)))
        at = choices.index(self.target_index())
        index = choices[min(max(at + delta, 0), len(choices) - 1)]
        self._target = None if index == self.active else index

    def follow(self):
        """The target is the point flown to again."""
        self._target = None

    def label(self, index):
        """The map's and the header's short name: T takeoff, S start, F finish, the turn points 1..n."""
        if index == TAKEOFF:
            return "T"
        role = self.task.role(index)
        return "S" if role == "start" else "F" if role == "finish" else str(index)

    def target(self, lat, lon):
        """The target, and the route to it from here: through the point flown to and the points
        between, or straight to the takeoff. `bearing_deg` is to the route's first point: the way to fly."""
        task = self.task
        index = self.target_index()
        if index == TAKEOFF:
            w, first, along = task.takeoff, task.takeoff, 0.0
            role, legs = "takeoff", 1
        else:
            w, first = task.points[index], task.points[self.active]
            along = sum(task.legs_m[self.active:index])
            role, legs = task.role(index), index - self.active + 1
        return {"index": index, "name": w.name, "role": role, "label": self.label(index),
                "elev_m": None if w.elev_m is None else round(w.elev_m, 1),
                "dist_m": round(distance_m(lat, lon, first.lat, first.lon) + along, 1),
                "bearing_deg": round(bearing_deg(lat, lon, first.lat, first.lon), 1), "legs": legs}

    def route(self, lat, lon):
        """The legs from here to the target, as `target` follows them: [(metres, initial course in
        degrees true), ...], for the arrival height (`nav/glide.py`, `arrival`)."""
        task = self.task
        index = self.target_index()
        if index == TAKEOFF:
            w = task.takeoff
            return [(distance_m(lat, lon, w.lat, w.lon), bearing_deg(lat, lon, w.lat, w.lon))]
        first = task.points[self.active]
        legs = [(distance_m(lat, lon, first.lat, first.lon), bearing_deg(lat, lon, first.lat, first.lon))]
        for i in range(self.active, index):
            a, b = task.points[i], task.points[i + 1]
            legs.append((task.legs_m[i], bearing_deg(a.lat, a.lon, b.lat, b.lon)))
        return legs

    def way_minimums(self):
        """The minimum heights (above sea level) of the points on the way to the target, the target
        itself left out (`target_floor`): one per leg of `route` but the last, None for a point
        without one. Only what the task asks for: a point's elevation alone is no minimum."""
        index = self.target_index()
        return [] if index == TAKEOFF else [zone.min_m for zone in self.task.zones[self.active:index]]

    def target_floor(self):
        """The height the target is to be reached at, above sea level: its elevation, or its zone's
        minimum if that is higher (PLN soaring tasks); None if the file gives neither."""
        index = self.target_index()
        if index == TAKEOFF:
            return self.task.takeoff.elev_m
        elev, low = self.task.points[index].elev_m, self.task.zones[index].min_m
        if elev is None or low is None:
            return low if elev is None else elev
        return max(elev, low)

    def nav(self, lat, lon, t=None, msl=None):
        """The snapshot's `nav`: the point flown to, bearing and distance to it, and what is left; the
        target; whether the start is armed (the glider in the start's zone, not started); the
        task's time and average speed at simulator time `t`, once started; the height limits of
        the point flown to (`max_m`, `min_m`, None without) and where `msl` stands against them
        (`height`: "high", "low", or None within them)."""
        task = self.task
        index = self.active
        p = task.points[index]
        dist = distance_m(lat, lon, p.lat, p.lon)
        left = dist + sum(task.legs_m[index:]) if not self.finished else 0.0
        done = 1.0 - left / task.total_m if task.total_m > 0.0 and self.started else 0.0
        task_s = speed = None
        if self.started and self.start_t is not None:
            end = self.finish_t if self.finished else t
            if end is not None:
                task_s = max(end - self.start_t, 0.0)
                if task_s >= TASK_SPEED_AFTER_S:
                    speed = round(max(task.total_m - left, 0.0) / task_s, 2)
                task_s = round(task_s, 1)
        zone = task.zones[index]
        return {"name": p.name, "code": p.code, "index": index, "count": len(task.points),
                "role": task.role(index),
                "bearing_deg": round(bearing_deg(lat, lon, p.lat, p.lon), 1), "dist_m": round(dist, 1),
                "task_left_m": round(left, 1), "task_done": round(min(max(done, 0.0), 1.0), 3),
                "in_zone": task.zones[index].contains(lat, lon),
                "started": self.started, "finished": self.finished,
                "armed": not self.started and task.zones[0].contains(lat, lon),
                "task_s": task_s, "task_speed_ms": speed,
                "max_m": _rounded(zone.max_m), "min_m": _rounded(zone.min_m),
                "height": None if self.finished else zone.height(msl),
                "target": self.target(lat, lon)}
