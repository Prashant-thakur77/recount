# T-042 review and checks (the demo film)

## How the film is checked

- `python video/figures.py --check` (first step of `build.sh`): every figure on screen or spoken comes from `video/figures.json`, read from committed files and pinned to the commit each was read at.
- `make_film.py` refuses to build when a screen scene would outlast its recording, or when the appeal text or the golden households no longer match the registry.
- `tools/qa_video.py` on the output: length, streams, loudness (−14.0 LUFS, true peak −1.9 dBTP on the first full build), frozen or black stretches, voice gaps, and a contact sheet that must be written.
- The figures the film quotes match the README, the Day 15 post and the final post: 44,275 compared, 96.37% exact (91.72% first run), 531,379 monthly payments replayed, 4,203 other households, $30,526, 13,358 of 13,358 on planted bugs, 87% vs 96% against a chat model alone.
- External context figures were dropped: the USDA error-rate page refused automated fetches and the Colorado hearing figures were not found on their source's site, so the film uses only the repository's own results.

## Local Qodo review of the first two commits (8 findings)

| Finding | Outcome |
|---|---|
| action_required: on-screen counts skip the registry check | **Fixed.** Every count is read from the registry (adverse actions, disagreements, bug classes run, the appeal's issued and correct amounts); the golden file's sha256 is in the registry and `make_film.py` checks it. |
| action_required: unrelated commits make the figure check fail | **Fixed.** Each source records the commit that last changed it, and the eval results on other pull-request branches are pinned to the commits they were read at, so a merge or an advancing branch no longer changes the film. |
| action_required: the documented install stops before rendering (no lockfile) | Not valid: `video/film/package-lock.json` is committed; the review was run with lockfiles excluded. |
| action_required: caption burning stops at a missing font | **Fixed.** `build.sh` fetches the caption font when it is absent. |
| remediation: the film cannot rebuild from the repository alone | **Partly fixed.** `build.sh` now says exactly what is missing and how to make it. The narrators' reference clips are deliberately not committed (`video/refs/`), so the voice takes need two reference voices supplied by whoever rebuilds; this is stated in `video/README.md`. |
| remediation: a failed navigation can become film footage | **Fixed.** `capture.mjs` stops the shot when a page does not load or answers with an error status. |
| remediation: one pull-request shot ends mid-scene | **Fixed.** The PR #71 shot was recaptured with a longer hold, the reliability shot too, and `make_film.py` now fails the build when any capture is shorter than its scene. |
| remediation: failed contact sheets still pass QA | **Fixed.** QA fails when the contact sheet was not written. |

## Qodo PR review of cd2ea90 (PR #75, 10 open findings)

| Finding | Outcome |
|---|---|
| action_required: updated figures can leave old words spoken | **Fixed.** `video/takes_check.py` lists every line whose chosen take was not made from its current words (take names hash the spoken text); `build.sh` remakes those takes and stops if any is still stale. Tested in `tests/video/test_takes_check.py`. |
| remediation: the build needs assets the script does not make | **Fixed, one input left.** `build.sh` now makes the voice takes and records missing screen captures itself (`RECAPTURE=1` records them all). The narrators' two reference clips stay uncommitted by the owner's choice; the script stops with a clear message when they are absent. |
| remediation: font attribution table in the repository | **Fixed.** `video/LICENSES.md` removed. The fonts load from Google Fonts at render time and are not committed. |
| remediation: edited appeal prose escapes source checks | **Fixed.** The registry records the sha256 of `data/appeals/A-001.md` at its commit, and `make_film.py` refuses to build when the working file differs. |
| remediation: a failed capture can reuse old footage | **Fixed.** `capture.mjs` removes a shot's earlier recording before recording it and exits non-zero when a shot fails; `build.sh` checks each listed shot. |
| remediation: the film build fails on a fresh clone | **Fixed.** The pinned eval commits are full SHAs and `figures.py` fetches a pinned commit when it is absent. Checked in a fresh single-branch clone: `figures.json is current (41 figures)`. |
| remediation: the 720p copy bypasses quality checks | **Fixed.** `build.sh` runs `qa_video.py` on the 720p copy too (−14.1 LUFS, −1.4 dBTP, no failures). |
| remediation: a black scene still passes QA | **Fixed.** Interior black is a failure. Both current copies pass. |
| informational: QA passes a master that misses −14 LUFS | Left for the maintainer (Low). The current master measures −14.0 LUFS. |
| informational: a failed voice-take conversion goes unnoticed | Left for the maintainer (Low). `takes_check.py` now also reports a missing take file. |

## Qodo PR review of 796c777 (PR #75)

The eight findings above show as resolved. Two new ones, both fixed:

| Finding | Outcome |
|---|---|
| action_required: the new test fails the lint gate (bare `dict` under strict mypy) | **Fixed.** `dict[str, str]` in the test and `dict[str, Any]` in `takes_check.py`; `mypy` over the configured files and over `tests/video` and `video/takes_check.py` passes. |
| action_required: fresh captures stop the film build (G_pr71, S_queue, S_rel shorter than their scenes) | **Fixed.** Each shot's last hold is lengthened so its explicit holds exceed what its scene needs (duration, trim and transition) by at least 2 s, and `make_film.py` now checks the plans too, so a short plan stops before anything is recorded. Checked by shortening G_pr71 back to 7 s: the build stops with "plans 7.0 s of holds, scene catch needs 9.9 s". |

The two informational findings stay with the maintainer.

## Qodo PR review of 964d915 (PR #75, 4 new findings)

| Finding | Outcome |
|---|---|
| remediation: a video scene shows a hand-typed monthly figure (`$1` in the A-001 total line) | **Fixed.** The monthly shortfall is the registry's correct minus issued amount, and `make_film.py` refuses to build unless months × shortfall equals the registered restoration. The rendered line is unchanged (`7 months × $1 = $7.00`; `film.json` is byte-identical). |
| remediation: missing capture logs silently remove zooms | **Fixed.** `build.sh` records a list again when any shot's clip or its events log is missing. |
| remediation: rebuilds can highlight the wrong words (cached ASR reused across renders) | **Fixed.** `karaoke_burn.py` stores the sha256 of the film it transcribed with the word list and transcribes again when the film differs. |
| remediation: changing a voice can leave old takes (reference identified by its first 4 KiB) | **Fixed.** `tts_takes.py` records the whole reference file's sha256 per line and `takes_check.py` treats a take as stale when it differs. Test first (red commit `a14c5f5`): `test_a_replaced_voice_reference_makes_its_takes_stale`. The local report was backfilled with the hashes of the unchanged reference clips; no take is stale. |

Two informational findings stay with the maintainer.

## Qodo PR review of ffe713c (PR #75, 1 new finding)

| Finding | Outcome |
|---|---|
| remediation: supplied caption timings are overwritten (`--asr` without a film hash was re-transcribed and replaced) | **Fixed.** Word timings passed with `--asr` are the caller's and are used as given, as a plain list or a cache file, and never rewritten; only the default cache is tied to the film it was transcribed from. Checked by burning captions with a supplied 555-word list: 533 word events placed and the list file unchanged (same md5). |
