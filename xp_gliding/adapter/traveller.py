"""One instance that feeds many clouds, going from one to the next. No `xp`: the sky service is given.

Its object is one of `ring_object.py`'s, with a set of particles for each ring, the later drawn over
the earlier; `engine/cloud_order.Feeder` says whose turn it is. `feed` runs in every frame and tells
X-Plane something at most once. A visit is two frames at the cloud's place, as the emitters need.
"""

from .ring_object import SCALE, ring_ref


class Traveller:
    __slots__ = ("sky", "made", "rings", "feeder", "instance", "visits", "lit", "_left", "_frame_s", "_place", "_values")

    def __init__(self, sky, obj, made, feeder):
        """obj: X-Plane's object, loaded; made: its `RingObject`. The instance is made at once;
        `instance` is None if X-Plane gives none."""
        self.sky, self.made, self.feeder = sky, made, feeder
        self.rings = made.rings
        self.visits = 0  # times a cloud was given particles
        self.lit = None  # the ring fed in the last frame
        self._left = None  # in the middle of a visit: how much it still gives (`RingObject.k_for`)
        self._frame_s = 0.0  # how long the first frame of the visit was
        self._place = (0.0, 0.0, 0.0, 0.0)  # local x, y, z and heading
        self._values = [0.0] * (self.rings + 1)  # a rate for each ring, and the scale
        self.instance = sky.create(obj, tuple(ring_ref(ring) for ring in range(self.rings)) + (SCALE,))
        if self.instance is not None:
            sky.auto_shift(self.instance)
            self._tell(None)

    def feed(self, t, where):
        """Go on with the visit under way, or begin the next, at time t. where(key): the cloud's
        (lat, lon, m MSL, heading, scale, ring) now.

        One ring is never fed in two frames running at two places: X-Plane would lay its particles
        on the way between them (seen 2026-12-24). A frame that feeds nothing goes between.
        """
        if self._left is not None:  # the second frame, which gives the amount
            left, self._left = self._left, None
            # What it gives is by the frame to come. After a single long one that is the shorter.
            self._tell(self.lit, left, min(self._frame_s, self.sky.frame_s()))
            return
        key = self.feeder.next(t)
        if key is None:
            self.rest()
            return
        lat, lon, msl_m, heading, scale, ring = where(key)
        if ring == self.lit:
            self.rest()
            return
        x, y, z = self.sky.world_to_local(lat, lon, msl_m)
        self._place = (x, y, z, heading)
        self._values[-1] = scale
        self._left = self.made.k_for(self.feeder.take(key, t))
        self._frame_s = self.sky.frame_s()
        self._tell(ring, self._left, self._frame_s)
        self.visits += 1

    def _tell(self, ring, k=0.0, frame_s=1.0):
        """Feed this ring's particles where the instance is, or none (None)."""
        values = self._values
        if self.lit is not None:
            values[self.lit] = 0.0
        if ring is not None:
            # Never 0: a kind's first particle comes with the rate, however small it is.
            values[ring] = max(k, 0.001) / max(frame_s, 0.001)
        self.lit = ring
        x, y, z, heading = self._place
        self.sky.set_position(self.instance, x, y, z, values, heading=heading)

    def rest(self):
        """Feed nothing until the next `feed`: also when the sim stops, as in a replay."""
        self._left = None
        if self.lit is not None:
            self._tell(None)

    def destroy(self):
        """Every particle it gave goes with it, at once."""
        if self.instance is not None:
            self.sky.destroy(self.instance)
            self.instance = None
