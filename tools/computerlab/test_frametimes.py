"""Unit tests for the computerlab frame-time spike recorder and analyzer."""

import importlib.util
import json
import pathlib
import sys
import types
import unittest

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import frametimes  # noqa: E402


def _load_plugin_with_fake_xp(tmp_path):
    """Import PI_xpg_computerlab.py against a minimal stub `xp` module."""
    scheduled = []
    registered = {}
    logs = []
    injected = []

    fake_xp = types.SimpleNamespace(
        WindowContentTypeBrowser=1,
        WindowDecorationRoundRectangle=1,
        WindowLayerFloatingWindows=1,
        WindowPopOut=2,
        WindowPositionFree=1,
        Type_Int=1,
        Type_Float=2,
        FlightLoop_Phase_BeforeFlightModel=0,
        FlightLoop_Phase_AfterFlightModel=1,
        _elapsed=0.0,
        getSystemPath=lambda: str(tmp_path) + "/",
        getElapsedTime=lambda: fake_xp._elapsed,
        getScreenBoundsGlobal=lambda: (0, 1440, 2560, 0),
        log=lambda msg: logs.append(msg),
        hasKeyboardFocus=lambda w: 0,
        windowInjectScript=lambda w, js: injected.append((w, js)),
        createFlightLoop=lambda cb, phase, ref: (cb, phase),
        scheduleFlightLoop=lambda loop, interval, rel=1: scheduled.append((loop[0].__name__, interval)),
        destroyFlightLoop=lambda loop: None,
        registerDataAccessor=lambda name, kind, writable, **kw: registered.setdefault(name, kw) or name,
        unregisterDataAccessor=lambda ref: None,
    )
    old = sys.modules.get("xp")
    sys.modules["xp"] = fake_xp
    try:
        spec = importlib.util.spec_from_file_location("pi_computerlab_test", HERE / "PI_xpg_computerlab.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, fake_xp, scheduled, registered, logs, injected
    finally:
        if old is None:
            sys.modules.pop("xp", None)
        else:
            sys.modules["xp"] = old


class FrameTimesTests(unittest.TestCase):
    def test_empty_and_invalid_frames(self):
        s = frametimes.summarize([])
        self.assertEqual(s["count"], 0)
        self.assertEqual(s["max_ms"], 0.0)
        self.assertIsNone(s["spike_isi_p50_ms"])

        s2 = frametimes.summarize([(0.1, float("nan")), (0.2, -5.0), (0.3, 0.0), (0.4, float("inf"))])
        self.assertEqual(s2["count"], 0)

    def test_steady_60fps_has_zero_hitches(self):
        dt = 1000.0 / 60.0
        frames = [(i * dt * 1e-3, dt) for i in range(1, 601)]
        s = frametimes.summarize(frames)
        self.assertEqual(s["count"], 600)
        self.assertAlmostEqual(s["p50_ms"], 16.67, places=2)
        self.assertAlmostEqual(s["p99_ms"], 16.67, places=2)
        self.assertEqual(s["hitches_5ms"], 0)
        self.assertEqual(s["hitches_10ms"], 0)
        self.assertEqual(s["hitches_1_5x"], 0)
        self.assertEqual(s["hitches_2x"], 0)
        self.assertEqual(s["excess_ms_s"], 0.0)
        self.assertIsNone(s["spike_isi_p50_ms"])

    def test_periodic_5hz_spikes_report_200ms_cadence(self):
        # 60 fps baseline (16.67 ms) with one 28 ms spike every 12 frames (~200 ms = 5 Hz).
        frames = []
        t = 0.0
        for i in range(1, 601):
            dt = 28.0 if i % 12 == 0 else 16.67
            t += dt * 1e-3
            frames.append((t, dt))
        s = frametimes.summarize(frames)
        self.assertEqual(s["hitches_5ms"], 50)
        self.assertEqual(s["hitches_10ms"], 50)
        self.assertEqual(s["hitches_1_5x"], 50)
        self.assertEqual(s["hitches_2x"], 0)
        self.assertAlmostEqual(s["p50_ms"], 16.67, places=2)
        self.assertAlmostEqual(s["p99_ms"], 28.0, places=2)
        # 11 * 16.67 + 28.0 = 211.37 ms between spikes.
        self.assertIsNotNone(s["spike_isi_p50_ms"])
        self.assertAlmostEqual(s["spike_isi_p50_ms"], 211.4, delta=1.0)
        self.assertAlmostEqual(s["spike_isi_iqr_ms"], 0.0, delta=0.5)
        self.assertGreater(s["excess_ms_s"], 50.0)

    def test_periodic_1hz_pan_spikes_report_1000ms_cadence(self):
        # Plain dt list (without timestamps) should also work and detect ~1 s spike cadence.
        dts = [35.0 if i % 60 == 0 else 16.67 for i in range(1, 601)]
        s = frametimes.summarize(dts)
        self.assertEqual(s["hitches_5ms"], 10)
        self.assertEqual(s["hitches_2x"], 10)
        self.assertAlmostEqual(s["spike_isi_p50_ms"], 1018.5, delta=2.0)

    def test_relative_thresholds_adapt_to_30fps(self):
        # At 30 fps (p50 = 33.33 ms), a 40 ms frame is >+5 ms, not >+10 ms and not >1.5x.
        dts = [40.0 if i % 30 == 0 else 33.33 for i in range(1, 301)]
        s = frametimes.summarize(dts)
        self.assertEqual(s["hitches_5ms"], 10)
        self.assertEqual(s["hitches_10ms"], 0)
        self.assertEqual(s["hitches_1_5x"], 0)

    def test_small_poll_overruns_3_5ms_long_short_pairs_detected_at_200ms(self):
        # Locked 60 fps (16.67 ms) with a 20.2 ms slow frame + 13.1 ms catch-up every 12 frames (5 Hz).
        # Under +5 ms this produces 0 hitches, but >+2 ms + ISI2 captures the exact 200 ms cadence.
        frames = []
        t = 0.0
        for i in range(1, 601):
            dt = 20.2 if i % 12 == 0 else 13.1 if i % 12 == 1 and i > 1 else 16.67
            t += dt * 1e-3
            frames.append((t, dt))
        s = frametimes.summarize(frames)
        self.assertEqual(s["hitches_5ms"], 0)
        self.assertEqual(s["hitches_2ms"], 50)
        self.assertEqual(s["short_2ms"], 49)
        self.assertAlmostEqual(s["hitches_2ms_per_s"], 5.0, delta=0.1)
        self.assertAlmostEqual(s["isi_2ms_p50_ms"], 200.0, delta=0.5)
        self.assertAlmostEqual(s["isi_2ms_iqr_ms"], 0.0, delta=0.5)
        self.assertIsNone(s["p999_ms"])  # < 1000 frames

    def test_p999_computed_only_from_1000_frames(self):
        self.assertIsNone(frametimes.summarize([16.67] * 900)["p999_ms"])
        dts = [16.67] * 998 + [22.0, 40.0]
        s = frametimes.summarize(dts)
        self.assertEqual(s["p999_ms"], 22.0)
        self.assertEqual(s["max_ms"], 40.0)

    def test_aggregate_and_format_report(self):
        closed_runs = [
            {"p50_ms": 16.7, "p95_ms": 17.0, "p99_ms": 17.5, "max_ms": 19.0,
             "hitches_2ms_per_s": 0.3, "isi_2ms_p50_ms": 3000.0,
             "hitches_5ms_per_min": 0.0, "hitches_10ms_per_min": 0.0, "excess_ms_s": 0.0,
             "main_ms_s": 400.0, "children_ms_s": 0.0, "requests_per_s": 0.0},
            {"p50_ms": 16.6, "p95_ms": 17.1, "p99_ms": 17.6, "max_ms": 21.0,
             "hitches_2ms_per_s": 0.4, "isi_2ms_p50_ms": 2500.0,
             "hitches_5ms_per_min": 0.0, "hitches_10ms_per_min": 0.0, "excess_ms_s": 0.0,
             "main_ms_s": 402.0, "children_ms_s": 0.0, "requests_per_s": 0.0},
        ]
        poll0_runs = [
            {"p50_ms": 16.7, "p95_ms": 18.0, "p99_ms": 18.1, "max_ms": 24.0,
             "hitches_2ms_per_s": 0.4, "isi_2ms_p50_ms": 2400.0,
             "hitches_5ms_per_min": 4.0, "hitches_10ms_per_min": 0.0, "excess_ms_s": 1.35,
             "spike_isi_p50_ms": 4000.0, "main_ms_s": 415.0, "children_ms_s": 1.1, "requests_per_s": 0.1},
        ]
        poll5_runs = [
            {"p50_ms": 16.7, "p95_ms": 20.2, "p99_ms": 20.6, "max_ms": 26.7,
             "hitches_2ms_per_s": 4.8, "isi_2ms_p50_ms": 200.0,
             "hitches_5ms_per_min": 20.0, "hitches_10ms_per_min": 4.0, "excess_ms_s": 16.57,
             "spike_isi_p50_ms": 904.0, "main_ms_s": 425.0, "children_ms_s": 30.5, "requests_per_s": 6.1},
        ]
        agg = frametimes.aggregate(closed_runs)
        self.assertEqual(agg["runs"], 2)
        self.assertEqual(agg["worst_max_ms"], 21.0)
        text = frametimes.format_report({"closed": closed_runs, "open_poll0": poll0_runs, "open_poll5": poll5_runs})
        self.assertIn(">+2/s", text)
        self.assertIn("ISI2", text)
        self.assertIn("  main  ", text)
        self.assertIn("CEF idle cost (open_poll0 - closed)", text)
        self.assertIn("Repaint/poll cost (open_poll5 - open_poll0)", text)
        self.assertIn("all bridge calls", text)

        # Under --lock_fr busy-wait (main >= 900 ms/s), main column is omitted with a clear note.
        locked_a = [dict(closed_runs[0], main_ms_s=982.0)]
        locked_b = [dict(poll5_runs[0], main_ms_s=985.0)]
        locked_text = frametimes.format_report({"closed": locked_a, "open_poll5": locked_b})
        self.assertNotIn("  main  ", locked_text)
        self.assertIn("busy-wait", locked_text)

    def test_inspect_file_raw_and_multi_case(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            raw_path = pathlib.Path(td) / "frames.json"
            raw_path.write_text(json.dumps({"frames": [[0.017, 16.7], [0.033, 16.7], [0.063, 30.0]]}),
                                encoding="utf-8")
            out = frametimes.inspect_file(str(raw_path))
            self.assertIn("3 frames", out)
            self.assertIn("30.0ms", out)

            cap_path = pathlib.Path(td) / "cap.json"
            cap_path.write_text(json.dumps({
                "baseline": "closed",
                "cases": {"closed": [frametimes.summarize([16.7] * 30)]},
            }), encoding="utf-8")
            out2 = frametimes.inspect_file(str(cap_path))
            self.assertIn("closed", out2)


class RecorderPluginTests(unittest.TestCase):
    def test_self_timed_recording_suppresses_disk_io_and_flushes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            mod, fake_xp, scheduled, registered, logs, _ = _load_plugin_with_fake_xp(tmp)
            clock = [100.0]
            old_pc = mod.time.perf_counter
            mod.time.perf_counter = lambda: clock[0]
            try:
                pi = mod.PythonInterface()
                pi.XPluginStart()
                self.assertIn("xp_gliding/computerlab/record_s", registered)
                self.assertIn("xp_gliding/computerlab/recording", registered)
                self.assertIn("xp_gliding/computerlab/frames_seq", registered)

                # Trigger timed recording of 0.05 s via dataref; non-finite values ignored.
                registered["xp_gliding/computerlab/record_s"]["writeFloat"](None, float("nan"))
                self.assertEqual(pi._pending_record_s, 0.0)
                registered["xp_gliding/computerlab/record_s"]["writeFloat"](None, 0.05)

                # First on_loop tick arms frame_loop with warmup and suppresses write_state.
                fake_xp._elapsed = 1.0
                pi.on_loop(0.1, 1.0, 1, None)
                self.assertTrue(pi.recording)
                self.assertFalse(pathlib.Path(pi.state_path).exists())
                self.assertIn(("on_frame", -1), scheduled)

                # During warmup (0.25 s), frames are ignored.
                clock[0] += 0.10
                self.assertEqual(pi.on_frame(0.1, 1.1, 2, None), -1)
                self.assertEqual(len(pi._frames), 0)

                # Past warmup: first frame anchors t0, subsequent frames record dt_ms.
                clock[0] = 100.30
                self.assertEqual(pi.on_frame(0.016, 1.3, 3, None), -1)
                self.assertEqual(len(pi._frames), 0)

                for dt_s in (0.016, 0.025, 0.016):
                    clock[0] += dt_s
                    ret = pi.on_frame(dt_s, 1.4, 4, None)
                # Last frame reaches 0.057 s >= 0.05 s -> self-stops (returns 0).
                self.assertEqual(ret, 0)
                self.assertFalse(pi.recording)
                self.assertTrue(pi._frame_done)
                self.assertEqual(pi.frames_seq, 0)

                # Next on_loop flushes frames.json atomically and increments frames_seq.
                fake_xp._elapsed = 2.0
                pi.on_loop(0.1, 2.0, 5, None)
                self.assertEqual(pi.frames_seq, 1)
                data = json.loads(pathlib.Path(pi.frames_path).read_text(encoding="utf-8"))
                self.assertEqual(data["seq"], 1)
                self.assertEqual(data["count"], 3)
                self.assertAlmostEqual(data["frames"][1][1], 25.0, places=2)
                # State file resumes writing once recording is done.
                self.assertTrue(pathlib.Path(pi.state_path).exists())
                self.assertFalse(any("loop error" in m for m in logs), logs)

                pi.XPluginDisable()
                pi.XPluginStop()
            finally:
                mod.time.perf_counter = old_pc

    def test_manual_frames_start_and_stop_commands(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            mod, fake_xp, _, registered, logs, _ = _load_plugin_with_fake_xp(tmp)
            clock = [50.0]
            old_pc = mod.time.perf_counter
            mod.time.perf_counter = lambda: clock[0]
            try:
                pi = mod.PythonInterface()
                pi.XPluginStart()
                registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 26)  # frames_start
                pi.on_loop(0.1, 1.0, 1, None)
                self.assertTrue(pi.recording)
                pi.on_frame(0.016, 1.0, 2, None)
                clock[0] += 0.020
                pi.on_frame(0.020, 1.02, 3, None)
                clock[0] += 0.016
                pi.on_frame(0.016, 1.036, 4, None)

                registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 27)  # frames_stop
                pi.on_loop(0.1, 1.1, 5, None)
                self.assertFalse(pi.recording)
                self.assertEqual(pi.frames_seq, 1)
                data = json.loads(pathlib.Path(pi.frames_path).read_text(encoding="utf-8"))
                self.assertEqual(data["count"], 2)
                self.assertAlmostEqual(data["frames"][0][1], 20.0, places=2)
                self.assertFalse(any("loop error" in m for m in logs), logs)
            finally:
                mod.time.perf_counter = old_pc

    def test_pad_paint_and_live_settings_push(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            mod, _, _, registered, logs, injected = _load_plugin_with_fake_xp(tmp)
            pi = mod.PythonInterface()
            pi.XPluginStart()

            # Tiny reply by default; snapshot-sized reply when pad_on is set.
            small = pi.on_ping(1, "1", None)
            self.assertLess(len(small), 120)
            registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 28)  # pad_on
            pi.on_loop(0.1, 1.0, 1, None)
            padded = pi.on_ping(1, "2", None)
            self.assertGreaterEqual(len(padded), 1200)
            self.assertEqual(len(json.loads(padded)["pad"]), 1200)
            registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 29)  # pad_off
            pi.on_loop(0.1, 1.1, 2, None)
            self.assertLess(len(pi.on_ping(1, "3", None)), 120)

            # With an open, loaded window, rate/paint/pan changes push via windowInjectScript
            # so a page stopped at rate0 still receives updates.
            pi.window = 42
            pi.loads.append([1.0, "file:///index.html"])
            registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 19)  # rate0
            registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 30)  # paint_on
            registered["xp_gliding/computerlab/cmd"]["writeInt"](None, 12)  # rate5
            pi.on_loop(0.1, 1.2, 3, None)
            self.assertEqual(len(injected), 3)
            self.assertIn('"rate":0', injected[0][1])
            self.assertIn('"paint":true', injected[1][1])
            self.assertIn('"rate":5', injected[2][1])
            self.assertFalse(any("loop error" in m for m in logs), logs)


if __name__ == "__main__":
    unittest.main()
