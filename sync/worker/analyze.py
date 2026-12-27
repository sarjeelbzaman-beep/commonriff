"""
CommonRiff auto-sync worker.

Aligns a tab timeline (bar boundaries + drum/note onsets, in ms) to a real
audio recording and emits per-bar sync points.

Design (simple-first, then advanced):

  * SIMPLE sync assumes the tab tempo is correct (scale = 1.0) and searches for
    the single best global offset -- where tab time 0 lands in the audio. The
    offset is searched *from the start of the audio* within a bounded intro
    window, anchored to the first detected onset, with a prior that keeps bar 0
    near the song start, so a later chorus can no longer win.

  * MULTI-BAND matching. When the tab's drums are available, their GM note
    numbers are grouped into low (kick), mid (snare/toms) and high (hats/
    cymbals) bands, and the audio is turned into matching band onset envelopes.
    Onsets are then scored per band, so a kick landing on a hi-hat no longer
    counts as a hit -- this breaks beat-level phase ambiguity that a single
    pooled onset train cannot.

  * DOWNBEATS. Beat tracking on the kick+snare accent envelope estimates the
    bar phase (which beat is "1"). A downbeat-aligned offset that ties the
    lag-search hit rate is preferred, so a pickup/anacrusis voice before the
    first full bar no longer captures bar 0.

  * ADVANCED sync additionally searches the tempo scale near 1.0 and adds a
    bounded, smoothed per-bar drift correction, so tabs whose BPM was rounded
    can still lock to the recording without a cumulative runaway.

  * Both are scored by "hit rate" (fraction of the tab's onsets landing on an
    audio onset peak). Confidence is the *peak-to-sidelobe* gap: the chosen
    offset's score minus the best score at least one bar away. A repetitive
    groove makes every shift look equally good, so this flags an ambiguous
    (off-by-N-bar) start that a z-score-vs-random would happily call "good".

The tab's drum onsets are used as the reference when available (impulsive and
unambiguous); otherwise all note onsets, then bar starts, are used.

Invariants (enforced before returning):
  * offset >= 0 (a recording has no content before 0; pickups are handled by
    anchoring to the first strong downbeat, not by a negative offset).
  * bar times are monotonic (isotonic / PAVA, non-decreasing), so alphaTab
    never interpolates through a backward jump.

Usage: python analyze.py <timeline.json> <audio> [drums|-] [auto|simple|advanced]
Prints a single-line JSON result to stdout.
"""

import json
import sys

import numpy as np
import librosa
from scipy.fft import irfft, next_fast_len, rfft

SR = 22050
HOP = 512
GRID_MS = 5.0

# Tolerance for calling a tab onset "on" an audio peak.
HIT_TOL_MS = 50.0

# Global tempo-scale search range around 1.0.
SCALE_SPAN = 0.03
SCALE_STEPS = 61

# Bar 0 must land within this many ms of the audio start (a hard cap on how
# much lead-in / count-in / intro a recording may have before the tab starts).
INTRO_WINDOW_MS = 60000.0

# Offsets beyond this many ms get a Gaussian start-prior penalty. Keeps the
# chosen offset near the song start so a later section cannot out-score bar 0.
START_PRIOR_SIGMA_MS = 12000.0

# Allow bar 0 to sit up to this many ms *before* the first detected audio onset
# (a pickup / grace note / missed downbeat). Currently 0: pickups/anacrusis are
# handled by the downbeat tie-break; a hard margin re-opens periodicity aliasing
# (an offset one subdivision early still matches a periodic groove almost
# perfectly).
PICKUP_MARGIN_MS = 0.0

# Per-bar drift correction is bounded to this many ms (also capped at half a beat).
MAX_DRIFT_MS = 600.0

# A drift window needs at least this many reference onsets spanning at least two
# bars; otherwise its local offset is noise (e.g. a drumless intro's first hit).
MIN_DRIFT_ONSETS = 6

# Per-bar review flags: a bar with fewer reference onsets than this is reported
# uncertain (no evidence); hit-rate/improvement thresholds separate "likely
# wrong" (suspicious) from "worth a look" (uncertain).
MIN_BAR_REFS = 3
BAR_SUSPICIOUS_HIT = 0.30
BAR_SUSPICIOUS_GAIN = 0.30
BAR_UNCERTAIN_HIT = 0.55
BAR_UNCERTAIN_GAIN = 0.15

# HPSS median-filter kernel used to isolate percussive content on the mel
# spectrogram. A smaller kernel is much faster than librosa's default 31 and
# (tested) aligns as well or better on real recordings.
HPSS_KERNEL_SIZE = 9

# The FFT offset/scale search grid can be decimated (1 = full 5 ms grid) with
# local refinement still resolving to 1 ms. Kept at 1 for maximum alignment
# fidelity; >1 trades a little accuracy for faster FFTs.
CORRELATION_DECIMATE = 1

# Auto mode only promotes simple -> advanced when advanced wins the held-out
# hit-rate test by at least this fraction.
HELDOUT_MARGIN = 0.02

# Peak-to-sidelobe confidence thresholds. `hit_rate` is a fraction in [0, 1];
# a confident start sits noticeably above any shift >= one bar away.
PSL_GOOD = 0.10
PSL_FAIR = 0.03

# A downbeat-aligned offset wins over the lag-search offset when its raw hit
# rate is within this much of the lag candidate's (a tie at a bar/beat phase).
DB_TIE_MARGIN = 0.02

# Frequency bands (Hz) used to build per-band drum onset envelopes.
DRUM_BANDS = {
    "low": (20.0, 150.0),      # kick
    "mid": (150.0, 2000.0),    # snare / toms
    "high": (2000.0, 8000.0),  # hats / cymbals
}


# --- Loading / features ----------------------------------------------------


def load_timeline(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def pick_reference(timeline):
    """Return (ref_ms, drum_count, note_count) for alignment.

    Prefer drum onsets; fall back to note onsets; finally bar starts. Times are
    de-duplicated and sorted so chords/grace notes don't over-weight a beat.
    """
    drums = sorted({round(o["timeMs"], 2) for o in (timeline.get("drumOnsets") or [])})
    notes = sorted({round(o["timeMs"], 2) for o in (timeline.get("noteOnsets") or [])})
    if len(drums) >= 8:
        return np.asarray(drums, dtype=float), len(drums), len(notes)
    if len(notes) > 0:
        return np.asarray(notes, dtype=float), len(drums), len(notes)
    return np.asarray([b["startMs"] for b in timeline["bars"]], dtype=float), len(drums), len(notes)


def drum_band(midi):
    """Map a GM percussion note number to a coarse audio band."""
    try:
        m = int(round(float(midi)))
    except (TypeError, ValueError):
        return "mid"
    if m in (35, 36):
        return "low"
    if 42 <= m <= 59:
        return "high"
    return "mid"


def pick_band_reference(timeline):
    """Per-band drum onset times from the tab, or None if not worth using.

    Requires at least two non-empty bands (so the timbre actually
    discriminates) and enough total onsets.
    """
    drums = timeline.get("drumOnsets") or []
    if not drums:
        return None
    buckets = {"low": [], "mid": [], "high": []}
    for o in drums:
        buckets[drum_band(o.get("midi"))].append(round(float(o["timeMs"]), 2))
    refs = {}
    for name, times in buckets.items():
        if times:
            refs[name] = np.asarray(sorted(set(times)), dtype=float)
    if len(refs) < 2 or sum(int(r.size) for r in refs.values()) < 8:
        return None
    return refs


def analysis_signal(y, drums_path):
    """Return the signal used for onset detection (isolated drums if present).

    Without a drums stem, emphasise percussive content so sustained guitars and
    vocals don't swamp the rhythmic alignment.
    """
    if drums_path:
        y_detect, _ = librosa.load(drums_path, sr=SR, mono=True)
        return y_detect, True
    return librosa.effects.percussive(y, margin=3.0, kernel_size=HPSS_KERNEL_SIZE), False


def onset_envelope_grid(y_detect):
    env = librosa.onset.onset_strength(y=y_detect, sr=SR, hop_length=HOP)
    env = np.asarray(env, dtype=np.float32)
    return grid_envelope(env)


def grid_envelope(raw_env):
    """Interpolate a frame-grid envelope onto the 5 ms grid."""
    env = np.asarray(raw_env, dtype=np.float32)
    times_ms = librosa.frames_to_time(np.arange(len(env)), sr=SR, hop_length=HOP) * 1000.0
    if times_ms.size == 0:
        return np.zeros(1, dtype=np.float32), np.zeros(1), env
    grid = np.arange(0.0, times_ms[-1] + GRID_MS, GRID_MS)
    return np.interp(grid, times_ms, env).astype(np.float32), grid, env


MEL_BAND_PARAMS = {"n_fft": 2048, "n_mels": 128, "fmin": 20.0, "fmax": 8000.0}


def compute_onset_features(y, drums_path=None, include_bands=True):
    """One mel + HPSS pass -> (grid_env, grid, raw_env, band_raw, using_drums).

    Instead of isolating percussive content in the time domain (STFT + median
    filter + iSTFT) and then computing separate mel spectrograms for the full
    and per-band envelopes, we compute a single mel spectrogram and separate
    harmonic/percussive on it, then derive the full and band onset fluxes from
    that same percussive mel. This removes the expensive waveform HPSS pass.
    """
    using_drums = bool(drums_path)
    if drums_path:
        y_feat, _ = librosa.load(drums_path, sr=SR, mono=True)
    else:
        y_feat = y

    S = librosa.feature.melspectrogram(
        y=y_feat,
        sr=SR,
        hop_length=HOP,
        power=2.0,
        **MEL_BAND_PARAMS,
    )
    if S.size == 0:
        zero = np.zeros(1, dtype=np.float32)
        return zero, np.zeros(1), zero, {}, using_drums

    if using_drums:
        perc = S
    else:
        _H, perc = librosa.decompose.hpss(S, kernel_size=HPSS_KERNEL_SIZE, margin=3.0)
    logP = librosa.power_to_db(perc, ref=np.max)
    diff = np.diff(logP, axis=1, prepend=logP[:, :1])
    raw_env = np.mean(np.maximum(0.0, diff), axis=0).astype(np.float32)
    env, grid, raw_env = grid_envelope(raw_env)

    band_raw = {}
    if include_bands:
        freqs = librosa.mel_frequencies(
            n_mels=S.shape[0],
            fmin=MEL_BAND_PARAMS["fmin"],
            fmax=MEL_BAND_PARAMS["fmax"],
        )
        for name, (lo, hi) in DRUM_BANDS.items():
            bins = (freqs >= lo) & (freqs < hi)
            if not np.any(bins):
                continue
            sub = logP[bins, :]
            d = np.diff(sub, axis=1, prepend=sub[:, :1])
            band_raw[name] = np.mean(np.maximum(0.0, d), axis=0).astype(np.float32)
    return env, grid, raw_env, band_raw, using_drums


def band_onset_envelopes(y_detect, n_frames):
    """Per-band spectral-flux onset envelopes on the frame grid.

    Returns {band: array(n_frames)} for the low/mid/high drum bands.
    """
    S = librosa.feature.melspectrogram(
        y=y_detect,
        sr=SR,
        hop_length=HOP,
        n_fft=2048,
        n_mels=128,
        fmin=20.0,
        fmax=8000.0,
        power=2.0,
    )
    if S.size == 0:
        return {}
    logS = librosa.power_to_db(S, ref=np.max)
    freqs = librosa.mel_frequencies(n_mels=S.shape[0], fmin=20.0, fmax=8000.0)
    out = {}
    for name, (lo, hi) in DRUM_BANDS.items():
        bins = (freqs >= lo) & (freqs < hi)
        if not np.any(bins):
            continue
        sub = logS[bins, :]
        diff = np.diff(sub, axis=1, prepend=sub[:, :1])
        flux = np.mean(np.maximum(0.0, diff), axis=0).astype(np.float32)
        if flux.size < n_frames:
            flux = np.pad(flux, (0, n_frames - flux.size))
        elif flux.size > n_frames:
            flux = flux[:n_frames]
        out[name] = flux
    return out


def detect_peaks(env):
    peaks = librosa.onset.onset_detect(
        onset_envelope=env,
        sr=SR,
        hop_length=HOP,
        units="time",
        backtrack=False,
    )
    return np.sort(np.asarray(peaks, dtype=float) * 1000.0)


def build_hit_mask(n, peaks_ms, tol_ms=HIT_TOL_MS):
    mask = np.zeros(n, dtype=np.float32)
    for p in peaks_ms:
        a = max(0, int(round((p - tol_ms) / GRID_MS)))
        b = min(n - 1, int(round((p + tol_ms) / GRID_MS)))
        if b >= a:
            mask[a:b + 1] = 1.0
    return mask


# --- Scoring primitives ----------------------------------------------------


def hit_rate_1d(peaks_ms, ref_ms, scale, offset_ms, tol_ms=HIT_TOL_MS):
    """Fraction of (scaled+shifted) tab onsets landing within tol of a peak."""
    if peaks_ms.size == 0 or len(ref_ms) == 0:
        return 0.0
    mapped = np.asarray(ref_ms, dtype=float) * scale + offset_ms
    order = np.searchsorted(peaks_ms, mapped)
    dist = np.full(mapped.shape, np.inf)
    for k in (-1, 0):
        idx = np.clip(order + k, 0, len(peaks_ms) - 1)
        dist = np.minimum(dist, np.abs(peaks_ms[idx] - mapped))
    return float((dist <= tol_ms).mean())


def hit_rate_mapped_1d(mapped_ms, peaks_ms, tol_ms=HIT_TOL_MS):
    """Hit rate for onsets already mapped into audio time (supports per-bar drift)."""
    if peaks_ms.size == 0 or len(mapped_ms) == 0:
        return 0.0
    mapped = np.asarray(mapped_ms, dtype=float)
    order = np.searchsorted(peaks_ms, mapped)
    dist = np.full(mapped.shape, np.inf)
    for k in (-1, 0):
        idx = np.clip(order + k, 0, len(peaks_ms) - 1)
        dist = np.minimum(dist, np.abs(peaks_ms[idx] - mapped))
    return float((dist <= tol_ms).mean())


class Matcher:
    """Scores a tab onset set against audio onset peaks.

    Either a single pooled onset train (fallback) or per-band trains. Multi-band
    hit rate is the onset-weighted average of per-band rates, so a kick landing
    on a hi-hat is a miss.
    """

    def __init__(self, bands):
        self.bands = []
        for name, (ref, peaks, mask) in bands.items():
            ref = np.asarray(ref, dtype=float)
            peaks = np.asarray(peaks, dtype=float)
            if ref.size == 0 or peaks.size == 0:
                continue
            self.bands.append(
                (name, ref, peaks, np.asarray(mask, dtype=np.float32))
            )
        self.n_ref = sum(int(ref.size) for _, ref, _, _ in self.bands)
        self._fft_cache = None

    def _get_mask_ffts(self):
        if self._fft_cache is not None:
            return self._fft_cache
        if not self.bands:
            self._fft_cache = (0, 0, GRID_MS, [])
            return self._fft_cache
        n = len(self.bands[0][3])
        dec = max(1, int(CORRELATION_DECIMATE))
        if dec > 1 and n > dec:
            n_corr = (n + dec - 1) // dec
            full = (n // dec) * dec
            masks = []
            for _, _, _, mask in self.bands:
                m = mask[:full].reshape(-1, dec).max(axis=1)
                if n % dec:
                    m = np.append(m, mask[full:].max())
                masks.append(m.astype(np.float64))
            grid_ms = GRID_MS * dec
        else:
            n_corr = n
            grid_ms = GRID_MS
            masks = [mask.astype(np.float64) for _, _, _, mask in self.bands]
        nfft = next_fast_len(2 * n_corr - 1)
        ffts = [rfft(m, nfft) for m in masks]
        self._fft_cache = (n_corr, nfft, grid_ms, ffts)
        return self._fft_cache

    @property
    def all_ref(self):
        if not self.bands:
            return np.zeros(0, dtype=float)
        return np.sort(np.concatenate([ref for _, ref, _, _ in self.bands]))

    @property
    def all_peaks(self):
        if not self.bands:
            return np.zeros(0, dtype=float)
        return np.sort(np.concatenate([peaks for _, _, peaks, _ in self.bands]))

    def correlation(self, scale):
        """Combined normalized FFT cross-correlation on the coarse grid."""
        if not self.bands:
            return np.zeros(1, dtype=float), np.zeros(1, dtype=float)
        n_corr, nfft, grid_ms, mask_ffts = self._get_mask_ffts()
        acc = np.zeros(nfft // 2 + 1, dtype=np.complex128)
        total = 0
        for (_, ref, _, _), mask_fft in zip(self.bands, mask_ffts):
            idx = np.rint(ref * scale / grid_ms).astype(int)
            idx = idx[(idx >= 0) & (idx < n_corr)]
            if idx.size == 0:
                continue
            d = np.zeros(n_corr, dtype=np.float64)
            np.add.at(d, idx, 1.0)
            acc += mask_fft * rfft(d[::-1], nfft)
            total += int(idx.size)
        if total == 0:
            return np.zeros(n_corr, dtype=float), np.zeros(n_corr, dtype=float)
        conv_sum = irfft(acc, nfft)[:2 * n_corr - 1]
        shift = n_corr - 1
        lags_ms = (np.arange(len(conv_sum)) - shift) * grid_ms
        return lags_ms, conv_sum.astype(np.float64) / float(total)

    def hit_rate(self, scale, offset_ms, tol_ms=HIT_TOL_MS):
        if self.n_ref == 0:
            return 0.0
        hits = 0.0
        total = 0
        for _, ref, peaks, _ in self.bands:
            if ref.size == 0 or peaks.size == 0:
                continue
            hits += hit_rate_1d(peaks, ref, scale, offset_ms, tol_ms) * ref.size
            total += int(ref.size)
        return hits / total if total else 0.0

    def window_hit_rate(self, start_ms, end_ms, scale, offset_ms, tol_ms=HIT_TOL_MS):
        """Hit rate restricted to reference onsets whose tab time is in [start, end)."""
        hits = 0.0
        total = 0
        for _, ref, peaks, _ in self.bands:
            seg = ref[(ref >= start_ms) & (ref < end_ms)]
            if seg.size == 0 or peaks.size == 0:
                continue
            hits += hit_rate_1d(peaks, seg, scale, offset_ms, tol_ms) * seg.size
            total += int(seg.size)
        return hits / total if total else 0.0

    def hit_rate_drift(self, scale, offset_ms, drift, bars, tol_ms=HIT_TOL_MS):
        """Hit rate for onsets mapped with a per-bar drift correction."""
        if self.n_ref == 0:
            return 0.0
        hits = 0.0
        total = 0
        for _, ref, peaks, _ in self.bands:
            if ref.size == 0 or peaks.size == 0:
                continue
            mapped = np.asarray(ref, dtype=float) * scale + offset_ms
            mapped = mapped + drift[bar_index_for(ref, bars)]
            hits += hit_rate_mapped_1d(mapped, peaks, tol_ms) * ref.size
            total += int(ref.size)
        return hits / total if total else 0.0

    def parity_split(self):
        """Split the reference onsets into fit (3/4) and eval (1/4) matchers."""
        fit_bands, eval_bands = {}, {}
        for name, ref, peaks, mask in self.bands:
            keep = (np.arange(ref.size) % 4) != 0
            fit_bands[name] = (ref[keep], peaks, mask)
            eval_bands[name] = (ref[~keep], peaks, mask)
        return Matcher(fit_bands), Matcher(eval_bands)


def build_matcher(ref_ms, peaks_ms, hit_mask, band_refs=None, band_peaks=None):
    """Prefer per-band matchers when bands are usable; else fall back to pooled."""
    if band_refs and band_peaks:
        bands = {}
        for name, ref in band_refs.items():
            peaks = band_peaks.get(name)
            if peaks is None:
                continue
            ref = np.asarray(ref, dtype=float)
            peaks = np.asarray(peaks, dtype=float)
            if ref.size == 0 or peaks.size == 0:
                continue
            bands[name] = (ref, peaks, build_hit_mask(len(hit_mask), peaks))
        if len(bands) >= 2:
            return Matcher(bands)
    return Matcher(
        {
            "all": (
                np.asarray(ref_ms, dtype=float),
                np.asarray(peaks_ms, dtype=float),
                np.asarray(hit_mask, dtype=np.float32),
            )
        }
    )


def start_prior(offset_ms):
    """Gaussian prior on the offset, peaking at 0 (the song start)."""
    if offset_ms <= 0.0:
        return 1.0
    return float(np.exp(-0.5 * (offset_ms / START_PRIOR_SIGMA_MS) ** 2))


def best_offset(matcher, scale, min_offset_ms, max_offset_ms, use_prior=True):
    """Best global offset in [min_offset_ms, max_offset_ms], via FFT correlation."""
    lags, corr = matcher.correlation(scale)
    lo = int(np.searchsorted(lags, min_offset_ms))
    hi = int(np.searchsorted(lags, max_offset_ms, side="right")) - 1
    if hi < lo:
        return 0.0, 0.0
    score = corr[lo:hi + 1]
    if use_prior:
        lags_sub = lags[lo:hi + 1]
        prior = np.exp(-0.5 * (np.maximum(lags_sub, 0.0) / START_PRIOR_SIGMA_MS) ** 2)
        score = score * prior
    k = lo + int(np.argmax(score))
    return float(lags[k]), float(corr[k])


def refine_offset(matcher, scale, offset0, search_ms=250.0, step_ms=1.0):
    """Locally refine an offset by directly maximising the hit rate.

    Uses a coarse pass (5x the requested step) followed by a fine pass around
    the best coarse point, cutting hit-rate evaluations by ~4x with the same
    local optimum on the smooth onset-hit-rate landscape.
    """
    best_o = float(offset0)
    best_r = matcher.hit_rate(scale, best_o)
    coarse_step = max(float(step_ms) * 5.0, float(step_ms))
    lo = float(offset0) - float(search_ms)
    hi = float(offset0) + float(search_ms)
    if search_ms >= coarse_step and step_ms < coarse_step:
        for o in np.arange(lo, hi + step_ms, coarse_step):
            r = matcher.hit_rate(scale, o)
            if r > best_r:
                best_r, best_o = r, float(o)
        fine_lo = best_o - coarse_step
        fine_hi = best_o + coarse_step
        for o in np.arange(fine_lo, fine_hi + step_ms, step_ms):
            r = matcher.hit_rate(scale, o)
            if r > best_r:
                best_r, best_o = r, float(o)
        return best_o, best_r
    for o in np.arange(lo, hi + step_ms, step_ms):
        r = matcher.hit_rate(scale, o)
        if r > best_r:
            best_r, best_o = r, float(o)
    return best_o, best_r


def peak_to_sidelobe(matcher, scale, offset_ms, bar_len_ms, max_offset_ms):
    """Confidence = best score minus the best score >= one bar away.

    A repetitive groove makes every shift by a bar look equally good, so a
    wrong (off-by-N-bar) start has a sidelobe nearly as high as the best; the
    gap is what flags it. Returns a score in roughly [-1, 1] (higher is more
    confident).
    """
    best = matcher.hit_rate(scale, offset_ms)
    side = 0.0
    for cand in (offset_ms - bar_len_ms, offset_ms + bar_len_ms):
        if 0.0 <= cand <= max_offset_ms:
            _, r = refine_offset(matcher, scale, cand)
            side = max(side, r)
    return best - side


def confidence_z(matcher, scale, best_offset_ms, span_ms, n_samples=160):
    """z-score of the best hit rate against random offsets in [0, span].

    Kept as a secondary diagnostic only; peak-to-sidelobe is the primary
    confidence signal (z-vs-random is blind to off-by-a-bar shifts).
    """
    if matcher.n_ref == 0:
        return 0.0
    best = matcher.hit_rate(scale, best_offset_ms)
    offsets = np.linspace(0.0, max(span_ms, 1.0), n_samples)
    vals = np.array([matcher.hit_rate(scale, o) for o in offsets])
    sd = float(vals.std())
    if sd <= 1e-6:
        return 0.0
    return (best - float(vals.mean())) / sd


def pick_downbeat_offset(
    matcher, scale, downbeat_ms, min_offset_ms, max_offset_ms, bar0_start_ms
):
    """Best offset that lands tab bar 0 on a detected audio downbeat.

    Returns (offset_ms, raw_hit_rate) or None.
    """
    if downbeat_ms is None:
        return None
    downbeats = np.asarray(downbeat_ms, dtype=float)
    if downbeats.size == 0:
        return None
    cands = downbeats - bar0_start_ms * scale
    cands = cands[(cands >= min_offset_ms) & (cands <= max_offset_ms)]
    if cands.size == 0:
        return None
    scored = sorted(
        ((matcher.hit_rate(scale, float(o)), float(o)) for o in cands),
        key=lambda t: (-t[0], t[1]),
    )
    best = None
    for _, o in scored[:5]:
        ro, rr = refine_offset(matcher, scale, o, search_ms=120.0, step_ms=1.0)
        ro = max(0.0, ro)
        combined = rr * start_prior(ro)
        if best is None or combined > best[2]:
            best = (ro, rr, combined)
    return (best[0], best[1]) if best else None


def downbeat_agreement(bar_times, downbeat_ms, tol_ms=HIT_TOL_MS):
    """Fraction of tab bar starts landing within tol of a detected downbeat."""
    if downbeat_ms is None:
        return None
    d = np.asarray(downbeat_ms, dtype=float)
    b = np.asarray(bar_times, dtype=float)
    if d.size == 0 or b.size == 0:
        return None
    order = np.searchsorted(d, b)
    dist = np.full(b.shape, np.inf)
    for k in (-1, 0):
        idx = np.clip(order + k, 0, len(d) - 1)
        dist = np.minimum(dist, np.abs(d[idx] - b))
    return float((dist <= tol_ms).mean())


def estimate_audio_bpm(y=None, onset_env=None):
    """Fast tempo estimate from the onset-envelope autocorrelation (numpy only).

    This is a diagnostic value (not used for alignment); avoiding librosa's
    beat tracker here also avoids compiling its numba kernel on every run.
    """
    if onset_env is None:
        onset_env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    env = np.asarray(onset_env, dtype=np.float64)
    if env.size < 16:
        return 0.0
    env = env - float(env.mean())
    fps = SR / HOP
    n = len(env)
    nfft = 1 << (2 * n - 1).bit_length()
    spec = np.fft.rfft(env, nfft)
    ac = np.fft.irfft(spec * np.conj(spec), nfft)[:n]
    min_lag = max(1, int(round((60.0 / 220.0) * fps)))
    max_lag = min(n - 1, int(round((60.0 / 50.0) * fps)))
    if max_lag <= min_lag:
        return 0.0
    lag = min_lag + int(np.argmax(ac[min_lag:max_lag + 1]))
    return float(60.0 * fps / lag)


def accent_score_for_layout(accent_env, bars, scale, offset_ms):
    """Mean accent strength sampled at the mapped tab bar starts."""
    if accent_env is None or len(accent_env) == 0:
        return 0.0
    starts = np.asarray([b["startMs"] for b in bars], dtype=float)
    times_ms = offset_ms + float(scale) * starts
    idx = np.rint((times_ms / 1000.0) * (SR / HOP)).astype(int)
    idx = idx[(idx >= 0) & (idx < len(accent_env))]
    if idx.size == 0:
        return 0.0
    vals = accent_env[idx].astype(float)
    prev = accent_env[np.clip(idx - 1, 0, len(accent_env) - 1)].astype(float)
    nxt = accent_env[np.clip(idx + 1, 0, len(accent_env) - 1)].astype(float)
    return float(np.mean(np.maximum(vals, np.maximum(prev, nxt))))


def detect_downbeats(raw_env, band_raw, numerator, start_bpm=None):
    """Estimate downbeat times (ms) from beat tracking + band accent.

    Beat tracking runs on the kick+snare (low+mid) accent envelope when
    available, seeded with the tab's tempo when known; the downbeat phase is the
    beat position (mod numerator) with the strongest mean accent.
    """
    beat_env = raw_env
    accent = raw_env
    if band_raw:
        parts = [band_raw[k] for k in ("low", "mid") if k in band_raw]
        if parts:
            beat_env = np.sum(parts, axis=0).astype(np.float32)
            accent = beat_env
    numerator = max(1, int(numerator or 4))
    beat_kwargs = {"start_bpm": float(start_bpm)} if start_bpm else {}
    _tempo, beats = librosa.beat.beat_track(
        onset_envelope=beat_env, sr=SR, hop_length=HOP, **beat_kwargs
    )
    beats = np.asarray(beats, dtype=int)
    if beats.size == 0:
        return np.zeros(0, dtype=float)
    beat_ms = librosa.frames_to_time(beats, sr=SR, hop_length=HOP) * 1000.0
    if beats.size < numerator:
        return np.sort(beat_ms)
    best_phase, best_score = 0, -1.0
    for p in range(numerator):
        idx = beats[p::numerator]
        if idx.size == 0:
            continue
        score = float(np.mean(accent[np.clip(idx, 0, len(accent) - 1)]))
        if score > best_score:
            best_score, best_phase = score, p
    return np.sort(np.asarray(beat_ms[best_phase::numerator], dtype=float))


def level_for(psl):
    if psl >= PSL_GOOD:
        return "good"
    if psl >= PSL_FAIR:
        return "fair"
    return "poor"


def median_bar_len_ms(bars):
    starts = np.asarray([b["startMs"] for b in bars], dtype=float)
    if len(starts) > 1:
        d = np.diff(starts)
        if d.size and float(np.median(d)) > 0:
            return float(np.median(d))
    return 2000.0


def performed_bar_list(timeline):
    """Performance-order bars with occurrence, falling back to notated bars.

    ``performedBars`` comes from alphaTab's unfolded tick lookup (repeats/jumps
    applied, each entry carrying its master bar index + occurrence). When it is
    absent (e.g. synthetic timelines without repeats) we fall back to the
    notated bars with occurrence 0.
    """
    pb = timeline.get("performedBars") or []
    if pb:
        return [
            {
                "barIndex": int(b["barIndex"]),
                "occurrence": int(b.get("occurrence", 0)),
                "startMs": float(b["startMs"]),
                "endMs": float(b["endMs"]),
            }
            for b in pb
        ]
    return [
        {
            "barIndex": int(b["index"]),
            "occurrence": 0,
            "startMs": float(b["startMs"]),
            "endMs": float(b["endMs"]),
        }
        for b in timeline.get("bars") or []
    ]


# --- Independent grid check (used to choose simple vs advanced) -------------


def bar_index_for(ref_ms, bars):
    starts = np.asarray([b["startMs"] for b in bars], dtype=float)
    idx = np.searchsorted(starts, np.asarray(ref_ms, dtype=float), side="right") - 1
    return np.clip(idx, 0, len(bars) - 1)


def map_with_drift(ref_ms, scale, offset_ms, drift, bars):
    bi = bar_index_for(ref_ms, bars)
    return np.asarray(ref_ms, dtype=float) * scale + offset_ms + drift[bi]


# --- Advanced: tempo scale + bounded per-bar drift --------------------------


def search_scale(
    matcher,
    min_offset_ms,
    max_offset_ms,
    fixed_start_time_ms=None,
    bar0_start_ms=0.0,
    scale_steps=SCALE_STEPS,
):
    """Coarse FFT scale search, then exact-hit-rate refinement of the top few."""
    if fixed_start_time_ms is not None:
        # Bar 0 is pinned to a caller-supplied audio time; only the tempo scale
        # is searched (offset follows so bar 0 stays exactly at the given time).
        best = None
        for scale in np.linspace(1.0 - SCALE_SPAN, 1.0 + SCALE_SPAN, scale_steps):
            off = float(fixed_start_time_ms) - float(scale) * float(bar0_start_ms)
            r = matcher.hit_rate(scale, off)
            if best is None or r > best[2]:
                best = (float(scale), off, r)
        assert best is not None
        return best

    candidates = []
    for scale in np.linspace(1.0 - SCALE_SPAN, 1.0 + SCALE_SPAN, scale_steps):
        off, _score = best_offset(matcher, scale, min_offset_ms, max_offset_ms)
        best_off = float(off)
        best_r = matcher.hit_rate(scale, best_off)
        candidates.append((best_r, float(scale), best_off))
    candidates.sort(key=lambda c: c[0], reverse=True)

    # The coarse FFT floor can clip a true optimum that sits a detection
    # latency *before* the first detected peak; test right at the anchor for
    # the strongest candidates only (cheaper than doing it for every scale).
    refined = []
    for best_r, scale, best_off in candidates[:12]:
        a_off, a_r = refine_offset(
            matcher, scale, min_offset_ms, search_ms=HIT_TOL_MS, step_ms=5.0
        )
        if a_r > best_r:
            best_off, best_r = max(0.0, a_off), a_r
        refined.append((best_r, scale, best_off))
    refined.sort(key=lambda c: c[0], reverse=True)

    best = None
    for _, scale, off in refined[:5]:
        o, r = refine_offset(matcher, scale, off, search_ms=200.0, step_ms=2.0)
        if best is None or r > best[2]:
            best = (scale, o, r)
    assert best is not None
    return best


def compute_drift(bars, matcher, scale, offset_ms, quarter_notes_per_bar=4.0, pin_first=False):
    """Per-bar drift deltas (ms) added on top of the global scale/offset line.

    Deltas are estimated independently per anchor window (so they don't wander
    cumulatively), smoothed, then clamped to half a *beat* so a bad window cannot
    hop to a neighbouring beat. Windows with too few reference onsets (or onsets
    confined to a single bar, e.g. a drumless intro) contribute no drift.
    """
    n_bars = len(bars)
    if n_bars < 3 or matcher.n_ref == 0:
        return np.zeros(n_bars)

    starts = np.asarray([b["startMs"] for b in bars], dtype=float)
    bar_dur = float(np.median(np.diff(starts))) if n_bars > 1 else 2000.0
    bar_dur = bar_dur if bar_dur > 1 else 2000.0
    qn = float(quarter_notes_per_bar) if quarter_notes_per_bar and quarter_notes_per_bar > 0 else 4.0
    beat_dur = bar_dur / qn
    search = min(MAX_DRIFT_MS, beat_dur * 0.5)

    window_bars = 8
    anchors = list(range(0, n_bars, window_bars))
    if anchors[-1] != n_bars - 1:
        anchors.append(n_bars - 1)

    deltas = []
    for a in anchors:
        lo = max(0, min(a - window_bars // 2, n_bars - window_bars))
        hi = min(n_bars, lo + window_bars)
        s, e = starts[lo], bars[hi - 1]["endMs"]
        segs = []
        for _, ref, peaks, _ in matcher.bands:
            seg = ref[(ref >= s) & (ref < e)]
            if seg.size:
                segs.append((seg, peaks))
        total = sum(int(seg.size) for seg, _ in segs)
        if total < MIN_DRIFT_ONSETS:
            deltas.append(0.0)
            continue
        all_seg = np.concatenate([seg for seg, _ in segs])
        if np.unique(bar_index_for(all_seg, bars)).size < 2:
            deltas.append(0.0)
            continue

        def rate(off):
            return sum(
                hit_rate_1d(peaks, seg, scale, off) * seg.size for seg, peaks in segs
            ) / total

        base_r = rate(offset_ms)
        best_d, best_r = 0.0, base_r
        # Coarse-to-fine local search (20 ms then 5 ms around the best) to cut
        # hit-rate evaluations without losing local optimum accuracy.
        max_coarse = int(search // 20.0) * 20.0
        for d in np.arange(-max_coarse, max_coarse + 1e-6, 20.0):
            r = rate(offset_ms + d)
            if r > best_r:
                best_r, best_d = r, float(d)
        for d in np.arange(best_d - 20.0, best_d + 20.0 + 1e-6, 5.0):
            if abs(d) > search + 1e-6:
                continue
            r = rate(offset_ms + d)
            if r > best_r:
                best_r, best_d = r, float(d)
        deltas.append(best_d)

    deltas = np.asarray(deltas, dtype=float)
    # Median filter (3-wide) to kill isolated bad anchors.
    if deltas.size >= 3:
        padded = np.pad(deltas, (1, 1), mode="edge")
        deltas = np.median(
            np.vstack([padded[:-2], padded[1:-1], padded[2:]]), axis=0
        )
    # A user-pinned start / reference bar must stay exactly where the caller put
    # it; do not let drift shift it.
    if pin_first and deltas.size and anchors[0] == 0:
        deltas[0] = 0.0

    drift = np.interp(np.arange(n_bars), anchors, deltas)
    return np.clip(drift, -search, search)


def isotonic_nondecreasing(values):
    """Least-squares non-decreasing fit via pool-adjacent-violators (PAVA)."""
    blocks = []  # [sum, count]
    for v in np.asarray(values, dtype=float):
        blocks.append([float(v), 1])
        while len(blocks) >= 2:
            a, b = blocks[-2], blocks[-1]
            if a[0] / a[1] <= b[0] / b[1]:
                break
            blocks.pop()
            blocks.pop()
            blocks.append([a[0] + b[0], a[1] + b[1]])
    out = []
    for total, count in blocks:
        out.extend([total / count] * count)
    return np.asarray(out, dtype=float)


def enforce_monotonic(bar_ms):
    """Make per-bar times monotonic and non-negative (protects alphaTab)."""
    arr = np.asarray(bar_ms, dtype=float)
    if arr.size == 0:
        return arr
    return np.maximum(isotonic_nondecreasing(arr), 0.0)


def compute_bar_review(performed, matcher, bar_times_ms, quarter_notes_per_bar=4.0):
    """Per-bar alignment evidence -> review flags (uncertain / suspicious).

    For each performed bar we map its reference onsets into audio time using
    the chosen bar times and score how many land on a peak in their band. A bar
    with too little evidence is ``uncertain``; a bar whose local hit rate is
    poor, or where a small local shift (bounded by half a beat) would clearly
    fit much better, is ``suspicious``.
    """
    n = len(performed)
    if n == 0:
        return []
    bt = np.asarray(bar_times_ms, dtype=float)
    starts = np.asarray([b["startMs"] for b in performed], dtype=float)
    ends = np.asarray([b["endMs"] for b in performed], dtype=float)
    bar_dur = median_bar_len_ms(performed)
    beat_dur = bar_dur / max(1.0, float(quarter_notes_per_bar or 4.0))
    half_beat = min(MAX_DRIFT_MS, beat_dur * 0.5)
    shifts = np.arange(-half_beat, half_beat + 1e-6, 20.0)

    flags = []
    for i in range(n):
        s, e = float(starts[i]), float(ends[i])
        t0 = float(bt[i])
        if i + 1 < n:
            t1 = float(bt[i + 1])
        elif i > 0 and starts[i] > starts[i - 1]:
            slope = (bt[i] - bt[i - 1]) / (starts[i] - starts[i - 1])
            t1 = t0 + (e - s) * float(slope)
        else:
            t1 = t0 + (e - s)

        mapped_parts = []
        support = 0
        for _, ref, peaks, _ in matcher.bands:
            seg = ref[(ref >= s) & (ref < e)]
            if seg.size == 0 or peaks.size == 0:
                continue
            frac = (seg - s) / (e - s) if e > s else np.zeros(seg.size)
            mapped = t0 + (t1 - t0) * frac
            mapped_parts.append((mapped, peaks, int(seg.size)))
            support += int(seg.size)

        if support == 0:
            flags.append({
                "index": i,
                "bar": int(performed[i]["barIndex"]),
                "occurrence": int(performed[i]["occurrence"]),
                "support": 0,
                "hitRate": 0.0,
                "bestShiftMs": 0.0,
                "bestHitRate": 0.0,
                "uncertain": True,
                "suspicious": False,
            })
            continue

        def rate(shift):
            h = 0.0
            tot = 0
            for mapped, peaks, cnt in mapped_parts:
                h += hit_rate_mapped_1d(mapped + shift, peaks) * cnt
                tot += cnt
            return h / tot if tot else 0.0

        current = rate(0.0)
        best_r, best_s = current, 0.0
        # Shift sweep is only needed for bars with enough evidence that aren't
        # already matching strongly (sparse bars are flagged from `current`).
        if support >= MIN_BAR_REFS and current < 1.0 - BAR_UNCERTAIN_GAIN:
            for sh in shifts:
                if sh == 0.0:
                    continue
                r = rate(float(sh))
                if r > best_r + 1e-12:
                    best_r, best_s = r, float(sh)
        gain = best_r - current

        suspicious = False
        uncertain = False
        if support < MIN_BAR_REFS:
            # Sparse evidence is fine when everything there actually matches;
            # otherwise flag the bar as uncertain rather than trusted.
            uncertain = current < 0.999
        elif current < BAR_SUSPICIOUS_HIT or gain >= BAR_SUSPICIOUS_GAIN:
            suspicious = True
        elif current < BAR_UNCERTAIN_HIT or gain >= BAR_UNCERTAIN_GAIN:
            uncertain = True

        flags.append({
            "index": i,
            "bar": int(performed[i]["barIndex"]),
            "occurrence": int(performed[i]["occurrence"]),
            "support": support,
            "hitRate": round(current, 3),
            "bestShiftMs": round(best_s, 1),
            "bestHitRate": round(best_r, 3),
            "uncertain": uncertain,
            "suspicious": suspicious,
        })
    return flags


# --- Main ------------------------------------------------------------------


def align(
    timeline,
    peaks_ms,
    hit_mask,
    ref_ms,
    n_drums,
    n_notes,
    method,
    band_refs=None,
    band_peaks=None,
    downbeat_ms=None,
    start_time_ms=None,
    accent_env=None,
):
    """Pure alignment core: (ref, peaks) -> sync result dict (no file I/O).

    Separated from ``main`` so the benchmark can exercise the alignment math
    deterministically. ``hit_mask`` must match the 5 ms grid of ``peaks_ms``.
    Optional ``band_refs``/``band_peaks`` enable multi-band matching; optional
    ``downbeat_ms`` enables the downbeat bar-phase tie-break.
    """
    bars = timeline["bars"]
    if not bars:
        raise SystemExit("timeline has no bars")
    performed = performed_bar_list(timeline)
    if not performed:
        raise SystemExit("timeline has no bars")

    tab_bpm = float(timeline.get("bpm") or 120)
    duration_ms = float(len(hit_mask) * GRID_MS)
    bar_len_ms = median_bar_len_ms(performed)
    b0 = bars[0]
    quarter_notes_per_bar = max(
        1.0,
        float(b0.get("numerator") or 4) * (4.0 / float(b0.get("denominator") or 4)),
    )

    peaks_ms = np.asarray(peaks_ms, dtype=float)
    matcher = build_matcher(ref_ms, peaks_ms, hit_mask, band_refs, band_peaks)
    all_ref = matcher.all_ref
    all_peaks = matcher.all_peaks

    # Anchor the search to the first detected audio onset: bar 0's first note
    # (tab time ``first_ref_ms``) must land on the recording's first onset, so
    # a long silent intro can't be skipped by a periodic groove that also
    # matches one cycle earlier. Downbeats below then resolve pickups.
    first_peak_ms = (
        float(peaks_ms[0])
        if peaks_ms.size
        else (float(all_peaks[0]) if all_peaks.size else 0.0)
    )
    first_ref_ms = float(all_ref[0]) if all_ref.size else 0.0
    anchor_ms = first_peak_ms - first_ref_ms
    pickup_margin = min(PICKUP_MARGIN_MS, bar_len_ms * 0.5)
    min_offset_ms = max(0.0, anchor_ms - pickup_margin)
    max_offset_ms = min(duration_ms, anchor_ms + INTRO_WINDOW_MS)
    if max_offset_ms < min_offset_ms:
        max_offset_ms = min_offset_ms
    bar0_start_ms = float(performed[0]["startMs"])

    forced_start_ms = None
    if start_time_ms is not None:
        try:
            v = float(start_time_ms)
            if np.isfinite(v):
                forced_start_ms = max(0.0, v)
        except (TypeError, ValueError):
            pass

    def resolve_offset(scale, lag_offset):
        """Prefer a downbeat/bar-accent-aligned offset when it ties the lag candidate."""
        off = float(lag_offset)
        if forced_start_ms is not None:
            return off
        if downbeat_ms is not None:
            db = pick_downbeat_offset(
                matcher, scale, downbeat_ms, min_offset_ms, max_offset_ms, bar0_start_ms
            )
            if db is not None:
                r_lag = matcher.hit_rate(scale, off)
                if db[1] >= r_lag - DB_TIE_MARGIN:
                    off = db[0]
            return max(0.0, off)
        if accent_env is not None and len(accent_env) > 0:
            # Cheap bar-phase tie-break: among beat-shifted offsets whose raw
            # hit rate is within margin of the lag candidate, prefer the one
            # whose mapped bar starts land on the strongest audio accents.
            beat_len = bar_len_ms / max(1.0, quarter_notes_per_bar) * float(scale)
            if beat_len > 0:
                r_lag = matcher.hit_rate(scale, off)
                lag_accent = accent_score_for_layout(accent_env, performed, scale, off)
                best_cand = None
                for k in range(-4, 5):
                    if k == 0:
                        continue
                    cand = off + k * beat_len
                    if cand < 0.0:
                        continue
                    if matcher.hit_rate(scale, cand) < r_lag - DB_TIE_MARGIN:
                        continue
                    acc = accent_score_for_layout(accent_env, performed, scale, cand)
                    if acc > lag_accent + 1e-9:
                        key = (acc, -abs(k))
                        if best_cand is None or key > best_cand[0]:
                            best_cand = (key, cand)
                if best_cand is not None:
                    off = best_cand[1]
        return max(0.0, off)

    # --- SIMPLE: scale = 1.0, offset only. ---
    if forced_start_ms is not None:
        simple_offset = forced_start_ms - bar0_start_ms
    else:
        # Candidate A: refine right around the anchor (handles onset-detection
        # latency / a first peak detected a few ms after the true offset).
        anchor_off, anchor_r = refine_offset(
            matcher, 1.0, min_offset_ms, search_ms=HIT_TOL_MS, step_ms=1.0
        )
        # Candidate B: coarse FFT argmax + local refinement.
        coarse_off, _ = best_offset(matcher, 1.0, min_offset_ms, max_offset_ms)
        coarse_off, coarse_r = refine_offset(matcher, 1.0, coarse_off)
        simple_lag = anchor_off if anchor_r >= coarse_r else coarse_off
        simple_lag = max(0.0, simple_lag)
        simple_offset = resolve_offset(1.0, simple_lag)
    simple_sync_out = max(0.0, simple_offset + bar0_start_ms)
    simple_z = confidence_z(matcher, 1.0, simple_offset, max(duration_ms, 1.0))

    # --- ADVANCED: tempo scale + bounded per-bar drift. ---
    a_scale, a_off = 1.0, simple_offset
    adv_z = simple_z
    drift = np.zeros(len(performed), dtype=float)
    if method != "simple":
        if forced_start_ms is not None:
            a_scale, a_off, _ = search_scale(
                matcher,
                min_offset_ms,
                max_offset_ms,
                fixed_start_time_ms=forced_start_ms,
                bar0_start_ms=bar0_start_ms,
            )
        else:
            a_scale, a_off, _ = search_scale(matcher, min_offset_ms, max_offset_ms)
            a_off, _ = refine_offset(matcher, a_scale, a_off)
            a_off = resolve_offset(a_scale, a_off)
        adv_z = confidence_z(matcher, a_scale, a_off, max(duration_ms, 1.0))
        drift = compute_drift(
            performed,
            matcher,
            a_scale,
            a_off,
            quarter_notes_per_bar,
            pin_first=forced_start_ms is not None,
        )

    # --- Choose simple vs advanced with a held-out hit-rate test. ---
    # Both models are (re)fit on 3/4 of the onsets and scored on the held-out 1/4,
    # so advanced's extra parameters only win if they generalise rather than
    # merely fitting the peaks they were optimised against.
    heldout = None
    eval_m = None
    if method == "auto" and matcher.n_ref >= 16:
        fit_m, eval_m = matcher.parity_split()

        if forced_start_ms is not None:
            s_fit = forced_start_ms - bar0_start_ms
            s_eval = eval_m.hit_rate(1.0, s_fit)
            a_fit_scale, a_fit_off, _ = search_scale(
                fit_m,
                min_offset_ms,
                max_offset_ms,
                fixed_start_time_ms=forced_start_ms,
                bar0_start_ms=bar0_start_ms,
            )
        else:
            s_fit, _ = best_offset(fit_m, 1.0, min_offset_ms, max_offset_ms)
            s_fit, _ = refine_offset(fit_m, 1.0, s_fit)
            s_fit = max(0.0, s_fit)
            s_eval = eval_m.hit_rate(1.0, s_fit)

            a_fit_scale, a_fit_off, _ = search_scale(fit_m, min_offset_ms, max_offset_ms)
            a_fit_off, _ = refine_offset(fit_m, a_fit_scale, a_fit_off)
            a_fit_off = max(0.0, a_fit_off)
        a_fit_drift = compute_drift(
            performed,
            fit_m,
            a_fit_scale,
            a_fit_off,
            quarter_notes_per_bar,
            pin_first=forced_start_ms is not None,
        )
        a_eval = eval_m.hit_rate_drift(a_fit_scale, a_fit_off, a_fit_drift, performed)
        heldout = {
            "simple": round(s_eval, 4),
            "advanced": round(a_eval, 4),
            "advancedScale": round(a_fit_scale, 5),
        }

    scale_meaningful = abs(a_scale - 1.0) > 0.0015
    drift_used = bool(np.any(np.abs(drift) > 1e-6))

    if method == "simple":
        chosen = "simple"
    elif method == "advanced":
        chosen = "advanced"
    else:
        if heldout is not None:
            promote = (
                (scale_meaningful or drift_used)
                and heldout["advanced"] >= heldout["simple"] + HELDOUT_MARGIN
            )
        else:
            promote = (scale_meaningful or drift_used) and adv_z >= simple_z + 0.3
        chosen = "advanced" if promote else "simple"

    if chosen == "simple":
        f_scale, f_off, f_drift = 1.0, simple_offset, np.zeros(len(performed))
    else:
        f_scale, f_off, f_drift = a_scale, a_off, drift

    # Absolute per-bar audio times in performance order, then enforce the
    # invariants: monotonic and non-negative (no content before 0).
    bar_times = [
        f_off + f_scale * bar["startMs"] + float(f_drift[i])
        for i, bar in enumerate(performed)
    ]
    bar_times = enforce_monotonic(bar_times)

    sync_points = [
        {
            "bar": bar["barIndex"],
            "occurrence": bar["occurrence"],
            "ms": round(float(bar_times[i])),
        }
        for i, bar in enumerate(performed)
    ]

    # Primary confidence: peak-to-sidelobe gap of the chosen model.
    psl = peak_to_sidelobe(matcher, f_scale, f_off, bar_len_ms, max_offset_ms)
    conf_z = adv_z if chosen == "advanced" else simple_z
    conf_level = level_for(psl)
    db_agree = downbeat_agreement(bar_times, downbeat_ms)

    # Per-bar review flags (uncertain / suspicious measures and an overall
    # sync-verified hint).
    review = compute_bar_review(performed, matcher, bar_times, quarter_notes_per_bar)
    points_uncertain = [int(f["index"]) for f in review if f["uncertain"]]
    points_suspicious = [int(f["index"]) for f in review if f["suspicious"]]
    flagged_points = [f for f in review if f["uncertain"] or f["suspicious"]]
    uncertain_frac = len(points_uncertain) / max(1, len(performed))
    is_sync_verified = bool(
        conf_level == "good" and not points_suspicious and uncertain_frac <= 0.10
    )

    return {
        "syncMethod": chosen,
        "simpleSync": round(simple_sync_out),
        "tabBpm": tab_bpm,
        "scale": round(f_scale, 6),
        "offsetMs": round(f_off, 1),
        "driftRangeMs": [round(float(f_drift.min()), 1), round(float(f_drift.max()), 1)],
        "simpleConfidenceZ": round(simple_z, 2),
        "advancedConfidenceZ": round(adv_z, 2),
        "confidenceZ": round(conf_z, 2),
        "peakToSidelobe": round(psl, 4),
        "confidenceLevel": conf_level,
        "heldOutHitRate": heldout,
        "bandCount": len(matcher.bands),
        "downbeatAgreement": None if db_agree is None else round(db_agree, 4),
        "isSyncVerified": is_sync_verified,
        "pointsUncertain": points_uncertain,
        "pointsSuspicious": points_suspicious,
        "flaggedPoints": flagged_points,
        "startTimeMs": None if forced_start_ms is None else round(forced_start_ms, 1),
        "referenceOnsets": int(matcher.n_ref),
        "drumOnsets": n_drums,
        "noteOnsets": n_notes,
        "detectedPeaks": int(peaks_ms.size),
        "performedBars": len(performed),
        "syncPoints": sync_points,
    }


def main(timeline_path, audio_path, drums_path=None, method="auto", options=None):
    options = options or {}
    timeline = load_timeline(timeline_path)
    bars = timeline["bars"]
    if not bars:
        raise SystemExit("timeline has no bars")

    structure_only = bool(options.get("structureOnly") or options.get("structure_only"))
    start_time_ms = options.get("startTimeMs", options.get("start_time_ms"))

    ref_ms, n_drums, n_notes = pick_reference(timeline)
    if structure_only:
        # Note-tolerant fallback: match the performed bar grid (bar starts)
        # rather than individual note/drum onsets.
        performed = performed_bar_list(timeline)
        ref_ms = np.asarray([b["startMs"] for b in performed], dtype=float)

    y, _sr = librosa.load(audio_path, sr=SR, mono=True)
    duration_ms = 1000.0 * len(y) / SR

    band_refs = None if structure_only else pick_band_reference(timeline)
    env, grid, raw_env, band_raw, using_drums = compute_onset_features(
        y, drums_path, include_bands=band_refs is not None
    )
    peaks_ms = detect_peaks(raw_env)
    hit_mask = build_hit_mask(len(env), peaks_ms)

    band_peaks = None
    if band_refs is not None and band_raw:
        band_peaks = {b: detect_peaks(e) for b, e in band_raw.items()}
    else:
        band_refs = None
        band_raw = None

    # Accent envelope (kick+snare flux when available) drives the cheap
    # bar-phase tie-break; no beat-tracker / numba compile needed.
    if band_raw:
        accent_parts = [band_raw[k] for k in ("low", "mid") if k in band_raw]
        accent_env = np.sum(accent_parts, axis=0).astype(np.float32) if accent_parts else raw_env
    else:
        accent_env = raw_env

    audio_bpm = estimate_audio_bpm(onset_env=raw_env)

    result = align(
        timeline,
        peaks_ms,
        hit_mask,
        ref_ms,
        n_drums,
        n_notes,
        method,
        band_refs=band_refs,
        band_peaks=band_peaks,
        start_time_ms=start_time_ms,
        accent_env=accent_env,
    )

    result.update({
        "audioBpm": audio_bpm,
        "tempoRatio": round(audio_bpm / result["tabBpm"], 3) if result["tabBpm"] else None,
        "usingDrumsStem": using_drums,
        "durationSeconds": round(duration_ms / 1000.0, 1),
        "structureOnly": structure_only,
    })
    print(json.dumps(result))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(
            "usage: analyze.py <timeline.json> <audio> [drums|-] [auto|simple|advanced] [options-json]",
            file=sys.stderr,
        )
        sys.exit(2)
    drums_arg = sys.argv[3] if len(sys.argv) > 3 and sys.argv[3] != "-" else None
    method_arg = sys.argv[4] if len(sys.argv) > 4 else "auto"
    options_arg = None
    if len(sys.argv) > 5:
        try:
            options_arg = json.loads(sys.argv[5])
        except Exception:
            options_arg = None
    main(sys.argv[1], sys.argv[2], drums_arg, method_arg, options_arg)
