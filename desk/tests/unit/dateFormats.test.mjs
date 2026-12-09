// Run: node --test tests/unit/dateFormats.test.mjs   (from the desk folder)
// Every date the desk shows follows the site's System Settings (getDateFormat / getTimeFormat / dateFormat in
// src/utils.ts, rule 15): no screen may carry its own English display format ("MMM D", "ddd, ...", "LLLL", "h:mm a").
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const SRC = new URL("../../src/", import.meta.url).pathname;
// a display format that is not the site's: month names, weekday names, localized long formats, 12-hour clocks
const OWN_FORMAT = /\.format\(\s*["'`](?:[^"'`]*\b(?:MMM|MMMM|ddd|dddd|LLLL|LLL|LL)\b|[^"'`]*\bh:mm\b)[^"'`]*["'`]|:format="'MMM D'"|toLocale(?:Date|Time)?String\(\)/;

// month names inside a calendar grid are not a date display format
const CALENDAR_MONTH_NAMES = new Set(["components/datepicker/CalendarPanel.vue", "composables/useDatePicker.ts"]);

function sources(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.(vue|ts)$/.test(name) && !/\.test\./.test(name) ? [path] : [];
  });
}

test("no screen of the desk carries its own date display format", () => {
  const hits = [];
  for (const file of sources(SRC)) {
    if (CALENDAR_MONTH_NAMES.has(file.slice(SRC.length))) continue;
    readFileSync(file, "utf8")
      .split("\n")
      .forEach((line, i) => {
        if (OWN_FORMAT.test(line)) hits.push(`${file.slice(SRC.length)}:${i + 1}: ${line.trim()}`);
      });
  }
  assert.deepEqual(hits, []);
});
