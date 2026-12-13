import { test } from "node:test";
import assert from "node:assert/strict";
import { totalsByRate, grandTotals, isRate } from "../src/domain/vat.js";

const line = (net, vatRate) => ({ net, vatRate });

test("VAT liczony od sumy netto w stawce, nie od pozycji", () => {
  const byRate = totalsByRate([line(21.9, "23"), line(12.4, "23"), line(39, "5")]);
  assert.deepEqual(byRate, [
    { vatRate: "23", net: 34.3, vat: 7.89, gross: 42.19 },
    { vatRate: "5", net: 39, vat: 1.95, gross: 40.95 },
  ]);
});

test("kolejność stawek: 23, 8, 5, 0, zw", () => {
  const byRate = totalsByRate([line(350, "zw"), line(11.4, "8"), line(89, "23")]);
  assert.deepEqual(byRate.map((r) => r.vatRate), ["23", "8", "zw"]);
  assert.equal(byRate[2].vat, 0);
});

test("sumy faktury", () => {
  const totals = grandTotals(totalsByRate([line(89, "23"), line(11.4, "8")]));
  assert.deepEqual(totals, { net: 100.4, vat: 21.38, gross: 121.78 });
});

test("isRate", () => {
  assert.ok(isRate("23"));
  assert.ok(isRate("zw"));
  assert.ok(!isRate("7"));
});
