"""Deterministic audio analysis, beat-grid helpers, and preview playback.

Runtime dependencies are imported lazily so the UI opens fast.
No AI, network calls, or external executables are used here.
"""

from __future__ import annotations

import math
import threading
from typing import Iterable, List, Optional, Sequence, Tuple

DENSITIES = ("every_beat", "every_2_beats", "half_beats")
DENSITY_LABELS = {
    "every_beat": "Every Beat",
    "every_2_beats": "Every 2 Beats",
    "half_beats": "Half-Beats",
}
DENSITY_BY_LABEL = {v: k for k, v in DENSITY_LABELS.items()}


def _clean_beats(beats: Iterable[float], duration: float) -> List[float]:
    out: List[float] = []
    for value in sorted(float(b) for b in beats):
        if value < -1e-6 or value > duration + 1e-6:
            continue
        value = min(max(value, 0.0), duration)
        if not out or abs(value - out[-1]) > 1e-4:
            out.append(value)
    return out


def derive_beat_grid(
    beats: Sequence[float],
    density: str,
    drop: float,
    duration: float,
) -> List[float]:
    """Build the active slot grid from the raw beat markers.

    The grid is always anchored at Drop. For every_2_beats, the first two-beat
    boundary is two raw beats after Drop. Half-Beats inserts one midpoint
    between each pair of raw beat boundaries. All results stay inside
    [0, duration].
    """
    if density not in DENSITIES:
        raise ValueError("Unknown beat density: %s" % density)
    if duration <= 0:
        return []
    base = _clean_beats(beats, duration)
    drop = min(max(float(drop), 0.0), duration)
    after = [b for b in base if b > drop + 1e-4]

    if density == "every_beat":
        grid = [drop] + after
    elif density == "every_2_beats":
        grid = [drop] + after[1::2]
    else:  # half_beats
        grid = [drop]
        if after:
            before = [b for b in base if b <= drop + 1e-4]
            on_midpoint = bool(before) and abs((before[-1] + after[0]) * 0.5 - drop) <= 1e-3
            if on_midpoint:
                # Drop sits on the half-beat between two raw beats: keep the
                # regular half-beat spacing from the next raw beat onward.
                grid.append(after[0])
            else:
                grid.append((drop + after[0]) * 0.5)
                grid.append(after[0])
            for a, b in zip(after, after[1:]):
                grid.append((a + b) * 0.5)
                grid.append(b)
    return _clean_beats(grid, duration)


def grid_between(
    grid: Sequence[float],
    drop: float,
    outro: float,
    eps: float = 1e-4,
) -> List[float]:
    """Return slot boundaries from Drop through Outro (inclusive)."""
    if outro <= drop + eps:
        return []
    inside = [b for b in grid if b > drop + eps and b <= outro + eps]
    if not inside:
        return []
    bounds = [float(drop)] + inside
    if abs(bounds[-1] - outro) > 1e-4:
        # Outro is not on the grid: the last partial interval is not a slot.
        # The caller checks on-grid separately; keep the complete intervals only.
        pass
    return bounds


def count_slots(grid: Sequence[float], drop: float, outro: float) -> int:
    bounds = grid_between(grid, drop, outro)
    return max(0, len(bounds) - 1)


def is_on_grid(time_value: float, grid: Sequence[float], tol: float = 1e-3) -> bool:
    if not grid:
        return False
    return min(abs(time_value - b) for b in grid) <= tol


def snap_to_grid(
    time_value: float,
    grid: Sequence[float],
    max_distance: Optional[float] = None,
    prefer_later: bool = True,
) -> Optional[float]:
    if not grid:
        return None
    best = None
    best_dist = None
    for boundary in grid:
        dist = abs(boundary - time_value)
        if best_dist is None or dist < best_dist - 1e-9:
            best = boundary
            best_dist = dist
        elif abs(dist - best_dist) <= 1e-9:
            if prefer_later and boundary > best:
                best = boundary
            elif not prefer_later and boundary < best:
                best = boundary
    if max_distance is not None and best_dist is not None and best_dist > max_distance:
        return None
    return best


def fit_outro_to_count(
    required_slots: int,
    grid: Sequence[float],
    drop: float,
    duration: float,
    eps: float = 1e-4,
) -> Optional[float]:
    """Return the grid boundary that produces exactly required_slots."""
    if required_slots <= 0 or duration <= 0:
        return None
    boundaries = [b for b in grid if b > drop + eps and b <= duration - 0.02]
    if len(boundaries) < required_slots:
        return None
    return boundaries[required_slots - 1]


def analysis_summary(info: dict) -> str:
    return "%.2f BPM | %.2f s | %d beats" % (
        float(info.get("bpm", 0.0)),
        float(info.get("duration", 0.0)),
        len(info.get("beats", [])),
    )


def _estimate_drop(beat_rms, beats: Sequence[float], duration: float) -> Tuple[float, float]:
    """Find the strongest sustained energy jump in the first half."""
    import numpy as np

    n = len(beats)
    if n < 3:
        return min(duration * 0.2, max(0.0, duration * 0.5)), 0.0

    energies = np.log(np.maximum(np.asarray(beat_rms, dtype=float), 1e-5))
    best_i = None
    best_score = -1e18
    best_jump = 0.0
    latest_allowed = duration * 0.55
    latest_i = max(1, n - 4)

    earliest_allowed = max(0.6, duration * 0.05)
    for i in range(1, min(n - 1, latest_i) + 1):
        t = beats[i]
        if t < earliest_allowed or t > latest_allowed:
            continue
        kpre = min(3, i)
        kpost = min(8, n - i)
        if kpost < 2:
            continue
        pre = float(np.median(energies[max(0, i - kpre):i]))
        post_vals = energies[i:i + kpost]
        post = float(np.median(post_vals))
        jump = post - pre
        if jump <= 0:
            continue
        consistency = float(np.mean(post_vals > pre + 0.35 * jump))
        # A drop is a clear, sustained jump. Slight preference for earlier
        # candidates only breaks near-ties.
        position_bonus = 0.03 * (1.0 - min(1.0, t / max(latest_allowed, 0.001)))
        score = jump * (0.75 + 0.25 * consistency) + position_bonus
        if score > best_score:
            best_score = score
            best_i = i
            best_jump = jump

    if best_i is not None and best_jump >= 0.32:
        return float(beats[best_i]), float(best_jump)

    # No clear jump: use a beat near 20% of the track as a safe starting point.
    target = duration * 0.20
    candidates = [b for b in beats if 0.3 <= b <= duration * 0.45]
    if not candidates:
        return min(max(target, 0.0), duration * 0.5), float(best_jump)
    fallback = min(candidates, key=lambda b: (abs(b - target), b))
    return float(fallback), float(best_jump)


def _waveform_peaks(y, buckets: int = 720) -> List[float]:
    import numpy as np

    if len(y) == 0:
        return [0.0] * buckets
    buckets = max(60, int(buckets))
    size = int(math.ceil(len(y) / float(buckets)))
    padded_len = size * buckets
    if padded_len > len(y):
        y = np.concatenate([y, np.zeros(padded_len - len(y), dtype=y.dtype)])
    frames = np.abs(y.reshape(buckets, size)).max(axis=1)
    scale = float(np.percentile(frames, 99.5)) if frames.size else 0.0
    if scale <= 1e-7:
        scale = float(frames.max()) if frames.size else 1.0
    if scale <= 1e-7:
        scale = 1.0
    frames = np.clip(frames / scale, 0.0, 1.0)
    return [round(float(v), 4) for v in frames]


def _estimate_tempo_autocorr(onset_env, sr: int, hop_length: int) -> float:
    """Estimate the dominant tempo from the onset envelope autocorrelation.

    librosa's beat tracker defaults to a 120 BPM prior, which often locks onto
    double or half tempo on soft songs. This estimate follows the actual
    periodicity of the song (50-200 BPM) and is used as the tracker prior.
    """
    import numpy as np
    import librosa

    env = np.asarray(onset_env, dtype=float)
    if env.size < 8:
        return 120.0
    env = env - float(np.mean(env))
    ac = librosa.autocorrelate(env)
    if ac.size < 3:
        return 120.0
    ac[0] = 0.0
    fps = float(sr) / float(hop_length)
    lag_min = max(1, int(math.ceil(fps * 60.0 / 200.0)))
    lag_max = min(int(math.floor(fps * 60.0 / 50.0)), len(ac) - 2)
    if lag_max <= lag_min:
        return 120.0
    seg = np.asarray(ac[lag_min:lag_max + 1], dtype=float)
    idx = int(np.argmax(seg))
    return 60.0 * fps / float(lag_min + idx)


def _score_beat_candidate(onset_env, beat_frames, sr: int, hop_length: int):
    """Score a beat grid: onset alignment x regularity (interval stability)."""
    import numpy as np
    import librosa

    frames = np.atleast_1d(np.asarray(beat_frames, dtype=float))
    frames = frames[np.isfinite(frames)]
    if frames.size < 4:
        return -1.0, 0.0
    times = librosa.frames_to_time(frames, sr=sr, hop_length=hop_length)
    ibi = np.diff(times)
    med = float(np.median(ibi))
    if med <= 0:
        return -1.0, 0.0
    reg = float(np.mean(np.abs(ibi - med) <= 0.12 * med))
    n = len(onset_env)
    vals = []
    for f in frames:
        i = int(round(float(f)))
        i0 = max(0, i - 2)
        i1 = min(n, i + 3)
        vals.append(float(np.max(onset_env[i0:i1])) if i1 > i0 else 0.0)
    peak = float(np.percentile(onset_env, 95)) + 1e-9
    align = float(np.mean(vals)) / peak
    reg_factor = max(0.05, 1.0 - 2.0 * (1.0 - reg))
    return align * reg_factor, med


def _track_beats_best(onset_env, sr: int, hop_length: int, bpm_prior: float):
    """Try several beat grids and return the best (score, method, frames, ibi)."""
    import numpy as np
    import librosa

    candidates = []

    def add(name, frames):
        arr = np.atleast_1d(np.asarray(frames, dtype=float))
        arr = arr[np.isfinite(arr)]
        if arr.size >= 4:
            candidates.append((name, arr))

    try:
        _, bf = librosa.beat.beat_track(
            onset_envelope=onset_env, sr=sr, hop_length=hop_length, trim=False, units="frames")
        add("default tracker", bf)
    except Exception:
        pass
    for tight in (30, 100, 300):
        try:
            _, bf = librosa.beat.beat_track(
                onset_envelope=onset_env, sr=sr, hop_length=hop_length, trim=False,
                units="frames", start_bpm=float(bpm_prior), tightness=float(tight))
            add("tempo-guided tracker (tightness %d)" % tight, bf)
        except Exception:
            pass
    # Predominant Local Pulse: works when onsets are soft or melodic.
    try:
        from scipy.signal import find_peaks
        from scipy.stats import norm

        pulse = None
        try:
            pulse = librosa.beat.plp(onset_envelope=onset_env, sr=sr, hop_length=hop_length,
                                     prior=norm(loc=float(bpm_prior), scale=1.5))
        except Exception:
            pulse = librosa.beat.plp(onset_envelope=onset_env, sr=sr, hop_length=hop_length)
        pulse = np.asarray(pulse, dtype=float)
        wait = max(2, int(round(0.5 * 60.0 / max(float(bpm_prior), 40.0) * sr / float(hop_length))))
        peaks = find_peaks(pulse, distance=wait)[0]
        add("pulse-guided tracker", peaks)
    except Exception:
        pass

    best = None
    for name, frames in candidates:
        score, med = _score_beat_candidate(onset_env, frames, sr, hop_length)
        if best is None or score > best[0]:
            best = (score, name, frames, med)
    return best


def analyze_audio(path: str, sr: int = 22050, hop_length: int = 512) -> dict:
    """Analyze an audio file with librosa.

    Returns raw beat markers (unshifted), BPM, duration, estimated Drop and
    Outro times, and a normalized waveform peak list for display.
    """
    import numpy as np
    import librosa

    y, sr = librosa.load(path, sr=sr, mono=True)
    if y is None or len(y) == 0:
        raise RuntimeError("The audio file contains no samples.")
    duration = float(len(y)) / float(sr)

    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length)

    tempo_prior = 120.0
    try:
        tempo_prior = _estimate_tempo_autocorr(onset_env, sr, hop_length)
    except Exception:
        tempo_prior = 120.0
    if not (40.0 <= tempo_prior <= 240.0) or not math.isfinite(tempo_prior):
        tempo_prior = 120.0

    bpm = 0.0
    beats: List[float] = []
    beat_method = ""
    try:
        best = _track_beats_best(onset_env, sr, hop_length, tempo_prior)
    except Exception:
        best = None
    if best is not None and best[0] > 0:
        score, beat_method, beat_frames, med_ibi = best
        beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop_length)
        beats = _clean_beats([round(float(t), 4) for t in beat_times], duration)
        if med_ibi > 0:
            bpm = 60.0 / float(med_ibi)

    beat_fallback = False
    if len(beats) < 4 or bpm <= 0 or not math.isfinite(bpm):
        beat_fallback = True
        beat_method = "fixed grid (%.1f BPM tempo estimate)" % tempo_prior
        if not (40.0 <= bpm <= 240.0):
            bpm = tempo_prior if (40.0 <= tempo_prior <= 240.0) else 120.0
        interval = 60.0 / bpm
        start = 0.05
        fallback = []
        t = start
        while t < duration:
            fallback.append(round(t, 4))
            t += interval
        if not fallback:
            fallback = [0.0]
        beats = _clean_beats(fallback, duration)

    # Energies per beat interval.
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=hop_length)[0]
    frame_times = librosa.frames_to_time(
        np.arange(len(rms), dtype=float), sr=sr, hop_length=hop_length
    )
    beat_rms: List[float] = []
    for i, start in enumerate(beats):
        end = beats[i + 1] if i + 1 < len(beats) else duration
        i0 = int(np.searchsorted(frame_times, start, side="left"))
        i1 = int(np.searchsorted(frame_times, end, side="left"))
        if i1 <= i0:
            i0 = min(max(i0, 0), max(len(rms) - 1, 0))
            i1 = min(max(i0 + 1, 1), len(rms))
        if len(rms) == 0 or i0 >= len(rms):
            beat_rms.append(0.0)
        else:
            beat_rms.append(float(np.mean(rms[i0:i1])))

    drop, jump = _estimate_drop(beat_rms, beats, duration)

    # Outro estimate: one short hero tail near the end, placed on a raw beat.
    outro_span = min(3.2, max(1.8, duration * 0.12))
    outro_target = duration - outro_span
    if outro_target <= drop + 0.5:
        outro_target = drop + max(0.5, (duration - drop) * 0.5)
    outro_candidates = [b for b in beats if b > drop + 0.25]
    if outro_candidates:
        outro = min(outro_candidates, key=lambda b: (abs(b - outro_target), -b))
    else:
        outro = outro_target
    outro = min(max(outro, drop + 0.1), duration)

    return {
        "path": path,
        "duration": round(duration, 6),
        "bpm": round(float(bpm), 3),
        "beats": beats,
        "drop": round(float(drop), 6),
        "outro": round(float(outro), 6),
        "drop_energy_jump": round(float(jump), 4),
        "beat_fallback": beat_fallback,
        "beat_method": beat_method,
        "tempo_prior": round(float(tempo_prior), 2),
        "waveform": _waveform_peaks(y),
        "sr": sr,
        "hop_length": hop_length,
    }


def load_preview_audio(path: str):
    """Load an audio file as float32 frames x channels for preview playback."""
    try:
        import numpy as np
        import soundfile as sf

        data, sr = sf.read(path, dtype="float32", always_2d=True)
        return np.ascontiguousarray(data, dtype=np.float32), int(sr)
    except Exception:
        import numpy as np
        import librosa

        y, sr = librosa.load(path, sr=None, mono=False)
        arr = np.asarray(y, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        return np.ascontiguousarray(arr.T), int(sr)


class AudioPreviewPlayer:
    """Small non-blocking preview player using sounddevice.

    play() starts or resumes, pause() keeps the cursor, stop() rewinds.
    Audio output is optional: errors are reported by raising RuntimeError so
    the UI can keep working without an output device.
    """

    def __init__(self) -> None:
        self.path: Optional[str] = None
        self.data = None
        self.sr: int = 44100
        self.pos: int = 0
        self.playing: bool = False
        self.stream = None
        self._lock = threading.Lock()
        self.duration: float = 0.0
        self.output_latency: float = 0.0

    def has_audio(self) -> bool:
        return self.data is not None

    def load(self, path: str) -> None:
        self.shutdown_stream()
        with self._lock:
            self.path = None
            self.data = None
            self.pos = 0
            self.playing = False
            self.duration = 0.0
        data, sr = load_preview_audio(path)
        with self._lock:
            self.data = data
            self.sr = sr
            self.pos = 0
            self.path = path
            self.duration = float(data.shape[0]) / float(sr)

    def _callback(self, outdata, frames, time_info, status) -> None:
        with self._lock:
            if self.data is None:
                outdata.fill(0)
                return
            if not self.playing:
                outdata.fill(0)
                return
            total = self.data.shape[0]
            remaining = total - self.pos
            count = min(frames, remaining)
            if count > 0:
                outdata[:count] = self.data[self.pos:self.pos + count]
                self.pos += count
            if count < frames:
                outdata[count:].fill(0)
                self.pos = total
                self.playing = False

    def _ensure_stream(self) -> None:
        if self.stream is not None:
            return
        if self.data is None:
            raise RuntimeError("No audio is loaded.")
        try:
            import sounddevice as sd
        except Exception as exc:
            raise RuntimeError("Audio preview needs the 'sounddevice' package: %s" % exc)
        try:
            channels = int(self.data.shape[1])
            try:
                stream = sd.OutputStream(
                    samplerate=int(self.sr),
                    channels=channels,
                    dtype="float32",
                    latency="low",
                    blocksize=512,
                    callback=self._callback,
                )
            except Exception:
                stream = sd.OutputStream(
                    samplerate=int(self.sr),
                    channels=channels,
                    dtype="float32",
                    callback=self._callback,
                )
            stream.start()
            self.stream = stream
            try:
                self.output_latency = max(0.0, float(stream.latency))
            except Exception:
                self.output_latency = 0.0
        except Exception as exc:
            self.stream = None
            self.output_latency = 0.0
            raise RuntimeError("Audio preview is unavailable: %s" % exc)

    def play(self, start_time: Optional[float] = None) -> None:
        if self.data is None:
            if not self.path:
                raise RuntimeError("No audio is loaded.")
            self.load(self.path)
        with self._lock:
            total = self.data.shape[0]
            if start_time is not None:
                self.pos = int(max(0.0, min(float(start_time), self.duration)) * self.sr)
            if self.pos >= total - 1:
                self.pos = 0
        self._ensure_stream()
        with self._lock:
            self.playing = True

    def pause(self) -> None:
        with self._lock:
            self.playing = False

    def stop(self) -> None:
        with self._lock:
            self.playing = False
            self.pos = 0

    def seek(self, seconds: float) -> None:
        with self._lock:
            if self.data is None:
                return
            total = self.data.shape[0]
            self.pos = int(max(0.0, min(float(seconds), self.duration)) * self.sr)
            self.pos = min(max(self.pos, 0), max(total - 1, 0))

    def get_time(self) -> float:
        with self._lock:
            if self.data is None:
                return 0.0
            t = float(self.pos) / float(self.sr)
        # The callback position is ahead of what the speakers play by the
        # output buffer latency. Subtract it so the playhead and beat flash
        # follow the sound you hear.
        if self.stream is not None:
            t -= self.output_latency
        return max(0.0, t)

    def is_playing(self) -> bool:
        with self._lock:
            return bool(self.playing)

    def shutdown_stream(self) -> None:
        stream = self.stream
        self.stream = None
        self.output_latency = 0.0
        if stream is not None:
            try:
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def shutdown(self) -> None:
        with self._lock:
            self.playing = False
        self.shutdown_stream()
