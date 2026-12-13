// Eksport miesiąca do programu księgowego: XML w uproszczonym układzie zbliżonym do JPK (sprzedaż).
// Program księgowy importuje plik raz w miesiącu; dokumenty anulowane nie wchodzą do eksportu.
import { yearMonth } from "../lib/dates.js";
import { sum } from "../lib/money.js";
import { RATE_ORDER } from "./vat.js";
import { STATUS } from "./invoices.js";
import { SELLER } from "../settings.js";

const xmlEsc = (s) => String(s ?? "").replace(/[<>&'"]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", "'": "&apos;", '"': "&quot;" })[c]);
const amount = (v) => v.toFixed(2);

// Pola K_ jak w ewidencji sprzedaży: podstawa i podatek dla każdej stawki.
const FIELDS = {
  "23": ["K_19", "K_20"],
  "8": ["K_17", "K_18"],
  "5": ["K_15", "K_16"],
  "0": ["K_13", null],
  zw: ["K_10", null],
};

export function documentsForMonth(db, year, month) {
  return db.invoices
    .filter((i) => i.status !== STATUS.CANCELLED)
    .filter((i) => {
      const ym = yearMonth(i.issueDate);
      return ym.year === year && ym.month === month;
    })
    .sort((a, b) => a.issueDate.localeCompare(b.issueDate) || a.number.localeCompare(b.number));
}

function rowXml(doc, lp) {
  const fields = [];
  for (const code of RATE_ORDER) {
    const r = doc.totalsByRate.find((x) => x.vatRate === code);
    if (!r) continue;
    const [base, tax] = FIELDS[code];
    fields.push(`<${base}>${amount(r.net)}</${base}>`);
    if (tax) fields.push(`<${tax}>${amount(r.vat)}</${tax}>`);
  }
  return `  <SprzedazWiersz>
    <LpSprzedazy>${lp}</LpSprzedazy>
    <NrKontrahenta>${xmlEsc(doc.buyer.nip)}</NrKontrahenta>
    <NazwaKontrahenta>${xmlEsc(doc.buyer.name)}</NazwaKontrahenta>
    <DowodSprzedazy>${xmlEsc(doc.number)}</DowodSprzedazy>
    <DataWystawienia>${doc.issueDate}</DataWystawienia>
    ${fields.join("\n    ")}
  </SprzedazWiersz>`;
}

export function exportMonth(db, year, month) {
  const docs = documentsForMonth(db, year, month);
  const taxTotal = sum(docs.map((d) => d.totals.vat));
  return `<?xml version="1.0" encoding="UTF-8"?>
<Ewidencja okres="${year}-${month}">
  <Podmiot><NIP>${SELLER.nip}</NIP><Nazwa>${xmlEsc(SELLER.name)}</Nazwa></Podmiot>
${docs.map((d, i) => rowXml(d, i + 1)).join("\n")}
  <SprzedazCtrl><LiczbaWierszySprzedazy>${docs.length}</LiczbaWierszySprzedazy><PodatekNalezny>${amount(taxTotal)}</PodatekNalezny></SprzedazCtrl>
</Ewidencja>
`;
}
