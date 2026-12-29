import { expect, test, usePersona } from "../../../helpers/fixtures";
import { emailOf } from "../../../helpers/personas";

// the portal has no desk boot: its date locale and mail cards need their own wiring
usePersona("customer");

test("a Hungarian customer reads the mail card and its time in Hungarian", async ({ page, api, ticket }) => {
  const user = await api.userId(emailOf("customer"));
  await api.update("User", user, { language: "hu" });
  try {
    await page.goto(`/help/tickets/${ticket.name}`);
    const thread = page.locator(".portal-thread");
    await expect(page.frameLocator("iframe").first().locator("body")).toContainText(ticket.subject);
    await expect(thread).toContainText(/ezelőtt|másodperc|perce/);
    await expect(thread).not.toContainText(/Subject:|\bago\b/);
    // the site's 24-hour time format, not the portal's own English clock
    await expect(page.locator("body")).not.toContainText(/\d\s?(AM|PM)\b/);
  } finally {
    await api.update("User", user, { language: "en" });
  }
});
