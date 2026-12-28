// Run: node --test tests/unit/sharedExports.test.mjs   (from the desk folder)
// `@helpdesk/shared/...` resolves through the `exports` map of shared/package.json: an import
// of a file the map does not list fails only in the production build.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("../../../", import.meta.url).pathname;
const exported = Object.keys(
  JSON.parse(readFileSync(join(ROOT, "shared/package.json"), "utf8")).exports
);

function sources(dir) {
  return readdirSync(dir).flatMap((name) => {
    if (name === "node_modules") return [];
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(vue|ts|js|jsx|tsx)$/.test(name) ? [path] : [];
  });
}

test("every @helpdesk/shared import is in the exports map", () => {
  const missing = [];
  for (const file of ["desk/src", "shared/src", "studio"].flatMap((dir) =>
    sources(join(ROOT, dir))
  )) {
    for (const [, path] of readFileSync(file, "utf8").matchAll(
      /["']@helpdesk\/shared\/([^"']+)["']/g
    )) {
      const key = `./${path}`;
      const listed = exported.some((entry) =>
        entry.endsWith("*") ? key.startsWith(entry.slice(0, -1)) : entry === key
      );
      if (!listed) missing.push(`${file.slice(ROOT.length)}: ${key}`);
    }
  }
  assert.deepEqual(missing, []);
});
