#!/usr/bin/env python3
"""Burn word-highlight (karaoke) captions into the finished film. Always used (references/owner-defaults.md §6).

  python karaoke_burn.py --film video/out/film.mp4 --cues video/out/film.srt --out video/out/film-final.mp4 \
      --font-file video/film/public/fonts/Inter.woff2 [--weight 800] [--accent FFB21A] [--size 62] \
      [--zones zones.json] [--asr asr_words.json] [--fix "wrong=>right" ...] [--ass-only]

What it does, and why it beats a plain \\k karaoke file:
- Word times: faster-whisper on the film's own audio (or --asr, a cached [{word,start,end}] list). Each cue of the
  .srt is aligned only against the words heard inside that cue's window, so one misheard word can never shift the
  rest of the film. Spelling always comes from the cue text (product names, numbers, "$0.0837").
- Phrases of 2-7 words (<= 34 chars), all visible; the active word in the accent colour with a ~108% pop
  (100 -> 112 -> 108 over 150 ms); spoken and upcoming words white. Phrase fades in 90 ms, out 120 ms.
- Look: a heavy weight of the film's own font (a variable font is instanced at --weight with fontTools), white,
  thick near-opaque dark stroke, soft shadow, slight letter spacing, \\blur0.6 edges. No box.
- Placement zones (--zones): JSON list of {"from": s, "to": s, "place": "left"|"right"|"edge"|"top"} to move the band
  clear of a face box (left/right), plates near the bottom (edge = smaller, at the frame edge) or busy lower thirds.
- Encode: x264 CRF 15 (>= master quality), audio stream copied, and a frame-count check against the master.

Customise per film: font, weight, accent, size, zones. Always preview full-size crops over the darkest and the
lightest scene before the full encode (--ass-only writes the .ass and stops; burn a few frames with
ffmpeg -ss T -copyts -i film.mp4 -vf "subtitles=x.ass:fontsdir=DIR" -frames:v 1 crop.png).
Needs: ffmpeg with libass; faster-whisper (the GPU/TTS venv) unless --asr; fontTools + brotli for .woff2/variable.
"""
import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile


def norm(w):
    return re.sub(r"[^a-z0-9%]", "", w.lower())


def secs(ts):
    h, m, rest = ts.replace(",", ".").split(":")
    return int(h) * 3600 + int(m) * 60 + float(rest)


def ass_time(t):
    cs = max(0, int(round(t * 100)))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def read_srt(path, fixes):
    cues = []
    for block in re.split(r"\n\s*\n", open(path, encoding="utf-8").read().strip()):
        lines = block.strip().splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        a, z = [x.strip() for x in lines[1].split("-->")]
        text = " ".join(l.strip() for l in lines[2:])
        for old, new in fixes:
            text = text.replace(old, new)
        cues.append((secs(a), secs(z), text))
    return cues


def transcribe(film):
    from faster_whisper import WhisperModel

    with tempfile.TemporaryDirectory() as d:
        wav = os.path.join(d, "vo.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", film, "-ac", "1", "-ar", "16000", wav], check=True)
        try:
            import torch

            dev = "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            dev = "cpu"
        m = WhisperModel("small.en", device=dev, compute_type="float16" if dev == "cuda" else "int8")
        segs, _ = m.transcribe(wav, language="en", word_timestamps=True, beam_size=5)
        return [{"word": w.word.strip(), "start": w.start, "end": w.end} for s in segs for w in s.words]


def align_cue(words, asr, a, z):
    pool = [w for w in asr if a - 0.25 <= (w["start"] + w["end"]) / 2 <= z + 0.25]
    out = [None] * len(words)
    if pool:
        sm = difflib.SequenceMatcher(None, [norm(w) for w in words], [norm(w["word"]) for w in pool], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    out[i1 + k] = (pool[j1 + k]["start"], pool[j1 + k]["end"])
            elif tag == "replace" and j2 > j1:
                s, e = pool[j1]["start"], pool[j2 - 1]["end"]
                for k in range(i2 - i1):
                    out[i1 + k] = (s + (e - s) * k / (i2 - i1), s + (e - s) * (k + 1) / (i2 - i1))
    i = 0
    while i < len(out):  # words never heard: share the gap between known neighbours
        if out[i] is not None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is None:
            j += 1
        left = out[i - 1][1] if i else a
        right = out[j][0] if j < len(out) else z
        right = right if right > left else left + 0.25 * (j - i)
        step = (right - left) / (j - i)
        for k in range(i, j):
            out[k] = (left + step * (k - i), left + step * (k - i + 1))
        i = j
    fixed, last = [], a
    for s, e in out:
        s = min(max(s, last, a - 0.05), z)
        fixed.append((s, max(e, s + 0.08)))
        last = s + 0.01
    return fixed


def phrases(words, max_words=7, max_chars=34):
    res, cur = [], []
    for i, w in enumerate(words):
        cur.append(i)
        if len(cur) >= max_words or len(" ".join(words[k] for k in cur)) >= max_chars or re.search(r"[.?!:;,]$", w):
            res.append(cur)
            cur = []
    if cur:
        if res and len(cur) == 1 and len(" ".join(words[k] for k in res[-1] + cur)) <= max_chars + 6:
            res[-1].extend(cur)
        else:
            res.append(cur)
    return res


def font_dir(font_file, weight, family):
    """A TTF the subtitle renderer can use, instanced at `weight` if the font is variable."""
    d = tempfile.mkdtemp(prefix="capfont-")
    if font_file.lower().endswith((".ttf", ".otf")) and weight is None:
        import shutil

        shutil.copy(font_file, d)
        return d, None
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer

    f = TTFont(font_file)
    if "fvar" in f:
        f = instancer.instantiateVariableFont(f, {"wght": weight or 800})
    f.flavor = None
    for rec in f["name"].names:
        if rec.nameID in (1, 4, 16):
            rec.string = family
        elif rec.nameID in (2, 17):
            rec.string = "Regular"
        elif rec.nameID == 6:
            rec.string = family.replace(" ", "")
    f["OS/2"].usWeightClass = 400
    f.save(os.path.join(d, "captions.ttf"))
    return d, family


def build_ass(cues, asr, family, accent_hex, size, zones):
    a = accent_hex.lstrip("#").upper()
    accent = f"&H00{a[4:6]}{a[2:4]}{a[0:2]}&"
    st = lambda name, fs, outline, shadow, align, ml, mr, mv, sp: (  # noqa: E731
        f"Style: {name},{family},{fs},&H00FFFFFF,&H00FFFFFF,&H0A000000,&H78000000,0,0,0,0,100,100,{sp},0,1,"
        f"{outline},{shadow},{align},{ml},{mr},{mv},1"
    )
    o = round(size * 0.074, 1)
    head = "\n".join([
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 2",
        "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        st("Cap", size, o, 2.5, 2, 160, 160, 40, 2),
        st("left", size, o, 2.5, 2, 80, 560, 40, 2),
        st("right", size, o, 2.5, 2, 560, 80, 40, 2),
        st("edge", round(size * 0.78), round(o * 0.8, 1), 1.5, 2, 160, 160, 0, 1.5),
        st("top", size, o, 2.5, 8, 160, 160, 60, 2),
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", "",
    ])
    spans = []
    for a0, z0, text in cues:
        words = text.split()
        times = align_cue(words, asr, a0, z0)
        for idx in phrases(words):
            spans.append((times[idx[0]][0], times[idx[-1]][1], [words[k] for k in idx], [times[k] for k in idx]))
    ev = []
    esc = lambda w: w.replace("{", "(").replace("}", ")").replace("\\", "/")  # noqa: E731
    for n, (start, end, words, times) in enumerate(spans):
        nxt = spans[n + 1][0] if n + 1 < len(spans) else end + 1
        end = min(end + 0.25, nxt - 0.02)
        mid = (start + end) / 2
        style = next((z["place"] for z in zones if z["from"] <= mid <= z["to"]), "Cap")
        for i, (ws, _) in enumerate(times):
            s = start if i == 0 else ws
            e = times[i + 1][0] if i + 1 < len(times) else end
            if e - s < 0.02:
                continue
            pop = r"\fscx100\fscy100\t(0,70,\fscx112\fscy112)\t(70,150,\fscx108\fscy108)"
            body = " ".join(
                f"{{\\c{accent}{pop}}}{esc(w)}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}" if j == i else esc(w)
                for j, w in enumerate(words)
            )
            lead = r"{\blur0.6\fad(90,0)}" if i == 0 else r"{\blur0.6}"
            tail = r"{\fad(0,120)}" if i == len(times) - 1 else ""
            ev.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},{style},,0,0,0,,{lead}{tail}{body}")
    return head + "\n".join(ev) + "\n", len(spans), len(ev)


def frames(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return int(r.stdout.strip())


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--film", required=True)
    p.add_argument("--cues", required=True, help=".srt whose cue text is the script's spelling")
    p.add_argument("--out", required=True)
    p.add_argument("--font-file", required=True)
    p.add_argument("--weight", type=int, default=800)
    p.add_argument("--family", default="Film Captions")
    p.add_argument("--accent", default="FFB21A")
    p.add_argument("--size", type=int, default=62)
    p.add_argument("--zones", help="JSON file of placement zones")
    p.add_argument("--asr", help="cached word list JSON; transcribed and written next to --out if missing")
    p.add_argument("--fix", action="append", default=[], help='"wrong=>right" text fix in cue text')
    p.add_argument("--crf", type=int, default=15)
    p.add_argument("--ass-only", action="store_true")
    a = p.parse_args()
    fixes = [tuple(f.split("=>", 1)) for f in a.fix]
    cues = read_srt(a.cues, fixes)
    asr_path = a.asr or os.path.splitext(a.out)[0] + ".asr.json"
    # word timings passed with --asr are the caller's and used as given (a plain list or a cache
    # file); the default cache names the film it came from and is redone for a different render
    film_sha = hashlib.sha256(open(a.film, "rb").read()).hexdigest()
    cached = json.load(open(asr_path)) if os.path.exists(asr_path) else None
    if a.asr and cached is not None:
        asr = cached["words"] if isinstance(cached, dict) else cached
    elif isinstance(cached, dict) and cached.get("film_sha256") == film_sha:
        asr = cached["words"]
    else:
        asr = transcribe(a.film)
        json.dump({"film_sha256": film_sha, "words": asr}, open(asr_path, "w"))
    zones = json.load(open(a.zones)) if a.zones else []
    fdir, family = font_dir(a.font_file, a.weight, a.family)
    ass, n_ph, n_ev = build_ass(cues, asr, family or a.family, a.accent, a.size, zones)
    ass_path = os.path.splitext(a.out)[0] + ".ass"
    open(ass_path, "w", encoding="utf-8").write(ass)
    print(f"{len(cues)} cues -> {n_ph} phrases, {n_ev} word events -> {ass_path} (fonts in {fdir})")
    if a.ass_only:
        return
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.film, "-vf", f"subtitles={ass_path}:fontsdir={fdir}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart", a.out], check=True)
    f0, f1 = frames(a.film), frames(a.out)
    print(f"frames: master {f0}, captioned {f1}" + ("" if f0 == f1 else "  <-- MISMATCH"))
    sys.exit(0 if f0 == f1 else 1)


if __name__ == "__main__":
    main()
