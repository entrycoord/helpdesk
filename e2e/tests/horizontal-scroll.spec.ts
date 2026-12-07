import type { Page } from "@playwright/test";
import { expect, test, usePersona } from "../helpers/fixtures";
import { openTicket } from "../helpers/ticket";
import {
  clippedContent,
  horizontalScrollers,
  overflowingParent,
} from "../helpers/horizontalScroll";

/**
 * Rule 13 guard: no Settings page, dialog, popup or dropdown may scroll sideways.
 *
 * The Settings tabs are read at runtime from the sidebar (`[data-settings-group] nav button`), so a tab
 * added later is walked too. Nothing is allow-listed inside the Settings dialog; ticket tables and tab
 * bars are outside the scanned scopes (they scroll on purpose).
 */

usePersona("admin");

const WIDTHS = [1280, 1366, 1760];
const DIALOG = '[role="dialog"]';
const POPUPS = '[role="menu"], [role="listbox"], [data-reka-popper-content-wrapper]';

async function openSettings(page: Page) {
  await page.goto("/helpdesk/tickets");
  await page.waitForLoadState("networkidle");
  // the first button of the page is the sidebar user menu (its name is the site brand, translated)
  await page.getByRole("button").first().click();
  await page.getByRole("menuitem", { name: /^(Settings|Beállítások)$/ }).click();
  await expect(page.locator("[data-settings-group] nav button").first()).toBeVisible();
}

async function tabLabels(page: Page) {
  return page
    .locator("[data-settings-group] nav button")
    .evaluateAll((buttons) => buttons.map((button) => (button.textContent || "").trim()));
}

/** Sideways scrollers or clipped content in the Settings dialog (sidebar and page). */
async function settingsOffenders(page: Page) {
  const scrollers = await horizontalScrollers(page, DIALOG);
  const clipped = [
    ...(await clippedContent(page, "[data-settings-content]")),
    // the theme preview draws a UI mock that bleeds off its frame on purpose
    ...(await overflowingParent(page, "[data-settings-content]", ["[role='radiogroup']"])),
  ];
  return { scrollers, clipped };
}

for (const width of WIDTHS) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: 900 } });

    test("no Settings page scrolls sideways", async ({ page }) => {
      await openSettings(page);
      const labels = await tabLabels(page);
      expect(labels.length).toBeGreaterThan(8);

      const offenders: Record<string, unknown> = {};
      for (const label of labels) {
        await page.locator("[data-settings-group] nav button", { hasText: label }).first().click();
        await page.waitForTimeout(800);
        const found = await settingsOffenders(page);
        if (found.scrollers.length || found.clipped.length) offenders[label] = found;
      }
      expect(offenders).toEqual({});
    });

    test("the create form of a Settings page does not scroll sideways", async ({ page }) => {
      test.setTimeout(420_000);
      await openSettings(page);
      const labels = await tabLabels(page);
      const offenders: Record<string, unknown> = {};
      let opened = 0;
      for (const label of labels) {
        await openSettings(page);
        await page.locator("[data-settings-group] nav button", { hasText: label }).first().click();
        await page.waitForTimeout(600);
        // the first caption button of the page header that opens a create form
        const create = page
          .locator("[data-settings-content]")
          .getByRole("button", { name: /^(New|Create|Add|Új|Létrehozás|Hozzáadás)/ })
          .first();
        if (!(await create.isVisible().catch(() => false))) continue;
        await create.click();
        opened++;
        await page.waitForTimeout(800);
        const found = await settingsOffenders(page);
        if (found.scrollers.length || found.clipped.length) offenders[label] = found;
      }
      expect(opened).toBeGreaterThan(3);
      expect(offenders).toEqual({});
    });

    test("popups and dropdowns of the ticket list do not scroll sideways", async ({ page }) => {
      await page.goto("/helpdesk/tickets");
      await page.waitForLoadState("networkidle");
      const { opened, offenders } = await probePopups(page);
      expect(opened).toBeGreaterThan(0);
      expect(offenders).toEqual([]);
    });

    test("popups and dropdowns of a ticket do not scroll sideways", async ({ page }) => {
      await page.goto("/helpdesk/tickets");
      await page.waitForLoadState("networkidle");
      const hrefs = await page
        .locator("a[href*='/helpdesk/tickets/']")
        .evaluateAll((links) => links.map((link) => link.getAttribute("href") || ""));
      const ticketHref = hrefs.find((href) => /\/helpdesk\/tickets\/\d+$/.test(href));
      test.skip(!ticketHref, "no ticket on the site");
      await page.goto(ticketHref!);
      await page.waitForLoadState("networkidle");
      const { opened, offenders } = await probePopups(page);
      expect(opened).toBeGreaterThan(0);
      expect(offenders).toEqual([]);
    });

    test("the dropdowns of the new ticket form do not scroll sideways", async ({ page }) => {
      await page.goto("/helpdesk/tickets/new");
      await page.waitForLoadState("networkidle");
      const { opened, offenders } = await probePopups(page);
      expect(opened).toBeGreaterThan(0);
      expect(offenders).toEqual([]);
    });

    test("the create dialogs of the list pages do not scroll sideways", async ({ page }) => {
      const offenders: Record<string, unknown> = {};
      let opened = 0;
      for (const path of ["customers", "contacts", "call-logs", "kb", "teams"]) {
        await page.goto(`/helpdesk/${path}`);
        await page.waitForLoadState("networkidle");
        const create = page
          .getByRole("button", { name: /^(New|Create|Add|Új|Létrehozás|Hozzáadás)/ })
          .first();
        if (!(await create.isVisible().catch(() => false))) continue;
        await create.click();
        await page.waitForTimeout(800);
        if (!(await page.locator(DIALOG).count())) continue;
        opened++;
        const found = await horizontalScrollers(page, DIALOG);
        const clipped = [
          ...(await clippedContent(page, DIALOG)),
          ...(await overflowingParent(page, DIALOG)),
        ];
        if (found.length || clipped.length) offenders[path] = { found, clipped };
        // the dropdowns of the dialog's own fields
        const inner = await probePopups(page, DIALOG);
        if (inner.offenders.length) offenders[`${path} dropdowns`] = inner.offenders;
        await page.keyboard.press("Escape");
      }
      expect(opened).toBeGreaterThan(1);
      expect(offenders).toEqual({});
    });
  });
}

test.describe("composer toolbars", () => {
  // narrow enough that the formatting buttons do not fit in one row
  test.use({ viewport: { width: 1000, height: 900 } });

  test("the reply and comment composers wrap their toolbar instead of scrolling", async ({ page, ticket }) => {
    await openTicket(page, ticket.name);
    const offenders: Record<string, unknown> = {};
    for (const [key, opener] of [
      ["reply", page.getByRole("button", { name: /^Reply/ }).first()],
      ["comment", page.getByRole("button", { name: "Comment", exact: true })],
    ] as const) {
      await opener.click();
      const toolbar = '[data-testid="composer-toolbar"]';
      await expect(page.locator(toolbar).last()).toBeVisible();
      const found = [
        ...(await horizontalScrollers(page, toolbar)),
        ...(await clippedContent(page, toolbar)),
        ...(await overflowingParent(page, toolbar)),
      ];
      // wrapped: the toolbar is taller than one row of buttons
      const height = await page.locator(toolbar).last().evaluate((el) => el.getBoundingClientRect().height);
      if (found.length) offenders[key] = found;
      expect(height, `${key} toolbar wraps onto a second row`).toBeGreaterThan(40);
      if (key === "reply") {
        // the To row: the Cc / Bcc buttons wrap under the address box instead of running off the pane
        const row = '[data-testid="composer-recipients"]';
        const clipped = [
          ...(await horizontalScrollers(page, row)),
          ...(await clippedContent(page, row)),
          ...(await overflowingParent(page, row)),
        ];
        if (clipped.length) offenders["reply recipients"] = clipped;
      }
    }
    expect(offenders).toEqual({});
  });
});

/**
 * Opens every dropdown / popup trigger of the page (menus, pickers, filter, sort, columns), one after
 * the other, and collects the popups that scroll sideways.
 */
async function probePopups(page: Page, within?: string) {
  const offenders: unknown[] = [];
  let opened = 0;
  const scope = within ? page.locator(within) : page;
  const triggers = scope.locator(
    "[aria-haspopup], [role='combobox'], button:text-matches('^(Filter|Szűrő|Columns|Oszlopok)$')"
  );
  const count = Math.min(await triggers.count(), 24);
  for (let i = 0; i < count; i++) {
    await triggers
      .nth(i)
      .click({ timeout: 3_000 })
      .catch(() => undefined);
    await page.waitForTimeout(500);
    offenders.push(...onlyReal(await horizontalScrollers(page, POPUPS)));
    if (await page.locator(POPUPS).count()) opened++;
    await page.keyboard.press("Escape");
  }
  return { opened, offenders };
}

/** `MISSING` only says no popup was open: not an offender. */
function onlyReal<T extends { tag: string }>(list: T[]) {
  return list.filter((item) => item.tag !== "MISSING");
}
