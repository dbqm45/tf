// Wspólne narzędzia testów API: serwer na losowym porcie ze świeżą bazą.
import { createApp } from "../src/server.js";
import { createDb } from "../src/db.js";

export async function startApp(db = createDb()) {
  const srv = createApp({ db });
  await new Promise((r) => srv.listen(0, "127.0.0.1", r));
  const base = `http://127.0.0.1:${srv.address().port}`;
  const call = async (method, path, body) => {
    const res = await fetch(base + path, { method, headers: { "content-type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
    const text = await res.text();
    let data = text;
    try { data = JSON.parse(text); } catch { /* CSV albo HTML */ }
    return { status: res.status, data };
  };
  return { db, base, call, close: () => new Promise((r) => srv.close(r)) };
}
