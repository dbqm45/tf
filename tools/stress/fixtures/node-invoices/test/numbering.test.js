import { test } from "node:test";
import assert from "node:assert/strict";
import { nextNumber, parseNumber } from "../src/domain/numbering.js";

const fakeDb = () => ({ sequences: new Map() });

test("numeracja rośnie w miesiącu i startuje od 1 w nowym", () => {
  const db = fakeDb();
  assert.equal(nextNumber(db, "FV", "2026-03-02"), "FV/2026/03/0001");
  assert.equal(nextNumber(db, "FV", "2026-03-31"), "FV/2026/03/0002");
  assert.equal(nextNumber(db, "FV", "2026-04-01"), "FV/2026/04/0001");
});

test("prefiksy mają osobne liczniki", () => {
  const db = fakeDb();
  nextNumber(db, "FV", "2026-03-02");
  assert.equal(nextNumber(db, "PRO", "2026-03-02"), "PRO/2026/03/0001");
});

test("parseNumber", () => {
  assert.deepEqual(parseNumber("FV/2026/03/0012"), { prefix: "FV", year: "2026", month: "03", seq: 12 });
  assert.equal(parseNumber("FV-2026-03"), null);
});
