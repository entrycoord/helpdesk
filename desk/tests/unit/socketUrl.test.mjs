// Run: node --test tests/unit/socketUrl.test.mjs   (from the desk folder)
// The realtime URL must follow the site's socketio_port (page boot), never a build-time value.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(
  new URL("../../src/socketUrl.ts", import.meta.url),
  "utf8"
);
const js = ts.transpile(source, {
  module: ts.ModuleKind.ESNext,
  target: ts.ScriptTarget.ES2020,
});
const { socketUrl } = await import(
  `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
);

const page = (protocol, hostname, port = "") => ({ protocol, hostname, port });

test("dev server page with a port uses the configured socketio port", () => {
  assert.equal(
    socketUrl(page("http:", "demo.localhost", "8000"), "demo.localhost", 9000),
    "http://demo.localhost:9000/demo.localhost"
  );
});

test("dev proxy publishes the websocket service on the page port (site config)", () => {
  assert.equal(
    socketUrl(page("http:", "demo.localhost", "8280"), "demo.localhost", 8280),
    "http://demo.localhost:8280/demo.localhost"
  );
});

test("page without a port uses the page origin (production behind TLS)", () => {
  assert.equal(
    socketUrl(page("https:", "desk.example.com"), "desk.example.com", 9000),
    "https://desk.example.com/desk.example.com"
  );
});

test("plain http page without a port stays on http", () => {
  assert.equal(
    socketUrl(page("http:", "desk.example.com"), "desk.example.com", 9000),
    "http://desk.example.com/desk.example.com"
  );
});

test("removed boot value: no socketio port falls back to the page origin, never ':undefined'", () => {
  for (const missing of [undefined, null, 0, ""]) {
    assert.equal(
      socketUrl(
        page("http:", "demo.localhost", "8280"),
        "demo.localhost",
        missing
      ),
      "http://demo.localhost:8280/demo.localhost"
    );
  }
});

test("missing site name falls back to the host name", () => {
  assert.equal(
    socketUrl(page("https:", "desk.example.com"), "", 9000),
    "https://desk.example.com/desk.example.com"
  );
});
