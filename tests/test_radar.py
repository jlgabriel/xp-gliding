"""X-Plane's RADR output read without waiting (adapter/radar.py), with a fake socket."""

import math
import struct

import pytest

from xp_gliding.adapter import radar as rd

XPLANE = ("127.0.0.1", 49000)


class FakeSocket:
    """Hands out queued datagrams; an empty queue is what a non-blocking socket says.

    A queued item is the data, from X-Plane, or (data, sender)."""

    def __init__(self, packets=(), fail_on_recv=None, fail_on_send=False):
        self.queue = list(packets)
        self.sent = []
        self.closed = False
        self.blocking = True
        self.bound = None
        self.fail_on_recv = fail_on_recv
        self.fail_on_send = fail_on_send

    def setblocking(self, flag):
        self.blocking = flag

    def setsockopt(self, *args):
        pass

    def bind(self, addr):
        self.bound = addr

    def sendto(self, data, addr):
        if self.fail_on_send and self.sent:
            raise OSError("network is down")
        self.sent.append(data)

    def recvfrom(self, n):
        assert not self.blocking
        if self.fail_on_recv is not None:
            raise self.fail_on_recv
        if not self.queue:
            raise BlockingIOError()
        item = self.queue.pop(0)
        return item if isinstance(item, tuple) else (item, XPLANE)

    def close(self):
        self.closed = True


def packet(points):
    return b"RADR\x00" + b"".join(struct.pack("<6f", lon, lat, 2750.0, 3250.0, share, 0.0)
                                  for lon, lat, share in points)


def lattice(n0, n1):
    return [(-103.0 + (k % 100) / 60.0, 32.0 + (k // 100) / 60.0, 0.5 if k % 7 == 0 else 0.0) for k in range(n0, n1)]


def radar_with(sock):
    logs = []
    return rd.CloudRadar(sock_factory=lambda: sock, log=logs.append), logs


def sweep(radar, limit_s=60.0):
    t, ended = 0.0, False
    while not ended and t < limit_s:
        t += 1 / 60
        ended = radar.poll(t)
    return ended


STOP = b"RADR\x000\x00"


def test_a_sweep_is_asked_for_read_and_stopped():
    # X-Plane walks the lattice over and over while asked.
    sock = FakeSocket([packet(lattice(k % 1200, k % 1200 + 100)) for k in range(0, 60000, 100)])
    radar, logs = radar_with(sock)
    radar.start(0.0)
    assert sock.sent[0] == b"RADR\x00100\x00"
    assert sweep(radar) and not radar.busy
    assert len(radar.result) == 1200
    assert sum(1 for p in radar.result if p.share > 0) == len([k for k in range(1200) if k % 7 == 0])
    assert sock.sent[-1] == STOP and sock.closed
    assert radar.sweeps == 1 and not logs
    assert "127.0.0.1:49000" in radar.why  # who answered, for the log


def test_a_poll_reads_a_few_packets_and_returns_at_once():
    sock = FakeSocket([packet(lattice(k, k + 100)) for k in range(0, 3000, 100)])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.01)
    assert len(sock.queue) == 30 - rd.MAX_PACKETS


def test_the_same_place_counts_once_and_the_latest_stays():
    first = packet([(-103.0, 32.0, 0.1)] * 3)
    later = packet([(-103.0, 32.0, 0.4)])
    sock = FakeSocket([first, later])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.1)
    assert len(radar._points) == 1
    assert abs(next(iter(radar._points.values())).share - 0.4) < 1e-6  # float32


def test_no_answer_ends_as_failed_and_says_why():
    sock = FakeSocket()
    radar, logs = radar_with(sock)
    radar.start(0.0)
    assert not radar.poll(5.0)
    assert radar.poll(rd.QUIET_S + 0.1)
    assert radar.result is None and not radar.busy and sock.closed
    assert "no answer" in logs[0] and "127.0.0.1:49000" in logs[0]


def test_nothing_listening_at_the_port_says_so_and_names_the_setting():
    """Windows: an ICMP port unreachable comes back as a reset on the next read."""
    sock = FakeSocket(fail_on_recv=ConnectionResetError("port unreachable"))
    radar, logs = radar_with(sock)
    radar.port = 49001
    radar.start(0.0)
    assert radar.poll(0.1)
    assert radar.result is None and sock.closed and sock.sent[-1] == STOP
    assert "127.0.0.1:49001" in logs[0] and "xplane_udp_port" in logs[0]


def test_any_error_while_reading_ends_the_sweep_and_closes():
    sock = FakeSocket(fail_on_recv=RuntimeError("anything"))
    radar, logs = radar_with(sock)
    radar.start(0.0)
    assert radar.poll(0.1)
    assert radar.result is None and not radar.busy and sock.closed and sock.sent[-1] == STOP
    assert "reading failed" in logs[0]


def test_junk_is_left_aside():
    sock = FakeSocket([b"DATA\x00" + bytes(40), b"RAD", packet([(-103.0, 32.0, 0.3)])])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.1)
    assert len(radar._points) == 1 and radar.packets == 1 and radar.dropped == 2


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("field", range(5))
def test_a_point_with_a_number_that_is_not_finite_is_left_aside(bad, field):
    """Audit (2026-12-01): a NaN latitude made `round` raise and stopped the flight loop."""
    broken = [-103.0, 32.0, 2750.0, 3250.0, 0.3, 0.0]
    broken[field] = bad
    data = (b"RADR\x00" + struct.pack("<6f", *broken)
            + struct.pack("<6f", -103.0, 32.02, 2750.0, 3250.0, 0.3, 0.0))
    radar, _ = radar_with(FakeSocket([data]))
    radar.start(0.0)
    assert not radar.poll(0.1)  # no error: the sweep goes on
    assert radar.busy and len(radar._points) == 1 and radar.dropped == 1
    radar.stop()


def test_a_point_off_the_globe_or_a_share_out_of_range_is_left_aside():
    sock = FakeSocket([packet([(-103.0, 91.0, 0.3), (190.0, 32.0, 0.3), (-103.0, 32.0, 1.5),
                               (-103.0, 32.0, -0.1), (-103.0, 32.0, 0.3)])])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.1)
    assert len(radar._points) == 1 and radar.dropped == 4


def test_a_datagram_cut_short_is_left_aside_whole():
    """Audit: a truncated datagram with one whole point made a sweep of one point."""
    sock = FakeSocket([packet([(-103.0, 32.0, 0.3), (-103.0, 32.02, 0.3)])[:-7]])
    radar, logs = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.1)
    assert not radar._points and radar.dropped == 1
    assert sweep(radar) and radar.result is None and "no answer" in logs[0]


class Trickle(FakeSocket):
    """One datagram a frame, as X-Plane sends them, and over and over while asked if `repeat`."""

    def __init__(self, packets=(), repeat=False):
        super().__init__(packets)
        self.repeat = repeat
        self._given = False

    def recvfrom(self, n):
        if self._given or not self.queue or (self.sent and self.sent[-1] == STOP):
            self._given = False
            raise BlockingIOError()
        self._given = True
        item = self.queue.pop(0)
        if self.repeat:
            self.queue.append(item)
        return item, XPLANE


def test_too_few_points_by_the_time_limit_is_a_failed_sweep():
    radar, logs = radar_with(Trickle([packet([(-103.0, 32.0, 0.3)])], repeat=True))
    radar.start(0.0)
    assert sweep(radar, limit_s=rd.LIMIT_S + 1.0) and radar.result is None and not radar.taken
    assert any(f"only 1 points in {rd.LIMIT_S:.0f} s" in line for line in logs)


def run_at(radar, fps, limit_s):
    """Polled at `fps`, X-Plane sending one datagram of 100 points a frame; the time it ended."""
    t = 0.0
    while t < limit_s:
        t += 1.0 / fps
        if radar.poll(t):
            return t
    return None


@pytest.mark.parametrize("fps", [60, 15, 10])
def test_a_sweep_at_a_low_frame_rate_still_gets_its_box(fps):
    """Gemini's (2026-12-02) and ChatGPT's (2026-12-03) audits: X-Plane sends a number of points a
    frame, so at 15 fps a sweep was cut at 40 s with half its box. The box here comes late in
    X-Plane's walk, as it does when X-Plane starts far from it: 40 000 points first."""
    box = [packet(lattice(k, k + 100)) for k in range(0, 10000, 100)]
    before = [packet([(-120.0 + (k % 100) / 60.0, 10.0 + (k // 100) / 60.0, 0.0) for k in range(j, j + 100)])
              for j in range(0, 40000, 100)]
    radar, logs = radar_with(Trickle(before + box, repeat=True))
    radar.start(0.0, keep=lambda lat, lon: lat >= 32.0, settle_points=9000)
    ended = run_at(radar, fps, rd.LIMIT_S + 1.0)
    assert ended is not None and radar.result is not None and len(radar.result) == 10000
    assert "cut" not in radar.why and "whole lattice" not in radar.why  # it settled
    assert ended == pytest.approx(500 / fps + rd.SETTLED_S, abs=0.5)  # 500 datagrams, then still


def test_x_planes_whole_lattice_sent_ends_a_sweep_short_of_the_points_wanted():
    """Nothing new can come once X-Plane has walked its whole lattice: the sweep ends there, with
    what it holds, not at the time limit."""
    radar, logs = radar_with(Trickle([packet(lattice(k, k + 100)) for k in range(0, 2000, 100)], repeat=True))
    radar.start(0.0, settle_points=5000)  # more than X-Plane has, at an edge of its lattice
    ended = run_at(radar, 30, rd.LIMIT_S + 1.0)
    assert radar.points_sent >= rd.LATTICE_POINTS
    assert ended == pytest.approx(rd.LATTICE_POINTS / 100 / 30, abs=0.1) and ended < rd.LIMIT_S
    assert radar.result is not None and len(radar.result) == 2000 and "whole lattice sent" in radar.why


def test_the_radar_taken_before_the_points_wanted_fails_at_once_and_says_so():
    """Gemini's audit (2026-12-02): it waited for `LIMIT_S` though nothing more would come."""
    radar, logs = radar_with(FakeSocket([packet(lattice(k, k + 100)) for k in range(0, 1200, 100)]))
    radar.start(0.0, settle_points=5000)
    t = 0.0
    while not radar.poll(t):
        t += 1 / 60
    assert t < rd.SETTLED_S + 0.5 and radar.result is None
    assert "not stopping it" in logs[-2]  # closed first, then said
    assert "only 1200 points of the 5000 wanted" in logs[-1] and "taken by another program" in logs[-1]


def test_x_plane_answering_outside_the_box_for_long_is_not_silence():
    """Gemini's audit (2026-12-02): X-Plane walked 20 000 points and more before the box kept; with
    no point kept by then, the sweep failed as "no answer". Packets are the answer."""
    outside = [packet([(-104.0 + (k % 100) / 60.0, 30.0 + (k // 100) / 600.0, 0.5) for k in range(j, j + 100)])
               for j in range(0, 60000, 100)]  # 600 packets, 10 s at a packet a frame, within a lattice
    inside = [packet(lattice(k, k + 100)) for k in range(0, 1200, 100)]
    sock = Trickle(outside + inside * 40)
    radar, logs = radar_with(sock)
    radar.start(0.0, keep=lambda lat, lon: lat >= 32.0)
    t, ended = 0.0, False
    while not ended and t < 60.0:
        t += 1 / 60
        ended = radar.poll(t)
    assert ended and t > rd.QUIET_S and radar.result is not None and not logs
    assert len(radar.result) == 1200 and radar.packets_before == 600
    assert "the first kept in packet 601" in radar.why


def test_a_sweep_settles_only_with_the_points_wanted():
    """The plugin wants most of its box (`CLOUD_MAP_COVER_MIN`): a pause in the new points before
    that is not the end of the sweep."""
    first = [packet(lattice(k, k + 100)) for k in range(0, 1200, 100)]
    pause = [packet(lattice(0, 100))] * 300  # 5 s of points already kept
    rest = [packet(lattice(k, k + 100)) for k in range(1200, 3000, 100)]
    sock = Trickle(first + pause + rest, repeat=False)
    sock.queue.extend(rest * 10)
    radar, _ = radar_with(sock)
    radar.start(0.0, settle_points=2500)
    assert sweep(radar) and radar.result is not None and len(radar.result) == 3000
    radar2, _ = radar_with(Trickle(first + pause + rest + rest * 10))
    radar2.start(0.0)  # wanting only `MIN_POINTS`, the pause ended it
    assert sweep(radar2) and len(radar2.result) == 1200


def test_an_answer_from_another_address_is_left_aside():
    sock = FakeSocket([(packet([(-103.0, 32.0, 0.3)]), ("192.168.1.9", 49000))])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.1)
    assert not radar._points and radar.dropped == 1
    radar.stop()


def test_on_this_machine_it_listens_on_loopback_only():
    sock = FakeSocket()
    radar, _ = radar_with(sock)
    radar.start(0.0)
    assert sock.bound == ("127.0.0.1", 0)
    radar.stop()


def test_180_east_and_west_are_one_point():
    radar, _ = radar_with(FakeSocket([packet([(180.0, 10.0, 0.3), (-180.0, 10.0, 0.5)])]))
    radar.start(0.0)
    radar.poll(0.1)
    assert len(radar._points) == 1
    radar.stop()


def test_only_the_points_asked_for_are_kept():
    points = lattice(0, 300)
    radar, _ = radar_with(FakeSocket([packet(points)]))
    radar.start(0.0, keep=lambda lat, lon: lat < 32.01)
    radar.poll(0.1)
    assert len(radar._points) == 100 == sum(1 for _, lat, _ in points if lat < 32.01)
    radar.stop()


def test_stop_tells_x_plane_to_stop():
    sock = FakeSocket()
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.stop()
    assert sock.sent[-1] == STOP and not radar.busy
    radar.stop()  # twice is harmless


def test_a_stop_that_cannot_be_sent_still_closes_and_is_said():
    sock = FakeSocket(fail_on_send=True)
    radar, logs = radar_with(sock)
    radar.start(0.0)
    radar.stop()
    assert sock.closed and not radar.busy
    assert "could not tell X-Plane" in logs[-1]


def test_a_log_that_fails_still_closes():
    def broken(text):
        raise RuntimeError("log gone")

    sock = FakeSocket()
    radar = rd.CloudRadar(sock_factory=lambda: sock, log=broken)
    radar.start(0.0)
    assert radar.poll(rd.QUIET_S + 1.0)
    assert sock.closed and sock.sent[-1] == STOP


def test_a_stream_taken_by_another_program_is_not_stopped():
    """X-Plane sends RADR to the last address that asked (12.4.4, 2026-12-01): when the packets stop
    coming altogether, another program has it, and stopping would end its stream too."""
    sock = FakeSocket([packet(lattice(k, k + 100)) for k in range(0, 1200, 100)])
    radar, logs = radar_with(sock)
    radar.start(0.0)
    assert sweep(radar)
    assert radar.taken and radar.result is not None and "taken by another program" in radar.why
    assert sock.sent == [b"RADR\x00100\x00"] and sock.closed
    assert "not stopping it" in logs[-1]


def test_a_stream_still_coming_is_stopped():
    sock = FakeSocket([packet(lattice(k % 1200, k % 1200 + 100)) for k in range(0, 60000, 100)])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    assert sweep(radar) and not radar.taken and sock.sent[-1] == STOP
