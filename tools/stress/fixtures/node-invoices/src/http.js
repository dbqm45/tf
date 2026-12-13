// Pomocnicze funkcje HTTP: odpowiedzi JSON, czytanie ciała żądania, pliki statyczne.
import { readFile } from "node:fs/promises";
import { join, extname, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { ValidationError } from "./lib/validate.js";

const PUBLIC_DIR = fileURLToPath(new URL("../public/", import.meta.url));
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8" };
const MAX_BODY = 100_000;

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function sendJson(res, status, data) {
  const body = JSON.stringify(data);
  res.writeHead(status, { "content-type": "application/json; charset=utf-8", "content-length": Buffer.byteLength(body) });
  res.end(body);
}

export function sendText(res, status, text, type = "text/plain; charset=utf-8") {
  res.writeHead(status, { "content-type": type });
  res.end(text);
}

export async function readJson(req) {
  let size = 0;
  const chunks = [];
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BODY) throw new HttpError(413, "żądanie jest za duże");
    chunks.push(chunk);
  }
  if (!chunks.length) return {};
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new HttpError(400, "niepoprawny JSON");
  }
}

export function sendError(res, err) {
  if (err instanceof ValidationError) return sendJson(res, 400, { error: "walidacja", details: err.errors });
  if (err instanceof HttpError) return sendJson(res, err.status, { error: err.message });
  console.error(err);
  return sendJson(res, 500, { error: "błąd serwera" });
}

export async function serveStatic(res, pathname) {
  const rel = pathname === "/" ? "index.html" : normalize(pathname).replace(/^([/\\])+/, "");
  if (rel.includes("..")) return sendText(res, 404, "nie znaleziono");
  try {
    const data = await readFile(join(PUBLIC_DIR, rel));
    sendText(res, 200, data, TYPES[extname(rel)] || "application/octet-stream");
  } catch {
    sendText(res, 404, "nie znaleziono");
  }
}
