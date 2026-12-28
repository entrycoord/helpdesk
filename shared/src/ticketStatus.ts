// Spelt out so Tailwind's scanner sees every class. Ink tokens, so a site theme can remap them.
const STATUS_DOT_CLASSES: Record<string, string> = {
  black: "!text-ink-gray-9",
  gray: "!text-ink-gray-5",
  blue: "!text-ink-blue-5",
  green: "!text-ink-green-5",
  red: "!text-ink-red-5",
  pink: "!text-ink-pink-5",
  orange: "!text-ink-orange-5",
  amber: "!text-ink-amber-5",
  yellow: "!text-ink-yellow-5",
  cyan: "!text-ink-cyan-5",
  teal: "!text-ink-teal-5",
  violet: "!text-ink-violet-5",
  purple: "!text-ink-purple-5",
};

export function statusDotClass(color?: string | null): string {
  return (
    STATUS_DOT_CLASSES[color?.toLowerCase() ?? ""] ?? STATUS_DOT_CLASSES.gray
  );
}
