"""Watch USDA's SNAP cost-of-living adjustment (COLA) page and open a `cola` ticket for a new memo.

    python -m tools.cola_watch --repo OWNER/REPO              # fetch the page, open tickets
    python -m tools.cola_watch --dry-run                      # print the tickets it would open
    python -m tools.cola_watch --dry-run --fixture page.html --memo fna.snap-cola2028.pdf

The job reads the COLA page, finds every memo link that names a fiscal year, and compares each
memo with the `sources` recorded in `engine/params/fy*.json`:

- **new:** no parameter file for that fiscal year, and the year is not older than the newest
  parameter file (older years are history Recount does not model, so they are listed as
  skipped; `--since YEAR` moves that floor when the maintainer wants an older year);
- **changed:** the year's parameter file cites a COLA memo, and this memo's SHA-256 differs;
- **known:** the SHA-256 matches a recorded memo, or the year's parameters cite another source
  (FY2024 comes from the QC technical documentation, not a COLA memo).

A new or changed memo opens one issue labelled `cola`, the label the `cola` issue form applies.
It does not add `ready-for-agent`: the maintainer releases backlog tickets to the factory one at
a time (SPEC section 10). The body ends with a marker holding the fiscal year and the memo's
SHA-256; an open issue that already carries the marker suppresses a second one. The job never
edits `engine/params/` and never opens a pull request.

Any failure to fetch or read the page or a memo (an HTTP error, a block page, a page with no memo
links, a memo that is not a PDF) exits non-zero with the reason, so a scheduled run never passes
without having checked. Requests send a plain `recount-cola-watch` User-Agent and are not retried
in other forms when refused.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from html.parser import HTMLParser
from http.client import HTTPMessage
from pathlib import Path, PurePosixPath
from typing import IO, Literal, Protocol
from urllib.parse import unquote, urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
PARAMS_DIR = ROOT / "engine" / "params"
PAGE_URL = "https://www.fns.usda.gov/snap/allotment/cola"
USER_AGENT = "recount-cola-watch"
LABEL = "cola"
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_MEMO_BYTES = 25 * 1024 * 1024
TIMEOUT_SECONDS = 60

Status = Literal["new", "changed", "known", "skipped"]


class WatchError(RuntimeError):
    """The page or a memo could not be fetched or read. The job must fail, never pass."""


# --------------------------------------------------------------------------------------------
# Finding memo links on the page


@dataclass(frozen=True)
class MemoLink:
    fiscal_year: int
    url: str
    text: str


class _Anchors(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._close()
            self._href = dict(attrs).get("href") or None
            self._text = []

    def handle_data(self, data: str) -> None:
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._close()

    def close(self) -> None:
        super().close()
        self._close()

    def _close(self) -> None:
        if self._href is not None:
            self.anchors.append((self._href, " ".join("".join(self._text).split())))
        self._href = None
        self._text = []


def anchors(html: str) -> list[tuple[str, str]]:
    parser = _Anchors()
    parser.feed(html)
    parser.close()
    return parser.anchors


# "fna.snap-cola2027.pdf", "snap-cola-fy2028.pdf", "cola_fy28.pdf": the fiscal year in the name.
_NAME_YEAR = re.compile(r"cola[-_ ]?(?:fy[-_ ]?)?(\d{4}|\d{2})(?!\d)", re.IGNORECASE)
# "Fiscal Year 2028 Cost-of-Living Adjustments", "FY 2028 COLA": the fiscal year in the text.
_TEXT_YEAR = re.compile(r"\b(?:fiscal year|fy)\s*(\d{4})\b", re.IGNORECASE)
_TEXT_COLA = re.compile(r"cost[- ]of[- ]living|\bcola\b", re.IGNORECASE)


def _year(token: str) -> int:
    return int(token) if len(token) == 4 else 2000 + int(token)


def memo_year(url: str, text: str) -> int | None:
    """The fiscal year a memo link names, from its file name or its link text."""
    name = unquote(PurePosixPath(urlsplit(url).path).name)
    if not name.lower().endswith(".pdf"):
        return None
    found = _NAME_YEAR.search(name)
    if found:
        return _year(found.group(1))
    if _TEXT_COLA.search(text):
        found = _TEXT_YEAR.search(text)
        if found:
            return _year(found.group(1))
    return None


def usda_url(url: str) -> bool:
    """Only HTTPS URLs on usda.gov are fetched: a link or redirect elsewhere is never followed."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and (host == "usda.gov" or host.endswith(".usda.gov"))


def find_memo_links(html: str, base_url: str) -> list[MemoLink]:
    """Every distinct COLA memo PDF on usda.gov linked from the page, in page order."""
    links: list[MemoLink] = []
    seen: set[str] = set()
    for href, text in anchors(html):
        url = urljoin(base_url, href.strip()).split("#", 1)[0]
        if not usda_url(url) or url in seen:
            continue
        year = memo_year(url, text)
        if year is not None:
            seen.add(url)
            links.append(MemoLink(year, url, text))
    return links


# --------------------------------------------------------------------------------------------
# What Recount already has


@dataclass(frozen=True)
class KnownYear:
    fiscal_year: int
    file: str
    memos: dict[str, str]  # sha256 -> URL of each COLA memo the parameter file cites


def _is_cola_source(source_id: str, source: dict[str, object]) -> bool:
    url = str(source.get("url", ""))
    return source_id.upper().startswith("USDA-COLA-") or memo_year(url, "") is not None


def load_known(params_dir: Path = PARAMS_DIR) -> dict[int, KnownYear]:
    known: dict[int, KnownYear] = {}
    for path in sorted(params_dir.glob("fy*.json")):
        if not re.fullmatch(r"fy\d{4}\.json", path.name):
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        year = data.get("fiscal_year")
        if not isinstance(year, int) or path.name != f"fy{year}.json":
            raise WatchError(f"{path.name}: fiscal_year {year!r} does not match the file name")
        memos: dict[str, str] = {}
        for source_id, source in (data.get("sources") or {}).items():
            if isinstance(source, dict) and _is_cola_source(source_id, source):
                digest = source.get("sha256")
                if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                    raise WatchError(f"{path.name}: source {source_id} has no valid sha256")
                memos[digest] = str(source.get("url", ""))
        known[year] = KnownYear(year, f"engine/params/{path.name}", memos)
    if not known:
        raise WatchError(f"no parameter files found in {params_dir}")
    return known


# --------------------------------------------------------------------------------------------
# Deciding


@dataclass(frozen=True)
class Finding:
    link: MemoLink
    status: Status
    reason: str
    sha256: str | None = None
    known: KnownYear | None = None


def floor_year(known: dict[int, KnownYear], since: int | None = None) -> int:
    """The oldest fiscal year whose missing parameter file counts as new (default: the newest)."""
    return max(known) if since is None else since


def needs_memo(link: MemoLink, known: dict[int, KnownYear], since: int | None = None) -> bool:
    """Whether the memo's SHA-256 is needed to classify it.

    It is needed for every year whose parameter file cites a COLA memo (to detect a changed
    memo) and for a year with no file that is not older than the floor year (a new memo). It is
    not needed for a year cited to another source, or for an older year that is skipped.
    """
    year = known.get(link.fiscal_year)
    if year is not None:
        return bool(year.memos)
    return link.fiscal_year >= floor_year(known, since)


def classify(
    link: MemoLink, sha256: str | None, known: dict[int, KnownYear], since: int | None = None
) -> Finding:
    floor = floor_year(known, since)
    year = known.get(link.fiscal_year)
    if year is None:
        if link.fiscal_year < floor:
            return Finding(link, "skipped", f"older than FY{floor}, the oldest year watched")
        if sha256 is None:
            raise WatchError(f"FY{link.fiscal_year} memo has no SHA-256")
        return Finding(link, "new", f"no parameter file for FY{link.fiscal_year}", sha256)
    if not year.memos:
        return Finding(link, "known", f"{year.file} cites a source other than a COLA memo", sha256)
    if sha256 is None:
        raise WatchError(f"FY{link.fiscal_year} memo has no SHA-256")
    if sha256 in year.memos:
        return Finding(link, "known", f"SHA-256 matches the memo {year.file} cites", sha256, year)
    return Finding(
        link, "changed", f"SHA-256 differs from the memo {year.file} cites", sha256, year
    )


# --------------------------------------------------------------------------------------------
# The issue


@dataclass(frozen=True)
class Issue:
    title: str
    body: str
    labels: tuple[str, ...]
    marker: str


def marker(fiscal_year: int, sha256: str) -> str:
    return f"<!-- cola-watch fy={fiscal_year} sha256={sha256} -->"


def build_issue(finding: Finding, page: str, today: dt.date, title_prefix: str = "") -> Issue:
    if finding.status not in ("new", "changed") or finding.sha256 is None:
        raise ValueError(f"no issue for a {finding.status} memo")
    year = finding.link.fiscal_year
    sha = finding.sha256
    name = unquote(PurePosixPath(urlsplit(finding.link.url).path).name)
    params = f"engine/params/fy{year}.json"
    start = dt.date(year - 1, 10, 1).isoformat()
    memo_lines = (
        f"- Memo: {finding.link.url}\n"
        f"- Link text: {finding.link.text or '(none)'}\n"
        f"- SHA-256: `{sha}`\n"
        f"- Found on: {page}\n"
        f"- Found: {today.isoformat()}\n"
    )
    checks = (
        "Schema validation passes (`python -m tools.params.validate "
        f"{params}`) and `make verify` passes.",
        "The golden checks pass: `pytest engine/tests/test_engine_golden.py`, the reference "
        "engine tests and `make compare` (engine vs reference) agree on every case.",
        "E1 passes against its baseline: `python -m evals.e1_qc_fidelity --baseline "
        "evals/baseline.json` reports no drop in the exact or within-$5 rate.",
        "No household's benefit drops in the benefit-delta corpus unless the pull request links "
        "a ticket labelled `reduces-benefit` and a human approves it (AGENTS.md rule 1).",
    )
    steps: tuple[str, ...]
    if finding.status == "new":
        title = f"COLA FY{year}: add {params} from the USDA memo"
        goal = (
            f"USDA has published a cost-of-living adjustment memo for fiscal year {year} and "
            f"Recount has no `{params}`. Add the parameter file from the memo, citing every value."
        )
        steps = (
            f"Save the memo as `data/sources/usda/{name}` with its extracted text beside it, and "
            f"record it in `data/sources/usda/SOURCES.json` as `USDA-COLA-FY{year}` with the "
            f"document title, issuer, date, URL, retrieved date and SHA-256 `{sha}`.",
            f"`{params}` is built from the memo by `tools/params/cola_memo.py` (extended for "
            f"FY{year} if the layout changed), never typed by hand, and every value cites its "
            "source: memo, table, page, URL and retrieved date (AGENTS.md rule 3).",
            *checks,
            f"The engine uses the FY{year} table for determinations on or after {start} and keeps "
            "the earlier table for earlier months.",
        )
    else:
        if finding.known is None:
            raise ValueError("a changed memo needs the parameter file it changes")
        title = f"COLA FY{year}: USDA memo changed (SHA-256 {sha[:12]})"
        recorded = ", ".join(
            f"`{digest}` ({url})" for digest, url in sorted(finding.known.memos.items())
        )
        goal = (
            f"The COLA memo USDA publishes for fiscal year {year} no longer matches the memo "
            f"`{finding.known.file}` cites (recorded SHA-256: {recorded}). Find what changed and "
            "update the parameters only where the new memo says so."
        )
        steps = (
            "List every value that differs between the recorded memo and this one, table by "
            "table, in the pull request; if nothing a parameter depends on changed, say so and "
            "only update the recorded source.",
            f"Replace the memo in `data/sources/usda/` with this one, update its "
            f"`data/sources/usda/SOURCES.json` entry (retrieved date and SHA-256 `{sha}`), and "
            f"rebuild `{finding.known.file}` with `tools/params/cola_memo.py`, never by hand; "
            "every value cites its source (AGENTS.md rule 3).",
            *checks,
        )
    criteria = "\n".join(f"{i}. {step}" for i, step in enumerate(steps, start=1))
    mark = marker(year, sha)
    body = (
        f"**Ticket:** COLA FY{year} ({finding.status} memo, opened by cola-watch)\n\n"
        f"{goal}\n\n{memo_lines}\n### Acceptance criteria\n\n{criteria}\n\n"
        "cola-watch only opens this ticket. It does not edit `engine/params/` or open a pull "
        "request.\n\n"
        f"{mark}\n"
    )
    return Issue(title_prefix + title, body, (LABEL,), mark)


def already_open(
    issue: Issue, open_issues: Iterable[dict[str, object]]
) -> dict[str, object] | None:
    """The open issue whose body already carries this memo's marker, if any."""
    for existing in open_issues:
        if issue.marker in str(existing.get("body") or ""):
            return existing
    return None


# --------------------------------------------------------------------------------------------
# Fetching and GitHub

Fetch = Callable[[str, int], bytes]


class _UsdaOnlyRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        if not usda_url(newurl):
            raise WatchError(f"GET {req.full_url}: redirected off usda.gov to {newurl}; refusing")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_UsdaOnlyRedirects)


def fetch_url(url: str, limit: int) -> bytes:
    if not usda_url(url):
        raise WatchError(f"GET {url}: not an HTTPS usda.gov URL; refusing to fetch it")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:
            data: bytes = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        hint = " (the site refused this client; it may block automated requests)" * (
            exc.code in (401, 403, 429)
        )
        raise WatchError(f"GET {url}: HTTP {exc.code} {exc.reason}{hint}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise WatchError(f"GET {url}: {exc}") from exc
    if len(data) > limit:
        raise WatchError(f"GET {url}: larger than {limit} bytes; refusing it")
    return data


def local_fetch(page: Path | None, memos: Sequence[Path]) -> Fetch:
    """A fetcher for offline runs: memo URLs resolve to local files by file name; no network."""
    by_name = {memo.name: memo for memo in memos}

    def fetch(url: str, limit: int) -> bytes:
        if page is not None and url == page.as_uri():
            return page.read_bytes()
        name = unquote(PurePosixPath(urlsplit(url).path).name)
        if name not in by_name:
            raise WatchError(
                f"offline run: no local copy of {url}; pass --memo <file> named {name}"
            )
        data = by_name[name].read_bytes()
        if len(data) > limit:
            raise WatchError(f"{by_name[name]}: larger than {limit} bytes")
        return data

    return fetch


class GitHub(Protocol):
    def open_issues(self) -> list[dict[str, object]]: ...

    def create_issue(self, issue: Issue) -> str: ...


@dataclass
class GhCli:
    repo: str

    def _gh(self, *args: str, stdin: str | None = None) -> str:
        run = subprocess.run(
            ["gh", *args, "--repo", self.repo],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
        )
        if run.returncode != 0:
            raise WatchError(f"gh {args[0]} {args[1]} failed: {run.stderr.strip()}")
        return run.stdout

    def open_issues(self) -> list[dict[str, object]]:
        # Every open issue, not a search: the search index can lag behind a just-opened issue.
        out = self._gh(
            "issue", "list", "--state", "open", "--limit", "1000", "--json", "number,url,body"
        )
        issues: list[dict[str, object]] = json.loads(out)
        if len(issues) >= 1000:
            raise WatchError("1000 or more open issues; cannot rule out a duplicate")
        return issues

    def create_issue(self, issue: Issue) -> str:
        labels = [arg for label in issue.labels for arg in ("--label", label)]
        out = self._gh(
            "issue", "create", "--title", issue.title, "--body-file", "-", *labels,
            stdin=issue.body,
        )  # fmt: skip
        return out.strip()


# --------------------------------------------------------------------------------------------
# The run


@dataclass(frozen=True)
class Report:
    findings: list[Finding]
    issues: list[Issue]
    duplicates: list[tuple[Issue, str]]
    opened: list[tuple[Issue, str]]


def run(
    page_url: str,
    fetch: Fetch,
    known: dict[int, KnownYear],
    github: GitHub | None,
    today: dt.date,
    *,
    base_url: str | None = None,
    page_label: str | None = None,
    title_prefix: str = "",
    since: int | None = None,
) -> Report:
    """Check the page; with `github`, open each new ticket that is not already open."""
    raw = fetch(page_url, MAX_PAGE_BYTES)
    try:
        html = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WatchError(f"{page_url}: not UTF-8 HTML ({exc})") from exc
    links = find_memo_links(html, base_url or page_url)
    if not links:
        raise WatchError(
            f"{page_url}: no COLA memo links found; the page layout changed or the response is "
            "not the COLA page (for example a block page)"
        )
    findings: list[Finding] = []
    for link in links:
        digest = None
        if needs_memo(link, known, since):
            memo = fetch(link.url, MAX_MEMO_BYTES)
            if not memo.startswith(b"%PDF-"):
                raise WatchError(f"{link.url}: response is not a PDF (blocked or moved?)")
            digest = hashlib.sha256(memo).hexdigest()
        findings.append(classify(link, digest, known, since))

    issues: list[Issue] = []
    for finding in findings:
        if finding.status in ("new", "changed"):
            issue = build_issue(finding, page_label or page_url, today, title_prefix)
            if all(issue.marker != other.marker for other in issues):
                issues.append(issue)

    duplicates: list[tuple[Issue, str]] = []
    opened: list[tuple[Issue, str]] = []
    if github is not None and issues:
        open_now = github.open_issues()
        for issue in issues:
            existing = already_open(issue, open_now)
            if existing is not None:
                duplicates.append((issue, str(existing.get("url") or existing.get("number"))))
            else:
                opened.append((issue, github.create_issue(issue)))
    return Report(findings, issues, duplicates, opened)


def render(report: Report, dry_run: bool) -> str:
    lines = [f"{len(report.findings)} COLA memo link(s) found:"]
    for f in report.findings:
        digest = f" sha256={f.sha256}" if f.sha256 else ""
        lines.append(f"  FY{f.link.fiscal_year} {f.status:<7} {f.link.url}{digest} ({f.reason})")
    if not report.issues:
        lines.append("No new or changed memo: no ticket to open.")
    duplicate = {issue.marker: where for issue, where in report.duplicates}
    opened = {issue.marker: where for issue, where in report.opened}
    for issue in report.issues:
        if dry_run:
            action = "DRY RUN: would open"
        elif issue.marker in duplicate:
            action = f"Already open as {duplicate[issue.marker]}; not opening"
        else:
            action = f"Opened {opened.get(issue.marker, '?')}"
        lines += [
            "",
            f"{action}: {issue.title}",
            f"labels: {', '.join(issue.labels)}",
            "-" * 72,
            issue.body.rstrip("\n"),
            "-" * 72,
        ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open a cola ticket for a new USDA COLA memo.")
    parser.add_argument("--page", default=PAGE_URL, help="COLA guidance page URL")
    parser.add_argument(
        "--fixture", type=Path, help="offline: read the page from this HTML file (links resolve "
        "against --page)"
    )  # fmt: skip
    parser.add_argument(
        "--memo", type=Path, action="append", default=[],
        help="offline: a local memo PDF, matched to a link by file name (repeatable)",
    )  # fmt: skip
    parser.add_argument("--repo", help="OWNER/REPO to open issues in (needed unless --dry-run)")
    parser.add_argument("--dry-run", action="store_true", help="print the issues; open none")
    parser.add_argument("--title-prefix", default="", help="prefix for issue titles (proof runs)")
    parser.add_argument(
        "--since", type=int, help="oldest fiscal year to open a new-memo ticket for "
        "(default: the newest parameter file's year)"
    )  # fmt: skip
    parser.add_argument("--params-dir", type=Path, default=PARAMS_DIR)
    args = parser.parse_args(argv)
    if not args.dry_run and not args.repo:
        parser.error("--repo is required unless --dry-run")
    if args.memo and args.fixture is None:
        parser.error("--memo needs --fixture: an offline run reads nothing from the network")

    if args.fixture is not None:
        fixture = args.fixture.resolve()
        page_url, fetch = fixture.as_uri(), local_fetch(fixture, args.memo)
        page_label: str | None = f"{args.fixture.as_posix()} (local fixture)"
    else:
        page_url, fetch, page_label = args.page, fetch_url, None
    github = None if args.dry_run else GhCli(args.repo)
    try:
        known = load_known(args.params_dir)
        report = run(
            page_url, fetch, known, github, dt.datetime.now(dt.UTC).date(),
            base_url=args.page, page_label=page_label, title_prefix=args.title_prefix,
            since=args.since,
        )  # fmt: skip
    except WatchError as exc:
        print(f"cola-watch failed: {exc}", file=sys.stderr)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error title=cola-watch failed::{exc}", file=sys.stderr)
        return 2
    sys.stdout.write(render(report, args.dry_run))
    return 0


if __name__ == "__main__":
    sys.exit(main())
