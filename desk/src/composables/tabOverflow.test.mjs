import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(new URL("tabOverflow.ts", import.meta.url), "utf8");
const js = ts.transpile(source, {
  module: ts.ModuleKind.ESNext,
  target: ts.ScriptTarget.ES2022,
});
const { planTabOverflow } = await import(
  `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
);

const opts = (extra = {}) => ({
  available: 500,
  gap: 20,
  moreWidth: 30,
  ...extra,
});

test("everything fits: no menu, all tabs in order", () => {
  assert.deepEqual(planTabOverflow([100, 100, 100], opts()), {
    visible: [0, 1, 2],
    overflow: [],
  });
});

test("not everything fits: the menu button gets its room first", () => {
  // 5 x 100 + 4 x 20 = 580 > 500; room = 500 - 30 - 20 = 450 -> 3 tabs (340), 4 tabs (460) too many
  const plan = planTabOverflow([100, 100, 100, 100, 100], opts());
  assert.deepEqual(plan.visible, [0, 1, 2]);
  assert.deepEqual(plan.overflow, [3, 4]);
});

test("the active tab never hides in the menu: it replaces the last tab that fits", () => {
  const plan = planTabOverflow(
    [100, 100, 100, 100, 100],
    opts({ activeIndex: 4 })
  );
  assert.deepEqual(plan.visible, [0, 1, 4]);
  assert.deepEqual(plan.overflow, [2, 3]);
});

test("an active tab that fits keeps its own place", () => {
  const plan = planTabOverflow(
    [100, 100, 100, 100, 100],
    opts({ activeIndex: 1 })
  );
  assert.deepEqual(plan.visible, [0, 1, 2]);
});

test("a very narrow bar keeps at least the active (or first) tab", () => {
  assert.deepEqual(
    planTabOverflow([100, 100], opts({ available: 50, activeIndex: 1 }))
      .visible,
    [1]
  );
  assert.deepEqual(
    planTabOverflow([100, 100], opts({ available: 50 })).visible,
    [0]
  );
});

test("unknown width or no tabs: nothing goes to the menu", () => {
  assert.deepEqual(
    planTabOverflow([100, 100], opts({ available: 0 })).overflow,
    []
  );
  assert.deepEqual(planTabOverflow([], opts()), { visible: [], overflow: [] });
});
