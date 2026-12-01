// JSON helpers that keep integer amounts exact beyond JavaScript's 2^53 limit.

/** Quote integer literals of 16 or more digits so JSON.parse keeps them exact as strings. */
export function parseExact(line: string): any {
  return JSON.parse(line.replace(/([:[,]\s*)(-?\d{16,})(?=\s*[,}\]])/g, '$1"$2"'));
}

/** A BigInt amount written as a JSON number, or null. */
export const amountJson = (value: bigint | null): string => (value === null ? "null" : value.toString());
