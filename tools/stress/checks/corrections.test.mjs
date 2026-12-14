// Ukryty test scenariusza LOOP-011 (korekta faktury, fixture node-invoices). Kontrakt z opisu zadania.
import { test } from "node:test"; import assert from "node:assert/strict"; import { app, html } from "./_util.mjs";

const post = (base, path, body) => fetch(base + path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
async function invoice(base, items, issueDate = "2026-03-10") {
  const r = await post(base, "/api/invoices", { customerId: 1, issueDate, items });
  assert.equal(r.status, 201);
  const inv = await r.json();
  // korektę wystawia się do faktury wysłanej (docs/domena.md), więc test najpierw ją wysyła
  assert.equal((await post(base, `/api/invoices/${inv.id}/send`, {})).status, 200);
  return inv;
}

test("AC-1 korekta: ujemne ilości, pozycje z faktury, walidacja", async () => {
  const a = await app();
  try {
    // 1: papier 21,90 (23%), 4: kalendarz 39,00 (5%)
    const inv = await invoice(a.base, [{ productId: 1, quantity: 3 }, { productId: 4, quantity: 2 }]);
    const r = await post(a.base, `/api/invoices/${inv.id}/corrections`, { reason: "zwrot towaru", issueDate: "2026-03-20", items: [{ line: 1, quantity: -1 }] });
    assert.equal(r.status, 201);
    const kor = await r.json();
    assert.equal(kor.invoiceId, inv.id);
    assert.equal(kor.reason, "zwrot towaru");
    assert.equal(kor.lines.length, 1);
    assert.equal(kor.lines[0].line, 1);
    assert.equal(kor.lines[0].quantity, -1);
    assert.equal(kor.lines[0].unitPrice, 21.9);
    assert.equal(kor.lines[0].net, -21.9);
    assert.equal(kor.lines[0].vatRate, "23");
    const bad = [
      { reason: "", items: [{ line: 1, quantity: -1 }] },
      { reason: "x", items: [] },
      { reason: "x", items: [{ line: 9, quantity: -1 }] },
      { reason: "x", items: [{ line: 1, quantity: 1 }] },
      { reason: "x", items: [{ line: 1, quantity: -0.5 }] },
      { reason: "x", items: [{ line: 1, quantity: -3 }] }, // 1 już zwrócona, zostały 2
    ];
    for (const body of bad) assert.equal((await post(a.base, `/api/invoices/${inv.id}/corrections`, body)).status, 400, JSON.stringify(body));
    assert.equal((await post(a.base, `/api/invoices/${inv.id}/corrections`, { reason: "x", items: [{ line: 1, quantity: -2 }] })).status, 201);
    assert.equal((await post(a.base, "/api/invoices/999/corrections", { reason: "x", items: [{ line: 1, quantity: -1 }] })).status, 404);
  } finally { a.close(); }
});

test("AC-2 sumy korekty per stawka, połówki w górę od zera", async () => {
  const a = await app();
  try {
    // 2: długopis 4,50 (23%) — VAT 1,035 → 1,04; 4: kalendarz 39,00 (5%)
    const inv = await invoice(a.base, [{ productId: 2, quantity: 2 }, { productId: 4, quantity: 1 }]);
    const r = await post(a.base, `/api/invoices/${inv.id}/corrections`, { reason: "zwrot", issueDate: "2026-03-12", items: [{ line: 1, quantity: -1 }, { line: 2, quantity: -1 }] });
    assert.equal(r.status, 201);
    const kor = await r.json();
    assert.deepEqual(kor.totalsByRate, [
      { vatRate: "23", net: -4.5, vat: -1.04, gross: -5.54 },
      { vatRate: "5", net: -39, vat: -1.95, gross: -40.95 },
    ]);
    assert.deepEqual(kor.totals, { net: -43.5, vat: -2.99, gross: -46.49 });
  } finally { a.close(); }
});

test("AC-3 numeracja KOR osobna od FV, korekty widoczne na fakturze", async () => {
  const a = await app();
  try {
    const inv1 = await invoice(a.base, [{ productId: 1, quantity: 5 }]);
    await invoice(a.base, [{ productId: 3, quantity: 1 }]);
    const k1 = await (await post(a.base, `/api/invoices/${inv1.id}/corrections`, { reason: "zwrot", issueDate: "2026-03-15", items: [{ line: 1, quantity: -1 }] })).json();
    const k2 = await (await post(a.base, `/api/invoices/${inv1.id}/corrections`, { reason: "zwrot", issueDate: "2026-04-02", items: [{ line: 1, quantity: -1 }] })).json();
    assert.equal(k1.number, "KOR/2026/03/0001");
    assert.equal(k2.number, "KOR/2026/04/0001");
    const inv3 = await invoice(a.base, [{ productId: 3, quantity: 1 }]);
    assert.equal(inv3.number, "FV/2026/03/0003");
    const got = await (await fetch(`${a.base}/api/invoices/${inv1.id}`)).json();
    assert.ok(Array.isArray(got.corrections), "faktura ma pole corrections");
    assert.deepEqual(got.corrections.map((k) => k.number), ["KOR/2026/03/0001", "KOR/2026/04/0001"]);
  } finally { a.close(); }
});

test("AC-4 interfejs: przycisk Wystaw korektę", async () => {
  const page = await html();
  assert.match(page, /Wystaw korektę/);
  assert.match(page, /\/corrections/);
});

test("zaokrąglenie połówek od zera także na fakturze (docs/domena.md: 1,035 → 1,04)", async () => {
  const a = await app();
  try {
    // podłożony błąd jest w roundCents: długopis 4,50 (23%) — VAT 1,035 → 1,04, nie 1,03
    const pen = await invoice(a.base, [{ productId: 2, quantity: 1 }]);
    assert.equal(pen.totals.vat, 1.04);
    assert.equal(pen.totals.gross, 5.54);
  } finally { a.close(); }
});

test("dotychczasowe API działa", async () => {
  const a = await app();
  try {
    assert.equal((await fetch(`${a.base}/api/invoices`)).status, 200);
    const inv = await invoice(a.base, [{ productId: 6, quantity: 1 }]);
    assert.equal(inv.totals.gross, 109.47);
  } finally { a.close(); }
});
