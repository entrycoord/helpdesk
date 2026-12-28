import { expect, test, uid, usePersona } from "../../../helpers/fixtures";
import { emailOf } from "../../../helpers/personas";
import { openSettings, snapshotSettings } from "../../../helpers/settings";
import { composer, openTicket } from "../../../helpers/ticket";
import type { Api } from "../../../helpers/api";

usePersona("agent");

const DRAFT_FIELDS = [
  "enable_email_drafts",
  "email_draft_autosave",
  "email_draft_autosave_seconds",
  "email_draft_retention_days",
  "email_draft_expiry_warning_days",
];

/** Switch drafts on (autosave 5 s) for one test; the returned function puts the settings back. */
async function draftsOn(api: Api, extra: Record<string, unknown> = {}) {
  const restore = await snapshotSettings(api, DRAFT_FIELDS);
  await api.update("HD Settings", "HD Settings", {
    enable_email_drafts: 1,
    email_draft_autosave: 1,
    email_draft_autosave_seconds: "5",
    email_draft_retention_days: 90,
    email_draft_expiry_warning_days: 14,
    ...extra,
  });
  return restore;
}

// the e2e agent only exists for these specs: whatever drafts a test leaves behind go, so the next
// run starts with an empty "My drafts" page and the 20-draft limit is never in the way
// Only the owner may delete a draft, so this runs as the agent. The agent's browser may still be
// touching its User row, which can deadlock the login: retry a few times.
test.afterEach(async ({ api, apiAs }) => {
  const left = await api.list("HD Email Draft", { filters: { owner: emailOf("agent") } });
  if (!left.length) return;
  await expect(async () => {
    const agent = await apiAs("agent");
    for (const draft of left) await agent.delete("HD Email Draft", draft.name).catch(() => undefined);
    expect(await api.list("HD Email Draft", { filters: { owner: emailOf("agent") } })).toEqual([]);
  }).toPass({ intervals: [500, 1000, 2000], timeout: 15_000 });
});

const draftsOf = (api: Api, ticket: string) =>
  api.list("HD Email Draft", {
    fields: ["name", "content", "recipients", "saved_by", "modified"],
    filters: { reference_name: ticket },
  });

async function openReply(page: import("@playwright/test").Page, ticket: string) {
  await openTicket(page, ticket);
  // the composer pill shows the draft's text instead of "Send a reply", so the shortcut opens it
  await page.keyboard.press("r");
  await expect(composer(page)).toBeVisible();
}

test("with drafts off the reply box has no draft controls and saves nothing on the server", async ({
  page,
  api,
  ticket,
}) => {
  const restore = await snapshotSettings(api, DRAFT_FIELDS);
  await api.update("HD Settings", "HD Settings", { enable_email_drafts: 0 });
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially("Only in this browser");
    await page.waitForTimeout(6500);
    await expect(page.getByRole("button", { name: "Save draft" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Drafts", exact: true })).toHaveCount(0);
    expect(await draftsOf(api, ticket.name)).toEqual([]);
    // the text still survives a reload, as before
    await openReply(page, ticket.name);
    await expect(composer(page)).toContainText("Only in this browser");
  } finally {
    await restore();
  }
});

test("a reply saves itself as a draft, survives a reload and is deleted once it is sent", async ({
  page,
  api,
  ticket,
}) => {
  const restore = await draftsOn(api);
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially("Draft that saves itself");

    await expect.poll(async () => (await draftsOf(api, ticket.name)).length, { timeout: 20_000 }).toBe(1);
    const [draft] = await draftsOf(api, ticket.name);
    expect(draft.content).toContain("Draft that saves itself");
    expect(draft.saved_by).toBe("Auto");
    await expect(page.getByTestId("email-draft-status")).toHaveAttribute("data-state", "saved");
    await expect(page.getByTestId("reply-drafts-badge")).toHaveText("1");

    await openReply(page, ticket.name); // reload: the browser's copy comes back
    await expect(composer(page)).toContainText("Draft that saves itself");

    await page.getByRole("button", { name: /^Send/ }).click();
    await expect.poll(() => draftsOf(api, ticket.name), { timeout: 20_000 }).toEqual([]);
    const sent = await api.list("Communication", {
      fields: ["content"],
      filters: { reference_name: ticket.name, sent_or_received: "Sent" },
    });
    expect(sent).toEqual([expect.objectContaining({ content: expect.stringContaining("Draft that saves itself") })]);
  } finally {
    await restore();
  }
});

test("a send that fails keeps the text and the draft", async ({ page, api, ticket }) => {
  const restore = await draftsOn(api);
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially("Must not be lost");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(1);

    await page.route("**/api/method/run_doc_method*", (route) => route.abort());
    await page.getByRole("button", { name: /^Send/ }).click();
    await expect(composer(page)).toContainText("Must not be lost");
    await page.unroute("**/api/method/run_doc_method*");
    expect(await draftsOf(api, ticket.name)).toHaveLength(1);
  } finally {
    await restore();
  }
});

test("New email keeps the first draft; the popup lists it, resumes it and deletes it", async ({ page, api, ticket }) => {
  const restore = await draftsOn(api);
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially("First letter");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(1);

    await page.getByRole("button", { name: "Drafts", exact: true }).click();
    await page.getByRole("button", { name: "New email" }).click();
    await expect(composer(page)).toHaveText("");
    await composer(page).click();
    await composer(page).pressSequentially("Second letter");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(2);

    // the popup lists the other draft, not the one being edited
    await page.getByRole("button", { name: "Drafts", exact: true }).click();
    const cards = page.getByTestId("email-draft-card");
    await expect(cards).toHaveCount(1);
    await expect(cards.first()).toContainText("First letter");
    await cards.first().click();
    await expect(composer(page)).toContainText("First letter");

    // delete the second one from the popup
    await page.getByRole("button", { name: "Drafts", exact: true }).click();
    await expect(cards).toHaveCount(1);
    await cards.first().getByRole("button", { name: "Delete draft" }).click();
    await page.getByRole("dialog").last().getByRole("button", { name: "Delete" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(1);
  } finally {
    await restore();
  }
});

test("discard asks first, then deletes the draft and empties the box", async ({ page, api, ticket }) => {
  const restore = await draftsOn(api);
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially("Throw this away");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(1);

    await page.getByRole("button", { name: "Discard" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Discard" }).click();
    await expect.poll(() => draftsOf(api, ticket.name)).toEqual([]);
  } finally {
    await restore();
  }
});

test("offline the box says so and keeps the text, back online it saves", async ({ page, context, api, ticket }) => {
  const restore = await draftsOn(api);
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await context.setOffline(true);
    await composer(page).pressSequentially("Typed while offline");
    await expect(page.getByTestId("email-draft-status")).toHaveAttribute("data-state", "error", { timeout: 20_000 });
    expect(await draftsOf(api, ticket.name)).toEqual([]);
    await context.setOffline(false);
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length, { timeout: 40_000 }).toBe(1);
    await expect(page.getByTestId("email-draft-status")).toHaveAttribute("data-state", "saved");
  } finally {
    await restore();
  }
});

test("a draft changed from another device is a conflict, nothing is overwritten, save as copy keeps both", async ({
  page,
  api,
  apiAs,
  ticket,
}) => {
  const restore = await draftsOn(api);
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially("Original text");
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(1);
    const [draft] = await draftsOf(api, ticket.name);

    // the same agent saves the draft from elsewhere
    const agent = await apiAs("agent");
    const elsewhere = await agent.call("helpdesk.api.email_draft.save_draft", {
      payload: { content: "<p>Changed elsewhere</p>", last_edit_source: "other-device" },
      name: draft.name,
      expected_modified: draft.modified,
      saved_by: "Manual",
    });
    expect(elsewhere.status).toBe("saved");

    await composer(page).click();
    await composer(page).pressSequentially(" plus more");
    await expect(page.getByTestId("email-draft-bar")).toHaveAttribute("data-bar", "conflict", { timeout: 20_000 });
    const [kept] = await draftsOf(api, ticket.name);
    expect(kept.content).toContain("Changed elsewhere");

    await page.getByRole("button", { name: "Save as copy" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(2);
  } finally {
    await restore();
  }
});

test("My drafts lists the drafts and opens one in its ticket", async ({ page, api, ticket }) => {
  const restore = await draftsOn(api);
  const text = `Find me on the drafts page ${uid()}`;
  try {
    await openReply(page, ticket.name);
    await composer(page).click();
    await composer(page).pressSequentially(text);
    await page.getByRole("button", { name: "Save draft" }).click();
    await expect.poll(async () => (await draftsOf(api, ticket.name)).length).toBe(1);

    await page.getByText("My drafts", { exact: true }).first().click();
    await expect(page).toHaveURL(/\/helpdesk\/drafts$/);
    const card = page.getByTestId("email-draft-card").filter({ hasText: text });
    await expect(card).toBeVisible();
    await card.click();
    await expect(page).toHaveURL(new RegExp(`/helpdesk/tickets/${ticket.name}$`));
    await expect(composer(page)).toContainText(text);
  } finally {
    await restore();
  }
});

test("an admin switches drafts on and sets how long they are kept in the settings modal", async ({
  pageAs,
  api,
}) => {
  const restore = await snapshotSettings(api, DRAFT_FIELDS);
  await api.update("HD Settings", "HD Settings", { enable_email_drafts: 0 });
  try {
    const admin = await pageAs("admin");
    await admin.goto("/helpdesk/tickets");
    const dialog = await openSettings(admin, "Email drafts");
    await dialog.getByRole("switch").first().click();
    await dialog.getByLabel("Keep drafts for (days)").fill("45");
    await dialog.getByLabel("Warn before deletion (days)").fill("7");
    await dialog.getByRole("button", { name: "Save", exact: true }).click();
    await expect
      .poll(async () => {
        const settings = await api.get("HD Settings", "HD Settings");
        return [settings.enable_email_drafts, settings.email_draft_retention_days, settings.email_draft_expiry_warning_days];
      })
      .toEqual([1, 45, 7]);
  } finally {
    await restore();
  }
});
