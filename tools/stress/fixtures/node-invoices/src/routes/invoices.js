import { sendJson, sendText, readJson, HttpError } from "../http.js";
import { listInvoices, getInvoice, createInvoice, markSent, cancelInvoice, outstanding } from "../domain/invoices.js";
import { addPayment, paymentsFor } from "../domain/payments.js";
import { eventsFor } from "../domain/audit.js";
import { invoiceHtml } from "../domain/print.js";

function view(db, inv) {
  return { ...inv, outstanding: outstanding(inv), payments: paymentsFor(db, inv.id) };
}

function mustGet(db, id) {
  const inv = getInvoice(db, id);
  if (!inv) throw new HttpError(404, "nie ma takiej faktury");
  return inv;
}

export function invoiceRoutes(router, db) {
  router.get("/api/invoices", (req, res, { query }) => {
    const customerId = query.has("customerId") ? Number(query.get("customerId")) : undefined;
    const list = listInvoices(db, { customerId, status: query.get("status") || undefined });
    sendJson(res, 200, list.map((i) => ({ id: i.id, number: i.number, buyer: i.buyer.name, issueDate: i.issueDate, status: i.status, gross: i.totals.gross, outstanding: outstanding(i) })));
  });
  router.get("/api/invoices/:id", (req, res, { params }) => sendJson(res, 200, view(db, mustGet(db, params.id))));
  router.get("/api/invoices/:id/history", (req, res, { params }) => sendJson(res, 200, eventsFor(db, "invoice", mustGet(db, params.id).id)));
  router.get("/api/invoices/:id/print", (req, res, { params }) => sendText(res, 200, invoiceHtml(mustGet(db, params.id)), "text/html; charset=utf-8"));
  router.post("/api/invoices", async (req, res) => sendJson(res, 201, view(db, createInvoice(db, await readJson(req)))));
  router.post("/api/invoices/:id/send", (req, res, { params }) => {
    mustGet(db, params.id);
    sendJson(res, 200, view(db, markSent(db, params.id)));
  });
  router.post("/api/invoices/:id/cancel", async (req, res, { params }) => {
    mustGet(db, params.id);
    const body = await readJson(req);
    sendJson(res, 200, view(db, cancelInvoice(db, params.id, body.reason)));
  });
  router.post("/api/invoices/:id/payments", async (req, res, { params }) => {
    mustGet(db, params.id);
    const payment = addPayment(db, params.id, await readJson(req));
    sendJson(res, 201, payment);
  });
}
