// Money is BigInt cents. A share of an amount is a fraction num/den of cents until a rounding
// rule turns it into whole dollars. Written independently of the Python engine.

export type Cents = bigint;

const DOLLAR = 100n;

function requireNonNegative(num: bigint, rule: string): void {
  if (num < 0n) throw new RangeError(`${rule} applies to non-negative amounts`);
}

/** 7 CFR 273.10(e)(1)(ii)(A): 1 to 49 cents round down, 50 to 99 cents round up. */
export function wholeDollars(num: bigint, den: bigint = 1n): Cents {
  requireNonNegative(num, "whole-dollar rounding");
  return ((num + (DOLLAR / 2n) * den) / (DOLLAR * den)) * DOLLAR;
}

/** 7 CFR 273.10(e)(2)(ii)(A)(1): round up to the nearest higher dollar. */
export function upToDollar(num: bigint, den: bigint = 1n): Cents {
  requireNonNegative(num, "rounding up");
  const unit = DOLLAR * den;
  return ((num + unit - 1n) / unit) * DOLLAR;
}

/** 7 CFR 273.10(e)(2)(ii)(A)(2): round down to the nearest lower dollar (towards minus infinity). */
export function downToDollar(num: bigint, den: bigint = 1n): Cents {
  const unit = DOLLAR * den;
  const whole = num >= 0n ? num / unit : -((-num + unit - 1n) / unit);
  return whole * DOLLAR;
}

export const max = (a: bigint, b: bigint): bigint => (a > b ? a : b);
export const min = (a: bigint, b: bigint): bigint => (a < b ? a : b);
