"""Writes work/audio/sfx_cues.json from film/film.json, then the effects track (tools/sfx_synth.py).

One sound per meaningful event, read from the film data so it lands on the frame: a soft paper feed on every
scene change (the signature transition), a stamp hit on "APPEAL WON" and "REFUSED", a riser into the lookback,
a tick on each checklist line, a chime on the end card. Every level sits 8-14 dB under the voice.

    python3 video/sfx.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
film = json.loads((HERE / "film" / "film.json").read_text("utf-8"))
AUDIO = HERE / "work" / "audio"
AUDIO.mkdir(parents=True, exist_ok=True)

cues: list[dict[str, Any]] = []
t = 0.0
for i, s in enumerate(film["scenes"]):
    if i > 0:
        cues.append({"t": round(t + 0.25, 3), "sfx": "whoosh", "db": -20})
    if s["type"] == "decision":
        cues.append({"t": round(t + s["stampAt"], 3), "sfx": "hit", "db": -11})
    if s["type"] == "ledger":
        for k in range(len(s["entries"])):
            cues.append({"t": round(t + (8 + k * 13) / 30, 3), "sfx": "tick", "db": -22})
        cues.append({"t": round(t + s["stampAt"], 3), "sfx": "hit", "db": -11})
    if s.get("riserInto"):
        cues.append({"t": round(t + s["litAt"], 3), "sfx": "riser", "db": -16, "align": "end"})
    if s["type"] == "dots" and s["mode"] == "ripple":
        cues.append({"t": round(t + s["litAt"] + 0.1, 3), "sfx": "shimmer", "db": -18})
    if s["type"] == "checklist":
        for it in s["items"]:
            cues.append({"t": round(t + it["at"] + 0.15, 3), "sfx": "click", "db": -16})
    if s["type"] == "proof":
        cues.append({"t": round(t + 1.6, 3), "sfx": "ping", "db": -18})
    if s["type"] == "endcard":
        cues.append({"t": round(t + 0.7, 3), "sfx": "chime", "db": -14})
    t += s["duration"]

out = AUDIO / "sfx_cues.json"
out.write_text(
    json.dumps({"duration": round(t, 3), "dir": str(AUDIO / "sfx"), "cues": cues}, indent=1) + "\n",
    "utf-8",
)
tools = HERE / "tools" / "sfx_synth.py"
subprocess.run(
    [sys.executable, str(tools), "kit", str(AUDIO / "sfx")], check=True, capture_output=True
)
subprocess.run(
    [sys.executable, str(tools), "track", str(out), str(AUDIO / "sfx_track.wav")],
    check=True,
    cwd=AUDIO,
)
print(f"{len(cues)} cues -> {AUDIO / 'sfx_track.wav'}")
