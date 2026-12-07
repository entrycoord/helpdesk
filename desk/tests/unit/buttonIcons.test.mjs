// Run: node --test tests/unit/   (from the desk folder)
import { test, describe } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(
  new URL("../../src/buttonIcons.ts", import.meta.url),
  "utf8"
);
const js = ts.transpile(source, {
  module: ts.ModuleKind.ESNext,
  target: ts.ScriptTarget.ES2022,
});
const icons = await import(
  `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
);
const {
  BUTTON_ICONS,
  FALLBACK_BUTTON_ICON,
  GROUP_BUTTON_FALLBACK_ICON,
  iconForLabel,
  resolveButtonIcon,
  withDialogActionIcons,
  customActionIconLeft,
} = icons;

describe("button icons (rule 14, runtime-built buttons)", () => {
  test("table icon by English label, case and punctuation insensitive", () => {
    assert.equal(iconForLabel("Save"), "lucide-save");
    assert.equal(iconForLabel("  CANCEL… "), "lucide-x");
    assert.equal(iconForLabel("Add ({0})"), "lucide-plus");
    assert.equal(iconForLabel("Unknown thing"), "");
    assert.equal(iconForLabel(undefined), "");
    assert.equal(iconForLabel(42), "");
  });

  test("resolveButtonIcon: author's icon, else table, else fallback; never empty", () => {
    assert.equal(resolveButtonIcon("lucide-star", "Save"), "lucide-star");
    assert.equal(resolveButtonIcon("", "Save"), "lucide-save");
    assert.equal(
      resolveButtonIcon(undefined, "Odd label"),
      FALLBACK_BUTTON_ICON
    );
    assert.equal(
      resolveButtonIcon(null, null, GROUP_BUTTON_FALLBACK_ICON),
      GROUP_BUTTON_FALLBACK_ICON
    );
    assert.equal(resolveButtonIcon({ not: "a string" }, "Save"), "lucide-save");
  });

  test("every table value is a lucide-* name", () => {
    for (const value of Object.values(BUTTON_ICONS))
      assert.match(value, /^lucide-[a-z0-9-]+$/);
  });

  test("dialog actions: missing icon filled, own icon kept, junk passes through", () => {
    const own = { label: "Go", iconLeft: "lucide-star" };
    const right = { label: "Go", iconRight: "lucide-star" };
    const icon = { label: "Go", icon: "lucide-star" };
    const out = withDialogActionIcons([
      { label: "Save", variant: "solid" },
      { label: "Odd" },
      own,
      right,
      icon,
      { variant: "solid" },
      null,
      "text",
    ]);
    assert.equal(out[0].iconLeft, "lucide-save");
    assert.equal(out[0].variant, "solid");
    assert.equal(out[1].iconLeft, FALLBACK_BUTTON_ICON);
    assert.equal(out[2], own);
    assert.equal(out[3], right);
    assert.equal(out[4], icon);
    assert.deepEqual(out[5], { variant: "solid" });
    assert.equal(out[6], null);
    assert.equal(out[7], "text");
  });

  test("dialog actions: input not mutated, non-array returned as is", () => {
    const input = [{ label: "Save" }];
    withDialogActionIcons(input);
    assert.equal("iconLeft" in input[0], false);
    assert.equal(withDialogActionIcons(undefined), undefined);
    assert.equal(withDialogActionIcons("x"), "x");
  });

  test("Form Script header action: own iconLeft, own icon (prefix slot) untouched, else table", () => {
    assert.equal(
      customActionIconLeft({ label: "Save", iconLeft: "lucide-star" }),
      "lucide-star"
    );
    assert.equal(
      customActionIconLeft({ label: "Save", icon: "lucide-star" }),
      undefined
    );
    assert.equal(customActionIconLeft({ label: "Save" }), "lucide-save");
    assert.equal(
      customActionIconLeft({ label: "Whatever" }),
      FALLBACK_BUTTON_ICON
    );
    assert.equal(customActionIconLeft({}), FALLBACK_BUTTON_ICON);
    assert.equal(customActionIconLeft(null), undefined);
  });
});
