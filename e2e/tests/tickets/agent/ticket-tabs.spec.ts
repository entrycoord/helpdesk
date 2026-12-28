import { expect, test, usePersona } from "../../../helpers/fixtures";
import { openTicket } from "../../../helpers/ticket";

/**
 * Visual guard (Antal 2026-12-07, N5): the tab row of the ticket page never cuts a tab off.
 * What does not fit a phone goes to a "More tabs" menu, and a tab picked there stays visible in the row.
 */

usePersona("agent");

test("phone ticket tabs: none is cut off, the rest sits in the More tabs menu", async ({
  page,
  ticket,
}) => {
  // narrow enough that Details, Activity and Comments do not fit in one row
  await page.setViewportSize({ width: 280, height: 700 });
  await openTicket(page, ticket.name);

  const row = page.locator("[data-slot='tab-list']");
  await expect(row).toBeVisible();
  const edge = async () =>
    row.evaluate((list) => {
      const right = list.getBoundingClientRect().right;
      return Array.from(
        list.querySelectorAll<HTMLElement>("[data-slot='tab-trigger'], button")
      )
        .filter((el) => getComputedStyle(el).visibility !== "hidden")
        .filter((el) => el.getBoundingClientRect().right > right + 1)
        .map((el) => el.textContent?.trim());
    });
  expect(await edge()).toEqual([]);

  const more = row.getByRole("button", { name: "More tabs" });
  await expect(more).toBeVisible();
  await more.click();
  await page.getByRole("menuitem", { name: "Comments" }).click();
  await expect(row.getByRole("tab", { name: "Comments" })).toHaveAttribute(
    "aria-selected",
    "true"
  );
  expect(await edge()).toEqual([]);
});
