// Proste walidatory wejścia API. Każdy zwraca listę błędów (pustą, gdy wszystko jest w porządku).

export class ValidationError extends Error {
  constructor(errors) {
    super(errors.join("; "));
    this.name = "ValidationError";
    this.errors = errors;
  }
}

export function requireFields(obj, fields) {
  const errors = [];
  for (const f of fields) {
    if (obj == null || obj[f] === undefined || obj[f] === null || obj[f] === "") errors.push(`pole ${f} jest wymagane`);
  }
  return errors;
}

export function isPositiveInt(v) {
  return Number.isInteger(v) && v > 0;
}

export function isNip(value) {
  if (typeof value !== "string") return false;
  const digits = value.replace(/[-\s]/g, "");
  if (!/^\d{10}$/.test(digits)) return false;
  const w = [6, 5, 7, 2, 3, 4, 5, 6, 7];
  const sum = w.reduce((acc, weight, i) => acc + weight * Number(digits[i]), 0);
  return sum % 11 === Number(digits[9]);
}

export function isEmail(value) {
  return typeof value === "string" && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
}

export function assertValid(errors) {
  if (errors.length) throw new ValidationError(errors);
}
