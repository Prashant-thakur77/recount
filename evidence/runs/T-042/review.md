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
| action_required: caption burning stops at a missing font | **Fixed.** `build.sh` fetches IBM Plex Sans (SIL OFL 1.1) when it is absent. |
| remediation: the film cannot rebuild from the repository alone | **Partly fixed.** `build.sh` now says exactly what is missing and how to make it. The narrators' reference clips are deliberately not committed (`video/refs/`), so the voice takes need two reference voices supplied by whoever rebuilds; this is stated in `video/README.md`. |
| remediation: a failed navigation can become film footage | **Fixed.** `capture.mjs` stops the shot when a page does not load or answers with an error status. |
| remediation: one pull-request shot ends mid-scene | **Fixed.** The PR #71 shot was recaptured with a longer hold, the reliability shot too, and `make_film.py` now fails the build when any capture is shorter than its scene. |
| remediation: failed contact sheets still pass QA | **Fixed.** QA fails when the contact sheet was not written. |
