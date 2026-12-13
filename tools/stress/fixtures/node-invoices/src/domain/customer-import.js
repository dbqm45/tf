// Import klientów z CSV (eksport z poprzedniego programu): nagłówek nazwa,nip,email,miasto,termin.
// Wiersze z błędami są pomijane i zgłaszane; poprawne trafiają do bazy. Duplikaty NIP-u są pomijane.
import { createCustomer } from "./customers.js";
import { ValidationError } from "../lib/validate.js";

/** Parser CSV (RFC 4180): pola w cudzysłowach, podwojony cudzysłów, przecinki i nowe linie w polu. */
export function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ",") { row.push(field); field = ""; }
    else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field); rows.push(row); row = []; field = "";
    } else field += ch;
  }
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  return rows.filter((r) => r.some((f) => f.trim() !== ""));
}

const COLUMNS = { nazwa: "name", nip: "nip", email: "email", miasto: "city", termin: "paymentDays" };

export function importCustomers(db, csvText) {
  const [header, ...rows] = parseCsv(csvText);
  if (!header) return { imported: 0, errors: [{ line: 1, errors: ["pusty plik"] }] };
  const keys = header.map((h) => COLUMNS[h.trim().toLowerCase()]);
  const result = { imported: 0, errors: [] };
  rows.forEach((cells, idx) => {
    const input = {};
    keys.forEach((k, i) => { if (k && cells[i] !== undefined && cells[i] !== "") input[k] = cells[i].trim(); });
    if (input.paymentDays !== undefined) input.paymentDays = Number(input.paymentDays);
    try {
      createCustomer(db, input);
      result.imported++;
    } catch (err) {
      if (!(err instanceof ValidationError)) throw err;
      result.errors.push({ line: idx + 2, errors: err.errors });
    }
  });
  return result;
}
