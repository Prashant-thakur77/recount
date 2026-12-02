#!/usr/bin/env bash
# Rebuild the film from the voice takes onward:  bash video/build.sh
# Takes are made once by:  ~/.venvs/tts/bin/python video/tools/tts_takes.py video/narration.json --seeds 3 --out video/work/voice/takes
set -euo pipefail
cd "$(dirname "$0")"
TTS=${TTS:-$HOME/.venvs/tts/bin/python}
# What the build needs that is not in the repository, with how to make each (README.md):
[ -d work/voice/takes ] || { echo "no voice takes: run tools/tts_takes.py (needs refs/girl.wav and refs/boy.wav, the narrators' reference clips, which are not committed)" >&2; exit 2; }
ls captures/*.mp4 >/dev/null 2>&1 || { echo "no captures: run node capture.mjs shots_site.json && node capture.mjs shots_gh.json" >&2; exit 2; }
FONT=work/fonts/IBMPlexSans-latin.woff2   # IBM Plex Sans (SIL OFL 1.1), the caption face
[ -f "$FONT" ] || { mkdir -p work/fonts && curl -fsS -o "$FONT" "https://fonts.gstatic.com/s/ibmplexsans/v23/zYXxKVElMYYaJe8bpLHnCwDKhdTEG46kmUZQCX598fQbGYTYAA.woff2"; }
python3 figures.py --check
python3 narration.py
python3 make_film.py --meta
VO_TEMPO=1.08 VO_GAP_SCALE=0.85 $TTS tools/vo_timeline.py narration.json work/voice/takes --film work/film_meta.json --out narration | tail -1
python3 make_film.py
python3 music.py
python3 sfx.py | tail -1
python3 - <<PY
import json
f = json.load(open("film/film.json")); m = json.load(open("mix.json"))
D = round(sum(s["duration"] for s in f["scenes"]), 3)
m["duration"] = D; m["music"][0]["end"] = D
json.dump(m, open("mix.json", "w"), indent=1)
PY
mkdir -p out work/tmp
( cd film && rm -f out/film.tmp.mp4 && TMPDIR="$PWD/../work/tmp" npx remotion render src/index.ts Film out/film.tmp.mp4 --codec=h264 --crf=16 --concurrency=4 \
    --pixel-format=yuv420p --color-space=bt709 --muted --log=error && mv out/film.tmp.mp4 out/film.mp4 )
$TTS tools/mix.py mix.json --mux film/out/film.mp4 work/premaster.mp4 | tail -1
$TTS tools/captions.py narration/vo_full.wav narration/script.txt --out narration/captions 2>&1 | tail -1
$TTS tools/karaoke_burn.py --film work/premaster.mp4 --cues narration/captions/film.srt --out out/recount.mp4 \
    --font-file work/fonts/IBMPlexSans-latin.woff2 --weight 700 --accent E0A526 --size 58 --zones zones.json | tail -2
ffmpeg -y -loglevel error -i out/recount.mp4 -vf scale=-2:720 -c:v libx264 -preset slow -crf 26 -c:a aac -b:a 128k -movflags +faststart out/recount-720p.mp4
cp narration/captions/film.srt out/recount.srt
$TTS tools/qa_video.py out/recount.mp4 --scenes film/film.json --sheet out/qa --vo narration/vo_full.wav | tail -8
echo BUILD_DONE
