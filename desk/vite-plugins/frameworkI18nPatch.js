// Build-time localisation of the few hard-coded English strings that the framework UI
// (`@framework/ui`, apps/frappe/ui/src) and reka-ui put on the screen and that cannot be reached any
// other way (the iframe title of a rendered mail, the "Clear" label of a Link, the "Show popup" label
// of a combobox button). The sources stay untouched: this Vite plugin rewrites the text of a handful of
// files while Vite loads them, with exact-string edits. An edit whose text is no longer found
// (framework upgrade) is skipped with a build warning and fails tests/unit/frameworkI18nPatch.test.mjs.
//
// `__('...')` in a framework template resolves to Helpdesk's translate function
// (app.config.globalProperties.__); in plain script it is `globalThis.__`, which main.js sets.
//
// The editor toolbar labels of frappe-ui are handled at runtime instead (src/frappeUiI18n.ts).

export const PATCHES = [
  {
    // path relative to the framework's ui/src, prefixed `framework/`
    file: "framework/components/ActivityTimeline/EmailContent.vue",
    edits: [
      { find: 'title="Email content"', replace: ':title="__(\'Email content\')"' },
    ],
  },
  {
    file: "framework/components/Link/Link.vue",
    edits: [
      { find: 'aria-label="Clear"', replace: ':aria-label="__(\'Clear\')"' },
    ],
  },
  {
    // the ticket page's composer (EmailComposer / CommentComposer)
    file: "framework/components/Composer/ComposerEditor.vue",
    edits: [
      {
        find: 'aria-label="Attach file"',
        replace: ':aria-label="__(\'Attach file\')"',
      },
      {
        find: 'label="Discard" @click="reset"',
        replace: ':label="__(\'Discard\')" @click="reset"',
      },
      {
        find: 'toast.error("Failed to upload the attachment.")',
        replace:
          'toast.error(globalThis.__("Failed to upload the attachment."))',
      },
    ],
  },
  {
    file: "framework/components/Composer/EmailComposer/HeaderFields.vue",
    edits: [
      {
        find: 'v-if="showFrom" label="From"',
        replace: 'v-if="showFrom" :label="__(\'From\')"',
      },
      {
        find: 'v-if="showTo" label="To"',
        replace: 'v-if="showTo" :label="__(\'To\')"',
      },
      { find: '<Row label="CC">', replace: '<Row :label="__(\'Cc\')">' },
      { find: '<Row label="BCC">', replace: '<Row :label="__(\'Bcc\')">' },
    ],
  },
  {
    file: "framework/components/Composer/EmailComposer/RecipientSelect.vue",
    edits: [
      {
        find: 'aria-label="Remove recipient"',
        replace: ':aria-label="__(\'Remove recipient\')"',
      },
    ],
  },
  {
    // the quick filters that do not fit the row
    file: "framework/components/QuickFilter/QuickFilterInputs.vue",
    edits: [
      {
        find: ":label=\"expanded ? 'Show less' : `${hiddenCount} more`\"",
        replace:
          ":label=\"expanded ? __('Show less') : __('{0} more', [hiddenCount])\"",
      },
    ],
  },
  {
    // the chart legends of the dashboard
    file: "frappe-ui/src/charts/components/ChartLegend.vue",
    edits: [
      {
        find: ':label="`Show ${items.length - shown.length} more series`"',
        replace:
          ':label="__(\'Show {0} more series\', [items.length - shown.length])"',
      },
      {
        find: "return `+${count} more`",
        replace: "return globalThis.__('+{0} more', [count])",
      },
    ],
  },
  {
    // the accessible name of the sidebar's <nav> (read out by screen readers, not shown)
    file: "frappe-ui/src/components/Sidebar/Sidebar.vue",
    edits: [
      {
        find: "ariaLabel: 'Main',",
        replace:
          "ariaLabel: () => globalThis.__ ? globalThis.__('Main navigation') : 'Main navigation',",
      },
    ],
  },
  {
    // the toast region's accessible name ("Notifications alt+T"; the hotkey part is appended by vue-sonner)
    file: "frappe-ui/src/components/Toast/ToastProvider.vue",
    edits: [
      {
        find: ':close-button="true"',
        replace:
          ':close-button="true"\n    :container-aria-label="__(\'Notifications\')"',
      },
    ],
  },
  {
    // path relative to node_modules
    file: "reka-ui/dist/Combobox/ComboboxTrigger.js",
    edits: [
      {
        find: '"aria-label": "Show popup"',
        replace:
          '"aria-label": globalThis.__ ? globalThis.__("Show popup") : "Show popup"',
      },
    ],
  },
];

/** Source msgids the patches introduce (for the translation catalog). */
export const PATCH_MSGIDS = [
  "+{0} more",
  "{0} more",
  "Show less",
  "Show {0} more series",
  "Attach file",
  "Bcc",
  "Cc",
  "Clear",
  "Discard",
  "Email content",
  "Failed to upload the attachment.",
  "From",
  "Main navigation",
  "Notifications",
  "Remove recipient",
  "Show popup",
  "To",
];

/** Apply the declared edits of `file` to `code`; edits not found exactly once are returned in `missing`. */
export function applyPatch(file, code, patches = PATCHES) {
  const entry = patches.find((p) => p.file === file);
  if (!entry) return null;
  let out = code;
  const missing = [];
  for (const edit of entry.edits) {
    const found = out.split(edit.find).length - 1;
    if (found !== 1) {
      missing.push({ find: edit.find, found });
      continue;
    }
    out = out.replace(edit.find, () => edit.replace);
  }
  return { code: out, missing };
}

/** `framework/<path in ui/src>` or `<path in node_modules>` for a module id; null for others. */
export function patchKey(id) {
  if (id.includes("?")) return null; // SFC sub-requests re-use the patched main module
  const path = id.replace(/\\/g, "/");
  const framework = "/frappe/ui/src/";
  const at = path.lastIndexOf(framework);
  if (at !== -1) return "framework/" + path.slice(at + framework.length);
  const modules = "/node_modules/";
  const mod = path.lastIndexOf(modules);
  return mod === -1 ? null : path.slice(mod + modules.length);
}

export default function frameworkI18nPatch() {
  return {
    name: "helpdesk-framework-i18n-patch",
    enforce: "pre",
    transform(code, id) {
      const file = patchKey(id);
      if (!file) return null;
      const result = applyPatch(file, code);
      if (!result) return null;
      for (const miss of result.missing) {
        this.warn(
          `framework i18n patch: ${file}: expected 1 x ${JSON.stringify(
            miss.find
          )}, found ${miss.found} (framework upgraded?)`
        );
      }
      return result.code === code ? null : { code: result.code, map: null };
    },
  };
}
