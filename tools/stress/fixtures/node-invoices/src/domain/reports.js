// Raporty: rejestr sprzedaży za miesiąc (do księgowej) i należności po terminie.
import { yearMonth, daysBetween, today } from "../lib/dates.js";
import { sum } from "../lib/money.js";
import { RATE_ORDER } from "./vat.js";
import { STATUS, outstanding } from "./invoices.js";

/** Rejestr sprzedaży: jedna linia na fakturę z sumami per stawka; anulowane pomijane. */
export function salesRegister(db, year, month) {
  const rows = db.invoices
    .filter((i) => i.status !== STATUS.CANCELLED)
    .filter((i) => {
      const ym = yearMonth(i.issueDate);
      return ym.year === year && ym.month === month;
    })
    .sort((a, b) => a.number.localeCompare(b.number))
    .map((i) => {
      const row = { number: i.number, issueDate: i.issueDate, buyer: i.buyer.name, nip: i.buyer.nip };
      for (const code of RATE_ORDER) {
        const r = i.totalsByRate.find((x) => x.vatRate === code);
        row[`net_${code}`] = r ? r.net : 0;
        row[`vat_${code}`] = r ? r.vat : 0;
      }
      row.gross = i.totals.gross;
      return row;
    });
  const totals = { gross: sum(rows.map((r) => r.gross)) };
  return { year, month, rows, totals };
}

export function overdue(db, asOf = today()) {
  return db.invoices
    .filter((i) => [STATUS.ISSUED, STATUS.SENT].includes(i.status) && outstanding(i) > 0 && i.dueDate < asOf)
    .map((i) => ({ id: i.id, number: i.number, buyer: i.buyer.name, dueDate: i.dueDate, daysLate: daysBetween(i.dueDate, asOf), outstanding: outstanding(i) }))
    .sort((a, b) => b.daysLate - a.daysLate);
}
