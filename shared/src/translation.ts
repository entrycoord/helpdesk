import { createResource } from "frappe-ui";
import { ref } from "vue";
import type { App } from "vue";

// Ref, so `__()` text re-renders on language change.
export const translations = ref<Record<string, string>>(
  (window as any).translatedMessages ?? {}
);

type Replacement = string | number;

function translate(message: string): string;
function translate(message: string, ...args: Replacement[]): string;
function translate(message: string, args: Replacement[]): string;
function translate(
  message: string,
  args: Replacement[] | null | undefined,
  context: string
): string;
function translate(
  message: string,
  ...args: (Replacement | Replacement[] | null | undefined)[]
): string {
  let context: string | undefined;
  if (
    args.length === 2 &&
    (args[0] == null || Array.isArray(args[0])) &&
    typeof args[1] === "string"
  ) {
    context = args[1];
    args = [args[0]];
  }
  // Same lookup as Frappe's own `__(message, replace, context)`: a contextual
  // row is stored under `message:context`, the plain row under `message`.
  const translatedMessage =
    (context && translations.value[`${message}:${context}`]) ||
    translations.value[message] ||
    message;
  const values = args.flat().filter((v) => v != null) as Replacement[];
  if (values.length === 0) {
    return translatedMessage;
  }
  return translatedMessage.replace(/{(\d+)}/g, function (match, index) {
    const value = values[Number(index)];
    return value === undefined ? match : String(value);
  });
}

export const __ = translate;

let resource: ReturnType<typeof createResource> | null = null;
let pending: Promise<unknown> | null = null;

// Later calls refetch, e.g. after a language change.
export function fetchTranslations() {
  if (resource) return (pending = resource.reload());
  resource = createResource({
    url: "helpdesk.api.general.get_translations",
    method: "GET",
    cache: "translations",
    transform(data: Record<string, string>) {
      translations.value = data || {};
      (window as any).translatedMessages = translations.value;
      return data;
    },
  });
  return (pending = resource.fetch());
}

/** Resolves when the dictionary is there, so the very first render can already
 *  be translated; a slow or failed request never blocks longer than `timeoutMs`. */
export async function loadTranslations(timeoutMs = 4000): Promise<void> {
  if (Object.keys(translations.value).length) return;
  try {
    await Promise.race([
      pending ?? fetchTranslations(),
      new Promise<never>((_, reject) =>
        setTimeout(() => reject(new Error("timeout")), timeoutMs)
      ),
    ]);
  } catch (e) {
    console.warn("Translations could not be loaded", e);
  }
}

export function translationPlugin(app: App<Element>) {
  app.config.globalProperties.__ = translate;
  (window as any).__ = translate;
  fetchTranslations();
}
