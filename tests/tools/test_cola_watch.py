"""cola-watch: a mocked new memo opens one `cola` ticket; known memos and duplicates open none.

No test touches the network: pages and memos come from tests/fixtures/cola_watch/ and the
committed FY2027 memo, and GitHub is a fake that records what would be opened.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import shutil
import urllib.error
import urllib.request
from http.client import HTTPMessage
from pathlib import Path
from typing import Any

import pytest
import yaml

from tools import cola_watch as cw

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "cola_watch"
NEW_PAGE = FIXTURES / "page-new-memo.html"
KNOWN_PAGE = FIXTURES / "page-known-memo.html"
MEMO_2028 = FIXTURES / "fna.snap-cola2028.pdf"
MEMO_2027 = ROOT / "data" / "sources" / "usda" / "fna.snap-cola2027.pdf"
WORKFLOW = ROOT / ".github" / "workflows" / "cola-watch.yml"
TODAY = dt.date(2026, 12, 2)
SHA_2028 = hashlib.sha256(MEMO_2028.read_bytes()).hexdigest()
URL_2028 = "https://www.fns.usda.gov/sites/default/files/guidance-documents/fna.snap-cola2028.pdf"


class FakeGitHub:
    def __init__(self, open_issues: list[dict[str, object]] | None = None) -> None:
        self.existing = open_issues or []
        self.created: list[cw.Issue] = []

    def open_issues(self) -> list[dict[str, object]]:
        return list(self.existing)

    def create_issue(self, issue: cw.Issue) -> str:
        self.created.append(issue)
        return f"https://github.com/example/recount/issues/{100 + len(self.created)}"


def _run(page: Path, memos: list[Path], github: cw.GitHub | None) -> cw.Report:
    return cw.run(
        page.as_uri(),
        cw.local_fetch(page, memos),
        cw.load_known(),
        github,
        TODAY,
        base_url=cw.PAGE_URL,
        page_label=f"{page.name} (local fixture)",
    )


def _criteria(body: str) -> list[tuple[str, str]]:
    section = body.split("### Acceptance criteria", 1)[1]
    found: list[tuple[str, str]] = re.findall(r"^(\d+)\. (.+)$", section, flags=re.MULTILINE)
    return found


# ---------------------------------------------------------------------------------------------
# Parsing the page


def test_memo_links_are_found_with_their_fiscal_year() -> None:
    links = cw.find_memo_links(NEW_PAGE.read_text(encoding="utf-8"), cw.PAGE_URL)
    assert [(link.fiscal_year, link.url) for link in links] == [
        (2028, URL_2028),
        (2027, "https://www.usda.gov/sites/default/files/guidance-documents/fna.snap-cola2027.pdf"),
        (
            2026,
            "https://www.fns.usda.gov/sites/default/files/resource-files/snap-cola-fy26memo.pdf",
        ),
        (
            2025,
            "https://www.fns.usda.gov/sites/default/files/resource-files/snap-fy25-cola-memo.pdf",
        ),
    ]
    assert links[0].text == "SNAP \u2013 Fiscal Year 2028 Cost-of-Living Adjustments"


@pytest.mark.parametrize(
    ("href", "text", "year"),
    [
        ("/x/fna.snap-cola2029.pdf", "", 2029),
        ("/x/SNAP-COLA-FY30.pdf", "", 2030),
        ("/x/memo.pdf", "FY 2031 Cost-of-Living Adjustments", 2031),
        ("/x/memo.pdf", "Fiscal Year 2031 annual report", None),
        ("/x/fna.snap-cola2029.html", "Fiscal Year 2029 COLA", None),
        ("/x/fna.snap-cola2029.pdf?download=1", "", 2029),
    ],
)
def test_memo_year(href: str, text: str, year: int | None) -> None:
    assert cw.memo_year(cw.PAGE_URL.rsplit("/", 1)[0] + href, text) == year


def test_duplicate_links_are_listed_once() -> None:
    html = '<a href="/a/fna.snap-cola2028.pdf">x</a> <a href="/a/fna.snap-cola2028.pdf#p2">y</a>'
    assert len(cw.find_memo_links(html, cw.PAGE_URL)) == 1


# ---------------------------------------------------------------------------------------------
# What Recount has


def test_known_years_come_from_the_parameter_files() -> None:
    known = cw.load_known()
    fy2027 = json.loads((ROOT / "engine" / "params" / "fy2027.json").read_text(encoding="utf-8"))
    recorded = fy2027["sources"]["USDA-COLA-FY2027"]
    assert recorded["sha256"] == hashlib.sha256(MEMO_2027.read_bytes()).hexdigest()
    assert known[2027].memos == {recorded["sha256"]: recorded["url"]}
    # FY2024 is cited to the QC technical documentation, not a COLA memo.
    assert known[2024].memos == {}


def test_a_parameter_file_whose_name_and_year_disagree_fails(tmp_path: Path) -> None:
    (tmp_path / "fy2030.json").write_text('{"fiscal_year": 2031, "sources": {}}', "utf-8")
    with pytest.raises(cw.WatchError, match="does not match"):
        cw.load_known(tmp_path)


# ---------------------------------------------------------------------------------------------
# The acceptance criteria of T-036


def test_dry_run_against_a_mocked_new_memo_produces_one_cola_ticket() -> None:
    report = _run(NEW_PAGE, [MEMO_2028, MEMO_2027], github=None)
    status = {f.link.fiscal_year: f.status for f in report.findings}
    assert status == {2028: "new", 2027: "known", 2026: "skipped", 2025: "skipped"}
    assert len(report.issues) == 1
    issue = report.issues[0]
    assert issue.labels == ("cola",)
    assert issue.title == "COLA FY2028: add engine/params/fy2028.json from the USDA memo"
    assert issue.body.startswith("**Ticket:** COLA FY2028")
    assert URL_2028 in issue.body and SHA_2028 in issue.body
    assert issue.body.rstrip().endswith(f"<!-- cola-watch fy=2028 sha256={SHA_2028} -->")
    criteria = _criteria(issue.body)
    assert [number for number, _ in criteria] == [str(n) for n in range(1, len(criteria) + 1)]
    text = "\n".join(line for _, line in criteria)
    assert "engine/params/fy2028.json" in text
    assert "cites its source" in text and "AGENTS.md rule 3" in text
    assert "engine/tests/test_engine_golden.py" in text and "make compare" in text
    assert "evals.e1_qc_fidelity --baseline" in text
    assert "on or after 2027-10-01" in text
    out = cw.render(report, dry_run=True)
    assert "DRY RUN: would open: COLA FY2028" in out


def test_opening_the_new_memo_ticket_creates_exactly_one_issue() -> None:
    github = FakeGitHub()
    report = _run(NEW_PAGE, [MEMO_2028, MEMO_2027], github)
    assert [issue.title for issue in github.created] == [report.issues[0].title]
    assert github.created[0].labels == ("cola",)
    assert "Opened https://github.com/example/recount/issues/101" in cw.render(report, False)


def test_a_known_memo_opens_no_ticket() -> None:
    github = FakeGitHub()
    report = _run(KNOWN_PAGE, [MEMO_2027], github)
    assert [(f.link.fiscal_year, f.status) for f in report.findings] == [
        (2027, "known"),
        (2026, "skipped"),
    ]
    assert report.issues == [] and github.created == []
    assert "no ticket to open" in cw.render(report, dry_run=True)


def test_an_open_issue_with_the_same_marker_is_not_duplicated() -> None:
    first = FakeGitHub()
    _run(NEW_PAGE, [MEMO_2028, MEMO_2027], first)
    existing = {"number": 101, "url": "https://example/101", "body": first.created[0].body}
    second = FakeGitHub([{"number": 7, "url": "https://example/7", "body": "other"}, existing])
    report = _run(NEW_PAGE, [MEMO_2028, MEMO_2027], second)
    assert second.created == []
    assert [where for _, where in report.duplicates] == ["https://example/101"]
    assert "Already open as https://example/101; not opening" in cw.render(report, False)


def test_a_marker_for_another_memo_does_not_suppress_the_ticket() -> None:
    other = f"<!-- cola-watch fy=2028 sha256={'0' * 64} -->"
    github = FakeGitHub([{"number": 9, "url": "https://example/9", "body": other}])
    _run(NEW_PAGE, [MEMO_2028, MEMO_2027], github)
    assert len(github.created) == 1


def test_a_changed_memo_for_a_known_year_opens_a_changed_memo_ticket(tmp_path: Path) -> None:
    changed = tmp_path / "fna.snap-cola2027.pdf"
    changed.write_bytes(MEMO_2027.read_bytes() + b"\n% revised\n")
    digest = hashlib.sha256(changed.read_bytes()).hexdigest()
    github = FakeGitHub()
    report = _run(KNOWN_PAGE, [changed], github)
    assert report.findings[0].status == "changed"
    assert len(github.created) == 1
    issue = github.created[0]
    assert issue.title == f"COLA FY2027: USDA memo changed (SHA-256 {digest[:12]})"
    assert issue.labels == ("cola",)
    recorded = cw.load_known()[2027].memos
    assert all(sha in issue.body for sha in recorded)
    assert digest in issue.body and "engine/params/fy2027.json" in issue.body
    assert f"<!-- cola-watch fy=2027 sha256={digest} -->" in issue.body
    assert len(_criteria(issue.body)) >= 4


def _params_with_fy2028(tmp_path: Path) -> Path:
    """A params directory where FY2028 exists too, citing the constructed FY2028 memo."""
    params = tmp_path / "params"
    shutil.copytree(ROOT / "engine" / "params", params)
    data = json.loads((params / "fy2027.json").read_text(encoding="utf-8"))
    data["fiscal_year"] = 2028
    data["sources"] = {"USDA-COLA-FY2028": {"url": URL_2028, "sha256": SHA_2028}}
    (params / "fy2028.json").write_text(json.dumps(data), encoding="utf-8")
    return params


def test_once_a_newer_year_has_a_file_older_cited_memos_are_still_checked(tmp_path: Path) -> None:
    known = cw.load_known(_params_with_fy2028(tmp_path))
    fetch = cw.local_fetch(NEW_PAGE, [MEMO_2028, MEMO_2027])
    report = cw.run(NEW_PAGE.as_uri(), fetch, known, None, TODAY, base_url=cw.PAGE_URL)
    status = {f.link.fiscal_year: f.status for f in report.findings}
    assert status == {2028: "known", 2027: "known", 2026: "skipped", 2025: "skipped"}
    assert report.issues == []


def test_a_changed_memo_for_an_older_cited_year_is_still_reported(tmp_path: Path) -> None:
    known = cw.load_known(_params_with_fy2028(tmp_path))
    changed = tmp_path / "fna.snap-cola2027.pdf"
    changed.write_bytes(MEMO_2027.read_bytes() + b"\n% revised\n")
    fetch = cw.local_fetch(NEW_PAGE, [MEMO_2028, changed])
    report = cw.run(NEW_PAGE.as_uri(), fetch, known, None, TODAY, base_url=cw.PAGE_URL)
    assert [(i.title.split(":")[0]) for i in report.issues] == ["COLA FY2027"]


def test_since_opens_tickets_for_older_years_without_a_file(tmp_path: Path) -> None:
    fy2026 = tmp_path / "snap-cola-fy26memo.pdf"
    fy2026.write_bytes(b"%PDF-1.4\n% CONSTRUCTED stand-in FY2026 memo for a test\n")
    fetch = cw.local_fetch(KNOWN_PAGE, [MEMO_2027, fy2026])
    report = cw.run(
        KNOWN_PAGE.as_uri(), fetch, cw.load_known(), None, TODAY, base_url=cw.PAGE_URL, since=2026
    )
    assert [(f.link.fiscal_year, f.status) for f in report.findings] == [
        (2027, "known"),
        (2026, "new"),
    ]
    assert [issue.title.split(":")[0] for issue in report.issues] == ["COLA FY2026"]


def test_a_year_cited_to_another_source_needs_no_download() -> None:
    known = cw.load_known()
    link = cw.MemoLink(2024, "https://www.fns.usda.gov/x/fna.snap-cola2024.pdf", "")
    assert not cw.needs_memo(link, known)
    assert cw.classify(link, None, known).status == "known"


def test_a_title_prefix_marks_a_proof_run() -> None:
    report = cw.run(
        NEW_PAGE.as_uri(),
        cw.local_fetch(NEW_PAGE, [MEMO_2028, MEMO_2027]),
        cw.load_known(),
        None,
        TODAY,
        base_url=cw.PAGE_URL,
        title_prefix="cola-watch dry run (fixture): ",
    )
    assert report.issues[0].title.startswith("cola-watch dry run (fixture): COLA FY2028")


# ---------------------------------------------------------------------------------------------
# Failing loudly


def _refuse(url: str, limit: int) -> bytes:
    raise cw.WatchError(f"GET {url}: HTTP 403 Forbidden")


def test_a_blocked_page_fails_the_run() -> None:
    with pytest.raises(cw.WatchError, match="403"):
        cw.run(cw.PAGE_URL, _refuse, cw.load_known(), None, TODAY)


def test_a_page_with_no_memo_links_fails_the_run(tmp_path: Path) -> None:
    page = tmp_path / "blocked.html"
    page.write_text("<html><h1>Access Denied</h1></html>", encoding="utf-8")
    with pytest.raises(cw.WatchError, match="no COLA memo links"):
        _run(page, [], None)


def test_a_memo_that_is_not_a_pdf_fails_the_run(tmp_path: Path) -> None:
    fake = tmp_path / "fna.snap-cola2028.pdf"
    fake.write_text("<html>Access Denied</html>", encoding="utf-8")
    with pytest.raises(cw.WatchError, match="not a PDF"):
        _run(NEW_PAGE, [fake, MEMO_2027], None)


def test_an_offline_run_never_reaches_the_network() -> None:
    with pytest.raises(cw.WatchError, match="no local copy"):
        _run(NEW_PAGE, [MEMO_2027], None)


def test_an_http_error_names_the_status_and_the_block(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: urllib.request.Request, timeout: float) -> Any:
        assert request.get_header("User-agent") == "recount-cola-watch"
        raise urllib.error.HTTPError(request.full_url, 403, "Forbidden", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(cw._OPENER, "open", refuse)
    with pytest.raises(cw.WatchError, match=r"HTTP 403 Forbidden \(the site refused this client"):
        cw.fetch_url(cw.PAGE_URL, 100)


@pytest.mark.parametrize(
    "url",
    [
        "http://www.fns.usda.gov/x/fna.snap-cola2028.pdf",
        "https://169.254.169.254/latest/fna.snap-cola2028.pdf",
        "https://usda.gov.example.com/fna.snap-cola2028.pdf",
        "https://notusda.gov/fna.snap-cola2028.pdf",
    ],
)
def test_links_and_fetches_off_usda_gov_are_refused(url: str) -> None:
    assert cw.find_memo_links(f'<a href="{url}">FY 2028 COLA</a>', cw.PAGE_URL) == []
    with pytest.raises(cw.WatchError, match=re.escape("not an HTTPS usda.gov URL")):
        cw.fetch_url(url, 100)


def test_a_redirect_off_usda_gov_is_refused() -> None:
    handler = cw._UsdaOnlyRedirects()
    request = urllib.request.Request(cw.PAGE_URL)
    with pytest.raises(cw.WatchError, match=re.escape("redirected off usda.gov")):
        handler.redirect_request(
            request,
            io.BytesIO(),
            302,
            "Found",
            HTTPMessage(),
            "http://169.254.169.254/",
        )
    followed = handler.redirect_request(
        request,
        io.BytesIO(),
        302,
        "Found",
        HTTPMessage(),
        "https://www.usda.gov/x",
    )
    assert followed is not None and followed.full_url == "https://www.usda.gov/x"


def test_main_exits_non_zero_with_the_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    page = tmp_path / "page.html"
    page.write_text("<p>nothing here</p>", encoding="utf-8")
    assert cw.main(["--dry-run", "--fixture", str(page)]) == 2
    assert "cola-watch failed" in capsys.readouterr().err


def test_main_dry_run_prints_the_ticket(capsys: pytest.CaptureFixture[str]) -> None:
    code = cw.main(
        [
            "--dry-run",
            "--fixture",
            str(NEW_PAGE),
            "--memo",
            str(MEMO_2028),
            "--memo",
            str(MEMO_2027),
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "DRY RUN: would open: COLA FY2028" in out
    assert "labels: cola" in out


def test_main_refuses_local_memos_without_a_fixture() -> None:
    with pytest.raises(SystemExit):
        cw.main(["--dry-run", "--memo", str(MEMO_2028)])


def test_params_are_never_written(tmp_path: Path) -> None:
    params = tmp_path / "engine" / "params"
    shutil.copytree(ROOT / "engine" / "params", params)
    before = {p.name: p.read_bytes() for p in params.iterdir()}
    cw.main(
        ["--dry-run", "--fixture", str(NEW_PAGE), "--memo", str(MEMO_2028), "--memo",
         str(MEMO_2027), "--params-dir", str(params)]
    )  # fmt: skip
    assert {p.name: p.read_bytes() for p in params.iterdir()} == before


# ---------------------------------------------------------------------------------------------
# The workflow


def _workflow() -> dict[Any, Any]:
    data: dict[Any, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return data


def test_the_workflow_runs_weekly_and_on_demand() -> None:
    triggers = _workflow()[True]  # YAML 1.1 reads the key `on` as True
    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert len(triggers["schedule"]) == 1
    _minute, _hour, dom, month, dow = triggers["schedule"][0]["cron"].split()
    assert (dom, month) == ("*", "*") and dow != "*"


def test_the_workflow_has_least_privilege() -> None:
    assert _workflow()["permissions"] == {"contents": "read", "issues": "write"}
    for job in _workflow()["jobs"].values():
        assert "permissions" not in job


def test_every_action_is_pinned_by_sha() -> None:
    for job in _workflow()["jobs"].values():
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", step["uses"]), step["uses"]


def test_the_workflow_never_edits_the_repository_or_hides_a_failure() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    for forbidden in ("continue-on-error", "|| true", "git push", "gh pr", "contents: write"):
        assert forbidden not in text
    steps = [step for job in _workflow()["jobs"].values() for step in job["steps"]]
    runs = "\n".join(str(step.get("run", "")) for step in steps)
    assert "python -m tools.cola_watch" in runs
    assert "${{" not in runs  # inputs reach the script through env, never inline
