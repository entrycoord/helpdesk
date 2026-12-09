// Run: node --test tests/unit/frappeUiI18n.test.mjs   (from the desk folder)
// frappe-ui's editor toolbar presets ship English labels ("Heading", "Bold", ...); the Helpdesk
// boot replaces them with getters that run the label through __() at render time.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(
  new URL("../../src/frappeUiI18n.ts", import.meta.url),
  "utf8"
);
const js = ts.transpile(source, {
  module: ts.ModuleKind.ESNext,
  target: ts.ScriptTarget.ES2020,
});
const { localizeEditorPresets, installFrappeUiI18n } = await import(
  `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
);

const hu = { Bold: "Félkövér", Heading: "Címsor", "Heading 2": "Címsor 2" };
const tr = (m) => hu[m] ?? m;

function makePresets() {
  const bold = { label: "Bold", icon: "x", action: () => true };
  const h2 = { label: "Heading 2", action: () => true };
  const group = { type: "group", label: "Heading", items: [h2] };
  return { Bold: bold, H2: h2, HeadingGroup: group, Separator: { type: "separator" } };
}

test("group, nested and plain labels are translated at read time", () => {
  const p = makePresets();
  const handle = localizeEditorPresets(p, tr);
  assert.equal(p.HeadingGroup.label, "Címsor");
  assert.equal(p.HeadingGroup.items[0].label, "Címsor 2");
  assert.equal(p.Bold.label, "Félkövér");
  assert.equal(handle.count, 3);
});

test("a dictionary that loads later still applies", () => {
  const p = makePresets();
  const dict = {};
  localizeEditorPresets(p, (m) => dict[m] ?? m);
  assert.equal(p.HeadingGroup.label, "Heading");
  dict.Heading = "Címsor";
  assert.equal(p.HeadingGroup.label, "Címsor");
});

test("install runs once and restore() puts the English labels back", () => {
  const p = makePresets();
  const handle = installFrappeUiI18n(p, tr);
  assert.equal(installFrappeUiI18n(makePresets(), tr), handle);
  handle.restore();
  assert.equal(p.HeadingGroup.label, "Heading");
});
