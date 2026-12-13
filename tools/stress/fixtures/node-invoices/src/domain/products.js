// Katalog produktów i usług: cena netto, jednostka, stawka VAT.
import { findById } from "../db.js";
import { requireFields, assertValid } from "../lib/validate.js";
import { isAmount } from "../lib/money.js";
import { isRate } from "./vat.js";

export function listProducts(db, { active } = {}) {
  return db.products.filter((p) => active === undefined || p.active === active);
}

export function getProduct(db, id) {
  return findById(db.products, id);
}

export function createProduct(db, input) {
  const errors = requireFields(input, ["sku", "name", "price", "vatRate"]);
  if (input?.price !== undefined && (!isAmount(input.price) || input.price < 0)) errors.push("cena musi być kwotą nieujemną");
  if (input?.vatRate !== undefined && !isRate(String(input.vatRate))) errors.push("nieznana stawka VAT");
  if (input?.sku && db.products.some((p) => p.sku === input.sku)) errors.push("produkt z tym SKU już istnieje");
  assertValid(errors);
  const product = {
    id: db.nextId("products"),
    sku: input.sku,
    name: input.name,
    unit: input.unit || "szt.",
    price: input.price,
    vatRate: String(input.vatRate),
    active: true,
  };
  db.products.push(product);
  return product;
}

export function deactivateProduct(db, id) {
  const p = getProduct(db, id);
  if (p) p.active = false;
  return p;
}
