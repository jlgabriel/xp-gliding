"""Frame-time and stutter analysis for `tools/computerlab/`.

Pure Python (no `xp`, no Windows APIs): turns raw per-frame intervals collected by
`PI_xpg_computerlab.py` into percentiles, relative hitch counts, excess stutter time,
and spike cadence (inter-spike intervals), so a measurement distinguishes between:

  - constant baseline CEF overhead (spikes present even at poll_hz = 0, page frozen),
  - periodic repaint/IPC stutter (spikes spaced ~200 ms at 5 Hz, or ~1000 ms at 1 Hz pan),
  - rare large hitches (e.g. tile decode, SVG track rebuild, GC).

Usage as a standalone inspector:
    python tools/computerlab/frametimes.py path/to/frames.json
    python tools/computerlab/frametimes.py path/to/stutter_capture.json

Measurement tool, not part of the plugin. License: GPL-3.0-or-later.
"""

import argparse
import json
import math
import statistics

SPIKE_OVER_MS = 5.0  # dt > p50 + this: visible micro-stutter at 60 fps
BIG_OVER_MS = 10.0  # dt > p50 + this: clear stutter
EXCESS_MARGIN_MS = 2.0  # frames above p50 + this contribute (dt - p50) to excess_ms_s
TOP_SPIKES = 8


def percentile(sorted_values, p):
    """Nearest-rank percentile for a sorted non-empty sequence (p in [0, 1])."""
    n = len(sorted_values)
    if not n:
        return 0.0
    if p <= 0.0:
        return sorted_values[0]
    if p >= 1.0:
        return sorted_values[-1]
    index = min(n - 1, max(0, int(math.ceil(p * n)) - 1))
    return sorted_values[index]


def _normalize(frames):
    """Accept [(t_s, dt_ms), ...] or [dt_ms, ...] and return finite positive (t_s, dt_ms) pairs."""
    out = []
    elapsed = 0.0
    for item in frames:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            t_s, dt_ms = float(item[0]), float(item[1])
            if not (math.isfinite(t_s) and math.isfinite(dt_ms) and dt_ms > 0.0):
                continue
            out.append((t_s, dt_ms))
        else:
            dt_ms = float(item)
            if not (math.isfinite(dt_ms) and dt_ms > 0.0):
                continue
            elapsed += dt_ms * 1e-3
            out.append((elapsed, dt_ms))
    return out


def summarize(frames, spike_over_ms=SPIKE_OVER_MS, big_over_ms=BIG_OVER_MS, top_n=TOP_SPIKES,
              small_over_ms=EXCESS_MARGIN_MS):
    """Summary statistics and spike cadence for one recorded stretch of frames."""
    pairs = _normalize(frames)
    if not pairs:
        return {
            "count": 0, "duration_s": 0.0, "fps": 0.0,
            "p50_ms": 0.0, "iqr_ms": 0.0, "p95_ms": 0.0, "p99_ms": 0.0, "p999_ms": None, "max_ms": 0.0,
            "hitches_2ms": 0, "hitches_2ms_per_s": 0.0, "short_2ms": 0, "short_2ms_per_s": 0.0,
            "hitches_5ms": 0, "hitches_10ms": 0, "hitches_1_5x": 0, "hitches_2x": 0,
            "hitches_5ms_per_min": 0.0, "hitches_10ms_per_min": 0.0,
            "excess_ms_s": 0.0,
            "isi_2ms_p50_ms": None, "isi_2ms_iqr_ms": None,
            "spike_isi_p50_ms": None, "spike_isi_iqr_ms": None,
            "top_spikes": [],
        }

    dts = [dt for _, dt in pairs]
    ordered = sorted(dts)
    n = len(ordered)
    duration_s = sum(dts) * 1e-3
    p25 = percentile(ordered, 0.25)
    p50 = percentile(ordered, 0.50)
    p75 = percentile(ordered, 0.75)
    p95 = percentile(ordered, 0.95)
    p99 = percentile(ordered, 0.99)
    # p99.9 requires >= 1000 frames to differ from max under nearest-rank.
    p999 = percentile(ordered, 0.999) if n >= 1000 else None
    max_ms = ordered[-1]

    thresh_2 = p50 + small_over_ms
    thresh_short_2 = p50 - small_over_ms
    thresh_5 = p50 + spike_over_ms
    thresh_10 = p50 + big_over_ms
    thresh_1_5x = p50 * 1.5
    thresh_2x = p50 * 2.0

    hitches_2 = 0
    short_2 = 0
    hitches_5 = 0
    hitches_10 = 0
    hitches_1_5x = 0
    hitches_2x = 0
    excess_ms = 0.0
    small_times = []
    spike_times = []
    for t_s, dt in pairs:
        if dt > thresh_2:
            hitches_2 += 1
            excess_ms += dt - p50
            small_times.append(t_s)
        elif dt < thresh_short_2:
            short_2 += 1
        if dt > thresh_5:
            hitches_5 += 1
            spike_times.append(t_s)
        if dt > thresh_10:
            hitches_10 += 1
        if dt > thresh_1_5x:
            hitches_1_5x += 1
        if dt > thresh_2x:
            hitches_2x += 1

    def _isi_stats(times):
        if len(times) < 2:
            return None, None
        isis = sorted((b - a) * 1e3 for a, b in zip(times, times[1:]) if b >= a)
        if not isis:
            return None, None
        return round(percentile(isis, 0.50), 1), round(percentile(isis, 0.75) - percentile(isis, 0.25), 1)

    isi2_p50, isi2_iqr = _isi_stats(small_times)
    isi5_p50, isi5_iqr = _isi_stats(spike_times)

    top = sorted(pairs, key=lambda x: x[1], reverse=True)[:top_n]
    per_min = 60.0 / duration_s if duration_s > 0.0 else 0.0

    return {
        "count": n,
        "duration_s": round(duration_s, 3),
        "fps": round(n / duration_s, 2) if duration_s > 0.0 else 0.0,
        "p50_ms": round(p50, 2),
        "iqr_ms": round(p75 - p25, 2),
        "p95_ms": round(p95, 2),
        "p99_ms": round(p99, 2),
        "p999_ms": None if p999 is None else round(p999, 2),
        "max_ms": round(max_ms, 2),
        "hitches_2ms": hitches_2,
        "hitches_2ms_per_s": round(hitches_2 / duration_s, 2) if duration_s > 0.0 else 0.0,
        "short_2ms": short_2,
        "short_2ms_per_s": round(short_2 / duration_s, 2) if duration_s > 0.0 else 0.0,
        "hitches_5ms": hitches_5,
        "hitches_10ms": hitches_10,
        "hitches_1_5x": hitches_1_5x,
        "hitches_2x": hitches_2x,
        "hitches_5ms_per_min": round(hitches_5 * per_min, 1),
        "hitches_10ms_per_min": round(hitches_10 * per_min, 1),
        "excess_ms_s": round(excess_ms / duration_s, 2) if duration_s > 0.0 else 0.0,
        "isi_2ms_p50_ms": isi2_p50,
        "isi_2ms_iqr_ms": isi2_iqr,
        "spike_isi_p50_ms": isi5_p50,
        "spike_isi_iqr_ms": isi5_iqr,
        "top_spikes": [[round(t, 3), round(dt, 2)] for t, dt in top],
    }


def _median_optional(values):
    present = [v for v in values if v is not None and math.isfinite(v)]
    return None if not present else statistics.median(present)


def aggregate(runs):
    """Aggregate repeated stretches of one case: median of each metric, plus worst max_ms."""
    if not runs:
        return {}
    fields = (
        "count", "duration_s", "fps", "p50_ms", "iqr_ms", "p95_ms", "p99_ms", "p999_ms",
        "max_ms", "hitches_2ms", "hitches_2ms_per_s", "short_2ms", "short_2ms_per_s",
        "hitches_5ms", "hitches_10ms", "hitches_1_5x", "hitches_2x",
        "hitches_5ms_per_min", "hitches_10ms_per_min", "excess_ms_s",
        "isi_2ms_p50_ms", "isi_2ms_iqr_ms", "spike_isi_p50_ms", "spike_isi_iqr_ms",
        "main_ms_s", "xplane_ms_s", "children_ms_s", "requests_per_s",
    )
    out = {"runs": len(runs)}
    for key in fields:
        vals = [r.get(key) for r in runs]
        med = _median_optional(vals)
        if med is not None:
            out[key] = round(med, 2)
    maxes = [r.get("max_ms") for r in runs if r.get("max_ms") is not None]
    if maxes:
        out["worst_max_ms"] = round(max(maxes), 2)
    return out


def _fmt(value, width, decimals=2, missing="-"):
    if value is None:
        return f"{missing:>{width}s}"
    return f"{value:{width}.{decimals}f}"


def format_report(cases_runs, baseline=None):
    """Human-readable comparison table across cases, with paired medians and a short diagnosis."""
    if not cases_runs:
        return "No runs recorded."
    agg = {name: aggregate(runs) for name, runs in cases_runs.items()}
    names = list(cases_runs.keys())
    if baseline is None:
        baseline = "closed" if "closed" in agg else names[0]

    # Under X-Plane's frame limiter (--lock_fr), the main thread busy-waits (~980 ms/s) in every case.
    main_vals = [agg[n].get("main_ms_s") for n in names if agg[n].get("main_ms_s") is not None]
    main_saturated = bool(main_vals) and min(main_vals) >= 900.0
    show_main = bool(main_vals) and not main_saturated

    name_w = max(len("case"), max(len(n) for n in names))
    header = (
        f"{'case':{name_w}s}  {'p50':>6s}  {'p95':>6s}  {'p99':>6s}  {'max':>6s}  {'wMax':>6s}"
        f"  {'>+2/s':>5s}  {'ISI2':>6s}  {'>+5/m':>6s}  {'exc':>6s}"
        + (f"  {'main':>6s}" if show_main else "")
        + f"  {'CEF':>6s}  {'req/s':>5s}"
    )
    lines = [
        header,
        "-" * len(header),
    ]
    for name in names:
        a = agg[name]
        row = (
            f"{name:{name_w}s}"
            f"  {_fmt(a.get('p50_ms'), 6, 2)}"
            f"  {_fmt(a.get('p95_ms'), 6, 2)}"
            f"  {_fmt(a.get('p99_ms'), 6, 2)}"
            f"  {_fmt(a.get('max_ms'), 6, 2)}"
            f"  {_fmt(a.get('worst_max_ms'), 6, 2)}"
            f"  {_fmt(a.get('hitches_2ms_per_s'), 5, 2)}"
            f"  {_fmt(a.get('isi_2ms_p50_ms'), 6, 0)}"
            f"  {_fmt(a.get('hitches_5ms_per_min'), 6, 1)}"
            f"  {_fmt(a.get('excess_ms_s'), 6, 2)}"
        )
        if show_main:
            row += f"  {_fmt(a.get('main_ms_s'), 6, 1)}"
        row += (
            f"  {_fmt(a.get('children_ms_s'), 6, 1)}"
            f"  {_fmt(a.get('requests_per_s'), 5, 1)}"
        )
        lines.append(row)
    lines.append("")
    lines.append("Units: p50/p95/p99/max/wMax (worst max across cycles) in ms; >+2/s is slow frames/s above p50+2 ms")
    lines.append("and ISI2 is their median spacing (ms); >+5/m is hitches/min above p50+5 ms; exc is excess ms/s above p50+2 ms.")
    lines.append("req/s counts all bridge calls (xpg_state + xpg_track + xpg_do), not only state polls.")
    if main_saturated:
        lines.append(
            f"Note: main-thread CPU ({min(main_vals):.0f}-{max(main_vals):.0f} ms/s) omitted "
            "(frame-limiter busy-wait detected, e.g. --lock_fr)."
        )

    # Concise diagnostic deltas against baseline when available.
    base = agg.get(baseline)
    if base:
        notes = []
        for name in names:
            if name == baseline:
                continue
            a = agg[name]
            dp99 = a.get("p99_ms", 0.0) - base.get("p99_ms", 0.0)
            dh2 = a.get("hitches_2ms_per_s", 0.0) - base.get("hitches_2ms_per_s", 0.0)
            dexc = a.get("excess_ms_s", 0.0) - base.get("excess_ms_s", 0.0)
            notes.append(f"  {name} vs {baseline}: p99 {dp99:+.2f} ms, >+2ms {dh2:+.2f}/s, excess {dexc:+.2f} ms/s")
        if notes:
            lines.append("")
            lines.append("Deltas vs " + baseline + ":")
            lines.extend(notes)

    if baseline in agg and "open_poll0" in agg:
        base_exc = agg[baseline].get("excess_ms_s", 0.0)
        p0_exc = agg["open_poll0"].get("excess_ms_s", 0.0)
        lines.append("")
        lines.append(
            f"CEF idle cost (open_poll0 - {baseline}): "
            f"p99 {agg['open_poll0'].get('p99_ms', 0.0) - agg[baseline].get('p99_ms', 0.0):+.2f} ms, "
            f">+2ms {agg['open_poll0'].get('hitches_2ms_per_s', 0.0) - agg[baseline].get('hitches_2ms_per_s', 0.0):+.2f}/s, "
            f"excess {p0_exc - base_exc:+.2f} ms/s"
        )
        if "open_poll5" in agg:
            p5_exc = agg["open_poll5"].get("excess_ms_s", 0.0)
            lines.append(
                f"Repaint/poll cost (open_poll5 - open_poll0): "
                f"p99 {agg['open_poll5'].get('p99_ms', 0.0) - agg['open_poll0'].get('p99_ms', 0.0):+.2f} ms, "
                f">+2ms {agg['open_poll5'].get('hitches_2ms_per_s', 0.0) - agg['open_poll0'].get('hitches_2ms_per_s', 0.0):+.2f}/s, "
                f"excess {p5_exc - p0_exc:+.2f} ms/s"
            )
    return "\n".join(lines)


def inspect_file(path):
    """Format a report for either a raw `frames.json` or a saved multi-case stutter capture."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if "cases" in data and isinstance(data["cases"], dict):
        return format_report(data["cases"], baseline=data.get("baseline"))
    if "frames" in data and isinstance(data["frames"], list):
        s = summarize(data["frames"])
        p999 = f"  p99.9 {s['p999_ms']:.2f}" if s["p999_ms"] is not None else ""
        lines = [
            f"{path}: {s['count']} frames over {s['duration_s']:.2f} s ({s['fps']:.1f} fps)",
            f"  p50 {s['p50_ms']:.2f} ms (IQR {s['iqr_ms']:.2f})  p95 {s['p95_ms']:.2f}  "
            f"p99 {s['p99_ms']:.2f}{p999}  max {s['max_ms']:.2f} ms",
            f"  slow >+2 ms: {s['hitches_2ms']} ({s['hitches_2ms_per_s']:.2f}/s)  "
            f"short <-2 ms: {s['short_2ms']} ({s['short_2ms_per_s']:.2f}/s)  "
            f"excess: {s['excess_ms_s']:.2f} ms/s",
            f"  hitches >+5 ms: {s['hitches_5ms']} ({s['hitches_5ms_per_min']:.1f}/min)  "
            f">+10 ms: {s['hitches_10ms']} ({s['hitches_10ms_per_min']:.1f}/min)  "
            f">1.5x: {s['hitches_1_5x']}  >2x: {s['hitches_2x']}",
        ]
        if s["isi_2ms_p50_ms"] is not None:
            lines.append(
                f"  >+2 ms cadence (ISI): p50 {s['isi_2ms_p50_ms']:.1f} ms  "
                f"IQR {s['isi_2ms_iqr_ms']:.1f} ms"
            )
        if s["spike_isi_p50_ms"] is not None:
            lines.append(
                f"  >+5 ms cadence (ISI): p50 {s['spike_isi_p50_ms']:.1f} ms  "
                f"IQR {s['spike_isi_iqr_ms']:.1f} ms"
            )
        if s["top_spikes"]:
            top = ", ".join(f"{dt:.1f}ms@{t:.2f}s" for t, dt in s["top_spikes"])
            lines.append(f"  worst spikes: {top}")
        return "\n".join(lines)
    raise ValueError(f"unrecognised capture format in {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", help="frames.json or saved stutter capture JSON")
    args = parser.parse_args(argv)
    print(inspect_file(args.path))


if __name__ == "__main__":
    main()
