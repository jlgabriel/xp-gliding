"""X-Plane's cloud map, read from its "RADR" network output (X-Plane's sky, stage 4).

The protocol is Laminar's, in X-Plane 12's `Instructions/Exchanging Data with X-Plane.rtfd`: a UDP
datagram to X-Plane's receive port (49000 by default, the setting `xplane_udp_port` here) holding
"RADR" and a null, then the points wanted a frame as a null-terminated decimal string. X-Plane sends
its weather radar back to the address and port the request came from, in datagrams of "RADR", one
byte for its own use, and tightly packed points of six floats: longitude, latitude, cloud base and
top (m MSL), the share of cloud seen from above, and the share of precipitation. Asking for 0 points
a frame stops it.

What it walks was measured here (E7, X-Plane 12.4.4): a lattice of one minute of latitude, 1856 m
both ways, 443 x 560 km around the aircraft, 72 720 points; at 100 points a frame a sweep takes about
12 s, and while it streams X-Plane uses about a quarter of a core more. So a sweep is asked for,
read and stopped, never left on.

`poll` is called from the flight loop and returns at once: the socket does not block, at most
`MAX_PACKETS` are read a frame, and an empty read ends the frame's reading. A datagram that is not
whole points after its header, or from another address than X-Plane's, is left aside; so is a point
off the globe or with a number that is not finite. A sweep ends when no new point has come for
`SETTLED_S` after the points it wants (`start`'s `settle_points`: the plugin wants most of its box),
or once X-Plane has sent its whole lattice (`LATTICE_POINTS`: nothing new can come after), or at
`LIMIT_S` (with fewer than `MIN_POINTS` it failed). X-Plane sends `PER_FRAME` points a frame of its
own, so a sweep takes longer at a lower frame rate: a limit of 40 s cut it at half its box under
about 18 fps (Gemini's audit, 2026-12-02; ChatGPT's, 2026-12-03), so the lattice ends it and the
limit is only for a stream that never does. With no packet from X-Plane within
`QUIET_S`, or any error, it failed. X-Plane answering is its packets, not the points kept: it walks
its lattice row by row, south to north and west to east along a row, and goes on from where it
stands when asked, not from a corner (seen 2026-12-02), so up to some 40 000 points can come before
the box kept: 34 000, 17 s at 20 fps, in that check (Gemini's audit, the same day). A failed sweep
leaves the sky as it was and the log says why. Whatever happens, the socket is closed and X-Plane told to stop, unless another program
has taken the radar: X-Plane sends it to one address only, the last that asked (seen in X-Plane
12.4.4, 2026-12-01: a second client's request moved the stream to it, and the first's stop ended it
for both), so when its packets stop coming altogether the stream is someone else's, and is left on;
if that happens before the points wanted, the sweep has failed, at once.

Not the engine: it talks to X-Plane, but through the network, not the SDK, so it has no `xp`.
"""

import math
import socket
import struct

from ..engine.cloudmap import CloudPoint, cell_key

PORT = 49000  # X-Plane's receive port by default
PER_FRAME = 100
MAX_PACKETS = 8  # read a frame, at most: 800 points, well over what X-Plane sends in one
QUIET_S = 10.0  # no packet within this: X-Plane is not listening there, or answers someone else
SETTLED_S = 3.0  # no new point for this long, with the points wanted: the sweep is whole
MIN_POINTS = 1000  # fewer is no sweep; and the points wanted when none are given
LIMIT_S = 180.0
LATTICE_POINTS = 72720  # X-Plane 12.4.4's whole lattice (E7)
RECV_BUFFER = 1 << 20  # a megabyte, room for a few seconds of packets between polls
HEADER = 5  # "RADR" and X-Plane's own byte
POINT = struct.Struct("<6f")
LOCAL_HOSTS = ("127.0.0.1", "localhost")


def valid_point(lon, lat, base, top, share):
    """A point that can be used: on the globe, every number finite, a share of 0 to 1."""
    return (math.isfinite(lat) and math.isfinite(lon) and math.isfinite(base) and math.isfinite(top)
            and math.isfinite(share) and abs(lat) <= 90.0 and abs(lon) <= 180.0 and 0.0 <= share <= 1.0)


class CloudRadar:
    """One sweep of X-Plane's RADR output at a time.

    `start(now)`, then `poll(now)` every frame while `busy`; when it ends, `result` holds the
    `CloudPoint`s (latest of each place) or None if it failed, and `why` says how it ended.
    keep(lat, lon), given to `start`: which points to keep; None: all. settle_points, given to
    `start` too: the points kept it wants before it can settle (at least `MIN_POINTS`).
    """

    def __init__(self, host="127.0.0.1", port=PORT, log=print, sock_factory=None):
        self.host = host
        self.port = port
        self.log = log
        self._sock_factory = sock_factory or (lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        self._sock = None
        self._points = {}
        self._keep = None
        self._want = MIN_POINTS
        self._from = None  # the address X-Plane's answers come from, resolved at start
        self.busy = False
        self.result = None
        self.why = "not asked yet"
        self.sweeps = 0
        self.packets = 0
        self.points_sent = 0  # points in X-Plane's packets this sweep, kept or not: how far it walked
        self.dropped = 0  # datagrams and points left aside in this sweep
        self.sender = None  # (host, port) of the first answer, for the log
        self.packets_before = None  # packets that came before the first point kept: how X-Plane walks
        self._t0 = self._t_new = self._t_packet = 0.0
        self.taken = False  # packets stopped coming altogether: another program asked for the radar

    @property
    def endpoint(self):
        return f"{self.host}:{self.port}"

    def start(self, now, keep=None, settle_points=MIN_POINTS):
        """Ask X-Plane for a sweep. A sweep under way is dropped and asked again."""
        self._close(stop=True)
        self._points = {}
        self._keep = keep
        self._want = max(MIN_POINTS, int(math.ceil(settle_points)))
        self.packets = self.dropped = self.points_sent = 0
        self.taken = False
        self.sender = None
        self.packets_before = None
        self.result = None
        try:
            sock = self._sock_factory()
            self._sock = sock
            sock.setblocking(False)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, RECV_BUFFER)
            except OSError:
                pass  # the system's own size: polled every frame, it is enough
            local = self.host in LOCAL_HOSTS
            sock.bind(("127.0.0.1" if local else "0.0.0.0", 0))  # on this machine: only it can answer
            self._from = "127.0.0.1" if local else socket.gethostbyname(self.host)
            sock.sendto(b"RADR\x00" + str(PER_FRAME).encode() + b"\x00", (self.host, self.port))
        except OSError as exc:
            self._fail(f"could not ask X-Plane at {self.endpoint} ({exc})")
            return
        self.busy = True
        self._t0 = self._t_new = self._t_packet = now
        self.why = "asking"

    def poll(self, now):
        """Read what has come, never waiting. True when the sweep has just ended."""
        if not self.busy:
            return False
        try:
            for _ in range(MAX_PACKETS):
                try:
                    data, sender = self._sock.recvfrom(65536)
                except (BlockingIOError, InterruptedError):
                    break
                self._take(data, sender, now)
        except ConnectionResetError:
            # Windows says so when nothing listens at the port asked (ICMP port unreachable).
            self._fail(f"nothing listens at {self.endpoint}: is X-Plane's receive port another? "
                       "(xplane_udp_port in config.json)")
            return True
        except Exception as exc:  # whatever it is, the sweep ends and X-Plane is told to stop
            self._fail(f"reading failed ({exc!r})")
            return True
        self.taken = self.packets > 0 and now - self._t_packet > SETTLED_S
        if not self.packets and now - self._t0 > QUIET_S:
            self._fail(f"no answer from X-Plane at {self.endpoint} in {QUIET_S:.0f} s")
            return True
        kept = len(self._points)
        if self.taken and kept < self._want:
            # Nothing more will come to it: another program has the stream.
            self._fail(f"only {kept} points of the {self._want} wanted, the radar taken by another program")
            return True
        settled = kept >= self._want and now - self._t_new > SETTLED_S
        walked = self.points_sent >= LATTICE_POINTS
        if settled or walked or now - self._t0 > LIMIT_S:
            if kept < MIN_POINTS:
                self._fail(f"only {kept} points in {now - self._t0:.0f} s")
                return True
            self.result = list(self._points.values())
            self.why = (f"{len(self.result)} points kept from {self.packets} packets of "
                        f"{self.sender[0]}:{self.sender[1]}, {now - self._t0:.0f} s"
                        + ("" if not self.packets_before else
                           f", the first kept in packet {self.packets_before + 1}")
                        + ("" if settled else ", X-Plane's whole lattice sent" if walked
                           else ", cut at the time limit")
                        + (f", {self.dropped} left aside" if self.dropped else "")
                        + (", then taken by another program: its stream left on" if self.taken else ""))
            self.sweeps += 1
            self._close(stop=True)
            return True
        return False

    def stop(self):
        """Stop a sweep under way (a new flight, another kind of flight, the plugin stopping)."""
        if self.busy:
            self.why = "stopped"
        self._close(stop=True)

    def _take(self, data, sender, now):
        if (sender[0] != self._from or len(data) < HEADER or data[:4] != b"RADR"
                or (len(data) - HEADER) % POINT.size):
            self.dropped += 1
            return
        if self.sender is None:
            self.sender = sender
        self.packets += 1
        self.points_sent += (len(data) - HEADER) // POINT.size
        self._t_packet = now
        new = False
        keep = self._keep
        for lon, lat, base, top, share, _ in POINT.iter_unpack(memoryview(data)[HEADER:]):
            if not valid_point(lon, lat, base, top, share):
                self.dropped += 1
                continue
            if keep is not None and not keep(lat, lon):
                continue
            key = cell_key(lat, lon)
            if key not in self._points:
                new = True
                if self.packets_before is None:
                    self.packets_before = self.packets - 1
            self._points[key] = CloudPoint(lat, lon, base, top, share)
        if new:
            self._t_new = now

    def _fail(self, why):
        self.why = why
        self.result = None
        self._close(stop=True)  # first: a log that fails must not leave X-Plane sending
        try:
            self.log(f"X-Plane's cloud map: {why}; the thermals stay as without it")
        except Exception:
            pass

    def _close(self, stop):
        sock, self._sock = self._sock, None
        self.busy = False
        if sock is None:
            return
        try:
            if stop and self.taken:
                self.log("X-Plane's cloud map: another program has taken X-Plane's radar; not stopping it")
            elif stop:
                sock.sendto(b"RADR\x00" + b"0\x00", (self.host, self.port))
        except Exception as exc:
            # UDP: the stop is sent, not delivered for sure. Said, as X-Plane may go on sending.
            try:
                self.log(f"X-Plane's cloud map: could not tell X-Plane at {self.endpoint} to stop ({exc!r})")
            except Exception:
                pass
        finally:
            try:
                sock.close()
            except Exception:
                pass
