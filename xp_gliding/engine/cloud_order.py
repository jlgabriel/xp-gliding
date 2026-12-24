"""The order clouds are drawn in, and whose turn it is to be fed.

X-Plane 12 does not sort particles between instances, and which instance it draws on top cannot be
known: neither the order they were created in nor their references tell it (X-Plane 12.4.4, seen
2026-12-24: pairs made one after another came out either way round, by what had been created and
destroyed before). Within one instance it is another matter: of its particle types, the later in its
particle system is drawn over the earlier, always, and the particles of one type are drawn by
distance.

So one instance draws every cloud. Its object has a set of the style's particle types for each ring
of distance around the glider, the farthest ring's first (`adapter/ring_object.py`), and the
instance goes from cloud to cloud, at each one feeding the particles of the ring that cloud is in.
A particle stays where it was emitted, so the clouds do not mind. A cloud in a nearer ring is then
always drawn over one in a farther ring, and within a ring only the parts of different kinds, the
body of a far cloud over the base of a near one, can come out wrong.

When the glider's moves take a cloud into another ring, its new particles are of that ring, and the
old ones keep theirs until they die. Coming nearer past one of REFILL_M, the cloud is fed fast, or
the old particles would show the farther clouds of its new ring over it for minutes as it is
approached; it holds up to twice its particles meanwhile. The other edges are close enough together
to leave it to the turnover a cloud has anyway.

Pure Python: no `xp`.
"""

import bisect
import heapq
import math

# Outer edges of the rings (m). The last ring, beyond these, is all the rest of the sky.
RING_EDGES_M = (1500.0, 2100.0, 3000.0, 3900.0, 5000.0, 6300.0, 8000.0, 10500.0, 14000.0)
RINGS = len(RING_EDGES_M) + 1
# A cloud coming nearer than one of these is filled again.
REFILL_M = (1500.0, 3000.0, 5000.0, 8000.0)
# A cloud changes ring only this far past an edge, so circling near one does not change it.
HYSTERESIS_M = 200.0


def ring_bounds(ring):
    low = RING_EDGES_M[ring - 1] if ring > 0 else 0.0
    high = RING_EDGES_M[ring] if ring < RINGS - 1 else math.inf
    return low, high


def ring_of(r, current=None):
    """The ring of a cloud at r metres from the glider; current: the one it is in, if any."""
    if current is not None:
        low, high = ring_bounds(current)
        if low - HYSTERESIS_M <= r < high + HYSTERESIS_M:
            return current
    return bisect.bisect_right(RING_EDGES_M, r)


def refills(old, new):
    """Should a cloud going from the ring `old` to `new` be filled again?"""
    return any(ring_bounds(new)[1] <= edge < ring_bounds(old)[1] for edge in REFILL_M)


class _Fed:
    __slots__ = ("rate", "owed", "at", "due")

    def __init__(self, t):
        self.rate = 0.0
        self.owed = 0.0  # seconds of the steady rate it should have been given by `at`
        self.at = t
        self.due = math.inf  # when it is worth a visit


class Feeder:
    """Whose turn it is: one emitter for many clouds, each with a rate of its own.

    Amounts are in seconds of the steady rate, 1. What a cloud is owed adds up at its rate from one
    visit to the next, and a visit gives all of it, so a visit that comes late only gives more. The
    clouds due longest go first.
    """

    def __init__(self, least_s, batch_s=40.0, longest_s=60.0, most_s=240.0):
        self.least_s = least_s  # a visit gives at least this much: a particle of each kind
        self.batch_s = batch_s  # and this much, if the cloud's rate makes it in time
        self.longest_s = longest_s  # or what its rate makes in this long
        self.most_s = most_s  # and never gives more than this: a whole cloud and some
        self.fed = {}
        self._queue = []  # (due, serial, key): those whose due is no longer the cloud's are skipped
        self._serial = 0

    def __len__(self):
        return len(self.fed)

    def _schedule(self, key, item):
        want = max(self.least_s, min(item.rate * self.longest_s, self.batch_s))
        if item.owed >= want:
            due = item.at
        elif item.rate > 0.0:
            due = item.at + (want - item.owed) / item.rate
        else:
            due = item.at if item.owed >= self.least_s else math.inf
        if due != item.due:
            item.due = due
            if due < math.inf:
                self._serial += 1
                heapq.heappush(self._queue, (due, self._serial, key))

    def set_rate(self, key, rate, t):
        """This cloud's rate from t on; one not known yet starts here."""
        item = self.fed.get(key)
        if item is None:
            item = self.fed[key] = _Fed(t)
        item.owed += item.rate * max(t - item.at, 0.0)
        item.rate, item.at = rate, t
        self._schedule(key, item)

    def stop(self, key):
        """Fed no more, not even what it was owed."""
        self.fed.pop(key, None)

    def next(self, t):
        """The cloud to visit at t, or None. It stays first until `take`."""
        queue = self._queue
        while queue:
            due, _, key = queue[0]
            item = self.fed.get(key)
            if item is not None and item.due == due:
                return key if due <= t else None
            heapq.heappop(queue)
        return None

    def take(self, key, t):
        """What a visit at t gives this cloud, in seconds of the steady rate."""
        item = self.fed[key]
        owed = min(item.owed + item.rate * max(t - item.at, 0.0), self.most_s)
        item.owed, item.at, item.due = 0.0, t, math.inf
        self._schedule(key, item)
        return owed

    def waiting(self, t):
        """How many are due at t and not visited yet. For tools: it looks at all of them."""
        return sum(item.due <= t for item in self.fed.values())

    def clear(self):
        self.fed.clear()
        self._queue.clear()
