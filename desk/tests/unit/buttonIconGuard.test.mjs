// Run: node --test tests/unit/   (from the desk folder; needs desk/node_modules)
// Rule 14: every <Button> that shows a caption shows an icon too, and so does every labelled
// dialog action. Same rule and same scanner as the CRM guard (apps/crm/frontend/tests/unit/buttonIconGuard.test.js).
import { test, describe } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import {
  iconlessButtons,
  scanRoot,
  vueFiles,
} from "../helpers/buttonIconScan.mjs";
import {
  iconlessDialogActions,
  scanDialogActions,
  scriptFiles,
} from "../helpers/dialogActionScan.mjs";

const DESK = join(import.meta.dirname, "../..");
const SRC = join(DESK, "src");
// A button that may stay without an icon, one line of reason each: 'path/File.vue:<label>' -> reason.
// The list is empty and its length is pinned: a new entry means this test (and the rule) was argued away.
const DOCUMENTED_EXCEPTIONS = {};
const MAX_EXCEPTIONS = 0;

function offenders(lines) {
  return lines.filter(
    (line) =>
      !Object.keys(DOCUMENTED_EXCEPTIONS).some((k) => line.startsWith(k))
  );
}

describe("every captioned <Button> has an icon (rule 14)", () => {
  test("scans the Helpdesk source tree", () => {
    assert.ok(vueFiles(SRC).length > 200);
  });

  test("no icon-less captioned <Button> in desk/src", () => {
    assert.deepEqual(offenders(scanRoot(SRC)), []);
  });

  test("no icon-less labelled dialog action in desk/src", () => {
    assert.ok(scriptFiles(SRC).length > 300);
    assert.deepEqual(offenders(scanDialogActions(SRC)), []);
  });

  test("the allowlist of documented exceptions stays empty", () => {
    assert.ok(Object.keys(DOCUMENTED_EXCEPTIONS).length <= MAX_EXCEPTIONS);
    for (const reason of Object.values(DOCUMENTED_EXCEPTIONS)) {
      assert.ok(reason.trim().length > 10);
    }
  });
});

describe("icon names exist (a name the sprite does not know renders as an empty slot)", () => {
  const ICON_DIR = join(DESK, "node_modules/lucide-static/icons");
  const skip = existsSync(ICON_DIR) ? false : "lucide-static not installed";

  test(
    "every literal lucide-* name of an icon prop, dialog action or the table is a real icon",
    { skip },
    () => {
      const names = new Set();
      for (const file of scriptFiles(SRC)) {
        const text = readFileSync(file, "utf8");
        for (const m of text.matchAll(
          /(?:icon-left|iconLeft|icon-right|iconRight|:icon)\s*[=:]\s*["']?[^"'\n]*?["'](lucide-[a-z0-9-]+)["']/g
        )) {
          names.add(m[1]);
        }
      }
      const table = readFileSync(join(SRC, "buttonIcons.ts"), "utf8");
      for (const m of table.matchAll(/"(lucide-[a-z0-9-]+)"/g)) names.add(m[1]);
      assert.ok(names.size > 25);
      const unknown = [...names].filter(
        (name) =>
          !existsSync(join(ICON_DIR, `${name.slice("lucide-".length)}.svg`))
      );
      assert.deepEqual(unknown, []);
    }
  );
});

describe("the scanners themselves", () => {
  const sfc = (template) => `<template>${template}</template>`;
  const count = (template) => iconlessButtons(sfc(template)).length;

  test("flag a label prop, a bound label and slot text without an icon", () => {
    assert.equal(count('<div><Button label="Save" /></div>'), 1);
    assert.equal(count(`<div><Button :label="__('Save')" /></div>`), 1);
    assert.equal(count("<div><Button>Save</Button></div>"), 1);
    assert.equal(count(`<div><Button>{{ __('Save') }}</Button></div>`), 1);
  });

  test("accept icon, iconLeft, iconRight (any spelling) and icon slots", () => {
    for (const attr of [
      'icon="lucide-x"',
      ':icon="x"',
      'iconLeft="lucide-x"',
      'icon-left="lucide-x"',
      ":iconLeft=\"x && 'lucide-x'\"",
      'iconRight="lucide-x"',
      ':icon-right="x"',
    ]) {
      assert.equal(count(`<Button label="A" ${attr} />`), 0, attr);
    }
    assert.equal(
      count('<Button label="A"><template #prefix><X /></template></Button>'),
      0
    );
    assert.equal(
      count('<Button label="A"><template #suffix><X /></template></Button>'),
      0
    );
    assert.equal(count("<Button><LucideIcon /> Save</Button>"), 0);
  });

  test("ignore icon-only and empty-label buttons", () => {
    assert.equal(count('<Button icon="lucide-x" />'), 0);
    assert.equal(count('<Button label="" />'), 0);
    assert.equal(count(`<Button :label="''" />`), 0);
    assert.equal(count("<Button><template #icon><X /></template></Button>"), 0);
  });

  test("find nested buttons and report a line number", () => {
    const found = iconlessButtons(
      `<script setup>\nconst a = 1\n</script>\n<template>\n  <div>\n    <Dropdown>\n      <Button label="Go" />\n    </Dropdown>\n  </div>\n</template>`
    );
    assert.equal(found.length, 1);
    assert.equal(found[0].line, 7);
  });

  test("do not look at other components or native buttons", () => {
    assert.equal(count('<button>Save</button><FormControl label="x" />'), 0);
  });

  test("dialog actions: flag a labelled action without icon, accept icon keys and spreads", () => {
    const flagged = (code, file = "a.ts") => iconlessDialogActions(code, file);
    assert.equal(flagged('$dialog({ actions: [{ label: "Go" }] })').length, 1);
    assert.equal(
      flagged(
        '$dialog({ actions: [{ label: __("Go"), variant: "solid" }, { label: "No" }] })'
      ).length,
      2
    );
    assert.equal(
      flagged('$dialog({ actions: [{ label: "Go", iconLeft: "lucide-x" }] })')
        .length,
      0
    );
    assert.equal(
      flagged('$dialog({ actions: [{ label: "Go", icon: "lucide-x" }] })')
        .length,
      0
    );
    assert.equal(
      flagged('$dialog({ actions: [{ label: "Go", iconRight: "lucide-x" }] })')
        .length,
      0
    );
    assert.equal(
      flagged('$dialog({ actions: [{ ...base, label: "Go" }] })').length,
      0
    );
    assert.equal(flagged("$dialog({ actions: [] })").length, 0);
    assert.equal(flagged("$dialog({ actions: list })").length, 0);
    assert.equal(flagged('const a = { items: [{ label: "x" }] }').length, 0);
    const vue =
      "<template><div /></template>\n<script setup lang=\"ts\">\nconst x = 1;\n$dialog({ actions: [{ label: 'Go' }] });\n</script>";
    const found = flagged(vue, "a.vue");
    assert.equal(found.length, 1);
    assert.equal(found[0].line, 4);
  });
});
