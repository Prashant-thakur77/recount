#!/usr/bin/env python3
"""The film's score, composed and synthesised here in numpy: no samples, nothing licensed.

One theme at 88 bpm. A felt piano plays a four-note figure that rises and comes back down, like money that comes
back. Under it a quiet tick on every beat: a ledger, one entry at a time.
  night    A minor, piano sparse and far, a low pad, the tick alone (the decision)
  steady   bass enters, still minor (the calculator, the cost of doing nothing)
  turn     the figure resolves to C major on "Recount turns..."; pad opens
  factory  steady, major, the tick forward (ticket, test, review, guard)
  lifted   the figure doubled an octave up (who else, the proofs)
  recap    the figure in double time (what makes it different)
  close    one held C major chord under the end card
Scene starts are read from film/film.json, so the arc follows the cut.

    python3 video/music.py [--out PATH]
"""

from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import numpy as np

SR = 48000
HERE = Path(__file__).resolve().parent
OUT = (
    Path(sys.argv[sys.argv.index("--out") + 1])
    if "--out" in sys.argv
    else HERE / "work" / "audio" / "music.wav"
)
BPM = 88
BEAT = 60 / BPM
BAR = 4 * BEAT
rng = np.random.default_rng(1129)

film = json.loads((HERE / "film" / "film.json").read_text())
START, t0 = {}, 0.0
for s in film["scenes"]:
    START[s["id"]] = t0
    t0 += s["duration"]
TOTAL = t0
END_AT = START["end"] + 0.4
TURN_AT = START["turn"] + 0.35

# bar grid: a downbeat lands exactly on the turn
OFFSET = TURN_AT % BAR
NBARS = int((TOTAL - OFFSET) / BAR) + 2


def midi(n: float) -> float:
    return 440.0 * 2 ** ((n - 69) / 12)


def env(n: int, a: float, r: float) -> np.ndarray:
    e = np.ones(n)
    na, nr = min(n, int(a * SR)), min(n, int(r * SR))
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def piano(note: int, dur: float, vel: float) -> np.ndarray:
    """Felt piano: a few inharmonic partials, a soft attack, the upper partials dying fast."""
    f, n = midi(note), int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for h, a in ((1, 1.0), (2, 0.42), (3, 0.18), (4, 0.09), (5, 0.05)):
        fh = f * h * (1 + 0.0004 * h * h)
        y += a * np.sin(2 * np.pi * fh * t) * np.exp(-t * (1.2 + 1.9 * h + f / 700))
    thud = rng.standard_normal(n) * np.exp(-t * 90) * 0.04
    return (y + thud) * vel * env(n, 0.006, 0.12)


def bass(note: int, dur: float, vel: float) -> np.ndarray:
    f, n = midi(note), int(dur * SR)
    t = np.arange(n) / SR
    y = np.sin(2 * np.pi * f * t) + 0.2 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t * 3)
    return y * vel * env(n, 0.02, 0.2) * np.exp(-t * 0.7)


def pad(notes: list[int], dur: float, bright: float, vel: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for note in notes:
        for det in (-0.06, 0.0, 0.05):
            f = midi(note + det)
            ph = rng.uniform(0, 2 * np.pi)
            for h in range(1, 6):
                y += np.sin(2 * np.pi * f * h * t + ph * h) * (bright ** (h - 1)) / h
    y /= max(1, len(notes) * 3)
    return y * vel * env(n, min(1.4, dur * 0.4), min(1.4, dur * 0.4))


def clock(vel: float, hi: bool) -> np.ndarray:
    """The window's clock: a short wooden tick, tock a little lower."""
    n = int(0.05 * SR)
    t = np.arange(n) / SR
    f = 2600 if hi else 2000
    return (
        np.sin(2 * np.pi * f * t) * np.exp(-t * 140) * vel
        + rng.standard_normal(n) * np.exp(-t * 400) * vel * 0.25
    )


def level(t: float) -> int:
    """0 night, 1 steady, 2 lifted, 3 recap run."""
    if t < START["calc"] - 0.01 or START["end"] <= t:
        return 0
    if t >= START["diff"] - 0.01:
        return 3
    if t < TURN_AT - 0.05:
        return 1
    if START["who"] <= t < START["hood"]:
        return 2
    return 1


# night: i  VI  iv  V in A minor; after the turn: I  vi  IV  V in C major
MINOR = [(45, [60, 64, 69]), (41, [60, 65, 69]), (38, [62, 65, 69]), (40, [59, 64, 68])]
MAJOR = [(36, [60, 64, 67]), (45, [60, 64, 69]), (41, [60, 65, 69]), (43, [59, 62, 67])]
FIGURE = [0, 1, 2, 1]

L = np.zeros(int((TOTAL + 4) * SR))
R = np.zeros_like(L)


def put(y: np.ndarray, at: float, gain: float, pan: float = 0.0) -> None:
    a = int(max(0, at) * SR)
    y = y[: max(0, len(L) - a)]
    L[a : a + len(y)] += y * gain * (1 - max(0, pan))
    R[a : a + len(y)] += y * gain * (1 + min(0, pan))


for b in range(-(int(OFFSET / BAR) + 1), NBARS):
    bt = OFFSET + b * BAR
    if bt < -0.01 or bt >= END_AT - 0.05:
        continue
    lv = level(bt + 0.02)
    major = TURN_AT - 0.05 <= bt < START["end"]
    root, tones = (MAJOR if major else MINOR)[b % 4]
    # the clock: every beat once the scale is set, every other beat in the night
    for k in range(4):
        tt = bt + k * BEAT
        if lv == 0 and k % 2:
            continue
        put(clock(1.0, k % 2 == 0), tt, 0.05 if lv <= 0 else 0.07, pan=0.35 if k % 2 else -0.35)
    bright = {-1: 0.28, 0: 0.3, 1: 0.42, 2: 0.55, 3: 0.6}[lv]
    put(
        pad(tones if lv != 0 else tones[:2], BAR * 1.25, bright, 1.0),
        bt,
        0.07 if lv <= 0 else 0.09 if lv == 1 else 0.12,
    )
    if lv == -1:
        continue
    if lv == 0:
        # one far piano note per bar, the figure's first tone
        put(piano(tones[0] + 12, BAR, 0.6), bt + BEAT * (b % 2), 0.16, pan=-0.2)
        continue
    put(bass(root - 12 if root > 40 else root, BEAT * 1.6, 1.0), bt, 0.28)
    put(bass(root - 12 if root > 40 else root, BEAT * 0.9, 0.7), bt + BEAT * 2.5, 0.18)
    steps = 16 if lv == 3 else 8
    for j in range(steps):
        tone = tones[FIGURE[j % 4] % len(tones)] + (12 if (lv >= 2 and j >= steps // 2) else 0)
        vel = 0.9 if j % 4 == 0 else 0.65
        put(
            piano(tone + 12, BEAT * (1.0 if lv == 3 else 1.8), vel),
            bt + j * BAR / steps,
            0.2,
            pan=0.22 if j % 2 else -0.22,
        )

# the turn: a soft swell into "Recount turns...", then the downbeat in C major
n = int(2.6 * SR)
sw = pad([60, 64, 67, 72], 2.6, 0.55, 1.0) * (np.arange(n) / SR / 2.6) ** 2
put(sw, TURN_AT - 2.6, 0.12)
# the end card: one held C major chord, struck twice, the last higher
for j, nn in enumerate([48, 55, 60, 64, 67, 72]):
    put(piano(nn + 12, 6.0, 0.95), END_AT + j * 0.014, 0.22, pan=(j - 2.5) * 0.12)
put(pad([60, 64, 67, 72], max(1.0, TOTAL - END_AT), 0.55, 1.0), END_AT, 0.14)
put(bass(36, 4.0, 1.0), END_AT, 0.3)
if END_AT + 2 * BAR < TOTAL - 0.5:
    for j, nn in enumerate([60, 64, 67, 72, 76]):
        put(piano(nn + 12, 4.0, 0.85), END_AT + 2 * BAR + j * 0.012, 0.18, pan=(j - 2) * 0.14)

mix = np.stack([L, R], axis=1)[: int((TOTAL + 0.3) * SR)]
gain = np.ones(len(mix))
r0, e0 = int(START["diff"] * SR), int(END_AT * SR)
gain[r0 : int(START["end"] * SR)] = np.linspace(1.0, 1.3, int(START["end"] * SR) - r0)
gain[e0:] = 2.0
mix *= gain[:, None]
k = np.array([0.25, 0.5, 0.25])
for c in range(2):
    mix[:, c] = np.convolve(mix[:, c], k, mode="same")
fi, fo = int(1.5 * SR), int(1.2 * SR)
mix[:fi] *= np.linspace(0, 1, fi)[:, None]
mix[-fo:] *= np.linspace(1, 0, fo)[:, None] ** 1.5
mix *= 0.5 / max(1e-9, np.abs(mix).max())
OUT.parent.mkdir(parents=True, exist_ok=True)
with wave.open(str(OUT), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
print(f"wrote {OUT} ({len(mix) / SR:.2f} s, {BPM} bpm, downbeat on the turn at {TURN_AT:.2f} s)")
