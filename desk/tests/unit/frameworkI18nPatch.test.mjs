// Run: node --test tests/unit/frameworkI18nPatch.test.mjs   (from the desk folder)
// Every edit of vite-plugins/frameworkI18nPatch.js must still match the installed framework / reka-ui
// source exactly once; after an upgrade the build would silently show the English text again.
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import {
  PATCHES,
  PATCH_MSGIDS,
  applyPatch,
  patchKey,
} from "../../vite-plugins/frameworkI18nPatch.js";

const FRAMEWORK = new URL("../../node_modules/@framework/ui/src/", import.meta.url);
const MODULES = new URL("../../node_modules/", import.meta.url);

function sourceOf(file) {
  return file.startsWith("framework/")
    ? new URL(file.slice("framework/".length), FRAMEWORK)
    : new URL(file, MODULES);
}

for (const entry of PATCHES) {
  test(`edits of ${entry.file} match the installed source once`, (t) => {
    const url = sourceOf(entry.file);
    if (!existsSync(url)) return t.skip("framework source not linked here");
    const result = applyPatch(entry.file, readFileSync(url, "utf8"));
    assert.deepEqual(result.missing, []);
    assert.notEqual(result.code, readFileSync(url, "utf8"));
  });
}

test("every patched text goes through the dictionary", () => {
  for (const entry of PATCHES)
    for (const edit of entry.edits) assert.match(edit.replace, /__\(/);
  for (const msgid of PATCH_MSGIDS)
    assert.ok(
      PATCHES.some((p) => p.edits.some((e) => e.replace.includes(`'${msgid}'`) || e.replace.includes(`"${msgid}"`))),
      msgid
    );
});

test("module ids map to the patch keys", () => {
  assert.equal(
    patchKey("/x/apps/frappe/ui/src/components/Link/Link.vue"),
    "framework/components/Link/Link.vue"
  );
  assert.equal(
    patchKey("/a/node_modules/reka-ui/dist/Combobox/ComboboxTrigger.js"),
    "reka-ui/dist/Combobox/ComboboxTrigger.js"
  );
  assert.equal(patchKey("/x/Link.vue?vue&type=style"), null);
});
