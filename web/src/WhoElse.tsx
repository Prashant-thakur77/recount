import { useEffect, useId, useState } from "react";

import {
  fetchHouseholds,
  fetchLookback,
  fetchLookbacks,
  type Checks,
  type HouseholdPage,
  type LookbackSummary,
  type UnderpaidHousehold,
} from "./api";
import { formatCents } from "./money";

const PAGE = 50;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function monthName(month: string): string {
  const [year, number] = month.split("-");
  return `${MONTHS[Number(number) - 1] ?? "?"} ${year ?? ""}`;
}

function count(n: number): string {
  return n.toLocaleString("en-US");
}

/** Pick the appeal whose lookback to show; the first published one by default. */
export function useAppeals(): { appeals: string[]; appeal: string; setAppeal: (a: string) => void; error: string } {
  const [appeals, setAppeals] = useState<string[]>([]);
  const [appeal, setAppeal] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    fetchLookbacks()
      .then((runs) => {
        const ids = runs.map((r) => r.appeal);
        setAppeals(ids);
        setAppeal((current) => current || ids[0] || "");
      })
      .catch((e: unknown) => setError(String(e)));
  }, []);
  return { appeals, appeal, setAppeal, error };
}

export function AppealPicker(props: { appeals: string[]; appeal: string; onChange: (a: string) => void }) {
  const id = useId();
  if (props.appeals.length <= 1) return null;
  return (
    <div className="field picker">
      <label htmlFor={id}>Appeal</label>
      <select id={id} value={props.appeal} onChange={(e) => props.onChange(e.target.value)}>
        {props.appeals.map((a) => (
          <option key={a} value={a}>
            {a}
          </option>
        ))}
      </select>
    </div>
  );
}

export function IntegrityNote({ checks, households = "" }: { checks: Checks; households?: string }) {
  const reasons = [
    checks.remedies_csv_sha256 ? "" : "the remedies file hash differs",
    checks.totals_equal_summary ? "" : "recomputed totals differ",
    households,
  ].filter(Boolean);
  if (reasons.length === 0) {
    return (
      <p className="checked" data-testid="integrity">
        Checked on load: the remedies file matches the sha256 the run published, and every total below
        was recomputed from it.
      </p>
    );
  }
  return (
    <p className="error" role="alert" data-testid="integrity">
      These figures do not match the published run ({reasons.join("; ")}). Do not rely on them.
    </p>
  );
}

export function WhoElse() {
  const { appeals, appeal, setAppeal, error: listError } = useAppeals();
  const [summary, setSummary] = useState<LookbackSummary | null>(null);
  const [checks, setChecks] = useState<Checks | null>(null);
  const [run, setRun] = useState("");
  const [page, setPage] = useState<HouseholdPage | null>(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [pageError, setPageError] = useState("");
  const heading = useId();

  // Each request applies its answer only while its appeal (and page) is still the one selected,
  // so a slow earlier response can never replace the current one.
  useEffect(() => {
    if (!appeal) return;
    let current = true;
    setSummary(null);
    setChecks(null);
    setRun("");
    setError("");
    fetchLookback(appeal)
      .then((body) => {
        if (!current) return;
        setSummary(body.summary);
        setChecks(body.checks);
        setRun(body.run);
      })
      .catch((e: unknown) => current && setError(String(e)));
    return () => {
      current = false;
    };
  }, [appeal]);

  useEffect(() => {
    if (!appeal) return;
    let current = true;
    fetchHouseholds(appeal, offset, PAGE)
      .then((body) => {
        if (!current) return;
        setPage(body);
        setPageError("");
      })
      .catch((e: unknown) => current && setPageError(String(e)));
    return () => {
      current = false;
    };
  }, [appeal, offset]);

  const choose = (next: string) => {
    setPage(null);
    setOffset(0);
    setAppeal(next);
  };

  const failure = error || listError || pageError;
  // The table is trusted only if both answers passed their checks, the summary's and the
  // household page's own, and both come from the same run (it could be replaced in between).
  const combined: Checks | null =
    checks && page
      ? {
          remedies_csv_sha256: checks.remedies_csv_sha256 && page.checks.remedies_csv_sha256,
          totals_equal_summary:
            checks.totals_equal_summary && page.checks.totals_equal_summary && !page.error,
        }
      : checks;
  // Without a household answer from the same run, nothing below is certified.
  const householdProblem = pageError
    ? "the households could not be loaded"
    : page && page.run !== run
      ? "the summary and the households come from different versions of the run; reload the page"
      : "";
  return (
    <section className="panel page" aria-labelledby={heading}>
      <h1 id={heading}>Who else did the same bug under-pay?</h1>
      <AppealPicker appeals={appeals} appeal={appeal} onChange={choose} />
      {failure ? (
        <p className="error" role="alert">
          {failure}
        </p>
      ) : null}
      {!summary && !failure ? <p className="empty">Loading the published lookback…</p> : null}
      {summary && combined ? (
        <Overview summary={summary} checks={combined} households={householdProblem} />
      ) : null}
      {/* An amount is labelled proposed only once the run's summary says it is not a preview; until
          then, or if the summary cannot be loaded, the households are still shown with a neutral label. */}
      {page && !summary ? (
        // Without the summary the household page's own integrity checks are shown, so an amount
        // is never on screen without the result of checking it.
        <IntegrityNote
          checks={{
            remedies_csv_sha256: page.checks.remedies_csv_sha256,
            totals_equal_summary: page.checks.totals_equal_summary && !page.error,
          }}
        />
      ) : null}
      {page ? (
        <HouseholdTable page={page} onPage={setOffset} preview={summary ? summary.stage === "preview" : null} />
      ) : null}
    </section>
  );
}

function Overview({ summary, checks, households }: { summary: LookbackSummary; checks: Checks; households: string }) {
  const window = [...summary.window].sort();
  const firstMonth = window[0] ?? "";
  const lastMonth = window[window.length - 1] ?? "";
  const others = summary.other_households;
  const inconclusive = summary.classes.INCONCLUSIVE ?? 0;
  const toVerify = summary.verification_queue_rows ?? 0;
  const preview = summary.stage === "preview";
  return (
    <>
      <p className="lede">
        Appeal {summary.appeal} showed that release <code>{summary.buggy_release}</code> paid too little. After the fix (
        <code>{summary.fixed_release}</code>) Recount replayed {count(summary.determinations)} monthly determinations
        for {count(summary.units)} households, each inside its own restoration window (7 CFR 273.17): for the
        households this run found, {monthName(firstMonth)} to {monthName(lastMonth)}. Every month was recomputed with
        the fixed engine and with the independent reference engine, and counts as under-paid only when both agree.
      </p>
      <p className="notice" role="note">
        This run's timeline is {summary.timeline}. The households come from USDA's public QC FY2024 sample; the appeal
        is constructed. Remedies are proposals for a person to approve.
      </p>
      {summary.stage === "preview" ? (
        <p className="notice preview" role="note" data-testid="preview">
          <strong>Preview.</strong> The fix behind this run has not been merged yet
          {summary.appeal_state_at_run ? ` (the appeal is at "${summary.appeal_state_at_run}")` : ""}, so nothing here is
          proposed. Remedies are proposed only after a person merges the fix and the appeal's own record says so.
        </p>
      ) : null}
      <IntegrityNote checks={checks} households={households} />
      <dl className="tiles">
        <div className="tile tile-accent">
          <dt>Other households under-paid</dt>
          <dd data-testid="other-households">{count(others.households_underpaid ?? 0)}</dd>
        </div>
        <div className="tile tile-accent">
          <dt>{preview ? "Would be proposed for them (preview)" : "Proposed for them"}</dt>
          <dd data-testid="other-total">{formatCents(others.remedy_total_cents)}</dd>
          <p className="tile-note">{count(others.remedy_rows)} household-months</p>
        </div>
        <div className="tile">
          <dt>The appellant</dt>
          <dd data-testid="appellant-total">{formatCents(summary.appellant.remedy_total_cents)}</dd>
          <p className="tile-note">{count(summary.appellant.remedy_rows)} months</p>
        </div>
        <div className="tile">
          <dt>Benefits lowered, debts created</dt>
          <dd data-testid="adverse">{count(summary.adverse_actions)}</dd>
          <p className="tile-note">Recount has no way to do either</p>
        </div>
        <div className="tile">
          <dt>Refused by the envelope</dt>
          <dd data-testid="refusals">{count(summary.envelope_refusals)}</dd>
        </div>
        <div className="tile">
          <dt>Sent to a person</dt>
          <dd data-testid="queued">{count(summary.caseworker_queue_rows + inconclusive + toVerify)}</dd>
          <p className="tile-note">
            {count(summary.caseworker_queue_rows)} over-paid, {count(inconclusive)} inconclusive, {count(toVerify)} to
            verify.{" "}
            <a href="#/caseworker">Caseworker queue</a>
          </p>
        </div>
      </dl>
      <p className="ledger">
        Every remedy points to its issuance entry in a hash-chained ledger of {count(summary.ledger_head.seq)} entries,
        committed compressed. Its head hash is the anchor; from a checkout, check the chain with{" "}
        <code className="wrap">
          gunzip -k evidence/runs/{summary.appeal}/ledger.jsonl.gz && python -m lookback.cli ledger verify
          evidence/runs/{summary.appeal}/ledger.jsonl --anchor {summary.ledger_head.hash}
        </code>
      </p>
    </>
  );
}

function monthIndex(month: string): number {
  const [year, number] = month.split("-").map(Number);
  return (year ?? 0) * 12 + (number ?? 1) - 1;
}

/** Every month, with consecutive months joined: "Oct 2023 to Dec 2023, Jun 2024". */
export function monthRuns(months: string[]): string {
  const runs: string[][] = [];
  for (const month of months) {
    const run = runs[runs.length - 1];
    const last = run?.[run.length - 1];
    if (run && last !== undefined && monthIndex(month) === monthIndex(last) + 1) run.push(month);
    else runs.push([month]);
  }
  return runs
    .map((run) => {
      const first = run[0] ?? "";
      const last = run[run.length - 1] ?? "";
      return first === last ? monthName(first) : `${monthName(first)} to ${monthName(last)}`;
    })
    .join(", ");
}

function PerMonth({ h }: { h: UnderpaidHousehold }) {
  const amounts = [...new Set(h.months.map((m) => m.remedy_cents))];
  if (amounts.length === 1 && amounts[0] !== undefined) return <>{formatCents(amounts[0])}</>;
  return (
    <details>
      <summary>Differs by month</summary>
      <ul className="month-list">
        {h.months.map((m) => (
          <li key={m.month}>
            {monthName(m.month)}: {formatCents(m.remedy_cents)}
          </li>
        ))}
      </ul>
    </details>
  );
}

function HouseholdTable({
  page,
  onPage,
  preview,
}: {
  page: HouseholdPage;
  onPage: (offset: number) => void;
  preview: boolean | null;
}) {
  const caption = useId();
  const from = page.total === 0 ? 0 : page.offset + 1;
  const to = Math.min(page.offset + page.limit, page.total);
  return (
    <div className="table-wrap">
      <table aria-describedby={caption}>
        <caption id={caption}>
          Under-paid households, largest remedy first. Showing {count(from)} to {count(to)} of {count(page.total)}.
        </caption>
        <thead>
          <tr>
            <th scope="col">Household</th>
            <th scope="col">Months under-paid</th>
            <th scope="col" className="num">
              Per month
            </th>
            <th scope="col" className="num" data-testid="remedy-column">
              {preview === null ? "Remedy (stage not known)" : preview ? "Would be proposed (preview)" : "Proposed"}
            </th>
          </tr>
        </thead>
        <tbody>
          {page.items.map((h) => (
            <tr key={h.unit_id} data-unit={h.unit_id}>
              <th scope="row">
                {h.unit_id}
                {h.appellant ? <span className="badge">appellant</span> : null}
              </th>
              <td>
                {h.months.length}: {monthRuns(h.months.map((m) => m.month))}
              </td>
              <td className="num">
                <PerMonth h={h} />
              </td>
              <td className="num">{formatCents(h.remedy_cents)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="pager">
        <button type="button" onClick={() => onPage(Math.max(0, page.offset - page.limit))} disabled={page.offset === 0}>
          Previous
        </button>
        <button type="button" onClick={() => onPage(page.offset + page.limit)} disabled={to >= page.total}>
          Next
        </button>
      </div>
    </div>
  );
}
