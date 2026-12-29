import type { Page } from "@playwright/test";

export interface HorizontalScroller {
  tag: string;
  cls: string;
  scrollWidth: number;
  clientWidth: number;
}

/**
 * Elements inside `scope` that can be scrolled sideways: computed overflow-x is
 * auto/scroll and the content is wider than the box. `allow` are CSS selectors of
 * tables/tab bars that scroll on purpose (rule 13 covers settings, dialogs,
 * dropdowns and sidebars, not data tables).
 */
export async function horizontalScrollers(
  page: Page,
  scope: string,
  allow: string[] = []
): Promise<HorizontalScroller[]> {
  return page.evaluate(
    ({ scope, allow }) => {
      const roots = Array.from(document.querySelectorAll(scope));
      if (!roots.length) {
        return [{ tag: "MISSING", cls: scope, scrollWidth: 0, clientWidth: 0 }];
      }
      const found: HorizontalScroller[] = [];
      const check = (el: Element) => {
        if (allow.some((selector) => el.closest(selector))) return;
        const style = getComputedStyle(el);
        if (!["auto", "scroll"].includes(style.overflowX)) return;
        if (el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1) {
          found.push({
            tag: el.tagName,
            cls: String(el.className || "").slice(0, 120),
            scrollWidth: el.scrollWidth,
            clientWidth: el.clientWidth,
          });
        }
      };
      for (const root of roots) {
        check(root);
        root.querySelectorAll("*").forEach(check);
      }
      return found;
    },
    { scope, allow }
  );
}

/**
 * Boxes that clip their content sideways (overflow-x hidden/clip) while the
 * content is wider than the box: no scrollbar, but text or buttons are lost.
 */
export async function clippedContent(page: Page, scope: string) {
  return page.evaluate((scope) => {
    const found: { tag: string; cls: string; hidden: number }[] = [];
    for (const root of document.querySelectorAll(scope)) {
      for (const el of [root, ...root.querySelectorAll("*")]) {
        // sr-only text is hidden from the eye on purpose
        if (el.classList.contains("sr-only")) continue;
        const style = getComputedStyle(el);
        if (!["hidden", "clip"].includes(style.overflowX)) continue;
        // truncate (text-overflow: ellipsis) clips on purpose
        if (style.textOverflow === "ellipsis") continue;
        const hidden = el.scrollWidth - el.clientWidth;
        if (el.clientWidth > 0 && hidden > 1) {
          found.push({
            tag: el.tagName,
            cls: String(el.className || "").slice(0, 120),
            hidden,
          });
        }
      }
    }
    return found;
  }, scope);
}

/**
 * Elements that stick out of the right edge of their parent box (in flow, not a popup): a flex row
 * that did not wrap or shrink. The text looks cut off or runs over the border of the box.
 */
export async function overflowingParent(page: Page, scope: string, allow: string[] = []) {
  return page.evaluate(
    ({ scope, allow }) => {
      const found: { tag: string; cls: string; out: number }[] = [];
      for (const root of document.querySelectorAll(scope)) {
        for (const el of root.querySelectorAll("*")) {
          const parent = el.parentElement;
          if (!parent || el.classList.contains("sr-only")) continue;
          if (allow.some((selector) => el.closest(selector))) continue;
          const style = getComputedStyle(el);
          if (["absolute", "fixed"].includes(style.position)) continue;
          if (style.display === "none" || style.display === "contents") continue;
          const parentStyle = getComputedStyle(parent);
          // a scroller / clipper owns its overflow; text-overflow ellipsis clips on purpose
          if (parentStyle.overflowX !== "visible") continue;
          const box = el.getBoundingClientRect();
          const parentBox = parent.getBoundingClientRect();
          if (!box.width || !box.height || !parentBox.width) continue;
          const out = box.right - parentBox.right;
          // a negative margin is a deliberate bleed into the padding around (rows with a hover fill)
          if (out > 1 && out > 1 - parseFloat(style.marginRight)) {
            found.push({
              tag: `${parent.tagName}>${el.tagName}`,
              cls: String(el.className || "").slice(0, 100),
              out: Math.round(out),
            });
          }
        }
      }
      return found;
    },
    { scope, allow }
  );
}
