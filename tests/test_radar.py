"""X-Plane's RADR output read without waiting (adapter/radar.py), with a fake socket."""

import struct

from xp_gliding.adapter import radar as rd


class FakeSocket:
    """Hands out queued packets; an empty queue is what a non-blocking socket says."""

    def __init__(self, packets=(), fail_on_recv=False):
        self.queue = list(packets)
        self.sent = []
        self.closed = False
        self.blocking = True
        self.fail_on_recv = fail_on_recv

    def setblocking(self, flag):
        self.blocking = flag

    def setsockopt(self, *args):
        pass

    def bind(self, addr):
        pass

    def sendto(self, data, addr):
        self.sent.append(data)

    def recv(self, n):
        assert not self.blocking
        if self.fail_on_recv:
            raise ConnectionResetError("port unreachable")
        if not self.queue:
            raise BlockingIOError()
        return self.queue.pop(0)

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


def test_a_sweep_is_asked_for_read_and_stopped():
    sock = FakeSocket([packet(lattice(k, k + 100)) for k in range(0, 1200, 100)])
    radar, logs = radar_with(sock)
    radar.start(0.0)
    assert sock.sent[0] == b"RADR\x00100\x00"
    t, ended = 0.0, False
    while not ended and t < 60.0:
        t += 1 / 60
        ended = radar.poll(t)
    assert ended and not radar.busy
    assert len(radar.result) == 1200
    assert sum(1 for p in radar.result if p.share > 0) == len([k for k in range(1200) if k % 7 == 0])
    assert sock.sent[-1] == b"RADR\x000\x00" and sock.closed
    assert radar.sweeps == 1 and not logs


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
    assert "no answer" in logs[0]


def test_an_error_ends_as_failed():
    sock = FakeSocket(fail_on_recv=True)
    radar, logs = radar_with(sock)
    radar.start(0.0)
    assert radar.poll(0.1)
    assert radar.result is None and "reading failed" in logs[0]


def test_junk_is_left_aside():
    sock = FakeSocket([b"DATA\x00" + bytes(40), b"RAD", packet([(-103.0, 32.0, 0.3)])])
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.poll(0.1)
    assert len(radar._points) == 1 and radar.packets == 1


def test_stop_tells_x_plane_to_stop():
    sock = FakeSocket()
    radar, _ = radar_with(sock)
    radar.start(0.0)
    radar.stop()
    assert sock.sent[-1] == b"RADR\x000\x00" and not radar.busy
    radar.stop()  # twice is harmless
