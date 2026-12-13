import { test } from "node:test";
import assert from "node:assert/strict";
import { startApp } from "./helpers.js";

test("API faktur: wystawienie, odczyt, lista, wysyłka, historia", async () => {
  const app = await startApp();
  try {
    const created = await app.call("POST", "/api/invoices", { customerId: 3, issueDate: "2026-05-04", items: [{ productId: 5, quantity: 2 }, { productId: 7, quantity: 5 }] });
    assert.equal(created.status, 201);
    assert.equal(created.data.number, "FV/2026/05/0001");
    assert.equal(created.data.totals.gross, 166.35);
    const got = await app.call("GET", `/api/invoices/${created.data.id}`);
    assert.equal(got.data.outstanding, 166.35);
    const list = await app.call("GET", "/api/invoices?customerId=3");
    assert.equal(list.data.length, 1);
    assert.equal((await app.call("POST", `/api/invoices/${created.data.id}/send`)).data.status, "sent");
    const history = await app.call("GET", `/api/invoices/${created.data.id}/history`);
    assert.deepEqual(history.data.map((e) => e.type), ["invoice.issued", "invoice.sent"]);
  } finally {
    await app.close();
  }
});

test("API: błędy 400, 404, 405", async () => {
  const app = await startApp();
  try {
    assert.equal((await app.call("POST", "/api/invoices", { customerId: 1, items: [] })).status, 400);
    assert.equal((await app.call("GET", "/api/invoices/999")).status, 404);
    assert.equal((await app.call("POST", "/api/invoices/999/payments", { amount: 1 })).status, 404);
    assert.equal((await app.call("DELETE", "/api/invoices/1")).status, 405);
    assert.equal((await app.call("GET", "/api/nic")).status, 404);
  } finally {
    await app.close();
  }
});

test("API klientów i produktów", async () => {
  const app = await startApp();
  try {
    assert.equal((await app.call("GET", "/api/customers?q=literka")).data.length, 1);
    const bad = await app.call("POST", "/api/customers", { name: "X", nip: "1234567890" });
    assert.equal(bad.status, 400);
    assert.equal((await app.call("POST", "/api/products", { sku: "T1", name: "Taśma", price: 3.2, vatRate: "23" })).status, 201);
    assert.equal((await app.call("POST", "/api/products", { sku: "T2", name: "Taśma", price: 3.2, vatRate: "7" })).status, 400);
  } finally {
    await app.close();
  }
});

test("raporty: rejestr sprzedaży (JSON i CSV) i należności po terminie", async () => {
  const app = await startApp();
  try {
    await app.call("POST", "/api/invoices", { customerId: 2, issueDate: "2026-06-01", items: [{ productId: 3, quantity: 10 }] });
    const reg = await app.call("GET", "/api/reports/sales?year=2026&month=06");
    assert.equal(reg.data.rows.length, 1);
    assert.equal(reg.data.rows[0].net_23, 124);
    assert.equal(reg.data.rows[0].vat_23, 28.52);
    const csv = await app.call("GET", "/api/reports/sales?year=2026&month=06&format=csv");
    assert.match(csv.data, /^number,issueDate,buyer,nip,net_23/);
    const late = await app.call("GET", "/api/reports/overdue?asOf=2026-07-01");
    assert.equal(late.data[0].daysLate, 23);
    assert.equal((await app.call("GET", "/api/reports/sales?year=26")).status, 400);
  } finally {
    await app.close();
  }
});

test("strona główna jest serwowana", async () => {
  const app = await startApp();
  try {
    const res = await fetch(app.base + "/");
    assert.match(await res.text(), /<h1>Faktury<\/h1>/);
  } finally {
    await app.close();
  }
});
