// Numeracja dokumentów: PREFIKS/RRRR/MM/NNNN, osobny licznik dla każdego prefiksu i miesiąca wystawienia.
import { yearMonth } from "../lib/dates.js";

export function nextNumber(db, prefix, issueDate) {
  const { year, month } = yearMonth(issueDate);
  const key = `${prefix}/${year}/${month}`;
  const n = (db.sequences.get(key) || 0) + 1;
  db.sequences.set(key, n);
  return `${key}/${String(n).padStart(4, "0")}`;
}

export function parseNumber(number) {
  const m = /^([A-Z]+)\/(\d{4})\/(\d{2})\/(\d{4})$/.exec(number || "");
  return m ? { prefix: m[1], year: m[2], month: m[3], seq: Number(m[4]) } : null;
}
