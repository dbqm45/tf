import { sendJson, readJson, HttpError } from "../http.js";
import { listCustomers, getCustomer, createCustomer } from "../domain/customers.js";
import { listInvoices } from "../domain/invoices.js";
import { importCustomers } from "../domain/customer-import.js";

export function customerRoutes(router, db) {
  router.get("/api/customers", (req, res, { query }) => sendJson(res, 200, listCustomers(db, { q: query.get("q") })));
  router.get("/api/customers/:id", (req, res, { params }) => {
    const c = getCustomer(db, params.id);
    if (!c) throw new HttpError(404, "nie ma takiego klienta");
    sendJson(res, 200, { ...c, invoices: listInvoices(db, { customerId: c.id }).map((i) => ({ id: i.id, number: i.number, status: i.status })) });
  });
  router.post("/api/customers/import", async (req, res) => {
    const body = await readJson(req);
    if (typeof body.csv !== "string") throw new HttpError(400, "podaj pole csv z treścią pliku");
    sendJson(res, 200, importCustomers(db, body.csv));
  });
  router.post("/api/customers", async (req, res) => sendJson(res, 201, createCustomer(db, await readJson(req))));
}
