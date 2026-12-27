"""
Synthetic benchmark for the sync engine's alignment core.

Feeds the pure ``analyze.align`` function deterministic (ref_ms, peaks_ms)
pairs with a known ground-truth offset/scale and checks the guarantees the
engine must hold. This isolates the alignment math from librosa's onset
detection, so a regression here is a real regression in the algorithm, not a
flaky detector.

Guarantees asserted:
  * offset >= 0 for every case (no negative offsets).
  * bar times are monotonic (non-decreasing) for every case.
  * a recording lead-in is recovered as the bar-0 anchor (not off by N bars).
  * a tempo-stretched recording yields the right advanced scale.
  * a bar-ambiguous groove is *flagged* low-confidence rather than reported
    confidently wrong (peak-to-sidelobe).
  * multi-band matching rejects a kick-on-hi-hat half-bar shift that a pooled
    onset train scores as a tie.
  * a downbeat-aligned offset wins over a pickup/anacrusis offset on a tie.
  * isotonic (PAVA) correction produces monotonic bar times.

Usage: python bench.py
Exit code 0 = all checks passed.
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import analyze  # noqa: E402

BAR_MS = 2000.0  # 4/4 @ 120 BPM

# A 4-bar groove with bar-level identity (dense / sparse / fill / sparse), so
# the bar *phase* is recoverable and "off by one bar" is a real, detectable error.
CYCLE = [
    [0.0, 500.0, 1000.0, 1500.0],                 # dense
    [0.0, 1000.0],                                 # sparse
    [0.0, 250.0, 500.0, 750.0, 1000.0, 1250.0, 1500.0, 1750.0],  # 16th fill
    [0.0, 1500.0],                                 # sparse
]

# A perfectly bar-periodic groove: every bar identical -> the onset train is
# periodic with period BAR_MS, so the offset is ambiguous modulo one bar.
PERIODIC = [[0.0, 500.0, 1000.0, 1500.0]]


def make_timeline(n_bars, bpm=120.0):
    bars = []
    for i in range(n_bars):
        start = i * BAR_MS * (120.0 / bpm)
        bars.append({
            "index": i,
            "startMs": start,
            "endMs": start + BAR_MS * (120.0 / bpm),
            "numerator": 4,
            "denominator": 4,
        })
    return {"title": "bench", "artist": "bench", "bpm": bpm,
            "ticksPerQuarter": 960, "hasRepeats": False,
            "tracks": [], "bars": bars, "performedBars": [],
            "drumOnsets": [], "noteOnsets": []}


def onset_times(n_bars, cycle):
    out = []
    for i in range(n_bars):
        base = i * BAR_MS
        for d in cycle[i % len(cycle)]:
            out.append(base + d)
    return np.asarray(out, dtype=float)


def build_inputs(n_bars, cycle, offset_ms, stretch, bpm=120.0):
    """Return (timeline, ref_ms, peaks_ms, hit_mask, truth_offset, truth_scale)."""
    timeline = make_timeline(n_bars, bpm)
    ref_ms = onset_times(n_bars, cycle)
    peaks_ms = np.sort(offset_ms + ref_ms * stretch)
    duration_ms = float(peaks_ms[-1]) + 4000.0
    n = int(duration_ms / analyze.GRID_MS) + 1
    hit_mask = analyze.build_hit_mask(n, peaks_ms)
    return timeline, ref_ms, peaks_ms, hit_mask, offset_ms, stretch


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)
    print(f"  ok: {msg}")


def run(name, n_bars, cycle, offset_ms, stretch, method, expect_scale=None,
        expect_level=None, tol_ms=120.0):
    print(f"[{name}]")
    timeline, ref_ms, peaks_ms, hit_mask, truth_off, truth_scale = build_inputs(
        n_bars, cycle, offset_ms, stretch
    )
    res = analyze.align(timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), method)

    off = res["offsetMs"]
    scale = res["scale"]
    check(off >= 0.0, f"offset >= 0 (got {off})")

    pts = [p["ms"] for p in res["syncPoints"]]
    check(all(pts[i] <= pts[i + 1] for i in range(len(pts) - 1)),
          f"bar times monotonic ({len(pts)} bars)")

    # bar-0 anchor: the first sync point must sit at the lead-in, not off by a bar.
    err = abs(pts[0] - truth_off)
    check(err <= tol_ms, f"bar-0 anchor ~ {truth_off} ms (got {pts[0]}, err {err:.0f})")

    if expect_scale is not None:
        check(abs(scale - expect_scale) <= 0.005,
              f"scale ~ {expect_scale} (got {scale})")

    if expect_level is not None:
        check(res["confidenceLevel"] == expect_level,
              f"confidenceLevel == {expect_level} (got {res['confidenceLevel']}, "
              f"PSL {res['peakToSidelobe']})")

    return res


def check_isotonic():
    print("[isotonic monotonicity]")
    vals = np.asarray([0.0, 100.0, 50.0, 200.0])
    out = analyze.isotonic_nondecreasing(vals)
    check(bool(np.all(np.diff(out) >= -1e-9)), f"non-decreasing ({out.tolist()})")
    check(abs(float(out.mean()) - float(vals.mean())) < 1e-9,
          "PAVA preserves the mean")


def check_multiband():
    print("[multi-band kick/snare beat-phase discrimination]")
    n_bars = 32
    offset = 5000.0
    low_ref = np.asarray(
        [i * BAR_MS + d for i in range(n_bars) for d in (0.0, 1000.0)], float
    )
    mid_ref = np.asarray(
        [i * BAR_MS + d for i in range(n_bars) for d in (500.0, 1500.0)], float
    )
    low_peaks = np.sort(offset + low_ref)
    mid_peaks = np.sort(offset + mid_ref)
    ref_ms = np.sort(np.concatenate([low_ref, mid_ref]))
    peaks_ms = np.sort(np.concatenate([low_peaks, mid_peaks]))
    duration = float(peaks_ms[-1]) + 4000.0
    n = int(duration / analyze.GRID_MS) + 1
    hit_mask = analyze.build_hit_mask(n, peaks_ms)
    timeline = make_timeline(n_bars)

    single = analyze.build_matcher(ref_ms, peaks_ms, hit_mask)
    multi = analyze.build_matcher(
        ref_ms, peaks_ms, hit_mask,
        band_refs={"low": low_ref, "mid": mid_ref},
        band_peaks={"low": low_peaks, "mid": mid_peaks},
    )
    r_single_ok = single.hit_rate(1.0, offset)
    r_single_shift = single.hit_rate(1.0, offset + 500.0)
    r_multi_ok = multi.hit_rate(1.0, offset)
    r_multi_shift = multi.hit_rate(1.0, offset + 500.0)
    check(r_single_shift > r_single_ok - 0.05,
          f"pooled train ties at +500ms ({r_single_ok:.3f} vs {r_single_shift:.3f})")
    check(r_multi_ok - r_multi_shift > 0.5,
          f"multi-band rejects +500ms shift ({r_multi_ok:.3f} vs {r_multi_shift:.3f})")

    res = analyze.align(
        timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "simple",
        band_refs={"low": low_ref, "mid": mid_ref},
        band_peaks={"low": low_peaks, "mid": mid_peaks},
    )
    check(res["bandCount"] == 2, f"uses 2 bands (got {res['bandCount']})")
    check(abs(res["offsetMs"] - offset) <= 120.0,
          f"multi-band offset ~ {offset} (got {res['offsetMs']})")
    pts = [p["ms"] for p in res["syncPoints"]]
    check(all(pts[i] <= pts[i + 1] for i in range(len(pts) - 1)), "monotonic")


def check_downbeat_tiebreak():
    print("[downbeat tie-break resolves pickup vs downbeat]")
    timeline, ref_ms, peaks_ms, hit_mask, _truth_off, _ = build_inputs(
        32, PERIODIC, 4000.0, 1.0
    )
    res_no_db = analyze.align(
        timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "simple"
    )
    check(abs(res_no_db["offsetMs"] - 4000.0) <= 120.0,
          f"without downbeats offset ~ 4000 (got {res_no_db['offsetMs']})")

    downbeats = np.arange(5000.0, 5000.0 + 32 * BAR_MS, BAR_MS)
    res_db = analyze.align(
        timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "simple",
        downbeat_ms=downbeats,
    )
    check(abs(res_db["offsetMs"] - 5000.0) <= 120.0,
          f"with downbeats offset ~ 5000 (got {res_db['offsetMs']})")
    agree = res_db["downbeatAgreement"]
    check(agree is not None and agree > 0.9,
          f"downbeatAgreement high (got {agree})")


def check_repeats():
    print("[repeat-unfolded performed bars -> per-occurrence sync points]")
    timeline = make_timeline(4)
    timeline["hasRepeats"] = True
    # 4 notated bars played twice (occurrence 0, then occurrence 1).
    timeline["performedBars"] = [
        {"barIndex": i, "occurrence": occ, "startMs": (occ * 4 + i) * BAR_MS,
         "endMs": (occ * 4 + i + 1) * BAR_MS}
        for occ in range(2) for i in range(4)
    ]
    ref_ms = np.arange(0.0, 8 * BAR_MS, 500.0)
    peaks_ms = np.sort(5000.0 + ref_ms)
    duration = float(peaks_ms[-1]) + 4000.0
    n = int(duration / analyze.GRID_MS) + 1
    hit_mask = analyze.build_hit_mask(n, peaks_ms)

    res = analyze.align(timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "simple")
    pts = res["syncPoints"]
    check(len(pts) == 8, f"emits one point per performed bar (got {len(pts)})")
    check([p["occurrence"] for p in pts] == [0, 0, 0, 0, 1, 1, 1, 1],
          f"occurrences follow the repeat pass ({[p['occurrence'] for p in pts]})")
    check([p["bar"] for p in pts] == [0, 1, 2, 3, 0, 1, 2, 3],
          "bar indices repeat for the second pass")
    check(abs(pts[0]["ms"] - 5000.0) <= 120.0,
          f"first performed bar anchored at 5000 (got {pts[0]['ms']})")
    check(abs(pts[-1]["ms"] - 19000.0) <= 200.0,
          f"last performed bar at ~19000 (got {pts[-1]['ms']})")
    check(all(pts[i]["ms"] <= pts[i + 1]["ms"] for i in range(len(pts) - 1)),
          "performed bar times monotonic")


def check_drumless_intro():
    print("[drumless intro drift safety]")
    n_bars = 32
    timeline = make_timeline(n_bars)
    # No drum reference until the last bar of the first 8-bar drift window.
    dense = np.arange(15600.0, 16000.0, 50.0)
    rest = np.arange(16000.0, n_bars * BAR_MS, 500.0)
    ref_ms = np.concatenate([dense, rest])
    offset = 5000.0
    # Full-band peaks include an early non-drum (guitar) onset, so the first
    # reference onset is much later than the first audio peak.
    peaks_ms = np.sort(np.concatenate([[500.0], offset + ref_ms]))
    duration = float(peaks_ms[-1]) + 4000.0
    n = int(duration / analyze.GRID_MS) + 1
    hit_mask = analyze.build_hit_mask(n, peaks_ms)

    res = analyze.align(timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "advanced")
    pts = [p["ms"] for p in res["syncPoints"]]
    check(abs(pts[0] - offset) <= 200.0,
          f"bar 0 stays near {offset} (got {pts[0]})")
    dr = res["driftRangeMs"]
    half_beat = BAR_MS / 4.0 * 0.5
    check(abs(dr[0]) <= half_beat + 1.0 and abs(dr[1]) <= half_beat + 1.0,
          f"drift bounded to half a beat ({dr})")
    check(all(pts[i] <= pts[i + 1] for i in range(len(pts) - 1)),
          "bar times monotonic")


def check_review_and_start_override():
    print("[per-bar review flags + start-time override]")
    timeline, ref_ms, peaks_ms, hit_mask, _truth_off, _ = build_inputs(32, CYCLE, 5000.0, 1.0)
    res = analyze.align(timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "simple")
    check(res["isSyncVerified"] is True,
          f"distinctive groove verified (got {res['isSyncVerified']}, conf {res['confidenceLevel']})")
    check(res["pointsSuspicious"] == [],
          f"no suspicious points (got {res['pointsSuspicious']})")

    res_forced = analyze.align(
        timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "advanced",
        start_time_ms=5300.0,
    )
    pts = [p["ms"] for p in res_forced["syncPoints"]]
    check(abs(pts[0] - 5300.0) <= 1.0,
          f"start override pins bar 0 to 5300 (got {pts[0]})")
    check(res_forced["startTimeMs"] == 5300.0, "startTimeMs echoed")
    check(all(pts[i] <= pts[i + 1] for i in range(len(pts) - 1)), "monotonic")
    check(len(res_forced["pointsSuspicious"]) > 0 or res_forced["confidenceLevel"] != "good",
          "deliberately wrong start time is flagged for review")

    res_ok = analyze.align(
        timeline, peaks_ms, hit_mask, ref_ms, 0, len(ref_ms), "auto",
        start_time_ms=5000.0,
    )
    pts_ok = [p["ms"] for p in res_ok["syncPoints"]]
    check(abs(pts_ok[0] - 5000.0) <= 1.0,
          f"exact start override stays at 5000 (got {pts_ok[0]})")


def main():
    print("=== sync-engine synthetic benchmark ===\n")

    run("no lead-in, distinctive groove", 32, CYCLE, 0.0, 1.0, "simple")
    run("5 s lead-in, distinctive groove", 32, CYCLE, 5000.0, 1.0, "simple",
        expect_level="good")
    run("long 25 s lead-in", 32, CYCLE, 25000.0, 1.0, "simple")
    run("2% faster recording", 32, CYCLE, 3000.0, 1.02, "advanced", expect_scale=1.02)
    run("1.5% slower recording", 32, CYCLE, 1200.0, 0.985, "advanced", expect_scale=0.985)

    # A perfectly periodic groove carries no bar-phase information: the engine
    # must still anchor to the first onset, but it must NOT report high
    # confidence (a z-score-vs-random would happily call this "good").
    res = run("bar-periodic groove -> not confident", 32, PERIODIC, 5000.0, 1.0,
              "simple")
    check(res["confidenceLevel"] != "good",
          f"periodic groove not 'good' (got {res['confidenceLevel']}, "
          f"PSL {res['peakToSidelobe']})")

    # A distinctive groove must report high confidence.
    run("distinctive groove -> confident", 32, CYCLE, 5000.0, 1.0, "simple",
        expect_level="good")

    check_multiband()
    check_downbeat_tiebreak()
    check_isotonic()
    check_repeats()
    check_drumless_intro()
    check_review_and_start_override()

    print("\nAll benchmark checks passed.")


if __name__ == "__main__":
    main()
