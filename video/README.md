# The demo film

The film is built from code and data, so a changed line or a new screen is a rerun, not a re-edit.

| Step | File | What it does |
|---|---|---|
| Figures | `figures.py` → `figures.json` | Every number the film shows or says, read from a committed file (`evals/results/*.json`, `evidence/runs/*/lookback.json`, `evals/NEGATIVE_RESULTS.md`, `lookback/restoration.json`) and pinned to the commit it was read at. `python video/figures.py --check` fails when the registry is stale. |
| Narration | `narration.py` → `narration.json` | Every line, its voice, its scene. Figures come from the registry and are spelled out for the voice by code. |
| Screens | `capture.mjs`, `shots_site.json`, `shots_gh.json` | Scripted captures of the live site and of the repository's real issues, CI runs and pull requests (with Qodo's reviews). |
| Picture | `make_film.py` → `film/film.json`, `film/` (Remotion) | The whole film as data; the decision text, the appeal ledger, the golden households and the captures are read from the repository. |
| Sound | `music.py`, `sfx.py` | The score and the effects, composed and synthesised in numpy. No samples. |
| Build | `build.sh` | Voice takes, captures, voice timeline, render, mix (−14 LUFS), burned captions, a 720p copy and the QA report on both copies. |

Run once:

```bash
cd video && npm install && (cd film && npm ci)
# the narrators' reference clips (refs/girl.wav, refs/boy.wav) are not committed; supply your own two voices
bash build.sh        # takes, captures, film: out/recount.mp4, out/recount-720p.mp4, out/recount.srt
```

`build.sh` makes every voice take whose words changed (`takes_check.py`) and records any missing screen capture
(`RECAPTURE=1` records them all again). Pinned eval results on other branches are fetched by commit when absent.

Labels on screen say what each picture is: the live site, a constructed appeal, a preview on simulated history, an illustration.
