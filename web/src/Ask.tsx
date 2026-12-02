import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";

import { askRecount, type AskAnswer, type AskOutcome, type Household, type Options } from "./api";
import { formatCents } from "./money";

// The server checks every [LINE | EXCERPT] citation before it returns an answer.
const CITATION = /\[\s*((?:SNAP|ROUND)\.[A-Z0-9_]+)\s*\|\s*(REG-[A-Za-z0-9.-]*[A-Za-z0-9])\s*\]/g;

const anchor = (lineId: string) => `ask-line-${lineId.replace(/[^A-Za-z0-9_-]/g, "-")}`;

type Request = { household: Household; options: Options } | string;

export function Ask({ request }: { request: Request }) {
  const uid = useId();
  const [question, setQuestion] = useState("");
  const [outcome, setOutcome] = useState<AskOutcome | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const latest = useRef(0);

  // An answer belongs to the household it was asked about: any edit retires it.
  const key = typeof request === "string" ? request : JSON.stringify(request);
  useEffect(() => {
    latest.current += 1;
    setProblem(null);
    setOutcome(null);
    setBusy(false);
    setActive(null);
  }, [key]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const ticket = ++latest.current;
    setOutcome(null);
    setActive(null);
    if (question.trim() === "") {
      setProblem("Type a question first.");
      return;
    }
    if (typeof request === "string") {
      setProblem(`Fix the household first: ${request}`);
      return;
    }
    setProblem(null);
    setBusy(true);
    try {
      const next = await askRecount(question, request.household, request.options);
      if (ticket === latest.current) setOutcome(next);
    } catch (e) {
      if (ticket === latest.current) setOutcome({ kind: "error", message: `Asking failed: ${(e as Error).message}` });
    } finally {
      if (ticket === latest.current) setBusy(false);
    }
  }

  const id = (name: string) => `${uid}-${name}`;
  return (
    <section className="panel ask-panel" aria-labelledby={id("title")}>
      <h2 id={id("title")}>Ask Recount</h2>
      <p className="lede">
        Ask why this household's amount is what it is. An LLM explains the calculator's cited lines for the household
        above. It never does the arithmetic, and when its answer cannot be checked against those lines it declines.
      </p>
      <form onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor={id("question")}>Your question</label>
          <textarea
            id={id("question")}
            rows={3}
            maxLength={1000}
            value={question}
            placeholder="Why is this benefit $673 and not more?"
            onChange={(e) => {
              // An answer belongs to the question it was asked for: editing retires it too.
              latest.current += 1;
              setProblem(null);
              setOutcome(null);
              setBusy(false);
              setActive(null);
              setQuestion(e.target.value);
            }}
          />
        </div>
        <button type="submit" className="primary" disabled={busy}>
          {busy ? "Asking…" : "Ask"}
        </button>
      </form>
      <div aria-live="polite">
        {problem ? (
          <p className="error" role="alert">
            {problem}
          </p>
        ) : null}
        {outcome?.kind === "not_configured" ? (
          <div className="ask-unavailable" role="status" data-testid="ask-not-configured">
            <p className="ask-unavailable-title">Ask Recount is not available here</p>
            <p>{outcome.message}</p>
          </div>
        ) : null}
        {outcome?.kind === "error" ? (
          <p className="error" role="alert">
            {outcome.message}
          </p>
        ) : null}
        {outcome?.kind === "answer" ? <AnswerView body={outcome.body} active={active} onCite={setActive} /> : null}
      </div>
    </section>
  );
}

function AnswerView({
  body,
  active,
  onCite,
}: {
  body: AskAnswer;
  active: string | null;
  onCite: (lineId: string) => void;
}) {
  if (body.status === "declined") {
    return (
      <div className="ask-declined" role="status" data-testid="ask-declined">
        <p>{body.answer}</p>
        <p className="hint">{body.notice}</p>
      </div>
    );
  }
  return (
    <div className="ask-answer" data-testid="ask-answer">
      {body.answer
        .split(/\n+/)
        .filter((p) => p.trim() !== "")
        .map((paragraph, i) => (
          <p key={i}>{withCitations(paragraph, onCite)}</p>
        ))}
      <p className="hint">{body.notice}</p>
      <h3>Cited lines</h3>
      <ol className="lines cited-lines">
        {body.citations.map((c) => (
          <li
            key={`${c.line_id}|${c.excerpt_id}`}
            id={anchor(c.line_id)}
            className={`line cited${active === c.line_id ? " active" : ""}`}
            data-cited={c.line_id}
          >
            <div className="line-head">
              <span className="line-label">{c.label}</span>
              <span className="line-amount">{formatCents(c.amount_cents)}</span>
            </div>
            <p className="line-note">
              <span className="cite">{c.rule}</span> · <code>{c.line_id}</code> · <code>{c.excerpt_id}</code>
            </p>
            <blockquote cite={c.excerpt_id}>{c.excerpt}</blockquote>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Turns each [LINE | EXCERPT] in the answer into a link to that cited line. */
function withCitations(paragraph: string, onCite: (lineId: string) => void): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of paragraph.matchAll(CITATION)) {
    const [whole, lineId = "", excerptId = ""] = match;
    const at = match.index ?? 0;
    if (at > last) parts.push(paragraph.slice(last, at));
    parts.push(
      <a
        key={`${at}-${lineId}`}
        className="cite-chip"
        href={`#${anchor(lineId)}`}
        data-cite={lineId}
        onClick={() => onCite(lineId)}
      >
        {lineId} · {excerptId}
      </a>,
    );
    last = at + whole.length;
  }
  if (last < paragraph.length) parts.push(paragraph.slice(last));
  return parts;
}
