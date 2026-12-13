// Płatności do faktur: wpłata zmniejsza saldo; pełna zapłata zmienia stan faktury na "paid".
import { findById } from "../db.js";
import { requireFields, assertValid } from "../lib/validate.js";
import { isAmount, roundCents } from "../lib/money.js";
import { isDate, today } from "../lib/dates.js";
import { STATUS, outstanding } from "./invoices.js";
import { record } from "./audit.js";

export function addPayment(db, invoiceId, input) {
  const invoice = findById(db.invoices, invoiceId);
  if (!invoice) return null;
  const errors = requireFields(input, ["amount"]);
  if (input?.amount !== undefined && (!isAmount(input.amount) || input.amount <= 0)) errors.push("kwota wpłaty musi być dodatnia");
  if (input?.date !== undefined && !isDate(input.date)) errors.push("data wpłaty jest niepoprawna");
  if (invoice.status === STATUS.CANCELLED) errors.push("faktura jest anulowana");
  if (isAmount(input?.amount) && input.amount > outstanding(invoice)) errors.push("wpłata przekracza saldo faktury");
  assertValid(errors);
  const payment = { id: db.nextId("payments"), invoiceId, amount: input.amount, date: input.date || today(), method: input.method || "przelew" };
  db.payments.push(payment);
  invoice.paid = roundCents(invoice.paid + input.amount);
  if (outstanding(invoice) === 0) invoice.status = STATUS.PAID;
  record(db, "payment.added", { entity: "invoice", entityId: invoice.id, amount: input.amount });
  return payment;
}

export function paymentsFor(db, invoiceId) {
  return db.payments.filter((p) => p.invoiceId === invoiceId);
}
