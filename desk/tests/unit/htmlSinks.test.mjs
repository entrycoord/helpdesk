// Every place that hands a string to the HTML parser of the app's own document, in desk, shared and
// the portal. A new one has to clean its input, or be listed here with the reason it cannot carry
// foreign markup. Behaviour is attacked in e2e/tests/tickets/agent/mail-body.spec.ts.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../../..", import.meta.url));
const read = (path) => readFileSync(join(root, path), "utf8");

function sources(directory) {
  return readdirSync(join(root, directory), { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) return entry.name === "node_modules" ? [] : sources(path);
    return /\.(vue|ts|js|jsx|tsx)$/.test(entry.name) && !/\.test\./.test(entry.name) ? [path] : [];
  });
}

const CLEANED = /^(sanitizeEmailHtml|sanitizeHighlight|sanitizeArticleHtml|formatWhatsAppText)\(/;

const KNOWN = {
  "desk/src/components/ConfirmDialog.vue": ["v-html message"], // translated constants only
  "desk/src/components/dialogs.jsx": ["v-html dialog.html"], // set by code, never from a document
  "studio/helpdesk/components/ticket/NewTicketForm.vue": ["v-html about"], // DOMPurify in `about`
  "studio/helpdesk/components/ticket/PortalEmailContent.vue": ["innerHTML label"], // a constant
};

test("every v-html and innerHTML write is cleaned or listed with its reason", () => {
  const found = {};
  for (const path of ["desk/src", "shared/src", "studio/helpdesk"].flatMap(sources)) {
    const code = read(path);
    const sinks = [
      ...[...code.matchAll(/v-html=(?:"([^"]*)"|\{([^}]*)\})/g)]
        .map((m) => (m[1] ?? m[2]).trim())
        .filter((expression) => !CLEANED.test(expression))
        .map((expression) => `v-html ${expression}`),
      ...[...code.matchAll(/(\w+)\.(?:innerHTML|outerHTML)\s*\+?=(?!=)/g)].map((m) => `innerHTML ${m[1]}`),
      ...[...code.matchAll(/insertAdjacentHTML|createContextualFragment/g)].map((m) => m[0]),
    ];
    if (sinks.length) found[relative(".", path)] = sinks;
  }
  assert.deepEqual(found, KNOWN);
});

test("bodies handed to the framework's parsers are cleaned first", () => {
  for (const [path, call] of [
    ["desk/src/components/ticket-agent/timeline/TicketTimeline.vue", "sanitizeEmailHtml(plainTextToHtml("],
    ["desk/src/components/suspended-email/SuspendedEmailContent.vue", "sanitizeEmailHtml(plainTextToHtml("],
    // the reply quote: it enters the composer and goes out with the mail
    ["desk/src/components/communication-area/CommunicationArea.vue", "quotedContent.value = sanitizeEmailHtml(body)"],
    ["studio/helpdesk/components/ticket/PortalTicketThread.vue", "sanitizeEmailHtml(plainTextToHtml("],
    ["studio/helpdesk/components/ticket/PortalEmailContent.vue", "stripEmailColors(sanitizeEmailHtml("],
    ["studio/helpdesk/components/knowledge_base/PortalArticleBody.vue", "sanitizeArticleHtml(props.content)"],
  ])
    assert.ok(read(path).includes(call), `${path}: ${call}`);
});

test("frames that show or measure foreign HTML never run its scripts", () => {
  const portal = read("studio/helpdesk/components/ticket/PortalEmailContent.vue");
  assert.match(portal, /sandbox="allow-same-origin allow-popups allow-popups-to-escape-sandbox"/);
  assert.match(portal, /script-src 'none'/);
  const writes = ["desk/src", "shared/src", "studio/helpdesk"]
    .flatMap(sources)
    .filter((path) => /\.write\(html\)|document\.write/.test(read(path)));
  assert.deepEqual(writes, ["shared/src/tiptap.ts"]);
  assert.match(read("shared/src/tiptap.ts"), /setAttribute\("sandbox", "allow-same-origin"\)/);
});

test("WhatsApp text is escaped before its own markup is added", async () => {
  const { formatWhatsAppText } = await import("../../../shared/src/whatsapp/format.ts");
  const html = formatWhatsAppText('<img src=x onerror=a()> https://a.b/"onmouseover="a() *bold*');
  assert.ok(!html.includes("<img"), html);
  assert.ok(!/href="[^"]*"onmouseover/.test(html), html);
  assert.ok(html.includes("<b>bold</b>"), html);
});
