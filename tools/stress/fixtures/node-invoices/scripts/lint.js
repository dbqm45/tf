// Prosty lint: bez spacji na końcu linii, bez `var`, bez console.log w src/, ścisłe porównania w kodzie aplikacji.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
let bad = 0;
const files = (dir) => readdirSync(dir).flatMap((f) => (statSync(join(dir, f)).isDirectory() ? files(join(dir, f)) : [join(dir, f)]));
for (const dir of ["src", "public", "test", "scripts"]) {
  for (const p of files(dir).filter((f) => /\.(js|mjs|html|css)$/.test(f))) {
    readFileSync(p, "utf8").split("\n").forEach((l, i) => {
      const at = `${p}:${i + 1}`;
      if (/\s+$/.test(l)) { console.error(`${at} spacje na końcu linii`); bad++; }
      if (/\bvar\s/.test(l)) { console.error(`${at} użyj let/const`); bad++; }
      if (dir === "src" && /console\.log/.test(l)) { console.error(`${at} console.log w src`); bad++; }
      if (/[^=!]==[^=]/.test(l.replace(/==\s*null/g, "")) && p.endsWith(".js") && dir !== "scripts") { console.error(`${at} użyj ===`); bad++; }
    });
  }
}
process.exit(bad ? 1 : 0);
