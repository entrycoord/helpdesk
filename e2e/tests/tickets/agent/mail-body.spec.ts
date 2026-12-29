import { expect, test, usePersona } from "../../../helpers/fixtures";
import { openTicket } from "../../../helpers/ticket";

/**
 * A mail body is whatever a stranger sent. Mails stored before the framework sanitized every
 * body (a body that is one quoted tag went in raw) are still in the database, so the ticket
 * page must not run anything in them either. The attack: the feed answers with such a body.
 */

usePersona("agent");

// no network round trip: the image fails at once
const PAYLOAD = "<img src=data:, onerror=window.parent.__mailScript=1>";

test("a mail body with a handler runs no script in the ticket view", async ({ page, ticket }) => {
  let served = false;
  await page.route("**/api/method/frappe.desk.form.activity.get_activity_timeline**", async (route) => {
    const response = await route.fetch();
    const body = await response.text();
    const marker = `${ticket.subject} description`;
    served ||= body.includes(marker);
    await route.fulfill({ response, body: body.replaceAll(marker, `${marker}${PAYLOAD}`) });
  });

  await openTicket(page, ticket.name);
  const mail = page.frameLocator("iframe[title='Email content']").first();
  await expect(mail.locator("body")).toContainText(`${ticket.subject} description`);
  expect(served, "the feed carried the mail").toBe(true);
  await page.waitForTimeout(1000);
  expect(await page.evaluate(() => (window as any).__mailScript)).toBeUndefined();
});

test("a mail body that writes out a tag runs no script in the search results", async ({ page, ticket }) => {
  // the index keeps the text of a mail: an escaped tag in it comes back as a real one
  const hit = {
    id: `HD Ticket:${ticket.name}`,
    doctype: "HD Ticket",
    name: String(ticket.name),
    title: `${ticket.subject}${PAYLOAD}`,
    content: `${PAYLOAD}<mark>found</mark>`,
  };
  await page.route("**/api/method/helpdesk.api.search.search*", (route) =>
    route.fulfill({
      json: { message: { results: [hit], summary: { total_matches: 1, returned_matches: 1, duration: 0 } } },
    })
  );

  await page.goto("/helpdesk/search?q=found");
  await expect(page.locator("mark", { hasText: "found" })).toBeVisible();
  await page.waitForTimeout(1000);
  expect(await page.evaluate(() => (window as any).__mailScript)).toBeUndefined();
});

// the same body in the customer portal, where the reader is the victim
test.describe("customer portal", () => {
  usePersona("customer");

  for (const layout of ["timeline", "chat"]) {
    test(`a mail body with a handler runs no script in the ${layout} layout`, async ({ page, ticket }) => {
      await page.addInitScript((value) => localStorage.setItem("kb:conversation-layout", value), layout);
      let served = false;
      await page.route("**/api/method/frappe.desk.form.activity.get_activity_timeline**", async (route) => {
        const response = await route.fetch();
        const body = await response.text();
        const marker = `${ticket.subject} description`;
        served ||= body.includes(marker);
        await route.fulfill({ response, body: body.replaceAll(marker, `${marker}${PAYLOAD}`) });
      });

      await page.goto(`/help/tickets/${ticket.name}`);
      await expect(page.frameLocator("iframe").first().locator("body")).toContainText(
        `${ticket.subject} description`
      );
      expect(served, "the feed carried the mail").toBe(true);
      await page.waitForTimeout(1000);
      expect(await page.evaluate(() => (window as any).__mailScript)).toBeUndefined();
    });
  }
});
