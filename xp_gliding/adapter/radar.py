"""X-Plane's cloud map, read from its "RADR" network output (X-Plane's sky, stage 4).

X-Plane answers the request "RADR\\0" + "<points per frame>\\0", sent to its UDP port (49000 unless
the pilot changed it), with packets sent back to the socket that asked: "RADR", one byte, then whole
points of six little-endian floats: longitude, latitude, cloud base and top (m MSL), the share of
cloud seen from above, and precipitation (Laminar, "Exchanging Data with X-Plane", in X-Plane's
Instructions folder). It walks a lattice of one minute around the aircraft, 72 720 points in
X-Plane 12.4.4 (E7), so at 100 points a frame one sweep takes about 12 s; then "RADR\\0" + "0\\0"
stops it. While it streams X-Plane's process uses about a quarter of a core more, so a sweep is
asked for, read and stopped: never left on.

NEVER WAITS: the socket is non-blocking, `poll` reads at most `MAX_PACKETS` a frame and returns at
the first empty read. No packet within `QUIET_S` of the request, or any error, and the sweep ends
as failed: the sky stays as it was, and the log says why. A sweep ends when no point has been new
for `SETTLED_S` after `MIN_POINTS`, or at `LIMIT_S`.

Not the engine: it talks to X-Plane, but through the network, not the SDK, so it has no `xp`.
"""

import socket
import struct

from ..engine.cloudmap import CloudPoint

PORT = 49000
PER_FRAME = 100
MAX_PACKETS = 8  # read a frame, at most: 800 points, well over what X-Plane sends in one
QUIET_S = 10.0  # no answer within this: X-Plane is not listening there, or answers someone else
SETTLED_S = 3.0  # no new point for this long, with at least MIN_POINTS: the sweep is whole
MIN_POINTS = 1000
LIMIT_S = 40.0
RECV_BUFFER = 1 << 20  # a megabyte, room for a few seconds of packets between polls
POINT = struct.Struct("<6f")


class CloudRadar:
    """One sweep of X-Plane's RADR output at a time.

    `start(now)`, then `poll(now)` every frame while `busy`; when it ends, `result` holds the
    `CloudPoint`s (latest of each place) or None if it failed, and `why` says how it ended.
    """

    def __init__(self, host="127.0.0.1", port=PORT, log=print, sock_factory=None):
        self.host = host
        self.port = port
        self.log = log
        self._sock_factory = sock_factory or (lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        self._sock = None
        self._points = {}
        self.busy = False
        self.result = None
        self.why = "not asked yet"
        self.sweeps = 0
        self.packets = 0
        self._t0 = self._t_new = 0.0

    def start(self, now):
        """Ask X-Plane for a sweep. A sweep under way is dropped and asked again."""
        self._close(stop=True)
        self._points = {}
        self.packets = 0
        self.result = None
        try:
            sock = self._sock_factory()
            self._sock = sock
            sock.setblocking(False)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECV_BUFFER)
            except OSError:
                pass  # the system's own size: polled every frame, it is enough
            sock.bind(("0.0.0.0", 0))
            sock.sendto(b"RADR\x00" + str(PER_FRAME).encode() + b"\x00", (self.host, self.port))
        except OSError as exc:
            self._fail(f"could not ask X-Plane ({exc})")
            return
        self.busy = True
        self._t0 = self._t_new = now
        self.why = "asking"

    def poll(self, now):
        """Read what has come, never waiting. True when the sweep has just ended."""
        if not self.busy:
            return False
        try:
            for _ in range(MAX_PACKETS):
                try:
                    data = self._sock.recv(65536)
                except (BlockingIOError, InterruptedError):
                    break
                self._take(data, now)
        except OSError as exc:
            self._fail(f"reading failed ({exc})")
            return True
        if not self._points and now - self._t0 > QUIET_S:
            self._fail(f"no answer from X-Plane on port {self.port} in {QUIET_S:.0f} s")
            return True
        settled = len(self._points) >= MIN_POINTS and now - self._t_new > SETTLED_S
        if settled or now - self._t0 > LIMIT_S:
            self.result = list(self._points.values())
            self.why = (f"{len(self.result)} points in {self.packets} packets, {now - self._t0:.0f} s"
                        + ("" if settled else ", cut at the time limit"))
            self.sweeps += 1
            self._close(stop=True)
            return True
        return False

    def stop(self):
        """Stop a sweep under way (a new flight, another kind of flight, the plugin stopping)."""
        if self.busy:
            self.why = "stopped"
        self._close(stop=True)

    def _take(self, data, now):
        if len(data) < 5 or data[:4] != b"RADR":
            return
        self.packets += 1
        new = False
        for k in range((len(data) - 5) // POINT.size):
            lon, lat, base, top, share, _ = POINT.unpack_from(data, 5 + POINT.size * k)
            key = (round(lat * 600.0), round(lon * 600.0))
            if key not in self._points:
                new = True
            self._points[key] = CloudPoint(lat, lon, base, top, share)
        if new:
            self._t_new = now

    def _fail(self, why):
        self.why = why
        self.result = None
        self.log(f"X-Plane's cloud map: {why}; the thermals stay as without it")
        self._close(stop=True)

    def _close(self, stop):
        sock, self._sock = self._sock, None
        self.busy = False
        if sock is None:
            return
        if stop:
            try:
                sock.sendto(b"RADR\x00" + b"0\x00", (self.host, self.port))
            except OSError:
                pass
        try:
            sock.close()
        except OSError:
            pass
