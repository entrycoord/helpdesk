<template>
  <div
    class="line-clamp-2 w-[106px] shrink-0 break-words text-base text-ink-gray-5"
  >
    <Tooltip :text="__(label)">
      <span>{{ __(label) }}</span>
    </Tooltip>
    <span v-if="required" class="text-ink-red-6"> * </span>
  </div>
</template>

<script setup lang="ts">
import { Tooltip } from "frappe-ui";

defineProps<{
  label: string;
  // Frappe fields carry 1 / 0, not true / false
  required?: boolean | number;
}>();
</script>
