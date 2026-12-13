// Klienci: dane do faktury (nazwa, NIP, adres e-mail, termin płatności w dniach).
import { findById } from "../db.js";
import { requireFields, isNip, isEmail, assertValid, isPositiveInt } from "../lib/validate.js";
import { record } from "./audit.js";

export function listCustomers(db, { q } = {}) {
  const needle = (q || "").trim().toLowerCase();
  return db.customers.filter((c) => !needle || c.name.toLowerCase().includes(needle) || c.nip.includes(needle));
}

export function getCustomer(db, id) {
  return findById(db.customers, id);
}

export function createCustomer(db, input) {
  const errors = requireFields(input, ["name", "nip"]);
  if (input?.nip && !isNip(input.nip)) errors.push("NIP jest niepoprawny");
  if (input?.email && !isEmail(input.email)) errors.push("adres e-mail jest niepoprawny");
  if (input?.paymentDays !== undefined && !isPositiveInt(input.paymentDays)) errors.push("termin płatności musi być dodatnią liczbą dni");
  if (input?.nip && db.customers.some((c) => c.nip === input.nip.replace(/[-\s]/g, ""))) errors.push("klient z tym NIP-em już istnieje");
  assertValid(errors);
  const customer = {
    id: db.nextId("customers"),
    name: input.name.trim(),
    nip: input.nip.replace(/[-\s]/g, ""),
    email: input.email || null,
    city: input.city || null,
    paymentDays: input.paymentDays ?? 14,
    createdAt: new Date().toISOString().slice(0, 10),
  };
  db.customers.push(customer);
  record(db, "customer.created", { entity: "customer", entityId: customer.id });
  return customer;
}
