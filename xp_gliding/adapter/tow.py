"""Our tow rope, drawn over X-Plane's native aerotow in place of its straight line.

X-Plane's aerotow pulls the glider by its own rope model and draws the rope as a straight line,
whatever it is doing. This draws a rope that hangs, lies on the runway before the roll, bows
when slack and trails behind the tug after release (`engine/rope.py`), and hides the native
line while it does (`sim/graphics/misc/kill_tow_lines`, made for this). It changes nothing in
how the tow flies: the force is still X-Plane's.

Measured in X-Plane 12.4.4 (2026-11-21, ASK 21 behind the PA-18 at Tobalaba):
- `line_aircraft_xyz` and `line_payload_xyz` are the line's ends in X-Plane's local frame:
  the glider's nose hook (2.6 m ahead of its reference point) and the tug's tail (4.3 m behind
  its). They are there before the tow starts, with the glider waiting on the runway.
- The native rope starts pulling at about 53 m between its ends and stretches like a bungee,
  1.5 mm per newton: 56-57 m in a climb.
- On release `tow_in_progress` goes to 0 and the line's ends stop moving. The tug is AI plane 1
  (`sim/multiplayer/position/plane1_*`), so after release its end of the rope follows the tug,
  from where the tug's hook was seen while towing.

How much it hangs. A real rope pulling a glider hangs a few decimetres (0.04 kg/m over 60 m at
1000 N: 0.2 m). While the native rope pulls (its ends 53 m apart or more) ours is drawn as long
as the hooks are apart and `TAUT_SLACK_M` more, on the runway and in the air: nearly straight
(0.8 m of hang over 56 m, worked out offline: a chord c with slack s hangs about sqrt(3 c s / 8),
and the rope's solver lets it stretch a little under its weight; with no slack at all it was a
rod). Nearer than that the native rope is slack, and so is ours: on the runway as long as the
hooks are apart and `GROUND_SLACK_M` more, paying out as the tug takes up the slack, so that it
does not lie in a wide curve; in the air the native rope's 53 m, hanging as the tug eases. Until
2026-12-05 it was drawn 57 m long in the air for a hang of 2-4 m (Juan Luis, 2026-11-21, after
Condor and Aerofly FS4), grown to after lift-off; he saw it go slack and fall into a curve as the
glider left the ground, and asked for it to go (2026-12-05). Most of that fall was X-Plane's own
line going slack after the session's first spoken line held the sim (see `plugin.XPluginEnable`).

States: no rope; on the tow (both ends X-Plane's); released (the glider's end free, the other
on the tug while the tug can be seen, for `TRAIL_S` seconds). A new flight starts over (the
plugin says so, `new_flight`; a glider put elsewhere is seen too); a shift of X-Plane's local
origin moves the rope with it. In a replay ours is taken away and X-Plane's line given back:
the line's ends are not replayed, so ours would hang where the flight left it.

Two flight loops. Before the flight model, `prepare` makes what the rope needs (its object, its
instances, the terrain probe): the SDK warns against making resources after the flight model.
After it, `update` moves the rope, so that it is drawn where the aircraft are this frame.

Every frame: 22 reads; while there is a rope, also its step and one position per segment,
300-400 us a frame in all (measured in X-Plane 12.4.4). No `xp` here: the SDK calls are in
`xpio.TowIO` and `xpio.SkyObjects`. Frames: the rope is solved in X-Plane's local frame with
its axes renamed (east, north, up) = (x, -z, y), which `engine.rope` allows for a rope this
short.
"""

import math
import time

from ..engine.rope import DRAG_CD, Rope

OBJECT_NAME = "segment"
NATIVE_SLACK_M = 53.0  # where the native rope starts pulling (measured above)
TAUT_SLACK_M = 0.01  # ours, while the native one pulls: this longer than the hooks are apart
# The air on our rope, as a share of a real rope's. Across a rope climbing to a tug 30 m above,
# a real rope's drag is two or three times its weight, and it bowed a longer rope of ours up and
# back (Juan Luis, 2026-11-21: "the curve is the wrong way round"). At a fifth gravity leads: a
# slack rope hangs down with the tug level, 15 m or 30 m above, and after release it still
# streams behind the tug, about 30 degrees down.
DRAG_SHARE = 0.2
SEGMENTS = 30
HOOK_REACH_M = 10.0  # the line's glider end is this close to the glider while it is real
LINE_REACH_M = 120.0  # and its tug end this close to the glider end
JUMP_M = 60.0  # the glider moved farther than this in one frame: it jumped
TUG_HOOK_REACH_M = 15.0  # the tug's hook is this close to AI plane 1's reference point
TRAIL_S = 90.0  # the released rope is drawn this long behind the tug
TRAIL_REACH_M = 3000.0  # and while the tug is this close to the glider
MAX_DT_S = 0.1
PROBE_PERIOD_S = 1.0  # the ground under the rope is probed this often
FLOOR_RATE_MS = 0.5  # and the rope's floor follows a new probe this fast, never by a jump
GROUND_AGL_M = 3.0  # the glider is on its ground roll below this
LENGTH_RATE_MS = 0.4  # a slack rope shortens this fast, never by a jump
# Waiting on the runway the tug is often nearer than NATIVE_SLACK_M, and a rope that long lay in
# a wide arc to one side (Juan Luis, 2026-11-22: "súper curva"). There it is drawn as long as
# the hooks are apart and this much more, and pays out as the tug takes up the slack.
GROUND_SLACK_M = 0.1
# Laid out on the runway, the rope's slack curves to the right of the line, or downwind when the
# wind across the line is at least this (about 2 kt). On the ground the wind then moves it as it
# does in the air, against the ground's friction, which holds it in a light wind.
CROSSWIND_MIN_MS = 1.0
PROBE_POINTS = 5  # the ground is probed under this many nodes: the ends and between them
# A rope resting on the runway lies on it: its axis one radius up, and a little more, since the
# ground between two probes may be higher than a straight line between them. With its axis on
# the ground it was half buried and could not be seen (Juan Luis, 2026-11-22).
ROPE_RADIUS_M = 0.0125  # drawn 25 mm thick: see tools/make_rope_obj.py
GROUND_CLEAR_M = ROPE_RADIUS_M + 0.02
END_JUMP_M = 10.0  # on the tow, a line end that moved farther than this in a frame jumped,
END_JUMP_MS = 80.0  # or farther than this speed allows in a long frame

# Each segment is drawn at its own length, as two rigid pieces PIECE_M long, one from each of its
# nodes toward the other, moved apart by the per-instance HALF_DATAREF (half the segment's
# length): a segment between PIECE_M - 2 OVERLAP_M and 2 (PIECE_M - OVERLAP_M) long is drawn
# whole, and no piece sticks out past a joint (`tools/make_rope_obj.py`). One fixed object for
# every length left gaps where the rope stretched and sticks where it was shorter (ChatGPT's
# review, 2026-11-22).
HALF_DATAREF = "xp_gliding/tow/half_m"
DATAREFS = (HALF_DATAREF,)
OVERLAP_M = 0.03  # each piece reaches this far past its node, to close the joint at a bend
PIECE_M = 36.0 / SEGMENTS  # segments of 1.14-2.34 m: a rope of 34-70 m in 30 of them
HALF_MAX_M = 5.0  # the object's animation range

NONE, TOWING, RELEASED = 0, 1, 2


def to_rope(x, y, z):
    return (x, -z, y)


def body_axes(psi_deg, theta_deg, phi_deg):
    """An aircraft's right, up and forward axes in (east, north, up), from X-Plane's heading,
    pitch and roll (positive phi: right wing down)."""
    psi, th, phi = math.radians(psi_deg), math.radians(theta_deg), math.radians(phi_deg)
    forward = (math.sin(psi) * math.cos(th), math.cos(psi) * math.cos(th), math.sin(th))
    right0 = (math.cos(psi), -math.sin(psi), 0.0)
    up0 = (right0[1] * forward[2] - right0[2] * forward[1],
           right0[2] * forward[0] - right0[0] * forward[2],
           right0[0] * forward[1] - right0[1] * forward[0])
    c, s = math.cos(phi), math.sin(phi)
    right = tuple(r * c - u * s for r, u in zip(right0, up0))
    up = tuple(u * c + r * s for r, u in zip(right0, up0))
    return right, up, forward


def _dist(p, q):
    return math.sqrt((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2)


def _ground_m(place, other):
    """Roughly how far apart two (lat, lon) are, m: enough to tell a jump from a frame's move."""
    north = (place[0] - other[0]) * 111_195.0
    across = (place[1] - other[1] + 180.0) % 360.0 - 180.0  # the short way, over 180 degrees too
    east = across * 111_195.0 * math.cos(math.radians(place[0]))
    return math.hypot(north, east)


def probe_nodes(segments, points=PROBE_POINTS):
    """The nodes the ground is probed under: both ends and evenly between."""
    return tuple(round(segments * k / (points - 1)) for k in range(points))


class LineReading:
    """One frame of what `tow.TowRope` reads, reused frame after frame. Positions are X-Plane's
    local (x, y, z), lists of three."""

    __slots__ = ("aircraft", "payload", "glider", "tug", "towing", "agl_m", "lat", "lon",
                 "wind_x", "wind_z", "rho", "tug_psi", "tug_theta", "tug_phi")

    def __init__(self):
        self.aircraft, self.payload, self.glider, self.tug = [], [], [0.0] * 3, [0.0] * 3
        self.towing = False
        self.agl_m = self.lat = self.lon = self.wind_x = self.wind_z = 0.0
        self.rho = 1.2
        self.tug_psi = self.tug_theta = self.tug_phi = 0.0


    def readable(self):
        """Are they all numbers? One sum: not finite if any of them is not."""
        return math.isfinite(sum(self.aircraft) + sum(self.payload) + sum(self.glider) + sum(self.tug) + self.agl_m
                             + self.lat + self.lon + self.wind_x + self.wind_z + self.rho + self.tug_psi
                             + self.tug_theta + self.tug_phi)


class TowStatus:
    """Published as datarefs, for the test pilot."""

    __slots__ = ("state", "frame_us", "sag_m", "span_m", "side_m", "half_dummy")

    def __init__(self):
        self.state = NONE
        self.frame_us = 0.0
        self.sag_m = 0.0  # the farthest node from the straight line between the ends
        self.span_m = 0.0  # between the ends
        self.side_m = 0.0  # the middle node, to the right of the line from the glider to the tug
        # HALF_DATAREF exists so the object finds it when it loads; its own value is never used.
        self.half_dummy = 0.0


class TowRope:
    """io: `xpio.TowIO` or a stand-in; objects: `xpio.SkyObjects("rope")` or a stand-in."""

    def __init__(self, io, objects, log, clock=time.monotonic):
        self.io = io
        self.objects = objects
        self.log = log
        self.clock = clock
        self.status = TowStatus()
        self.rope = Rope(NATIVE_SLACK_M, SEGMENTS, cd=DRAG_CD * DRAG_SHARE)
        self.obj = None
        self.loading = False
        self.instances = []
        self._data = [[0.0] for _ in range(SEGMENTS)]  # each instance's HALF_DATAREF
        self._want_instances = False
        self.native_hidden = False
        self._poses = None
        self._hook = None  # the tug's hook in its (right, up, forward) axes, seen while towing
        self._prev_glider = None
        self._prev_place = None
        self._released_at = None
        self._was_towing = False
        self._spent = None  # the glider's end of the native line as it froze on release
        self._probe_nodes = probe_nodes(SEGMENTS)
        self._floor = None  # under each probed node, local y, eased toward the probes
        self._floor_target = None
        self._floor_nodes = [0.0] * (SEGMENTS + 1)  # every node's, handed to the rope
        self._next_probe = 0.0
        self._paid_out = NATIVE_SLACK_M  # on the runway, the drawn length so far

    @property
    def state(self):
        return self.status.state

    def _set_rope_length(self, value):
        self.rope.length_m = value
        self.rope.rest_m = value / self.rope.segments

    def _length_toward(self, target, dt):
        now = self.rope.length_m
        step = LENGTH_RATE_MS * dt
        self._set_rope_length(min(now + step, target) if target > now else max(now - step, target))

    # --- before the flight model ------------------------------------------------

    def prepare(self, enabled):
        """Before the flight model, every frame: load the object, make the instances a rope
        about to be drawn needs, and the terrain probe. Nothing per frame once they are made."""
        if not enabled:
            return
        if self.obj is None:
            self._load()
        self.io.prepare()
        if self._want_instances and not self.instances and self.obj:
            made = [self.objects.create(self.obj, DATAREFS) for _ in range(SEGMENTS)]
            if None in made:
                for inst in made:
                    if inst is not None:
                        self.objects.destroy(inst)
                self.objects.unload(self.obj)
                self.obj = False  # do not try again
                self.log("tow rope: X-Plane gave no instance; its line stays")
            else:
                self.instances = made

    # --- after the flight model -------------------------------------------------

    def update(self, dt, enabled):
        """One frame. enabled: the pilot wants our rope."""
        if not enabled:
            self.clear()
            return
        io = self.io
        if io.in_replay():
            if self.status.state != NONE or self.instances or self.native_hidden:
                self.clear()
            return
        if io.paused():
            return
        t0 = time.perf_counter()
        line = io.read_line()
        if not line.readable():
            return  # as while X-Plane loads something: the rope stays as it is; taken in, it would never leave it
        a, b = to_rope(*line.aircraft), to_rope(*line.payload)
        glider = to_rope(*line.glider)
        towing = line.towing
        # A jump of the glider in X-Plane's local frame is either the frame's origin moving (the
        # glider stays where it is on the Earth) or the glider put somewhere else: a new flight.
        moved = self._prev_glider is not None and _dist(glider, self._prev_glider) > JUMP_M
        shift = tuple(g - p for g, p in zip(glider, self._prev_glider)) if moved else None
        place = (line.lat, line.lon)
        elsewhere = self._prev_place is not None and _ground_m(place, self._prev_place) > JUMP_M
        self._prev_glider, self._prev_place = glider, place
        live = (_dist(a, glider) < HOOK_REACH_M and 1.0 < _dist(a, b) < LINE_REACH_M)
        state = self.status.state
        if elsewhere:
            self._spent = None
        if elsewhere and state != NONE:
            self._drop()
            state = NONE
            self._was_towing = False
        elif shift is not None and state != NONE:
            self.rope.shift(*shift)

        if state == NONE:
            # Waiting on the runway the line is there before the tow; after a release its frozen
            # ends may still be beside a glider that stopped, and are not a new tow.
            fresh = self._spent is None or _dist(a, self._spent) > 0.05
            if live and (towing or (line.agl_m < 2.0 and fresh)):
                self._attach(a, b, line)
                state = TOWING
        elif state == TOWING:
            if self._was_towing and not towing:
                self._spent = a
                self._release(line)
                state = RELEASED
            elif not live:
                self._drop()
                state = NONE
            elif self._ends_jumped(a, b, dt):
                # The line was set up again where the rope is (a new tow from the same spot):
                # laid out afresh rather than dragged across.
                self._attach(a, b, line)
        elif state == RELEASED:
            if live and towing:
                self._attach(a, b, line)  # a new tow
                state = TOWING
            elif self.clock() - self._released_at > TRAIL_S:
                self._drop()
                state = NONE
        self._was_towing = towing
        self.status.state = state
        if state == NONE:
            self._hide_native(False)
            return

        wind = (line.wind_x, -line.wind_z, 0.0)
        dt = min(MAX_DT_S, max(0.0, dt))
        if state == TOWING:
            self._towing_length(a, b, line, dt)
        ground = self._ground_under(line, dt)
        if state == TOWING:
            self._learn_hook(line, b)
            self.rope.step(dt, a, b, wind=wind, ground_up=ground, rho=line.rho)
        else:
            hook = self._tug_hook(line)
            if hook is None or _dist(hook, glider) > TRAIL_REACH_M:
                self._drop()
                self.status.state = NONE
                self._hide_native(False)
                return
            self.rope.step(dt, None, hook, wind=wind, ground_up=ground, rho=line.rho)
        self._draw()
        self._hide_native(True)
        self._measure()
        us = (time.perf_counter() - t0) * 1e6
        self.status.frame_us += 0.05 * (us - self.status.frame_us)

    # --- states ----------------------------------------------------------------

    @staticmethod
    def _ground_length(a, b):
        return min(NATIVE_SLACK_M, _dist(a, b) + GROUND_SLACK_M)

    def _towing_length(self, a, b, line, dt):
        """The drawn length on the tow (see "How much it hangs"): the hooks' distance while the
        native rope pulls; slack, on the runway paying out and never shorter, in the air the
        native rope's length. After release it stays as it was.

        Pulled, it is as long as the hooks were apart at the frame's start or are at its end,
        whichever is more: the rope's substeps move the ends between the two, and the hooks are
        never farther apart on the way than at one of them. Fitted to the end alone, a line
        shortening through the frame (X-Plane's rope is a bungee) was longer than the rope on the
        way: it snapped straight, and its speed from snapping threw it metres the frame after.
        At 36 fps (in VR) the line breathing 0.3 m sent the rope 11 m out (Juan Luis,
        2026-12-09: "se vuelve loca" in the air)."""
        n = self.rope.nodes
        taut = max(_dist(a, b), _dist(n[0], n[-1])) + TAUT_SLACK_M
        if taut >= NATIVE_SLACK_M:
            self._set_rope_length(taut)
            self._paid_out = NATIVE_SLACK_M  # all paid out
        elif line.agl_m < GROUND_AGL_M:
            self._paid_out = max(self._paid_out, self._ground_length(a, b))
            if self._paid_out > self.rope.length_m:
                self._set_rope_length(self._paid_out)
            else:
                self._length_toward(self._paid_out, dt)
        else:
            self._length_toward(NATIVE_SLACK_M, dt)

    def _ends_jumped(self, a, b, dt):
        reach = max(END_JUMP_M, END_JUMP_MS * max(0.0, dt))
        return _dist(a, self.rope.nodes[0]) > reach or _dist(b, self.rope.nodes[-1]) > reach

    def _ground_under(self, line, dt):
        """The runway under the rope, probed under a few nodes and straight between them, lifted
        so that a rope resting on it lies on it (GROUND_CLEAR_M). `y_agl` is not the wheels'
        height (the ASK 21's hook sat 0.55 m under its reference point while y_agl read 0.03,
        2026-11-21). A new probe is followed at FLOOR_RATE_MS: a floor that jumped threw the
        rope up."""
        now = self.clock()
        fallback = line.glider[1] - line.agl_m
        if now >= self._next_probe or self._floor_target is None:
            self._next_probe = now + PROBE_PERIOD_S
            target = []
            for i in self._probe_nodes:
                e, n, u = self.rope.nodes[i]
                y = self.io.ground_y(e, u, -n)
                target.append(fallback if y is None else y)
            self._floor_target = target
            if self._floor is None:
                self._floor = list(target)
        step = FLOOR_RATE_MS * dt
        floor, nodes = self._floor, self._probe_nodes
        for k, goal in enumerate(self._floor_target):
            d = goal - floor[k]
            floor[k] += max(-step, min(step, d))
        out = self._floor_nodes
        for k in range(len(nodes) - 1):
            i0, i1 = nodes[k], nodes[k + 1]
            y0, y1 = floor[k] + GROUND_CLEAR_M, floor[k + 1] + GROUND_CLEAR_M
            for i in range(i0, i1 + 1):
                out[i] = y0 + (y1 - y0) * (i - i0) / (i1 - i0)
        return out

    def _attach(self, a, b, line):
        self._floor = self._floor_target = None
        self._paid_out = self._ground_length(a, b)
        self._set_rope_length(max(self._paid_out, _dist(a, b) + TAUT_SLACK_M) if line.agl_m < GROUND_AGL_M
                              else max(NATIVE_SLACK_M, _dist(a, b) + TAUT_SLACK_M))
        # The slack lies downwind: with a crosswind from the right, to the left of the line.
        dx, dy = b[0] - a[0], b[1] - a[1]
        across = line.wind_x * dy + line.wind_z * dx  # the wind (x, -z) on (dy, -dx): to the right
        self.rope.reset(a, b, left=across < -CROSSWIND_MIN_MS * math.hypot(dx, dy))
        self._hook = None
        self._released_at = None
        self._want_instances = True
        self.log("tow rope: on the tow, ours drawn in place of X-Plane's line")

    def _release(self, line):
        self.rope.release_a()
        self._released_at = self.clock()
        self.log("tow rope: released" + ("" if self._hook else "; the tug cannot be followed, the rope goes"))

    def _drop(self):
        self._want_instances = False
        self._destroy_instances()
        self._hook = None
        self._released_at = None

    def clear(self):
        """No rope drawn and X-Plane's line given back."""
        self._drop()
        self.status.state = NONE
        self._was_towing = False
        self._hide_native(False)

    def new_flight(self):
        """A new flight, or the same one restarted: whatever rope there was is gone, even where
        the glider starts within a jump of where it was."""
        self.clear()
        self._spent = None
        self._prev_glider = self._prev_place = None

    def shutdown(self):
        self.clear()
        self.io.release()
        if self.obj:
            self.objects.unload(self.obj)
        self.obj = None

    # --- the tug ---------------------------------------------------------------

    def _learn_hook(self, line, b):
        tug = to_rope(*line.tug)
        d = (b[0] - tug[0], b[1] - tug[1], b[2] - tug[2])
        if math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2) > TUG_HOOK_REACH_M:
            self._hook = None  # plane 1 is not the tug
            return
        axes = body_axes(line.tug_psi, line.tug_theta, line.tug_phi)
        self._hook = tuple(sum(di * ai for di, ai in zip(d, axis)) for axis in axes)

    def _tug_hook(self, line):
        if self._hook is None:
            return None
        tug = to_rope(*line.tug)
        axes = body_axes(line.tug_psi, line.tug_theta, line.tug_phi)
        return tuple(tug[i] + sum(h * axis[i] for h, axis in zip(self._hook, axes)) for i in range(3))

    # --- drawing ---------------------------------------------------------------

    def _load(self):
        if self.loading:
            return
        self.loading = True

        def loaded(obj, _name):
            self.loading = False
            if obj is None:
                self.log("tow rope: its object did not load; X-Plane's line stays")
                self.obj = False  # do not try again
                return
            self.obj = obj

        self.objects.load_async(OBJECT_NAME, loaded)

    def _draw(self):
        """Every segment where it is, at its length. The instances are made before the flight
        model (`prepare`): the first frame of a rope has none yet, and X-Plane's line shows."""
        if not self.instances:
            return
        self._poses = self.rope.segment_poses(self._poses)
        set_position = self.objects.set_position
        for inst, data, (e, n, u, length, heading, pitch) in zip(self.instances, self._data, self._poses):
            data[0] = min(HALF_MAX_M, 0.5 * length)
            set_position(inst, e, u, -n, data, pitch=pitch, heading=heading)

    def _destroy_instances(self):
        for inst in self.instances:
            self.objects.destroy(inst)
        self.instances = []

    def _hide_native(self, hide):
        # Only while ours is drawn: X-Plane's line stays whenever ours cannot be.
        # Written every frame while ours is drawn: something else (a script, the test pilot) may
        # have turned X-Plane's line back on (seen 2026-11-21). One write a frame.
        hide = bool(hide and self.instances)
        if hide or hide != self.native_hidden:
            self.io.hide_native_line(hide)
            self.native_hidden = hide

    def _measure(self):
        nodes = self.rope.nodes
        a, b = nodes[0], nodes[-1]
        span = _dist(a, b)
        sag = 0.0
        if span > 1e-6:
            u = tuple((q - p) / span for p, q in zip(a, b))
            for p in nodes:
                d = tuple(pi - ai for pi, ai in zip(p, a))
                along = sum(di * ui for di, ui in zip(d, u))
                off = math.sqrt(max(0.0, sum(di * di for di in d) - along * along))
                sag = max(sag, off)
        self.status.sag_m = sag
        self.status.span_m = span
        dx, dy = b[0] - a[0], b[1] - a[1]
        flat = math.hypot(dx, dy)
        m = nodes[len(nodes) // 2]
        self.status.side_m = ((m[0] - a[0]) * dy - (m[1] - a[1]) * dx) / flat if flat > 1e-6 else 0.0
