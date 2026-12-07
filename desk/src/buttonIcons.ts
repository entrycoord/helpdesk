// Every button with a caption shows an icon (rule 14). Buttons written in a template carry a literal
// `icon-left="lucide-..."` (guarded by tests/unit/buttonIconGuard.test.mjs). Buttons built at runtime
// (Form Script actions, $dialog actions) that come without an icon get the one of this table, looked up
// by the English label (the msgid, before translation), else the fallback. The icon names are literals
// on purpose: the lucide plugin only emits CSS for class names it can see in the source.

export const FALLBACK_BUTTON_ICON = "lucide-mouse-pointer-click";

/** Icon of the dropdown button of a Form Script button group when the script gives no `buttonIcon`. */
export const GROUP_BUTTON_FALLBACK_ICON = "lucide-list";

export const BUTTON_ICONS: Record<string, string> = {
  add: "lucide-plus",
  apply: "lucide-check",
  assign: "lucide-user-plus",
  back: "lucide-arrow-left",
  cancel: "lucide-x",
  close: "lucide-x",
  comment: "lucide-message-square",
  confirm: "lucide-check",
  continue: "lucide-arrow-right",
  create: "lucide-plus",
  delete: "lucide-trash-2",
  disable: "lucide-power-off",
  discard: "lucide-x",
  done: "lucide-check",
  download: "lucide-download",
  duplicate: "lucide-copy",
  edit: "lucide-pencil",
  enable: "lucide-power",
  import: "lucide-upload",
  merge: "lucide-merge",
  next: "lucide-arrow-right",
  ok: "lucide-check",
  open: "lucide-external-link",
  refresh: "lucide-refresh-cw",
  remove: "lucide-trash-2",
  rename: "lucide-pencil",
  replace: "lucide-replace",
  reset: "lucide-rotate-ccw",
  retry: "lucide-refresh-cw",
  save: "lucide-save",
  send: "lucide-send",
  skip: "lucide-skip-forward",
  submit: "lucide-check",
  update: "lucide-check",
  upload: "lucide-upload",
};

function normalizeLabel(label: unknown): string {
  if (typeof label !== "string") return "";
  return label
    .trim()
    .replace(/\{\d+\}/g, "") // "Add ({0})" -> "Add ()"
    .replace(/\(\s*\)/g, "")
    .replace(/[….:!]+$/u, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/** The table icon of an English label, or '' when the label is not in the table. */
export function iconForLabel(label: unknown): string {
  return BUTTON_ICONS[normalizeLabel(label)] || "";
}

/**
 * The icon a runtime-built button shows: the one the author gave, else the table icon of the label,
 * else the fallback. An icon name the sprite does not know renders as an empty slot, never an error.
 */
export function resolveButtonIcon(
  icon: unknown,
  label: unknown,
  fallback: string = FALLBACK_BUTTON_ICON
): string {
  if (typeof icon === "string" && icon) return icon;
  return iconForLabel(label) || fallback;
}

/**
 * `$dialog` actions with an icon on every labelled button: the author's `iconLeft`/`iconRight`/`icon`
 * stays, a missing icon is filled from the table. Not an array / null entries pass through untouched.
 */
export function withDialogActionIcons<T>(actions: T): T {
  if (!Array.isArray(actions)) return actions;
  return actions.map((action) => {
    if (!action || typeof action !== "object") return action;
    const entry = action as Record<string, unknown>;
    if (typeof entry.label !== "string" || !entry.label) return action;
    if (entry.icon || entry.iconLeft || entry.iconRight) return action;
    return { ...entry, iconLeft: resolveButtonIcon("", entry.label) };
  }) as T;
}

/** `icon-left` of a Form Script header action: its own `iconLeft`, else (without own `icon`, which the
 * template renders as a prefix) the table icon of its label. */
export function customActionIconLeft(action: any): string | undefined {
  if (!action || typeof action !== "object") return undefined;
  if (action.iconLeft) return action.iconLeft;
  if (action.icon) return undefined;
  return resolveButtonIcon("", action.label);
}
