// Sprawdzenie składni wszystkich plików JS (node --check) — w projekcie nie ma TypeScriptu.
import { readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
const files = (dir) => readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? files(join(dir, f)) : [join(dir, f)]));
let bad = 0;
for (const p of [...files("src"), ...files("public"), ...files("scripts")].filter((f) => f.endsWith(".js"))) {
  const r = spawnSync(process.execPath, ["--check", p], { encoding: "utf8" });
  if (r.status !== 0) { process.stderr.write(r.stderr); bad++; }
}
process.exit(bad ? 1 : 0);
