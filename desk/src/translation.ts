// TODO: drop after #3846/#3847 merge; import from shared directly.
import { useDateLocale } from "@helpdesk/shared/dateLocale";
import {
  __,
  loadTranslations as loadSharedTranslations,
} from "@helpdesk/shared/translation";

export { __, translationPlugin } from "@helpdesk/shared/translation";

/** Date locale and dictionary. Awaited before the app mounts. */
export async function loadTranslations(timeoutMs = 4000): Promise<void> {
  // the boot language is resolved for this user; browser and site defaults may differ
  await useDateLocale((window as any).lang);
  await loadSharedTranslations(timeoutMs);
}

declare module "@vue/runtime-core" {
  interface ComponentCustomProperties {
    __: typeof __;
  }
}
