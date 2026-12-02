import { Calculator } from "./Calculator";

export function App() {
  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to the calculator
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
          <a href="#main" aria-current="page">
            Calculator
          </a>
        </nav>
      </header>

      <p className="notice" role="note">
        Recount is not an eligibility determination and not legal advice. It never lowers a benefit,
        creates a debt or closes a case: a person does. Demo households are constructed, not real
        people.
      </p>

      <main id="main">
        <Calculator />
      </main>

      <footer className="footer">
        <p>
          Amounts follow USDA's FY2027 cost-of-living tables and 7 CFR 273.8 to 273.10. Every line
          quotes the regulation it rests on.
        </p>
      </footer>
    </div>
  );
}
