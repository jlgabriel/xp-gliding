"""Our tug pilot: how X-Plane's tug flies an aerotow, along a route the pilot chose.

X-Plane's native aerotow pulls the glider with its own rope from wherever its tug (AI plane 1) is,
also when a plugin moves the tug (seen in X-Plane 12.4.4, 2026-12-03). So the tug's aircraft, its
look and X-Plane's rope stay, and this decides where the tug goes: the take-off a tug pilot flies
for a glider, a tow speed for the glider, a route over the ground, the release height, and after
the release a descent away from the glider and a landing back on the runway it left from.

Why. X-Plane's AI flies each tug at its own aircraft's speeds: the PA-18 lifts off before the glider
and climbs steeply, which made the take-off nearly impossible to fly by hand, while with a tug that
lifted off after the glider it was easy (Juan Luis, 2026-11-21). Here the tug waits on the runway
for the glider to fly, stays low, then climbs at CLIMB_MS.

Frame: east-north-up metres, the adapter's (X-Plane's local frame with its axes renamed, as for the
rope); headings in degrees true, clockwise from north. Kinematic: the tug is not slowed by the
glider, and flies where it is told at the speed it is told, as a good tug pilot does.

Routes are ground waypoints in the runway's frame: metres along the tug's heading at the start
and to its right. Flown with the wind allowed for, a circuit stays over the field whatever the
wind. A route that loops goes round again; one that does not keeps its last heading.

Pure Python: no `xp`, no randomness (the adapter picks a random route).
"""

import math

GRAVITY = 9.81
RHO0 = 1.225

# Speeds and climb.
TOW_SPEED_FACTOR = 1.45  # times the glider's stall speed as X-Plane gives it (`acf_Vs`, knots): 43 kt
# for the ASK 21, above its real 65 km/h, so 115 km/h, about what an ASK 21 is towed at
TOW_SPEED_RANGE_KMH = (100.0, 140.0)
DEFAULT_TOW_KMH = 110.0  # the glider's stall speed unknown
CLIMB_MS = 2.5
LOW_CLIMB_MS = 1.0  # just after lift-off, until LOW_M above the field
LOW_M = 15.0
VZ_RATE_MS2 = 0.5  # how fast the climb rate changes
LEVEL_M = 2.0  # this close under the release height, the tug is there
AIR_ACCEL_MS2 = 1.0

# On the runway.
SLACK_SPEED_MS = 1.5  # taking up the slack, at walking pace
SLACK_MAX_S = 8.0
ROLL_ACCEL_MS2 = 1.2
LIFTOFF_SHARE = 0.85  # the tug lifts off at this share of the tow speed, the glider up or not: who
# is up first depends on how each is flown (a tug that waited for the glider made a pilot who waited
# for the tug roll far down the runway with it); with the glider still down it stays low
GLIDER_UP_M = 1.0  # the glider is flying once this high
TAIL_UP_MS = 15.0  # a taildragger's tail is up by this ground speed

# Turns and attitude.
ROUTE_MIN_M = 120.0  # no turns below this height above the field
BANK_DEG = 20.0
BANK_PER_DEG = 1.5  # degrees of bank per degree of heading still to turn
ROLL_RATE_DS = 10.0
PITCH_RATE_DS = 3.0
AOA_DEG = 3.0
SWITCH_M = 350.0  # a waypoint this close is reached
CIRCLE_R_M = 350.0  # under a cloud the tug circles at this radius
CIRCLE_AT_M = 600.0  # from this close to the cloud's centre
CIRCLE_PULL = 0.1  # degrees of heading per metre off the circle

# The release.
WAVE_OFF_S = 45.0  # after reaching the release height, the tug rocks its wings
ROCK_S = 6.0
ROCK_DEG = 15.0
ROCK_HZ = 0.5
ROCK_ROLL_RATE_DS = 50.0  # a wing rock is brisk
TUG_RELEASES_S = 30.0  # after rocking, the tug releases the glider

# After the release.
DEPART_BANK_DEG = 30.0  # away to the left, down
DEPART_TURN_DEG = 120.0
DEPART_SINK_MS = 5.0
RETURN_SINK_MS = 4.0
# After the release, a circuit to land: downwind on the side of the runway the tug is on, base, a
# short final. A straight-in final from 4.5 km out took six minutes in X-Plane (2026-12-03).
CIRCUIT_SIDE_M = 700.0  # the downwind leg this far beside the runway
DOWNWIND_FROM_M = 300.0  # from abeam this point (along the runway from the tug's start)
BASE_AT_M = -1500.0  # to this one, where it turns onto base and final
CIRCUIT_M = 150.0  # down to this height on the circuit
CIRCUIT_HIGH_M = 30.0  # higher than this over it, the tug circles down before going on
GROUND_HOLD_M = 5.0  # with the glider still on the runway, the tug climbs no higher
GLIDE_DEG = 3.0
APPROACH_SHARE = 0.8  # of the tow speed
TOUCHDOWN_M = 150.0  # past the start point
FLARE_M = 0.3
ROLLOUT_DECEL_MS2 = 2.0
# Stopped after its landing, the tug leaves the runway, to the side it flew its circuit on, and parks
# beside it: parked on the centreline, it sat where the glider lands (seen 2026-12-03).
CLEAR_M = 40.0  # it parks this far beside the centreline
TAXI_MS = 3.0
TAXI_TURN_DS = 20.0
CLEAR_ANGLE_DEG = 60.0  # it turns off the runway at this angle
GLIDE_GAIN = 0.15  # 1/s on the height error on the glide path
LINE_GAIN = 0.2  # degrees of heading per metre off the centreline
MIN_CLEAR_M = 60.0  # in the air it climbs back to this over the ground when lower
HARD_CLEAR_M = 30.0  # and is held no lower than this: over ground rising faster than it climbs

# Phases.
WAITING, SLACK, ROLL, TOWING, DEPART, RETURN, FINAL, ROLLOUT, PARKED, CLEARING = range(10)
PHASE_NAMES = ("waiting", "slack", "roll", "towing", "depart", "return", "final", "rollout", "parked", "clearing")
ON_GROUND = (WAITING, SLACK, ROLL, ROLLOUT, PARKED, CLEARING)

# Routes: (waypoints (along, right) in metres from the tug's start, loops). "clouds" flies to the
# target it is given, and out along the runway's heading while it has none.
ROUTES = {
    "straight": (((20000.0, 0.0),), False),
    "left_circuit": (((2500.0, 0.0), (2500.0, -1500.0), (-1500.0, -1500.0), (-1500.0, 0.0)), True),
    "right_circuit": (((2500.0, 0.0), (2500.0, 1500.0), (-1500.0, 1500.0), (-1500.0, 0.0)), True),
    "out_left": (((2500.0, 0.0), (2500.0, -20000.0)), False),
    "out_right": (((2500.0, 0.0), (2500.0, 20000.0)), False),
    "clouds": (((20000.0, 0.0),), False),
}
ROUTE_NAMES = tuple(ROUTES)

# Events, each said once: what the adapter tells the pilot or does.
RELEASE_HEIGHT, ROCKING, TUG_RELEASES, LANDED = "release height", "rocking", "tug releases", "landed"


def _finite(*values):
    return all(math.isfinite(v) for v in values)


def wrap180(deg):
    return (deg + 180.0) % 360.0 - 180.0


def tow_speed_kmh(stall_kmh):
    """The tow speed for a glider: TOW_SPEED_FACTOR times its stall speed, within the range."""
    if stall_kmh is None or not stall_kmh == stall_kmh or stall_kmh <= 0.0:
        return DEFAULT_TOW_KMH
    lo, hi = TOW_SPEED_RANGE_KMH
    return min(hi, max(lo, TOW_SPEED_FACTOR * stall_kmh))


def heading_to(e, n, target_e, target_n, tas, wind_e, wind_n):
    """Heading (degrees true) to fly to make good the track to the target in this wind."""
    de, dn = target_e - e, target_n - n
    track = math.atan2(de, dn)
    right = (math.cos(track), -math.sin(track))
    cross = wind_e * right[0] + wind_n * right[1]
    wca = math.asin(max(-0.9, min(0.9, cross / max(tas, 1.0))))
    return math.degrees(track - wca) % 360.0


class TugInputs:
    """What the tug pilot sees each step, reused step after step.

    started: the glider's brake is off and the tow under way; taut: the rope pulls; released: the
    rope is off; glider_agl_m: the glider's height above the ground; wind_e, wind_n: m/s; rho: kg/m3;
    ground_u: the ground under the tug (m, up), None while unknown; target: (e, n) of a cloud for the
    "clouds" route, or None."""

    __slots__ = ("started", "taut", "released", "glider_agl_m", "wind_e", "wind_n", "rho", "ground_u",
                 "target")

    def __init__(self):
        self.started = self.taut = self.released = False
        self.glider_agl_m = 0.0
        self.wind_e = self.wind_n = 0.0
        self.rho = RHO0
        self.ground_u = None
        self.target = None


class TugPilot:
    """One tow, from the tug waiting on the runway to the tug parked after landing.

    start: the tug's place (e, n, u) and attitude (heading, pitch, roll in degrees) when the tow is
    set up; ground_u: the ground under it then (m, up; None to take the tug's height); tow_kmh: the
    tow's indicated airspeed; release_m: the release height above the field."""

    def __init__(self, route, start, attitude, ground_u, tow_kmh=DEFAULT_TOW_KMH, release_m=600.0):
        if route not in ROUTES:
            raise ValueError(f"no route {route!r}")
        self.route = route
        self.e, self.n, self.u = (float(c) for c in start)
        self.psi, theta0, phi0 = (float(c) for c in attitude)
        self.theta0 = theta0
        self.theta, self.phi = theta0, phi0
        self.start = (self.e, self.n)
        self.runway_psi = self.psi
        self.field_u = self.u if ground_u is None else float(ground_u)
        self.gear_m = self.u - self.field_u  # the tug's reference point above the ground
        self.ground_u = self.field_u
        self.tow_ias = tow_kmh / 3.6
        self.release_m = float(release_m)
        self.phase = WAITING
        self.speed = 0.0  # ground speed on the ground, true airspeed in the air
        self.vz = 0.0
        self.t_phase = 0.0
        self.top_t = None  # time since the release height was reached
        self.events_said = set()
        self.max_agl = 0.0
        self.turned = 0.0
        self.circling = False
        points, self.loops = ROUTES[route]
        self.waypoints = [self.runway_point(a, r) for a, r in points]
        self.next_wp = 0
        self.free_heading = None  # past the last waypoint of a route that does not loop
        self.landed = False  # down on its runway after the tow: it then leaves the runway
        self.side = -1.0  # the side of the runway it flew its circuit on: -1 left, 1 right
        self.final_points = []  # the circuit, set as the return starts
        self.touchdown = self.runway_point(TOUCHDOWN_M, 0.0)

    # --- geometry ---------------------------------------------------------------------

    def runway_point(self, along, right):
        h = math.radians(self.runway_psi)
        return (self.start[0] + along * math.sin(h) + right * math.cos(h),
                self.start[1] + along * math.cos(h) - right * math.sin(h))

    def runway_coords(self, e, n):
        """(along, right) of a point in the runway's frame."""
        h = math.radians(self.runway_psi)
        de, dn = e - self.start[0], n - self.start[1]
        return de * math.sin(h) + dn * math.cos(h), de * math.cos(h) - dn * math.sin(h)

    @property
    def height_m(self):
        """Above the field, of the tug's reference point less its height on its wheels."""
        return self.u - self.gear_m - self.field_u

    @property
    def phase_name(self):
        return PHASE_NAMES[self.phase]

    @property
    def flying(self):
        return self.phase not in ON_GROUND

    def tas_for(self, ias, rho):
        return ias * math.sqrt(RHO0 / max(0.3, rho))

    # --- one step ---------------------------------------------------------------------

    def step(self, dt, inp):
        """Move the tug by dt seconds. Returns the events of this step (a tuple, mostly empty)."""
        events = []
        if not (dt > 0.0 and _finite(inp.wind_e, inp.wind_n, inp.rho, inp.glider_agl_m)
                and (inp.ground_u is None or math.isfinite(inp.ground_u))):
            return ()  # a frame X-Plane gave no numbers for: the tug stays where it is
        if inp.ground_u is not None:
            self.ground_u = inp.ground_u
        self.t_phase += dt
        phase = self.phase
        tow_tas = self.tas_for(self.tow_ias, inp.rho)
        if phase in (SLACK, ROLL) and inp.released:
            self._enter(ROLLOUT)  # the take-off abandoned: the tug stops
        elif phase == TOWING and inp.released:
            self._enter(DEPART)
        phase = self.phase

        if phase == WAITING:
            if inp.started:
                self._enter(SLACK)
        elif phase == SLACK:
            self._ground_move(dt, SLACK_SPEED_MS, 1.0)
            if inp.taut or self.t_phase > SLACK_MAX_S:
                self._enter(ROLL)
        elif phase == ROLL:
            headwind = -(inp.wind_e * math.sin(math.radians(self.psi)) + inp.wind_n * math.cos(math.radians(self.psi)))
            self._ground_move(dt, max(0.0, tow_tas - headwind), ROLL_ACCEL_MS2)
            airspeed = self.speed + headwind
            if airspeed >= LIFTOFF_SHARE * tow_tas:
                self.speed = airspeed
                self._enter(TOWING)
        elif phase in (TOWING, DEPART, RETURN, FINAL):
            self._fly(dt, inp, tow_tas, events)
        elif phase == ROLLOUT:
            self._ground_move(dt, 0.0, ROLLOUT_DECEL_MS2)
            if self.speed <= 0.0:
                if self.landed:
                    self._say(LANDED, events)
                    self._enter(CLEARING)
                else:
                    self._enter(PARKED)  # a take-off abandoned: it stays where it stopped
        elif phase == CLEARING:
            self._clear_runway(dt)
        if self.phase in ON_GROUND:
            self.u = self.ground_u + self.gear_m
            self.vz = 0.0
            self._ground_attitude(dt)
        else:
            self.max_agl = max(self.max_agl, self.u - self.gear_m - self.ground_u)
        return tuple(events)

    def _enter(self, phase):
        self.phase = phase
        self.t_phase = 0.0
        if phase == DEPART:
            self.turned = 0.0

    def _say(self, event, events):
        if event not in self.events_said:
            self.events_said.add(event)
            events.append(event)

    # --- on the ground ----------------------------------------------------------------

    def _ground_move(self, dt, target, accel):
        if self.speed < target:
            self.speed = min(target, self.speed + accel * dt)
        else:
            self.speed = max(target, self.speed - accel * dt)
        h = math.radians(self.psi)
        self.e += self.speed * math.sin(h) * dt
        self.n += self.speed * math.cos(h) * dt

    def _clear_runway(self, dt):
        """Off the runway at CLEAR_ANGLE_DEG to its side, then parallel to it, and stop."""
        along, right = self.runway_coords(self.e, self.n)
        off = self.side * right
        if off < CLEAR_M:
            want, speed = self.runway_psi + self.side * CLEAR_ANGLE_DEG, TAXI_MS
        else:
            want = self.runway_psi
            speed = 0.0 if abs(wrap180(want - self.psi)) < 2.0 else TAXI_MS
        err = wrap180(want - self.psi)
        self.psi = (self.psi + max(-TAXI_TURN_DS * dt, min(TAXI_TURN_DS * dt, err))) % 360.0
        self._ground_move(dt, speed, ROLL_ACCEL_MS2)
        if off >= CLEAR_M and self.speed <= 0.0:
            self._enter(PARKED)

    def _ground_attitude(self, dt):
        """A taildragger (sitting nose-up) raises its tail as it gathers speed. Landed, the tug
        lines up with the runway: on final it flew crabbed into the wind."""
        if self.phase in (ROLLOUT, PARKED):
            self.psi = (self.psi + max(-ROLL_RATE_DS * dt, min(ROLL_RATE_DS * dt,
                                                               wrap180(self.runway_psi - self.psi)))) % 360.0
        target = self.theta0 * max(0.0, 1.0 - self.speed / TAIL_UP_MS) if self.theta0 > 4.0 else self.theta0
        self.theta += max(-PITCH_RATE_DS * dt, min(PITCH_RATE_DS * dt, target - self.theta))
        self.phi += max(-ROLL_RATE_DS * dt, min(ROLL_RATE_DS * dt, -self.phi))

    # --- in the air -------------------------------------------------------------------

    def _fly(self, dt, inp, tow_tas, events):
        phase = self.phase
        height = self.height_m
        bank_max = BANK_DEG
        rock = 0.0
        if phase == TOWING:
            speed = tow_tas
            # Levelling off in time: the climb eases so as to stop at the release height.
            room = self.release_m - height
            climb_room = room
            if inp.glider_agl_m <= GLIDER_UP_M and self.top_t is None:
                # Low over the ground under it, not over the field: the runway can slope.
                climb_room = min(room, GROUND_HOLD_M - (self.u - self.gear_m - self.ground_u))
            vz = min(LOW_CLIMB_MS if height < LOW_M else CLIMB_MS,
                     math.sqrt(2.0 * VZ_RATE_MS2 * max(0.0, climb_room)))
            if room < LEVEL_M:
                if self.top_t is None:
                    self.top_t = 0.0
                    self._say(RELEASE_HEIGHT, events)
            if self.top_t is not None:
                self.top_t += dt
                if self.top_t >= WAVE_OFF_S:
                    self._say(ROCKING, events)
                    t = self.top_t - WAVE_OFF_S
                    if t < ROCK_S:
                        rock = ROCK_DEG * math.sin(2.0 * math.pi * ROCK_HZ * t)
                if self.top_t >= WAVE_OFF_S + TUG_RELEASES_S:
                    self._say(TUG_RELEASES, events)
            want = self._route_heading(inp, speed, height)
        elif phase == DEPART:
            speed = tow_tas
            bank_max = DEPART_BANK_DEG
            if self.turned <= 0.0 and height < ROUTE_MIN_M:
                # Released low: straight ahead and up before turning away. Released at 5 m, it
                # turned at 30 degrees of bank 6 m over the ground (Gemini's audit of 2.6.1).
                vz = CLIMB_MS
                want = self.psi
            else:
                vz = -DEPART_SINK_MS if height > CIRCUIT_M else 0.0
                want = (self.psi - 90.0) % 360.0  # always turning left
            if self.turned >= DEPART_TURN_DEG:
                self._enter(RETURN)
                self.final_points = self._circuit()
        elif phase == RETURN:
            speed = APPROACH_SHARE * tow_tas
            goal = self.final_points[0]
            want = heading_to(self.e, self.n, goal[0], goal[1], speed, inp.wind_e, inp.wind_n)
            # To the circuit's height: down to it, or up to it after a low release or a go-around (it
            # flew a whole circuit 6 m over the ground); over high ground, down to its floor over it
            # (held over a hill above the circuit's height, it circled there for good).
            approach_u = max(self.field_u + CIRCUIT_M, self.ground_u + min(MIN_CLEAR_M, self.max_agl)) + self.gear_m
            vz = max(-RETURN_SINK_MS, min(CLIMB_MS, GLIDE_GAIN * (approach_u - self.u)))
            high = self.u > approach_u + CIRCUIT_HIGH_M
            if math.hypot(goal[0] - self.e, goal[1] - self.n) < SWITCH_M and not high:
                self.final_points.pop(0)
                if not self.final_points:
                    self._enter(FINAL)
        else:  # FINAL
            speed = APPROACH_SHARE * tow_tas
            along, right = self.runway_coords(self.e, self.n)
            to_go = self.runway_coords(*self.touchdown)[0] - along
            track = (self.runway_psi - max(-30.0, min(30.0, LINE_GAIN * right))) % 360.0
            want = self._wind_corrected(track, speed, inp)
            # The glide path to the touchdown point, then on down to the runway under the tug: on a
            # runway sloping down, held at the touchdown point's height it never landed (Gemini).
            base_u = self.field_u if to_go > 0.0 else min(self.field_u, self.ground_u)
            glide_u = base_u + self.gear_m + max(0.0, to_go) * math.tan(math.radians(GLIDE_DEG))
            gs = self._ground_speed(speed, inp)
            vz = max(-RETURN_SINK_MS, min(0.5, -gs * math.tan(math.radians(GLIDE_DEG))
                                         + GLIDE_GAIN * (glide_u - self.u)))
            if to_go < -2000.0:
                # Well past the runway and still up: round again, from the height it is at (its floor
                # from the highest it had been put it 45 m up in a frame).
                self._enter(RETURN)
                self.final_points = self._circuit()
                self.max_agl = max(0.0, self.u - self.gear_m - self.ground_u)
                return
            if self.u - self.gear_m - self.ground_u <= FLARE_M:
                self.speed = self._ground_speed(self.speed, inp)
                self.u = self.ground_u + self.gear_m
                self.landed = True
                self._enter(ROLLOUT)
                return

        if phase != FINAL:
            # Under its floor over the ground, it climbs back to it.
            floor = self.ground_u + self.gear_m + min(MIN_CLEAR_M, self.max_agl)
            if self.u < floor:
                vz = max(vz, min(CLIMB_MS, GLIDE_GAIN * (floor - self.u)))
        # Speed and climb follow their targets at their rates.
        self.speed += max(-AIR_ACCEL_MS2 * dt, min(AIR_ACCEL_MS2 * dt, speed - self.speed))
        self.vz += max(-VZ_RATE_MS2 * dt, min(VZ_RATE_MS2 * dt, vz - self.vz))
        # Bank toward the heading wanted, at the roll rate; the heading follows the bank.
        err = wrap180(want - self.psi)
        phi_cmd = max(-bank_max, min(bank_max, BANK_PER_DEG * err)) + rock
        rate = ROCK_ROLL_RATE_DS if rock else ROLL_RATE_DS
        self.phi += max(-rate * dt, min(rate * dt, phi_cmd - self.phi))
        turn = math.degrees(GRAVITY * math.tan(math.radians(self.phi)) / max(self.speed, 5.0)) * dt
        self.psi = (self.psi + turn) % 360.0
        if self.phase == DEPART:
            self.turned += -turn
        h = math.radians(self.psi)
        self.e += (self.speed * math.sin(h) + inp.wind_e) * dt
        self.n += (self.speed * math.cos(h) + inp.wind_n) * dt
        self.u += self.vz * dt
        if self.phase != FINAL:
            # Held over ground that rises faster than it climbs (the floor itself put it there in a
            # frame, a jump the glider on the rope felt).
            floor = self.ground_u + self.gear_m + min(HARD_CLEAR_M, self.max_agl)
            if self.u < floor:
                self.u = floor
                self.vz = max(self.vz, 0.0)
        gamma = math.degrees(math.atan2(self.vz, max(self.speed, 1.0)))
        target_theta = gamma + AOA_DEG
        self.theta += max(-PITCH_RATE_DS * dt, min(PITCH_RATE_DS * dt, target_theta - self.theta))

    def velocity(self, inp):
        """(east, north, up) m/s over the ground, as the tug flies, for X-Plane."""
        h = math.radians(self.psi)
        ve, vn = self.speed * math.sin(h), self.speed * math.cos(h)
        if self.phase in ON_GROUND:
            return ve, vn, 0.0
        return ve + inp.wind_e, vn + inp.wind_n, self.vz

    def _circuit(self):
        """Downwind on the side of the runway the tug is on, then base: the points to fly through
        before the final. Already behind the downwind's start, it joins the downwind halfway."""
        along, right = self.runway_coords(self.e, self.n)
        side = -1.0 if right <= 0.0 else 1.0
        self.side = side
        points = [(DOWNWIND_FROM_M, side * CIRCUIT_SIDE_M), (BASE_AT_M, side * CIRCUIT_SIDE_M), (BASE_AT_M, 0.0)]
        if along < 0.5 * (DOWNWIND_FROM_M + BASE_AT_M):
            points = points[1:]
        return [self.runway_point(a, r) for a, r in points]

    def _ground_speed(self, speed, inp):
        h = math.radians(self.psi)
        return max(0.0, speed + inp.wind_e * math.sin(h) + inp.wind_n * math.cos(h))

    def _wind_corrected(self, track_deg, tas, inp):
        t = math.radians(track_deg)
        cross = inp.wind_e * math.cos(t) - inp.wind_n * math.sin(t)
        return (track_deg - math.degrees(math.asin(max(-0.9, min(0.9, cross / max(tas, 1.0)))))) % 360.0

    def _route_heading(self, inp, tas, height):
        """The heading the route wants now."""
        if height < ROUTE_MIN_M:
            return self._wind_corrected(self.runway_psi, tas, inp)
        if self.route == "clouds" and inp.target is not None:
            te, tn = inp.target
            r = math.hypot(te - self.e, tn - self.n)
            if r < CIRCLE_AT_M or (self.circling and r < 2.0 * CIRCLE_AT_M):
                self.circling = True
                bearing = math.degrees(math.atan2(te - self.e, tn - self.n))
                off = max(-60.0, min(60.0, CIRCLE_PULL * (r - CIRCLE_R_M)))
                return (bearing + 90.0 - off) % 360.0  # a left-hand circle round the cloud
            self.circling = False
            return heading_to(self.e, self.n, te, tn, tas, inp.wind_e, inp.wind_n)
        self.circling = False  # no cloud now: circling one is over
        if self.free_heading is not None:
            return self.free_heading
        wp = self.waypoints[self.next_wp]
        if math.hypot(wp[0] - self.e, wp[1] - self.n) < SWITCH_M:
            if self.next_wp + 1 < len(self.waypoints):
                self.next_wp += 1
            elif self.loops:
                self.next_wp = 0
            else:
                self.free_heading = self.psi
                return self.free_heading
            wp = self.waypoints[self.next_wp]
        return heading_to(self.e, self.n, wp[0], wp[1], tas, inp.wind_e, inp.wind_n)
