// Faktury sprzedaży. Pozycja: produkt, ilość, cena netto (z katalogu w chwili wystawienia), stawka VAT.
// Sumy liczy vat.js (VAT od sumy netto w stawce). Wystawionej faktury się nie zmienia — tylko płatności i anulowanie
// przed wysłaniem.
import { findById } from "../db.js";
import { requireFields, assertValid, isPositiveInt, ValidationError } from "../lib/validate.js";
import { multiply } from "../lib/money.js";
import { today, isDate, addDays } from "../lib/dates.js";
import { totalsByRate, grandTotals } from "./vat.js";
import { nextNumber } from "./numbering.js";
import { record } from "./audit.js";

export const STATUS = { ISSUED: "issued", SENT: "sent", PAID: "paid", CANCELLED: "cancelled" };

export function listInvoices(db, { customerId, status } = {}) {
  return db.invoices.filter((i) => (!customerId || i.customerId === customerId) && (!status || i.status === status));
}

export function getInvoice(db, id) {
  return findById(db.invoices, id);
}

function buildLines(db, items) {
  const errors = [];
  const lines = [];
  items.forEach((item, idx) => {
    const product = findById(db.products, item.productId);
    if (!product) errors.push(`pozycja ${idx + 1}: nieznany produkt`);
    else if (!product.active) errors.push(`pozycja ${idx + 1}: produkt jest wycofany`);
    if (!isPositiveInt(item.quantity)) errors.push(`pozycja ${idx + 1}: ilość musi być dodatnią liczbą całkowitą`);
    if (product && product.active && isPositiveInt(item.quantity)) {
      lines.push({
        no: idx + 1,
        productId: product.id,
        name: product.name,
        unit: product.unit,
        quantity: item.quantity,
        unitPrice: product.price,
        vatRate: product.vatRate,
        net: multiply(product.price, item.quantity),
      });
    }
  });
  assertValid(errors);
  return lines;
}

export function createInvoice(db, input, now = new Date()) {
  const errors = requireFields(input, ["customerId", "items"]);
  if (input?.items !== undefined && (!Array.isArray(input.items) || input.items.length === 0)) errors.push("faktura musi mieć co najmniej jedną pozycję");
  if (input?.issueDate !== undefined && !isDate(input.issueDate)) errors.push("data wystawienia jest niepoprawna");
  const customer = input?.customerId ? findById(db.customers, input.customerId) : null;
  if (input?.customerId && !customer) errors.push("nieznany klient");
  assertValid(errors);

  const lines = buildLines(db, input.items);
  const issueDate = input.issueDate || today(now);
  const byRate = totalsByRate(lines);
  const invoice = {
    id: db.nextId("invoices"),
    number: nextNumber(db, "FV", issueDate),
    customerId: customer.id,
    buyer: { name: customer.name, nip: customer.nip },
    issueDate,
    dueDate: addDays(issueDate, customer.paymentDays),
    status: STATUS.ISSUED,
    lines,
    totalsByRate: byRate,
    totals: grandTotals(byRate),
    paid: 0,
    notes: input.notes || "",
  };
  db.invoices.push(invoice);
  record(db, "invoice.issued", { entity: "invoice", entityId: invoice.id, number: invoice.number });
  return invoice;
}

export function markSent(db, id) {
  const inv = getInvoice(db, id);
  if (!inv) return null;
  if (inv.status !== STATUS.ISSUED) throw new ValidationError([`nie można wysłać faktury w stanie ${inv.status}`]);
  inv.status = STATUS.SENT;
  record(db, "invoice.sent", { entity: "invoice", entityId: inv.id });
  return inv;
}

export function cancelInvoice(db, id, reason) {
  const inv = getInvoice(db, id);
  if (!inv) return null;
  if (inv.status !== STATUS.ISSUED) {
    throw new ValidationError(["anulować można tylko fakturę, która nie została wysłana — wysłaną koryguje się korektą"]);
  }
  if (!reason) throw new ValidationError(["podaj powód anulowania"]);
  inv.status = STATUS.CANCELLED;
  record(db, "invoice.cancelled", { entity: "invoice", entityId: inv.id, reason });
  return inv;
}

export function outstanding(invoice) {
  return Math.max(0, Math.round((invoice.totals.gross - invoice.paid) * 100) / 100);
}
