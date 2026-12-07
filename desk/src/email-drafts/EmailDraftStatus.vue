<template>
  <Tooltip v-if="indicator.kind !== 'idle'" :text="indicator.tooltip">
    <span
      class="inline-flex min-w-0 items-center gap-1 text-p-xs"
      :class="tone"
      data-testid="email-draft-status"
      :data-state="indicator.kind"
    >
      <LoadingIndicator
        v-if="indicator.kind === 'saving'"
        class="size-3.5 shrink-0"
      />
      <LucideCloudCheck
        v-else-if="indicator.kind === 'saved'"
        class="size-3.5 shrink-0"
      />
      <LucideCircleDashed
        v-else-if="indicator.kind === 'unsaved'"
        class="size-3.5 shrink-0"
      />
      <LucideTriangleAlert v-else class="size-3.5 shrink-0" />
      <span v-if="indicator.label" class="hidden truncate xl:inline">{{
        indicator.label
      }}</span>
    </span>
  </Tooltip>
</template>

<script setup lang="ts">
import { LoadingIndicator, Tooltip } from "frappe-ui";
import { computed } from "vue";
import type { Indicator } from "./useEmailDraft";

const props = defineProps<{ indicator: Indicator }>();

const tone = computed(() =>
  ["error", "conflict", "gone"].includes(props.indicator.kind)
    ? "text-ink-amber-8"
    : "text-ink-gray-5"
);
</script>
