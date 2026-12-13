// Stawki VAT i sumy faktury. Zasada (art. 106e ustawy o VAT, w uproszczeniu): VAT liczy się od sumy netto
// pozycji w danej stawce, a nie od każdej pozycji osobno. "zw" — zwolnione, "0" — stawka 0%.
import { percentOf, sum, roundCents } from "../lib/money.js";

export const RATES = {
  "23": 23,
  "8": 8,
  "5": 5,
  "0": 0,
  zw: 0,
};

export const RATE_ORDER = ["23", "8", "5", "0", "zw"];

export function isRate(code) {
  return Object.prototype.hasOwnProperty.call(RATES, code);
}

/** Suma netto, VAT i brutto per stawka, w kolejności RATE_ORDER; pomija stawki bez pozycji. */
export function totalsByRate(lines) {
  const byRate = new Map();
  for (const line of lines) {
    const list = byRate.get(line.vatRate) || [];
    list.push(line.net);
    byRate.set(line.vatRate, list);
  }
  const result = [];
  for (const code of RATE_ORDER) {
    if (!byRate.has(code)) continue;
    const net = sum(byRate.get(code));
    const vat = percentOf(net, RATES[code]);
    result.push({ vatRate: code, net, vat, gross: roundCents(net + vat) });
  }
  return result;
}

export function grandTotals(byRate) {
  return {
    net: sum(byRate.map((r) => r.net)),
    vat: sum(byRate.map((r) => r.vat)),
    gross: sum(byRate.map((r) => r.gross)),
  };
}
