import { test } from "node:test";
import assert from "node:assert/strict";
import { requireFields, isNip, isEmail, isPositiveInt, assertValid, ValidationError } from "../src/lib/validate.js";
import { isDate, addDays, daysBetween } from "../src/lib/dates.js";
import { toCsv } from "../src/lib/csv.js";

test("NIP z sumą kontrolną", () => {
  assert.ok(isNip("5260250274"));
  assert.ok(isNip("526-025-02-74"));
  assert.ok(!isNip("5260250275"));
  assert.ok(!isNip("123"));
});

test("pola wymagane i proste walidatory", () => {
  assert.deepEqual(requireFields({ a: 1, b: "" }, ["a", "b", "c"]), ["pole b jest wymagane", "pole c jest wymagane"]);
  assert.ok(isEmail("a@b.pl"));
  assert.ok(!isEmail("a@b"));
  assert.ok(isPositiveInt(3));
  assert.ok(!isPositiveInt(1.5));
  assert.throws(() => assertValid(["x"]), ValidationError);
});

test("daty", () => {
  assert.ok(isDate("2026-02-28"));
  assert.ok(!isDate("2026-02-30"));
  assert.equal(addDays("2026-01-25", 14), "2026-02-08");
  assert.equal(daysBetween("2026-01-01", "2026-01-31"), 30);
});

test("CSV z cudzysłowami", () => {
  assert.equal(toCsv(["a", "b"], [["x,y", 'z"q']]), 'a,b\r\n"x,y","z""q"\r\n');
});
