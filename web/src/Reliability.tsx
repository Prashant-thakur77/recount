import { type ReactNode, useEffect, useId, useState } from "react";

import { fetchEvals, fetchNegativeResults, type EvalFile, type EvalsBody, type Headline } from "./api";
import { formatCents } from "./money";

/** 0.963704 -> "96.3704%", with integer arithmetic so the page shows exactly what the file says. */
export function formatRate(rate: number): string {
  const millionths = Math.round(rate * 1_000_000);
  const whole = Math.trunc(millionths / 10_000);
  const rest = String(millionths % 10_000).padStart(4, "0");
  return `${whole}.${rest}%`;
}

function count(n: number): string {
  return n.toLocaleString("en-US");
}

function formatValue(value: number | string, unit: Headline["unit"]): string {
  if (typeof value === "string") return value;
  if (unit === "rate") return formatRate(value);
  if (unit === "cents") return formatCents(value);
  return count(value);
}

type Json = Record<string, unknown>;

const isObject = (v: unknown): v is Json => typeof v === "object" && v !== null && !Array.isArray(v);
const num = (v: unknown): number | null => (typeof v === "number" ? v : null);

/** E1's own fields, read straight from e1.json: nothing is typed here. */
function e1Headline(result: Json): Headline[] {
  const unweighted = isObject(result.unweighted) ? result.unweighted : {};
  const weighted = isObject(result.weighted_by_FYWGT) ? result.weighted_by_FYWGT : {};
  const targets = isObject(result.targets) ? result.targets : {};
  const rows: Headline[] = [];
  const exact = num(unweighted.exact_match_rate);
  const within = num(unweighted.within_5_dollars_rate);
  const exactTarget = num(targets.exact_match_rate);
  const withinTarget = num(targets.within_5_dollars_rate);
  if (exact !== null)
    rows.push({
      label: "Exact match with USDA's benefit (to the cent)",
      value: exact,
      unit: "rate",
      target: exactTarget ?? undefined,
      met: exactTarget === null ? undefined : exact >= exactTarget,
    });
  const weightedExact = num(weighted.exact_match_rate);
  if (weightedExact !== null)
    rows.push({ label: "Exact match, weighted to the national caseload", value: weightedExact, unit: "rate" });
  const weightedWithin = num(weighted.within_5_dollars_rate);
  if (weightedWithin !== null)
    rows.push({ label: "Within $5, weighted to the national caseload", value: weightedWithin, unit: "rate" });
  if (within !== null)
    rows.push({
      label: "Within $5",
      value: within,
      unit: "rate",
      target: withinTarget ?? undefined,
      met: withinTarget === null ? undefined : within >= withinTarget,
    });
  const compared = num(result.compared);
  if (compared !== null) rows.push({ label: "Households compared", value: compared, unit: "count" });
  return rows;
}

function headlineOf(file: EvalFile): Headline[] | null {
  const result = file.result;
  if (!isObject(result)) return null;
  if (Array.isArray(result.headline)) return result.headline as Headline[];
  if (result.eval === "E1") return e1Headline(result);
  return null;
}

export function Reliability() {
  const [body, setBody] = useState<EvalsBody | null>(null);
  const [negative, setNegative] = useState<string | null>(null);
  const [error, setError] = useState("");
  const heading = useId();

  useEffect(() => {
    let current = true;
    fetchEvals()
      .then((b) => current && setBody(b))
      .catch((e: unknown) => current && setError(String(e)));
    fetchNegativeResults()
      .then((b) => current && setNegative(b.markdown))
      .catch((e: unknown) => current && setError(String(e)));
    return () => {
      current = false;
    };
  }, []);

  return (
    <section className="panel page" aria-labelledby={heading}>
      <h1 id={heading}>How reliable is Recount?</h1>
      <p className="lede">
        Every number Recount quotes comes from a file in <code>evals/results</code>, written by <code>make eval</code>.
        This page shows those files as committed, with each file's sha256, and the targets that were declared before
        each eval first ran. Misses are shown as misses.
      </p>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
      {!body && !error ? <p className="empty">Loading the eval results…</p> : null}
      {body?.results.map((file) => <EvalCard key={file.file} file={file} />)}
      {body?.baseline ? <Baseline baseline={body.baseline} /> : null}
      {body?.baseline_error ? (
        <p className="error" role="alert" data-testid="baseline-error">
          Regression floors cannot be shown: {body.baseline_error}
        </p>
      ) : null}
      {negative ? <NegativeResults markdown={negative} /> : null}
    </section>
  );
}

function EvalCard({ file }: { file: EvalFile }) {
  const heading = useId();
  const result = isObject(file.result) ? file.result : null;
  const headline = headlineOf(file);
  const name = typeof result?.eval === "string" ? result.eval : file.file;
  return (
    <article className="eval-card" aria-labelledby={heading} data-eval={name}>
      <h2 id={heading}>
        {name}
        {typeof result?.question === "string" ? <span className="eval-question">{result.question}</span> : null}
      </h2>
      <p className="eval-file">
        <code>{file.file}</code>
        {file.sha256 ? (
          <>
            {" "}
            · sha256 <code title={file.sha256}>{file.sha256.slice(0, 16)}…</code>
          </>
        ) : null}
      </p>
      {file.error ? (
        <p className="error" role="alert">
          {file.file}: {file.error}
        </p>
      ) : null}
      {headline ? (
        <table className="headline">
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col" className="num">
                Result
              </th>
              <th scope="col" className="num">
                Target
              </th>
              <th scope="col">Met?</th>
            </tr>
          </thead>
          <tbody>
            {headline.map((h) => (
              <tr key={h.label} data-measure={h.label}>
                <th scope="row">{h.label}</th>
                <td className="num" data-testid="value">
                  {formatValue(h.value, h.unit)}
                </td>
                <td className="num">{h.target === undefined ? "—" : formatValue(h.target, h.unit)}</td>
                <td>{h.met === undefined ? "—" : h.met ? "Met" : "Missed"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {result?.eval === "E1" ? <E1Details result={result} /> : null}
      {file.download ? (
        <p className="eval-file">
          <a href={file.download} data-testid="raw-link">
            Open {file.file} exactly as committed
          </a>
        </p>
      ) : (
        <p className="error" data-testid="download-refused">
          {file.file}: {file.download_refused ?? "no link is offered"}
        </p>
      )}
      {file.result === null ? null : (
        <details className="raw">
          <summary>Parsed values of {file.file}</summary>
          <pre>{JSON.stringify(file.result, null, 2)}</pre>
        </details>
      )}
    </article>
  );
}

function E1Details({ result }: { result: Json }) {
  const causes = isObject(result.mismatch_causes) ? result.mismatch_causes : {};
  const excluded = isObject(result.excluded) ? result.excluded : {};
  const inconclusive = isObject(result.inconclusive) ? result.inconclusive : {};
  const reasons = isObject(inconclusive.reasons) ? inconclusive.reasons : {};
  return (
    <>
      <table className="headline causes">
        <caption>Why the other households differ: the first calculation step where Recount and USDA part</caption>
        <thead>
          <tr>
            <th scope="col">Cause</th>
            <th scope="col" className="num">
              Households
            </th>
            <th scope="col" className="num">
              Share of compared
            </th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(causes).map(([cause, value]) => {
            const v = isObject(value) ? value : {};
            return (
              <tr key={cause} data-cause={cause}>
                <th scope="row">{cause}</th>
                <td className="num">{num(v.units) === null ? "—" : count(num(v.units) ?? 0)}</td>
                <td className="num">{num(v.share_of_compared) === null ? "—" : formatRate(num(v.share_of_compared) ?? 0)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="hint" data-testid="e1-coverage">
        Not compared:{" "}
        {Object.entries(excluded)
          .map(([why, n]) => `${why}: ${count(num(n) ?? 0)}`)
          .join("; ")}
        . Inconclusive (Recount declined to guess): {count(num(inconclusive.units) ?? 0)} households
        {num(inconclusive.share_of_eligible_population) === null
          ? ""
          : `, ${formatRate(num(inconclusive.share_of_eligible_population) ?? 0)} of the eligible population`}
        {Object.keys(reasons).length
          ? ` (${Object.entries(reasons)
              .map(([why, n]) => `${why}: ${count(num(n) ?? 0)}`)
              .join("; ")})`
          : ""}
        .
      </p>
    </>
  );
}

function Baseline({ baseline }: { baseline: Json }) {
  const exact = num(baseline.exact_match_rate);
  const within = num(baseline.within_5_dollars_rate);
  return (
    <p className="hint" data-testid="baseline">
      Regression floors (<code>evals/baseline.json</code>): later engine changes must keep E1's exact match at or above{" "}
      <span data-testid="floor-exact">{exact === null ? "—" : formatRate(exact)}</span> and within $5 at or above{" "}
      <span data-testid="floor-within">{within === null ? "—" : formatRate(within)}</span>; the qc-fidelity job fails
      otherwise.
    </p>
  );
}

/** A small Markdown subset (headings, lists, tables, bold, code) rendered as React elements. */
function inline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={i}>{part.slice(1, -1)}</code>;
    return part;
  });
}

export function NegativeResults({ markdown }: { markdown: string }) {
  const heading = useId();
  const blocks: ReactNode[] = [];
  const lines = markdown.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? "";
    if (line.startsWith("# ")) continue; // the section has its own heading
    if (line.startsWith("## ")) {
      blocks.push(<h3 key={i}>{inline(line.slice(3))}</h3>);
    } else if (line.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && (lines[i] ?? "").startsWith("- ")) items.push((lines[i++] ?? "").slice(2));
      i--;
      blocks.push(
        <ul key={i}>
          {items.map((item, j) => (
            <li key={j}>{inline(item)}</li>
          ))}
        </ul>,
      );
    } else if (line.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && (lines[i] ?? "").startsWith("|")) {
        const cells = (lines[i++] ?? "").split("|").slice(1, -1).map((c) => c.trim());
        if (!cells.every((c) => /^-+$/.test(c))) rows.push(cells);
      }
      i--;
      const [head, ...body] = rows;
      blocks.push(
        <div className="table-wrap" key={i}>
          <table>
            <thead>
              <tr>{head?.map((c, j) => <th key={j} scope="col">{inline(c)}</th>)}</tr>
            </thead>
            <tbody>
              {body.map((r, j) => (
                <tr key={j}>
                  {r.map((c, k) => (
                    <td key={k}>{inline(c)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else if (line.trim()) {
      blocks.push(<p key={i}>{inline(line)}</p>);
    }
  }
  return (
    <section className="negative" aria-labelledby={heading}>
      <h2 id={heading}>Negative results</h2>
      <p className="eval-file">
        <code>evals/NEGATIVE_RESULTS.md</code>, as committed
      </p>
      {blocks}
    </section>
  );
}
