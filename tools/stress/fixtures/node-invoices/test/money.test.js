import { test } from "node:test";
import assert from "node:assert/strict";
import { roundCents, sum, multiply, percentOf, formatPLN, isAmount, inWordsShort } from "../src/lib/money.js";

test("roundCents zaokrągla do grosza", () => {
  assert.equal(roundCents(10.004), 10);
  assert.equal(roundCents(10.006), 10.01);
  assert.equal(roundCents(-3.333), -3.33);
});

test("sum i multiply", () => {
  assert.equal(sum([0.1, 0.2]), 0.3);
  assert.equal(sum([]), 0);
  assert.equal(multiply(21.9, 3), 65.7);
  assert.equal(multiply(12.4, 10), 124);
});

test("percentOf liczy VAT od kwoty", () => {
  assert.equal(percentOf(100, 23), 23);
  assert.equal(percentOf(65.7, 23), 15.11);
  assert.equal(percentOf(39, 5), 1.95);
  assert.equal(percentOf(350, 0), 0);
});

test("formatPLN (separator tysięcy: twarda spacja)", () => {
  const nb = "\u00a0";
  assert.equal(formatPLN(1234.5), `1${nb}234,50${nb}zł`);
  assert.equal(formatPLN(0), `0,00${nb}zł`);
  assert.equal(formatPLN(-12.3), `-12,30${nb}zł`);
  assert.equal(formatPLN(1000000), `1${nb}000${nb}000,00${nb}zł`);
});

test("isAmount", () => {
  assert.ok(isAmount(12.34));
  assert.ok(isAmount(0));
  assert.ok(!isAmount(1.234));
  assert.ok(!isAmount("12"));
  assert.ok(!isAmount(Infinity));
});

test("inWordsShort", () => {
  assert.equal(inWordsShort(123.45), "123 zł 45/100");
  assert.equal(inWordsShort(7), "7 zł 00/100");
});
