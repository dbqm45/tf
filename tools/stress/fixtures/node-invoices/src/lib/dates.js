// Daty jako napisy RRRR-MM-DD (strefa Europe/Warsaw jest poza zakresem — aplikacja liczy w UTC).

export function today(now = new Date()) {
  return now.toISOString().slice(0, 10);
}

export function isDate(value) {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const d = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === value;
}

export function addDays(date, days) {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** Rok i miesiąc daty: { year: "2026", month: "03" }. */
export function yearMonth(date) {
  return { year: date.slice(0, 4), month: date.slice(5, 7) };
}

export function daysBetween(from, to) {
  const a = new Date(`${from}T00:00:00Z`).getTime();
  const b = new Date(`${to}T00:00:00Z`).getTime();
  return Math.round((b - a) / 86_400_000);
}
