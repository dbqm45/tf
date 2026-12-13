import { test } from "node:test";
import assert from "node:assert/strict";
import { createDb } from "../src/db.js";
import { createInvoice, markSent, cancelInvoice, outstanding } from "../src/domain/invoices.js";
import { addPayment } from "../src/domain/payments.js";
import { ValidationError } from "../src/lib/validate.js";

// Produkty z danych startowych: 1 papier 21,90 (23%), 3 segregator 12,40 (23%), 4 kalendarz 39,00 (5%),
// 6 kawa 89,00 (23%), 7 woda 11,40 (8%), 8 szkolenie 350,00 (zw).

test("wystawienie faktury: pozycje, sumy per stawka, numer, termin", () => {
  const db = createDb();
  const inv = createInvoice(db, { customerId: 1, issueDate: "2026-03-10", items: [{ productId: 1, quantity: 3 }, { productId: 4, quantity: 2 }, { productId: 8, quantity: 1 }] });
  assert.equal(inv.number, "FV/2026/03/0001");
  assert.equal(inv.dueDate, "2026-03-24");
  assert.equal(inv.lines[0].net, 65.7);
  assert.deepEqual(inv.totalsByRate, [
    { vatRate: "23", net: 65.7, vat: 15.11, gross: 80.81 },
    { vatRate: "5", net: 78, vat: 3.9, gross: 81.9 },
    { vatRate: "zw", net: 350, vat: 0, gross: 350 },
  ]);
  assert.deepEqual(inv.totals, { net: 493.7, vat: 19.01, gross: 512.71 });
  assert.equal(inv.status, "issued");
});

test("cena z katalogu jest zamrożona na fakturze", () => {
  const db = createDb();
  const inv = createInvoice(db, { customerId: 2, issueDate: "2026-03-10", items: [{ productId: 6, quantity: 1 }] });
  db.products[5].price = 99;
  assert.equal(inv.lines[0].unitPrice, 89);
});

test("walidacja: brak pozycji, zły produkt, ułamkowa ilość, nieznany klient", () => {
  const db = createDb();
  assert.throws(() => createInvoice(db, { customerId: 1, items: [] }), ValidationError);
  assert.throws(() => createInvoice(db, { customerId: 1, items: [{ productId: 99, quantity: 1 }] }), /nieznany produkt/);
  assert.throws(() => createInvoice(db, { customerId: 1, items: [{ productId: 1, quantity: 1.5 }] }), /ilość/);
  assert.throws(() => createInvoice(db, { customerId: 42, items: [{ productId: 1, quantity: 1 }] }), /nieznany klient/);
});

test("anulować można tylko niewysłaną", () => {
  const db = createDb();
  const a = createInvoice(db, { customerId: 1, issueDate: "2026-03-10", items: [{ productId: 1, quantity: 1 }] });
  assert.throws(() => cancelInvoice(db, a.id), /powód/);
  assert.equal(cancelInvoice(db, a.id, "pomyłka").status, "cancelled");
  const b = createInvoice(db, { customerId: 1, issueDate: "2026-03-10", items: [{ productId: 1, quantity: 1 }] });
  markSent(db, b.id);
  assert.throws(() => cancelInvoice(db, b.id, "pomyłka"), /korektą/);
});

test("płatności: częściowa, pełna, nadpłata odrzucona", () => {
  const db = createDb();
  const inv = createInvoice(db, { customerId: 1, issueDate: "2026-03-10", items: [{ productId: 6, quantity: 1 }] });
  assert.equal(inv.totals.gross, 109.47);
  addPayment(db, inv.id, { amount: 50, date: "2026-03-12" });
  assert.equal(outstanding(inv), 59.47);
  assert.throws(() => addPayment(db, inv.id, { amount: 60 }), /saldo/);
  addPayment(db, inv.id, { amount: 59.47 });
  assert.equal(inv.status, "paid");
});
