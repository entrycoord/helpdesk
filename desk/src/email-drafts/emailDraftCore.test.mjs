// Run: node --test src/email-drafts/emailDraftCore.test.mjs   (from the desk folder)
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(
  new URL("./emailDraftCore.ts", import.meta.url),
  "utf8"
);
const js = ts.transpile(source, {
  module: ts.ModuleKind.ESNext,
  target: ts.ScriptTarget.ES2022,
});
const core = await import(
  `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
);
const {
  BACKOFF_SECONDS,
  DraftApiError,
  DraftSyncController,
  classifySaveFailure,
  daysUntil,
  emptySnapshot,
  fingerprint,
  fromServerDraft,
  htmlHasContent,
  legacyLocalRecord,
  localKey,
  parseLocalRecord,
  snapshotIsEmpty,
  splitAddresses,
  toPayload,
} = core;

// ---- helpers -------------------------------------------------------------------

function fakeClock() {
  let now = 1_000_000;
  let nextId = 1;
  const timers = new Map();
  return {
    now: () => now,
    setTimeout(callback, ms) {
      const id = nextId++;
      timers.set(id, { at: now + ms, callback });
      return id;
    },
    clearTimeout(id) {
      timers.delete(id);
    },
    pending: () => timers.size,
    /** Move time forward, firing due timers in order; lets awaited saves settle in between. */
    async advance(ms) {
      const end = now + ms;
      for (;;) {
        const due = [...timers.entries()]
          .filter(([, t]) => t.at <= end)
          .sort((a, b) => a[1].at - b[1].at)[0];
        if (!due) break;
        timers.delete(due[0]);
        now = due[1].at;
        due[1].callback();
        await settle();
      }
      now = end;
      await settle();
    },
  };
}

async function settle() {
  for (let i = 0; i < 10; i++) await Promise.resolve();
}

function fakeTransport(script = []) {
  const calls = [];
  let counter = 0;
  const transport = {
    calls,
    gate: null, // a promise that holds every save until resolved
    async save(request) {
      calls.push(request);
      if (transport.gate) await transport.gate;
      const next = script.shift();
      if (next instanceof Error) throw next;
      if (next) return next;
      counter += 1;
      return {
        status: "saved",
        name: request.name || "DRAFT-1",
        modified: `2026-12-08 10:00:0${counter}`,
        warnings: [],
      };
    },
  };
  return transport;
}

const snap = (content, extra = {}) => ({
  ...emptySnapshot(),
  content,
  to: ["customer@example.com"],
  ...extra,
});

function setup({ script = [], autosave = { enabled: true, seconds: 5 } } = {}) {
  const clock = fakeClock();
  const transport = fakeTransport(script);
  const states = [];
  const persistent = [];
  const controller = new DraftSyncController({
    transport,
    reference: { doctype: "HD Ticket", name: "42" },
    source: "tab-1",
    autosave: () => autosave,
    clock,
    onState: (state) => states.push(state.status),
    onPersistentFailure: (error) => persistent.push(error.kind),
  });
  return { clock, transport, controller, states, persistent, autosave };
}

// ---- emptiness, fingerprint, payload --------------------------------------------

test("htmlHasContent: text and media count, an empty editor document does not", () => {
  assert.equal(htmlHasContent(""), false);
  assert.equal(htmlHasContent(null), false);
  assert.equal(htmlHasContent("<p></p>"), false);
  assert.equal(htmlHasContent("<p>&nbsp; </p><p><br></p>"), false);
  assert.equal(htmlHasContent("<p>Hello</p>"), true);
  assert.equal(htmlHasContent('<p><img src="a.png"></p>'), true);
  assert.equal(htmlHasContent("<video src='a.mp4'></video>"), true);
});

test("snapshotIsEmpty: recipients and quote do not make a draft, an attachment does", () => {
  const s = snap("<p></p>", { quotedContent: "<p>old mail</p>" });
  assert.equal(snapshotIsEmpty(s), true);
  s.attachments = [{ name: "FILE-1", file_name: "a.pdf", file_url: "/a.pdf" }];
  assert.equal(snapshotIsEmpty(s), false);
});

test("fingerprint: an empty editor document equals no document; every real change differs", () => {
  assert.equal(fingerprint(snap("<p></p>")), fingerprint(snap("")));
  const base = fingerprint(snap("<p>a</p>"));
  assert.notEqual(base, fingerprint(snap("<p>b</p>")));
  assert.notEqual(base, fingerprint(snap("<p>a</p>", { cc: ["x@y.z"] })));
  assert.notEqual(base, fingerprint(snap("<p>a</p>", { sender: "me@x.y" })));
  assert.notEqual(
    base,
    fingerprint(snap("<p>a</p>", { signatureMode: "none" }))
  );
  assert.notEqual(
    base,
    fingerprint(
      snap("<p>a</p>", {
        attachments: [{ name: "F", file_name: "f", file_url: "/f" }],
      })
    )
  );
});

test("toPayload: only keys the server knows; attachments by File name; no subject or thread", () => {
  const payload = toPayload(
    snap("<p>Hi</p>", {
      cc: ["a@b.c", "d@e.f"],
      attachments: [{ name: "FILE-1", file_name: "a.pdf", file_url: "/a.pdf" }],
    }),
    { doctype: "HD Ticket", name: "42" },
    "tab-1"
  );
  assert.deepEqual(Object.keys(payload).sort(), [
    "attachments",
    "bcc",
    "cc",
    "content",
    "last_edit_source",
    "quoted_content",
    "recipients",
    "reference_doctype",
    "reference_name",
    "sender",
    "signature_mode",
  ]);
  assert.equal(payload.cc, "a@b.c, d@e.f");
  assert.deepEqual(payload.attachments, [{ file: "FILE-1" }]);
});

test("fromServerDraft: text always kept; missing attachment dropped and counted; bad signature mode falls back", () => {
  const { snapshot, droppedAttachments } = fromServerDraft({
    name: "D1",
    modified: "x",
    content: "<p>text</p>",
    recipients: "a@b.c, d@e.f",
    cc: "",
    signature_mode: "weird",
    attachments: [
      { file: "F1", file_name: "one.pdf", file_url: "/1", exists: true },
      { file: "F2", file_name: "two.pdf", file_url: "/2", exists: false },
    ],
  });
  assert.equal(snapshot.content, "<p>text</p>");
  assert.deepEqual(snapshot.to, ["a@b.c", "d@e.f"]);
  assert.deepEqual(snapshot.cc, []);
  assert.equal(snapshot.signatureMode, "default");
  assert.deepEqual(
    snapshot.attachments.map((f) => f.name),
    ["F1"]
  );
  assert.equal(droppedAttachments, 1);
});

test("splitAddresses and daysUntil", () => {
  assert.deepEqual(splitAddresses(" a@b.c ,, d@e.f "), ["a@b.c", "d@e.f"]);
  assert.deepEqual(splitAddresses(null), []);
  const now = new Date(2026, 11, 8, 23, 59);
  assert.equal(daysUntil("2026-12-08", now), 0);
  assert.equal(daysUntil("2026-12-22", now), 14);
  assert.equal(daysUntil("2026-12-07", now), -1);
});

// ---- the local copy ------------------------------------------------------------

test("local record: round trip, garbage and wrong version give null, legacy keys convert", () => {
  assert.equal(localKey("a@b.c", "42"), "email-draft-local:a@b.c:42");
  assert.equal(parseLocalRecord(null), null);
  assert.equal(parseLocalRecord("not json"), null);
  assert.equal(parseLocalRecord(JSON.stringify({ v: 2, snapshot: {} })), null);
  const record = {
    v: 1,
    snapshot: snap("<p>x</p>", { bcc: ["z@z.z"] }),
    draftName: "D1",
    baseModified: "2026-12-08 10:00:01",
    dirty: true,
    localAt: 5,
  };
  assert.deepEqual(parseLocalRecord(JSON.stringify(record)), record);
  const broken = parseLocalRecord(
    JSON.stringify({ v: 1, snapshot: { content: 5, to: "x", attachments: [1] } })
  );
  assert.equal(broken.snapshot.content, "");
  assert.deepEqual(broken.snapshot.to, []);
  assert.deepEqual(broken.snapshot.attachments, []);

  assert.equal(legacyLocalRecord("<p></p>", null), null);
  const legacy = legacyLocalRecord("<p>old</p>", "<p>quote</p>");
  assert.equal(legacy.snapshot.content, "<p>old</p>");
  assert.equal(legacy.snapshot.quotedContent, "<p>quote</p>");
  assert.equal(legacy.draftName, null);
});

// ---- failure classes -------------------------------------------------------------

test("classifySaveFailure", () => {
  assert.deepEqual(classifySaveFailure({ offline: true }, false), {
    kind: "offline",
    retryable: true,
  });
  assert.equal(classifySaveFailure({ status: 429 }, true).kind, "rate");
  assert.equal(classifySaveFailure({ status: 401 }, true).retryable, false);
  assert.equal(
    classifySaveFailure({ status: 403, excType: "PermissionError" }, true).kind,
    "gone"
  );
  assert.equal(
    classifySaveFailure({ status: 403, excType: "PermissionError" }, false).kind,
    "permission"
  );
  assert.equal(
    classifySaveFailure({ status: 417, excType: "ValidationError" }, false).kind,
    "invalid"
  );
  assert.deepEqual(classifySaveFailure({ status: 500 }, false), {
    kind: "server",
    retryable: true,
  });
});

// ---- the controller ---------------------------------------------------------------

test("autosave: nothing before the idle time, one save after it, with the version token afterwards", async () => {
  const { clock, transport, controller } = setup();
  controller.update(snap("<p>one</p>"));
  assert.equal(controller.state.status, "dirty");
  await clock.advance(4_900);
  assert.equal(transport.calls.length, 0);
  await clock.advance(200);
  assert.equal(transport.calls.length, 1);
  assert.equal(transport.calls[0].savedBy, "Auto");
  assert.equal(transport.calls[0].name, null);
  assert.equal(transport.calls[0].expectedModified, null);
  assert.equal(controller.state.status, "saved");
  assert.equal(controller.state.name, "DRAFT-1");

  controller.update(snap("<p>two</p>"));
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 2);
  assert.equal(transport.calls[1].name, "DRAFT-1");
  assert.equal(transport.calls[1].expectedModified, "2026-12-08 10:00:01");
});

test("autosave: typing keeps pushing the idle timer, but the save comes at 4x the idle time at the latest", async () => {
  const { clock, transport, controller } = setup();
  for (let i = 0; i < 6; i++) {
    controller.update(snap(`<p>${i}</p>`));
    await clock.advance(4_000); // always before the 5 s idle time ends
  }
  // 24 s of typing: the 20 s ceiling has fired once
  assert.equal(transport.calls.length, 1);
});

test("autosave off: changes stay dirty, no timer, a manual save works", async () => {
  const { clock, transport, controller } = setup({
    autosave: { enabled: false, seconds: 5 },
  });
  controller.update(snap("<p>x</p>"));
  assert.equal(clock.pending(), 0);
  await clock.advance(120_000);
  assert.equal(transport.calls.length, 0);
  assert.equal(controller.state.status, "dirty");
  assert.equal(await controller.save("Manual"), "saved");
  assert.equal(transport.calls[0].savedBy, "Manual");
  assert.equal(controller.state.status, "saved");
});

test("a blank box never creates a draft; an existing draft follows the person emptying the box", async () => {
  const { clock, transport, controller } = setup();
  controller.update(snap("<p></p>"));
  await clock.advance(60_000);
  assert.equal(transport.calls.length, 0);
  assert.equal(controller.state.status, "idle");

  controller.update(snap("<p>text</p>"));
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 1);
  controller.update(snap(""));
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 2);
  assert.equal(transport.calls[1].payload.content, "");
});

test("changes during a save are coalesced into one follow-up; one request at a time", async () => {
  const { clock, transport, controller } = setup();
  let release;
  transport.gate = new Promise((resolve) => (release = resolve));
  controller.update(snap("<p>a</p>"));
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 1);
  assert.equal(controller.state.status, "saving");
  controller.update(snap("<p>ab</p>"));
  controller.update(snap("<p>abc</p>"));
  await clock.advance(30_000);
  assert.equal(transport.calls.length, 1, "still the first request only");
  transport.gate = null;
  release();
  await settle();
  assert.equal(controller.state.status, "dirty");
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 2);
  assert.equal(transport.calls[1].payload.content, "<p>abc</p>");
  assert.equal(controller.state.status, "saved");
});

test("a failed save backs off 5-10-30-60 s, speaks once after three failures, and recovers", async () => {
  const offline = () => new DraftApiError("offline", true);
  const { clock, transport, controller, persistent } = setup({
    script: [offline(), offline(), offline(), offline(), offline()],
  });
  controller.update(snap("<p>x</p>"));
  await clock.advance(5_000); // 1st try fails
  assert.equal(controller.state.status, "error");
  assert.equal(controller.state.error.kind, "offline");
  assert.equal(transport.calls.length, 1);
  await clock.advance(BACKOFF_SECONDS[0] * 1000);
  assert.equal(transport.calls.length, 2);
  await clock.advance(BACKOFF_SECONDS[1] * 1000 - 1);
  assert.equal(transport.calls.length, 2);
  await clock.advance(1);
  assert.equal(transport.calls.length, 3);
  assert.deepEqual(persistent, ["offline"], "told once after the third failure");
  await clock.advance(BACKOFF_SECONDS[2] * 1000);
  assert.equal(transport.calls.length, 4);
  await clock.advance(BACKOFF_SECONDS[3] * 1000);
  assert.equal(transport.calls.length, 5);
  assert.deepEqual(persistent, ["offline"], "not told again");
  await clock.advance(60_000); // the sixth succeeds (script is empty)
  assert.equal(controller.state.status, "saved");
  assert.equal(controller.state.failures, 0);
  assert.equal(controller.state.persistentFailure, false);
  assert.equal(controller.state.error, null);
});

test("a failure that cannot heal by itself is not retried; the next edit tries again", async () => {
  const { clock, transport, controller } = setup({
    script: [new DraftApiError("invalid", false, "The draft is too large")],
  });
  controller.update(snap("<p>x</p>"));
  await clock.advance(5_000);
  assert.equal(controller.state.status, "error");
  assert.equal(controller.state.error.reason, "The draft is too large");
  await clock.advance(300_000);
  assert.equal(transport.calls.length, 1);
  controller.update(snap("<p>x smaller</p>"));
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 2);
  assert.equal(controller.state.status, "saved");
});

test("a plain thrown error counts as a retryable server failure", async () => {
  const { clock, transport, controller } = setup({
    script: [new Error("boom")],
  });
  controller.update(snap("<p>x</p>"));
  await clock.advance(5_000);
  assert.equal(controller.state.error.kind, "server");
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 2);
  assert.equal(controller.state.status, "saved");
});

test("conflict: automatic saves stop, nothing is overwritten; save-as-copy writes a new draft", async () => {
  const { clock, transport, controller } = setup({
    script: [
      {
        status: "saved",
        name: "D1",
        modified: "2026-12-08 10:00:00",
        warnings: [],
      },
      {
        status: "conflict",
        name: "D1",
        serverModified: "2026-12-08 10:05:00",
        serverEditSource: "tab-9",
      },
    ],
  });
  controller.update(snap("<p>a</p>"));
  await clock.advance(5_000);
  controller.update(snap("<p>b</p>"));
  await clock.advance(5_000);
  assert.equal(controller.state.status, "conflict");
  assert.equal(controller.state.conflict.serverEditSource, "tab-9");
  const before = transport.calls.length;
  controller.update(snap("<p>c</p>"));
  await clock.advance(120_000);
  assert.equal(transport.calls.length, before, "no save while in conflict");

  assert.equal(await controller.saveAsCopy(), "saved");
  const copy = transport.calls.at(-1);
  assert.equal(copy.name, null);
  assert.equal(copy.expectedModified, null);
  assert.equal(copy.payload.content, "<p>c</p>");
  assert.equal(controller.state.status, "saved");
});

test("a draft that vanished (sent in another tab) stops the saves; save-as-copy brings the text back", async () => {
  const { clock, transport, controller } = setup({
    script: [
      {
        status: "saved",
        name: "D1",
        modified: "2026-12-08 10:00:00",
        warnings: [],
      },
      new DraftApiError("gone", false),
    ],
  });
  controller.update(snap("<p>a</p>"));
  await clock.advance(5_000);
  controller.update(snap("<p>b</p>"));
  await clock.advance(5_000);
  assert.equal(controller.state.status, "gone");
  await clock.advance(200_000);
  assert.equal(transport.calls.length, 2);
  assert.equal(await controller.saveAsCopy(), "saved");
  assert.equal(transport.calls.at(-1).name, null);
});

test("suspend (a send is under way): an emptied box never overwrites the draft; resume sees the real state", async () => {
  const { clock, transport, controller } = setup();
  controller.update(snap("<p>letter</p>"));
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 1);

  controller.suspend();
  controller.update(snap("")); // the composer was cleared for the send
  await clock.advance(60_000);
  assert.equal(transport.calls.length, 1);
  assert.equal(await controller.save("Manual"), "suspended");

  controller.resume();
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 2, "after a failed send the restored text saves");
});

test("settle: a send during the first create waits for it, so the draft name is known and can be deleted", async () => {
  const { clock, transport, controller } = setup();
  let release;
  transport.gate = new Promise((resolve) => (release = resolve));
  controller.update(snap("<p>letter</p>"));
  await clock.advance(5_000);
  assert.equal(controller.state.status, "saving");
  assert.equal(controller.state.name, null, "create still in flight: no name yet");

  controller.suspend(); // the send starts
  let settled = false;
  const waiting = controller.settle().then(() => (settled = true));
  await settle();
  assert.equal(settled, false, "settle waits for the request");

  transport.gate = null;
  release();
  await waiting;
  assert.equal(controller.state.name, "DRAFT-1", "the created draft is now known");
  assert.equal(transport.calls.length, 1, "no follow-up save while suspended");
});

test("settle: returns at once with nothing in flight, and a failed request does not throw", async () => {
  const { controller, transport } = setup({ script: [new Error("boom")] });
  await controller.settle();
  controller.update(snap("<p>x</p>"));
  assert.equal(await controller.save("Manual"), "failed");
  await controller.settle();
  assert.equal(transport.calls.length, 1);
});

test("generation: a save that finishes after detach or attach does not touch the new state", async () => {
  const { clock, transport, controller } = setup();
  let release;
  transport.gate = new Promise((resolve) => (release = resolve));
  controller.update(snap("<p>old letter</p>"));
  await clock.advance(5_000);
  assert.equal(controller.state.status, "saving");

  controller.detach(); // new letter while the create is still on its way
  controller.update(emptySnapshot()); // the box shows the blank letter
  transport.gate = null;
  release();
  await controller.settle();
  assert.equal(controller.state.name, null, "the late answer is not attached to the new letter");
  assert.equal(controller.state.status, "idle");

  // same for an attach to another draft
  const second = setup();
  let releaseSecond;
  second.transport.gate = new Promise((resolve) => (releaseSecond = resolve));
  second.controller.update(snap("<p>old letter</p>"));
  await second.clock.advance(5_000);
  second.controller.attach("D9", "2026-12-08 09:00:00", snap("<p>opened</p>"), true);
  second.controller.update(snap("<p>opened</p>"));
  second.transport.gate = null;
  releaseSecond();
  await second.controller.settle();
  assert.equal(second.controller.state.name, "D9");
  assert.equal(second.controller.state.modified, "2026-12-08 09:00:00");
  assert.equal(second.controller.state.status, "saved");
});

test("generation: a failure of a save from before the detach is not counted or retried", async () => {
  const { clock, transport, controller } = setup({ script: [new Error("boom")] });
  let release;
  transport.gate = new Promise((resolve) => (release = resolve));
  controller.update(snap("<p>old letter</p>"));
  await clock.advance(5_000);
  controller.detach();
  controller.update(emptySnapshot());
  transport.gate = null;
  release();
  await controller.settle();
  await clock.advance(120_000);
  assert.equal(controller.state.failures, 0);
  assert.equal(transport.calls.length, 1, "no retry timer was set");
});

test("attach: an opened draft is clean; a local copy with unsent changes saves itself", async () => {
  const { clock, transport, controller } = setup();
  controller.attach("D7", "2026-12-08 09:00:00", snap("<p>opened</p>"), true);
  assert.equal(controller.state.status, "saved");
  await clock.advance(60_000);
  assert.equal(transport.calls.length, 0);
  controller.update(snap("<p>opened</p>")); // the editor echoes the same text
  assert.equal(controller.state.status, "saved");

  controller.attach("D8", "2026-12-08 09:00:00", snap("<p>local</p>"), false);
  assert.equal(controller.state.status, "dirty");
  await clock.advance(5_000);
  assert.equal(transport.calls.length, 1);
  assert.equal(transport.calls[0].name, "D8");
  assert.equal(transport.calls[0].expectedModified, "2026-12-08 09:00:00");
});

test("detach: the next text starts a new draft", async () => {
  const { clock, transport, controller } = setup();
  controller.update(snap("<p>first</p>"));
  await clock.advance(5_000);
  controller.detach();
  assert.equal(controller.state.name, null);
  controller.update(snap("<p>second letter</p>"));
  await clock.advance(5_000);
  assert.equal(transport.calls.at(-1).name, null);
});

test("flushOnLeave: one keepalive save when there are unsaved changes, none when clean", async () => {
  const { clock, transport, controller } = setup();
  await controller.flushOnLeave();
  assert.equal(transport.calls.length, 0);
  controller.update(snap("<p>unsaved</p>"));
  await controller.flushOnLeave();
  assert.equal(transport.calls.length, 1);
  assert.equal(transport.calls[0].keepalive, true);
  assert.equal(transport.calls[0].savedBy, "Auto");
  await controller.flushOnLeave();
  assert.equal(transport.calls.length, 1);
  assert.equal(clock.pending(), 0);
});

test("save with an empty server answer leaves no draft", async () => {
  const { transport, controller } = setup({ script: [{ status: "empty" }] });
  controller.update(snap("<p>x</p>"));
  assert.equal(await controller.save("Manual"), "nothing");
  assert.equal(controller.state.name, null);
  assert.equal(transport.calls.length, 1);
});

test("dispose stops every timer", async () => {
  const { clock, transport, controller } = setup();
  controller.update(snap("<p>x</p>"));
  assert.ok(clock.pending() > 0);
  controller.dispose();
  assert.equal(clock.pending(), 0);
  await clock.advance(60_000);
  assert.equal(transport.calls.length, 0);
});
