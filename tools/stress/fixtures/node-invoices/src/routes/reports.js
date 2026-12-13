import { sendJson, sendText, HttpError } from "../http.js";
import { salesRegister, overdue } from "../domain/reports.js";
import { toCsv } from "../lib/csv.js";
import { isDate } from "../lib/dates.js";
import { exportMonth } from "../domain/accounting-export.js";

export function reportRoutes(router, db) {
  router.get("/api/reports/sales", (req, res, { query }) => {
    const year = query.get("year");
    const month = query.get("month");
    if (!/^\d{4}$/.test(year || "") || !/^(0[1-9]|1[0-2])$/.test(month || "")) throw new HttpError(400, "podaj year=RRRR i month=MM");
    const report = salesRegister(db, year, month);
    if (query.get("format") === "csv") {
      const header = report.rows.length ? Object.keys(report.rows[0]) : ["number"];
      return sendText(res, 200, toCsv(header, report.rows.map((r) => header.map((h) => r[h]))), "text/csv; charset=utf-8");
    }
    sendJson(res, 200, report);
  });
  router.get("/api/reports/export", (req, res, { query }) => {
    const year = query.get("year");
    const month = query.get("month");
    if (!/^\d{4}$/.test(year || "") || !/^(0[1-9]|1[0-2])$/.test(month || "")) throw new HttpError(400, "podaj year=RRRR i month=MM");
    sendText(res, 200, exportMonth(db, year, month), "application/xml; charset=utf-8");
  });
  router.get("/api/reports/overdue", (req, res, { query }) => {
    const asOf = query.get("asOf") || undefined;
    if (asOf && !isDate(asOf)) throw new HttpError(400, "asOf musi być datą RRRR-MM-DD");
    sendJson(res, 200, overdue(db, asOf));
  });
}
