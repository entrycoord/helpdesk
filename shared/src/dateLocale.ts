// Dates and "x minutes ago" in the reader's language, for the desk and the portal.
import { __, translations } from "./translation";
import { dayjs } from "frappe-ui";
import { watch } from "vue";

// Load only the requested locale. The boot language is resolved by Frappe for
// this user; browser language and site defaults may be different.
const localeLoaders = import.meta.glob<{ default: any }>(
  "../../desk/node_modules/dayjs/esm/locale/*.js"
);
let activeLocale = "en";

async function applyDateLocale(lang: unknown) {
  const language =
    typeof lang === "string" ? lang.trim().toLowerCase().replace(/_/g, "-") : "";
  const candidates = [language, language.split("-")[0]].filter(Boolean);
  activeLocale = "en";
  for (const candidate of candidates) {
    if (candidate === "en") break;
    const loader =
      localeLoaders[`../../desk/node_modules/dayjs/esm/locale/${candidate}.js`];
    if (!loader) continue;
    try {
      const { default: locale } = await loader();
      // Register on frappe-ui's dayjs instance, even if the package is duplicated.
      dayjs.locale({ ...locale }, undefined, true);
      activeLocale = locale.name;
      break;
    } catch (error) {
      console.warn("Date locale could not be loaded", candidate, error);
    }
  }
  dayjs.locale(activeLocale);
}

/** Hungarian catalog phrases use an "ezelőtt"/"múlva" wrapper.
 * Other locales need their native plural and direction rules. */
function applyRelativeTimeLocale() {
  if (activeLocale !== "hu") return;
  const relativeTime = {
    future: __("in %s"),
    past: __("%s ago"),
    s: __("a few seconds"),
    m: __("a minute"),
    mm: __("%d minutes"),
    h: __("an hour"),
    hh: __("%d hours"),
    d: __("a day"),
    dd: __("%d days"),
    M: __("a month"),
    MM: __("%d months"),
    y: __("a year"),
    yy: __("%d years"),
  };
  // Avoid mixed languages or lost substitutions with an incomplete catalog.
  const required = [
    ["in %s", "%s"],
    ["%s ago", "%s"],
    ["a few seconds", ""],
    ["a minute", ""],
    ["%d minutes", "%d"],
    ["an hour", ""],
    ["%d hours", "%d"],
    ["a day", ""],
    ["%d days", "%d"],
    ["a month", ""],
    ["%d months", "%d"],
    ["a year", ""],
    ["%d years", "%d"],
  ];
  if (
    required.every(([key, placeholder]) => {
      const value = translations.value[key];
      return (
        value && value !== key && (!placeholder || value.includes(placeholder))
      );
    })
  ) {
    dayjs.updateLocale("hu", { relativeTime });
  }
}

/** Loads the date locale of `lang`; relative times follow the dictionary when it arrives. */
export async function useDateLocale(lang: unknown) {
  await applyDateLocale(lang);
  // a dictionary that arrives later still applies
  watch(translations, applyRelativeTimeLocale, { immediate: true });
}
