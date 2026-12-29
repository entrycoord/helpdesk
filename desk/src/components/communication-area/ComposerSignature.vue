<!-- The signature the server adds when the reply is sent: preview and chooser. -->
<template>
  <div
    v-if="signature.data && signature.data.show_preview !== false"
    class="mx-5 mb-2 flex flex-col gap-1 border-t pt-2"
    data-testid="reply-signature"
  >
    <div class="flex items-center justify-between gap-2">
      <span
        class="min-w-0 flex-1 truncate text-p-xs text-ink-gray-5"
        data-testid="reply-signature-label"
      >
        {{ signature.data.label }}
      </span>
      <!-- full text as a tooltip: the select clips it on a narrow screen -->
      <div
        class="w-44 min-w-0 max-w-[60%] shrink-0 [&_select]:truncate"
        :title="modeLabel"
      >
        <FormControl
          v-model="mode"
          type="select"
          variant="ghost"
          data-testid="reply-signature-mode"
          :options="modeOptions"
        />
      </div>
    </div>
    <p
      v-if="signature.data.warning"
      class="text-p-xs text-ink-amber-3"
      data-testid="reply-signature-warning"
    >
      {{ signature.data.warning }}
    </p>
    <div
      v-if="signature.data.html"
      class="prose-sm max-h-24 max-w-full overflow-y-auto text-ink-gray-6"
      data-testid="reply-signature-preview"
      v-html="sanitizeEmailHtml(signature.data.html)"
    />
  </div>
</template>

<script setup lang="ts">
import { sanitizeEmailHtml } from "@helpdesk/shared/sanitize";
import type { SignatureMode } from "@/email-drafts/emailDraftCore";
import { __ } from "@/translation";
import { createResource, FormControl } from "frappe-ui";
import { computed, watch } from "vue";

const props = defineProps<{
  ticketId: string;
  doctype: string;
  /** The chosen sender address and its Email Account decide which signature applies. */
  sender?: string;
  emailAccount?: string;
}>();
const mode = defineModel<SignatureMode>({ default: "default" });

const modeOptions = computed(() => [
  { label: __("Default"), value: "default" },
  { label: __("Own"), value: "user" },
  { label: __("Email Account"), value: "account" },
  { label: __("None"), value: "none" },
]);
const modeLabel = computed(
  () => modeOptions.value.find((o) => o.value === mode.value)?.label ?? ""
);

const signature = createResource({
  url: "helpdesk.api.signature.get_signature_preview",
  // a failed preview only hides the block; the reply is still sent and signed
  onError: () => {},
});

watch(
  () => [props.sender, props.emailAccount, mode.value],
  () =>
    signature.submit({
      reference_doctype: props.doctype,
      reference_name: props.ticketId,
      email_account: props.emailAccount,
      sender: props.sender,
      mode: mode.value,
    }),
  { immediate: true }
);
</script>
