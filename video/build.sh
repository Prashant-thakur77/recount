#!/usr/bin/env bash
# Build the film from the repository:  bash video/build.sh   (RECAPTURE=1 records every screen again)
# Inputs it cannot make: the narrators' two reference clips, refs/girl.wav and refs/boy.wav (not committed).
set -euo pipefail
cd "$(dirname "$0")"
TTS=${TTS:-$HOME/.venvs/tts/bin/python}
FONT=work/fonts/IBMPlexSans-latin.woff2   # the caption face
[ -f "$FONT" ] || { mkdir -p work/fonts && curl -fsS -o "$FONT" "https://fonts.gstatic.com/s/ibmplexsans/v23/zYXxKVElMYYaJe8bpLHnCwDKhdTEG46kmUZQCX598fQbGYTYAA.woff2"; }
python3 figures.py --check
python3 narration.py
# voice takes: make every line whose take is missing or was spoken from older words, then require none stale
for r in refs/girl.wav refs/boy.wav; do [ -f "$r" ] || { echo "missing $r: put the narrators' reference clips in video/refs/" >&2; exit 2; }; done
mkdir -p work/voice/takes
STALE=$(python3 takes_check.py narration.json work/voice/takes)
[ -z "$STALE" ] || $TTS tools/tts_takes.py narration.json --only "$STALE" --seeds 3 --out work/voice/takes | tail -3
STALE=$(python3 takes_check.py narration.json work/voice/takes)
[ -z "$STALE" ] || { echo "voice takes still stale: $STALE" >&2; exit 1; }
# screen captures: record a list again when any shot's clip or events log is missing (capture.mjs exits non-zero on a failed shot)
for list in shots_site.json shots_gh.json; do
  missing=$(python3 -c "import json,os,sys; c=json.load(open(sys.argv[1])); print(' '.join(s['id'] for s in c['shots'] if not all(os.path.exists(os.path.join(c.get('out','captures'), s['id'] + x)) for x in ('.mp4', '.events.json'))))" "$list")
  if [ -n "${RECAPTURE:-}" ] || [ -n "$missing" ]; then node capture.mjs "$list"; fi
done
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
python3 describe.py   # out/DESCRIPTION.md: upload title, description and chapters
$TTS tools/qa_video.py out/recount.mp4 --scenes film/film.json --sheet out/qa --vo narration/vo_full.wav | tail -8
$TTS tools/qa_video.py out/recount-720p.mp4 --scenes film/film.json --sheet out/qa720 --vo narration/vo_full.wav | tail -8
echo BUILD_DONE
