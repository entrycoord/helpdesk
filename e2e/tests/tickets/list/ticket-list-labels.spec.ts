import { expect, test, usePersona } from "../../../helpers/fixtures";
import { TicketList } from "../../../helpers/list";

/**
 * Visual guard (Antal 2026-12-07, V60): text the list cuts off must stay readable.
 * Select and link quick filters keep the width of their label, a sidebar entry that the
 * sidebar truncates carries its full text as a tooltip, and the list footer fits a phone.
 */

usePersona("agent2");

test.describe("ticket list labels", () => {
  test("no select or link quick filter cuts its label", async ({ page }) => {
    await new TicketList(page).goto();
    const labels = await page.locator(".quick-filters").evaluate((strip) =>
      Array.from(strip.querySelectorAll("button[data-slot='trigger'] span.truncate")).map((label) => ({
        text: label.textContent?.trim(),
        cut: label.scrollWidth > label.clientWidth + 1,
      }))
    );
    test.skip(!labels.length, "the site has no Select or Link quick filter");
    expect(labels.filter((label) => label.cut)).toEqual([]);
  });

  test("every sidebar entry the sidebar truncates has a tooltip with its full text", async ({ page }) => {
    await new TicketList(page).goto();
    const bare = await page.locator("[data-slot='sidebar-item']").evaluateAll((items) =>
      items
        .map((item) => {
          const label = item.querySelector("span.truncate");
          const control = item.querySelector("a, button");
          return {
            text: label?.textContent?.trim() || "",
            cut: !!label && label.scrollWidth > label.clientWidth + 1,
            title: control?.getAttribute("title") || "",
          };
        })
        .filter((entry) => entry.cut && entry.title !== entry.text)
        .map((entry) => entry.text)
    );
    expect(bare).toEqual([]);
  });

  test("the list footer fits a 390 px screen", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await new TicketList(page).goto().catch(() => page.goto("/helpdesk/tickets"));
    await page.waitForLoadState("networkidle");
    const count = page.getByText(/^\d+ of \d+$/);
    await expect(count).toBeVisible();
    const box = await count.boundingBox();
    expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  });
});
