#!/usr/bin/env python3
"""beats.py <audio-or-video> [--start S] — tempo, beat grid and the strongest hits, as JSON.
numpy only: spectral-flux onsets, autocorrelation tempo, best-phase grid."""
import json, subprocess, sys
import numpy as np

SR, HOP, WIN = 22050, 512, 1024

def main():
    src = sys.argv[1]
    start = float(sys.argv[sys.argv.index("--start") + 1]) if "--start" in sys.argv else 0.0
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-i", src, "-vn", "-ac", "1",
                          "-ar", str(SR), "-f", "s16le", "-"], capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    n = 1 + (len(x) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * np.hanning(WIN), axis=1))
    flux = np.maximum(np.diff(np.log1p(mag), axis=0), 0).sum(axis=1)
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    fps = SR / HOP
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 70)          # 70-180 bpm
    lag = lo + int(np.argmax(ac[lo:hi]))
    best = max(range(lag), key=lambda p: flux[p::lag].sum())
    beats = [round(start + i / fps, 3) for i in range(best, len(flux), lag)]
    peaks = [i for i in range(1, len(flux) - 1) if flux[i] > flux[i - 1] and flux[i] >= flux[i + 1]]
    top = sorted(peaks, key=lambda i: -flux[i])[:12]
    json.dump({"bpm": round(60 * fps / lag, 1), "beat_s": round(lag / fps, 3), "beats": beats,
               "hits": sorted(round(start + i / fps, 3) for i in top)}, sys.stdout)
    print()

if __name__ == "__main__":
    main()
