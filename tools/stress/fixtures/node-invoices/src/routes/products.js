import { sendJson, readJson, HttpError } from "../http.js";
import { listProducts, getProduct, createProduct, deactivateProduct } from "../domain/products.js";

export function productRoutes(router, db) {
  router.get("/api/products", (req, res, { query }) => {
    const active = query.has("active") ? query.get("active") === "true" : undefined;
    sendJson(res, 200, listProducts(db, { active }));
  });
  router.get("/api/products/:id", (req, res, { params }) => {
    const p = getProduct(db, params.id);
    if (!p) throw new HttpError(404, "nie ma takiego produktu");
    sendJson(res, 200, p);
  });
  router.post("/api/products", async (req, res) => sendJson(res, 201, createProduct(db, await readJson(req))));
  router.post("/api/products/:id/deactivate", (req, res, { params }) => {
    const p = deactivateProduct(db, params.id);
    if (!p) throw new HttpError(404, "nie ma takiego produktu");
    sendJson(res, 200, p);
  });
}
