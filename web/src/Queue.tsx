import { useEffect, useId, useState } from "react";

import { fetchQueue, type Outcome, type Queue as QueueBody } from "./api";
import { formatCents } from "./money";
import { AppealPicker, useAppeals } from "./WhoElse";

function isOutcome(o: unknown): o is Outcome {
  return typeof o === "object" && o !== null;
}

function outcome(o: Outcome | null | undefined): string {
  if (!isOutcome(o)) return "missing";
  if (o.allotment_cents == null) return o.status ?? "—";
  return o.status === "ELIGIBLE" ? formatCents(o.allotment_cents) : `${o.status} ${formatCents(o.allotment_cents)}`;
}

/** Over-paid, disputed and inconclusive cases. Listed only: there is deliberately no control to act on them. */
export function Queue() {
  const { appeals, appeal, setAppeal, error: listError } = useAppeals();
  const [queue, setQueue] = useState<QueueBody | null>(null);
  const [error, setError] = useState("");
  const heading = useId();
  const overpaid = useId();
  const inconclusive = useId();
  const disputed = useId();
  const verify = useId();

  useEffect(() => {
    if (!appeal) return;
    let current = true; // a slow answer for an earlier appeal is dropped
    setQueue(null);
    setError("");
    fetchQueue(appeal)
      .then((body) => current && setQueue(body))
      .catch((e: unknown) => current && setError(String(e)));
    return () => {
      current = false;
    };
  }, [appeal]);

  const failure = error || listError;
  // A case without both engine outcomes cannot be shown as checked, even if the API missed it.
  const broken = queue?.disagreements.some((c) => !isOutcome(c.fixed) || !isOutcome(c.reference));
  const problem = queue?.error || (broken ? "a disagreement is missing an engine outcome" : null);
  return (
    <section className="panel page" aria-labelledby={heading} data-testid="queue">
      <h1 id={heading}>Caseworker queue</h1>
      <AppealPicker appeals={appeals} appeal={appeal} onChange={setAppeal} />
      {failure ? (
        <p className="error" role="alert">
          {failure}
        </p>
      ) : null}
      {queue ? (
        <>
          <p className="notice" role="note" data-testid="queue-action">
            {queue.action}
          </p>
          {problem ? (
            <p className="error" role="alert" data-testid="queue-error">
              The published queue cannot be trusted ({problem}). Check the run files before relying on the lists
              below.
            </p>
          ) : null}

          <h2 id={overpaid}>Over-paid ({queue.overpaid.length})</h2>
          {queue.overpaid.length === 0 ? (
            problem ? null : (
              <p className="empty">
                No household in {appeal}'s lookback was paid more than the fixed engine and the reference agree on.
              </p>
            )
          ) : (
            <div className="table-wrap">
              <table aria-labelledby={overpaid}>
                <thead>
                  <tr>
                    <th scope="col">Determination</th>
                    <th scope="col" className="num">
                      Issued
                    </th>
                    <th scope="col" className="num">
                      Fixed engine
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {queue.overpaid.map((c) => (
                    <tr key={c.record}>
                      <th scope="row">{c.record}</th>
                      <td className="num">{c.issued_cents == null ? "—" : formatCents(c.issued_cents)}</td>
                      <td className="num">{c.correct_cents == null ? "—" : formatCents(c.correct_cents)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h2 id={verify}>Paid more only if a person verifies ({queue.needs_verification.length})</h2>
          <p className="hint">
            These households would get more under the fix if their actual shelter costs are verified (7 CFR
            273.9(d)(6)(i)). Recount proposes nothing until a person checks.
          </p>
          {queue.needs_verification.length === 0 ? (
            problem ? null : <p className="empty">None in this run.</p>
          ) : (
            <div className="table-wrap">
              <table aria-labelledby={verify}>
                <thead>
                  <tr>
                    <th scope="col">Determination</th>
                    <th scope="col" className="num">
                      Issued
                    </th>
                    <th scope="col" className="num">
                      If costs are verified
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {queue.needs_verification.map((c) => (
                    <tr key={c.record}>
                      <th scope="row">{c.record}</th>
                      <td className="num">{formatCents(c.issued_cents)}</td>
                      <td className="num">{formatCents(c.if_costs_verified_cents)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h2 id={disputed}>Engines disagree ({queue.disagreements.length})</h2>
          <p className="hint">
            The fixed engine and the independent reference give different answers, so Recount proposes nothing. A
            person works out which is right.
          </p>
          {queue.disagreements.length === 0 ? (
            problem ? null : <p className="empty">None: the two engines agreed on every month.</p>
          ) : (
            <div className="table-wrap">
              <table aria-labelledby={disputed}>
                <thead>
                  <tr>
                    <th scope="col">Determination</th>
                    <th scope="col" className="num">
                      Issued
                    </th>
                    <th scope="col" className="num">
                      Fixed engine
                    </th>
                    <th scope="col" className="num">
                      Reference
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {queue.disagreements.map((c) => (
                    <tr key={c.record}>
                      <th scope="row">{c.record}</th>
                      <td className="num">{formatCents(c.issued_cents)}</td>
                      <td className="num">{outcome(c.fixed)}</td>
                      <td className="num">{outcome(c.reference)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h2 id={inconclusive}>Inconclusive ({queue.inconclusive.length})</h2>
          <p className="hint">
            The federal formula alone cannot settle these: a state option or a fact the record does not hold decides
            them. A person looks at each one.
          </p>
          {queue.inconclusive.length === 0 ? (
            problem ? null : <p className="empty">None.</p>
          ) : (
            <div className="table-wrap">
              <table aria-labelledby={inconclusive}>
                <thead>
                  <tr>
                    <th scope="col">Determination</th>
                    <th scope="col">Issued / fixed / reference</th>
                    <th scope="col">Why</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.inconclusive.map((c) => (
                    <tr key={c.record}>
                      <th scope="row">{c.record}</th>
                      <td>
                        {c.issued ?? "—"} / {c.fixed ?? "—"} / {c.reference ?? "—"}
                      </td>
                      <td>{c.reasons && c.reasons.length > 0 ? c.reasons.join("; ") : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      ) : null}
    </section>
  );
}
