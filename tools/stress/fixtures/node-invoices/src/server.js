// Punkt wejścia: createApp() buduje serwer HTTP z własną bazą w pamięci (testy tworzą świeżą instancję).
import { createServer } from "node:http";
import { createDb } from "./db.js";
import { Router } from "./router.js";
import { sendJson, sendError, serveStatic } from "./http.js";
import { customerRoutes } from "./routes/customers.js";
import { productRoutes } from "./routes/products.js";
import { invoiceRoutes } from "./routes/invoices.js";
import { reportRoutes } from "./routes/reports.js";

export function createApp({ db = createDb() } = {}) {
  const router = new Router();
  customerRoutes(router, db);
  productRoutes(router, db);
  invoiceRoutes(router, db);
  reportRoutes(router, db);
  router.get("/api/health", (req, res) => sendJson(res, 200, { ok: true }));

  return createServer(async (req, res) => {
    const url = new URL(req.url, "http://localhost");
    try {
      if (!url.pathname.startsWith("/api/")) return await serveStatic(res, url.pathname);
      const found = router.match(req.method, url.pathname);
      if (!found) return sendJson(res, 404, { error: "nie znaleziono" });
      if (found.methodNotAllowed) return sendJson(res, 405, { error: "metoda niedozwolona" });
      await found.handler(req, res, { params: found.params, query: url.searchParams });
    } catch (err) {
      sendError(res, err);
    }
  });
}

if (process.argv[1] && process.argv[1].endsWith("server.js")) {
  const port = Number(process.env.PORT || 3000);
  createApp().listen(port, () => process.stdout.write(`Faktury: http://localhost:${port}\n`));
}
