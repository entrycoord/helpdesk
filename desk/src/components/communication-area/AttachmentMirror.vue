<!-- Hands the composer's attachment list to the host: EmailComposer keeps it to itself,
     and only its `attachments` slot (rendered while there are files) shows it. -->
<template><span hidden /></template>

<script setup lang="ts">
import type { UploadedFile } from "@framework/ui/components/Composer/index.ts";
import { onBeforeUnmount, watch } from "vue";

const props = defineProps<{ files: UploadedFile[] }>();
const emit = defineEmits<{ change: [files: UploadedFile[]] }>();

watch(
  () => [...props.files],
  (files) => emit("change", files),
  { immediate: true }
);
onBeforeUnmount(() => emit("change", []));
</script>
