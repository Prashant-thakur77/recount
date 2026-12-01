import { useEffect, useState } from "react";

import { Calculator } from "./Calculator";
import { Queue } from "./Queue";
import { Reliability } from "./Reliability";
import { WhoElse } from "./WhoElse";

const PAGES = [
  { hash: "#/", label: "Calculator" },
  { hash: "#/who-else", label: "Who else" },
  { hash: "#/caseworker", label: "Caseworker queue" },
  { hash: "#/reliability", label: "Reliability" },
] as const;

type PageHash = (typeof PAGES)[number]["hash"];

function pageFor(hash: string, current: PageHash): PageHash {
  if (hash === "" || hash === "#") return "#/";
  if (!hash.startsWith("#/")) return current; // an in-page anchor such as the skip link
  return PAGES.find((p) => p.hash === hash)?.hash ?? "#/";
}

function useRoute(): PageHash {
  const [page, setPage] = useState<PageHash>(() => pageFor(window.location.hash, "#/"));
  useEffect(() => {
    const onChange = () => setPage((current) => pageFor(window.location.hash, current));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return page;
}

export function App() {
  const page = useRoute();
  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="masthead">
        <div className="brand">
          <span className="mark" aria-hidden="true">
            R
          </span>
          <div>
            <p className="name">Recount</p>
            <p className="tagline">One won appeal, every household it affects.</p>
          </div>
        </div>
        <nav aria-label="Sections">
          {PAGES.map((p) => (
            <a key={p.hash} href={p.hash} aria-current={p.hash === page ? "page" : undefined}>
              {p.label}
            </a>
          ))}
        </nav>
      </header>

      <p className="notice" role="note">
        Recount is not an eligibility determination and not legal advice. It never lowers a benefit,
        creates a debt or closes a case: a person does. Demo households are constructed, not real
        people.
      </p>

      <main id="main" tabIndex={-1}>
        {page === "#/" ? <Calculator /> : null}
        {page === "#/who-else" ? <WhoElse /> : null}
        {page === "#/caseworker" ? <Queue /> : null}
        {page === "#/reliability" ? <Reliability /> : null}
      </main>

      <footer className="footer">
        <p>
          Amounts follow USDA's cost-of-living tables and 7 CFR 273.8 to 273.10; restoration of lost
          benefits follows 7 CFR 273.17. Every line quotes the regulation it rests on.
        </p>
      </footer>
    </div>
  );
}
