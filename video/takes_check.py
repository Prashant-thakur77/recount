"""List the narration lines whose chosen voice take was not made from the line's current words.

    python video/takes_check.py narration.json work/voice/takes [--seeds 10]

tools/tts_takes.py names every take after a hash of the spoken text, the seed, the delivery settings and the
voice reference, and records the chosen take per line in report.json. A line is stale when its chosen take's
name matches none of the hashes its current text could produce, when the report's hash of the whole voice
reference differs from the current file, or when the take is missing. Prints the stale
line ids, comma-separated (empty when every take is current).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def stale(lines: list[dict[str, Any]], takes: Path, seeds: int = 10) -> list[str]:
    report_path = takes / "report.json"
    report = json.loads(report_path.read_text("utf-8")) if report_path.exists() else {}
    out = []
    for ln in lines:
        spoken = ln.get("spoken", ln["caption"])
        ex, cfg, temp = ln.get("exaggeration", 0.6), ln.get("cfg", 0.4), ln.get("temperature", 0.7)
        ref = ln.get("ref")
        sig = Path(ref).read_bytes()[:4096].hex() if ref else "builtin"
        names = {
            f"{ln['id']}_"
            + hashlib.sha1(
                json.dumps([spoken, seed, ex, cfg, temp, False, sig]).encode()
            ).hexdigest()[:16]
            + ".wav"
            for seed in range(seeds)
        }
        entry = report.get(ln["id"], {})
        chosen = entry.get("take", "")
        # take names hash only the reference's first 4 KiB; the report records the whole file's hash
        whole = hashlib.sha256(Path(ref).read_bytes()).hexdigest() if ref else "builtin"
        if (
            Path(chosen).name not in names
            or entry.get("ref_sha256") != whole
            or not (takes / f"{ln['id']}.wav").exists()
        ):
            out.append(ln["id"])
    return out


def main() -> int:
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    seeds = int(sys.argv[sys.argv.index("--seeds") + 1]) if "--seeds" in sys.argv else 10
    lines = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    print(",".join(stale(lines, Path(sys.argv[2]), seeds)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
