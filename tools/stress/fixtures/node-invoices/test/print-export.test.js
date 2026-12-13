import { test } from "node:test";
import assert from "node:assert/strict";
import { createDb } from "../src/db.js";
import { createInvoice, cancelInvoice } from "../src/domain/invoices.js";
import { invoiceHtml } from "../src/domain/print.js";
import { exportMonth, documentsForMonth } from "../src/domain/accounting-export.js";
import { parseCsv, importCustomers } from "../src/domain/customer-import.js";
import { startApp } from "./helpers.js";

test("wydruk zawiera numer, strony, sumy i adnotację o zwolnieniu", () => {
  const db = createDb();
  const inv = createInvoice(db, { customerId: 3, issueDate: "2026-04-02", items: [{ productId: 8, quantity: 2 }, { productId: 1, quantity: 1 }] });
  const html = invoiceHtml(inv);
  assert.match(html, /Faktura VAT nr FV\/2026\/04\/0001/);
  assert.match(html, /Księgarnia Literka/);
  assert.match(html, /Biuro Plus/);
  assert.match(html, /art\. 43 ust\. 1/);
  assert.match(html, /726,94/);
});

test("eksport księgowy: wiersze z miesiąca, bez anulowanych, pola per stawka, suma kontrolna", () => {
  const db = createDb();
  createInvoice(db, { customerId: 1, issueDate: "2026-04-02", items: [{ productId: 1, quantity: 1 }, { productId: 7, quantity: 2 }] });
  const cancelled = createInvoice(db, { customerId: 1, issueDate: "2026-04-03", items: [{ productId: 6, quantity: 1 }] });
  cancelInvoice(db, cancelled.id, "duplikat");
  createInvoice(db, { customerId: 2, issueDate: "2026-05-01", items: [{ productId: 6, quantity: 1 }] });
  assert.equal(documentsForMonth(db, "2026", "04").length, 1);
  const xml = exportMonth(db, "2026", "04");
  assert.match(xml, /<K_19>21\.90<\/K_19>/);
  assert.match(xml, /<K_20>5\.04<\/K_20>/);
  assert.match(xml, /<K_17>22\.80<\/K_17>/);
  assert.match(xml, /<LiczbaWierszySprzedazy>1</);
  assert.match(xml, /<PodatekNalezny>6\.86</);
});

test("parser CSV: cudzysłowy, przecinki w polu, CRLF", () => {
  assert.deepEqual(parseCsv('a,b\r\n"x, y","z ""q"""\r\n'), [["a", "b"], ["x, y", 'z "q"']]);
  assert.deepEqual(parseCsv("a\n\nb"), [["a"], ["b"]]);
});

test("import klientów: poprawne dodane, błędne zgłoszone z numerem linii", () => {
  const db = createDb();
  const csv = "nazwa,nip,email,miasto,termin\nKwiaciarnia Róża,6462933516,roza@example.pl,Gdańsk,21\nZły NIP,1234567890,,,\nPiekarnia duplikat,5260250274,,,\n";
  const r = importCustomers(db, csv);
  assert.equal(r.imported, 1);
  assert.deepEqual(r.errors.map((e) => e.line), [3, 4]);
  assert.equal(db.customers.at(-1).paymentDays, 21);
});

test("API: wydruk, eksport i import", async () => {
  const app = await startApp();
  try {
    const inv = await app.call("POST", "/api/invoices", { customerId: 1, issueDate: "2026-04-02", items: [{ productId: 3, quantity: 1 }] });
    const print = await app.call("GET", `/api/invoices/${inv.data.id}/print`);
    assert.match(print.data, /<h1>Faktura VAT nr/);
    const xml = await app.call("GET", "/api/reports/export?year=2026&month=04");
    assert.match(xml.data, /<DowodSprzedazy>FV\/2026\/04\/0001</);
    assert.equal((await app.call("GET", "/api/reports/export?year=2026")).status, 400);
    const imp = await app.call("POST", "/api/customers/import", { csv: "nazwa,nip\nNowa firma,6462933516\n" });
    assert.equal(imp.data.imported, 1);
    assert.equal((await app.call("POST", "/api/customers/import", {})).status, 400);
  } finally {
    await app.close();
  }
});
