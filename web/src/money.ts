// Dollars typed by a person <-> integer cents, without floating-point arithmetic on money.

export function formatCents(cents: number): string {
  const sign = cents < 0 ? "−" : "";
  const abs = Math.abs(cents);
  const dollars = Math.trunc(abs / 100).toLocaleString("en-US");
  return `${sign}$${dollars}.${String(abs % 100).padStart(2, "0")}`;
}

/**
 * "1,779.5" -> 177950; "" -> 0; null for anything that is not a dollar amount.
 * Commas are accepted only as thousands separators ("1,250"), so a typo such as "1,50"
 * is an error rather than $150.
 */
export function parseDollars(text: string): number | null {
  const clean = text.trim().replace(/^\$\s*/, "");
  if (clean === "") return 0;
  const match = /^(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?$/.exec(clean);
  if (!match) return null;
  const whole = (match[1] ?? "").replace(/,/g, "");
  const cents = Number(whole) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
  return Number.isSafeInteger(cents) ? cents : null;
}

/** 177900 -> "1779"; 20566 -> "205.66"; 0 or null -> "". */
export function centsToInput(cents: number | null | undefined): string {
  if (!cents) return "";
  const whole = Math.trunc(cents / 100);
  const rest = cents % 100;
  return rest === 0 ? String(whole) : `${whole}.${String(rest).padStart(2, "0")}`;
}
