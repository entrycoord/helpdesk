// Run: node --test tests/unit/msgids.test.mjs   (from the desk folder)
// The English msgid is what an English user reads and what the translation team translates: it is
// never Hungarian, and it names neither the framework nor its apps (white label: "ERP", "System").
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("../../../", import.meta.url).pathname;
const CALL =
  /(?<![\w.$])(?:__|t)\(\s*(?:"((?:\\.|[^"\\])*)"|'((?:\\.|[^'\\])*)'|`((?:\\.|[^`\\$])*)`)/g;

function sources(dir) {
  return readdirSync(dir).flatMap((name) => {
    if (name === "node_modules") return [];
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(vue|ts|js|jsx|tsx|json)$/.test(name) ? [path] : [];
  });
}

const msgids = ["desk/src", "shared/src", "studio/helpdesk"]
  .flatMap((dir) => sources(join(ROOT, dir)))
  .flatMap((file) =>
    [...readFileSync(file, "utf8").replaceAll('\\"', '"').matchAll(CALL)].map(
      (m) => ({
        file: file.slice(ROOT.length),
        msgid: m[1] ?? m[2] ?? m[3],
      })
    )
  );

const hits = (pattern) =>
  msgids
    .filter(({ msgid }) => pattern.test(msgid))
    .map(({ file, msgid }) => `${file}: ${msgid}`);

test("the scan sees the msgids", () => {
  assert.ok(msgids.length > 2000);
});

test("no msgid is Hungarian", () => {
  assert.deepEqual(hits(/[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]/), []);
});

test("no msgid names the framework or the ERP product", () => {
  // the vendor's mail service: offered nowhere, only an account that already uses it shows the label
  assert.deepEqual(hits(/ERPNext|Frappe(?! Mail)/), []);
});

test('the bare msgid "in" is not reused: it already means "in (a time)"', () => {
  // each other sense needs its own context, or it reads as the relative time phrase
  const bare = ["desk/src", "shared/src", "studio/helpdesk"]
    .flatMap((dir) => sources(join(ROOT, dir)))
    .filter((file) =>
      /(?<![\w.$])(?:__|t)\(\s*["'`]in["'`]\s*\)/.test(
        readFileSync(file, "utf8")
      )
    )
    .map((file) => file.slice(ROOT.length));
  assert.deepEqual(bare, []);
});
