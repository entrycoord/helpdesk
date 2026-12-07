<template>
  <div
    class="group relative flex min-w-0 flex-col gap-2 rounded-6 border border-outline-gray-1 bg-surface-base p-3 hover:border-outline-gray-3"
    :class="clickable ? 'cursor-pointer' : ''"
    data-testid="email-draft-card"
    @click="clickable && emit('open')"
  >
    <div class="flex min-w-0 items-center gap-2 border-b pb-2">
      <Tooltip
        :text="
          item.saved_by === 'Auto'
            ? __('Saved automatically')
            : __('Saved by you')
        "
      >
        <LucideTimer
          v-if="item.saved_by === 'Auto'"
          class="size-3.5 shrink-0 text-ink-gray-5"
        />
        <LucideSave v-else class="size-3.5 shrink-0 text-ink-gray-5" />
      </Tooltip>
      <div class="min-w-0 flex-1 truncate text-base-semibold text-ink-gray-8">
        <template v-if="item.to_first">
          {{ item.to_first }}
          <span v-if="item.to_count > 1" class="text-ink-gray-5">
            +{{ item.to_count - 1 }}
          </span>
        </template>
        <span v-else class="text-ink-gray-5">{{ __("No recipient yet") }}</span>
      </div>
      <Tooltip :text="dateFormat(item.modified)">
        <span class="shrink-0 text-p-xs text-ink-gray-5">
          {{ timeAgo(item.modified) }}
        </span>
      </Tooltip>
      <Tooltip :text="__('Delete draft')">
        <Button
          variant="ghost"
          size="sm"
          icon="lucide-trash-2"
          :aria-label="__('Delete draft')"
          @click.stop="emit('delete')"
        />
      </Tooltip>
    </div>
    <p
      v-if="titled && item.title"
      class="truncate text-p-sm text-ink-gray-7"
      data-testid="email-draft-ticket"
    >
      {{ item.title }}
    </p>
    <p
      class="min-h-[3.5rem] break-words text-p-sm text-ink-gray-6 line-clamp-4"
    >
      {{ item.snippet || __("(no text yet)") }}
    </p>
    <div class="flex min-w-0 items-center gap-3 text-p-xs text-ink-gray-5">
      <Tooltip v-if="item.attachment_count" :text="__('Attachments')">
        <span class="inline-flex items-center gap-1">
          <LucidePaperclip class="size-3.5" />
          {{ item.attachment_count }}
        </span>
      </Tooltip>
      <span
        v-if="item.cc_count || item.bcc_count"
        class="inline-flex items-center gap-1"
      >
        <LucideUsers class="size-3.5" />
        {{ item.cc_count + item.bcc_count }}
      </span>
    </div>
    <div
      v-if="expiryText"
      class="flex min-w-0 items-center gap-2 rounded-4 bg-surface-amber-1 px-2 py-1"
      data-testid="email-draft-expiry"
    >
      <LucideHourglass class="size-3.5 shrink-0 text-ink-amber-8" />
      <span class="min-w-0 flex-1 truncate text-p-xs text-ink-amber-8">{{
        expiryText
      }}</span>
      <Tooltip :text="__('Keep the draft: the expiry starts again')">
        <Button
          variant="ghost"
          size="sm"
          icon="lucide-calendar-check"
          :aria-label="__('Keep the draft: the expiry starts again')"
          @click.stop="emit('keep')"
        />
      </Tooltip>
    </div>
    <div
      v-if="loading"
      class="absolute inset-0 flex items-center justify-center rounded-6 bg-surface-white/60"
    >
      <LoadingIndicator class="size-4" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { __ } from "@/translation";
import { dateFormat, timeAgo } from "@/utils";
import { Button, LoadingIndicator, Tooltip } from "frappe-ui";
import { computed } from "vue";
import LucideHourglass from "~icons/lucide/hourglass";
import LucidePaperclip from "~icons/lucide/paperclip";
import LucideSave from "~icons/lucide/save";
import LucideTimer from "~icons/lucide/timer";
import LucideUsers from "~icons/lucide/users";
import type { DraftListItem } from "./emailDraftApi";
import { daysUntil } from "./emailDraftCore";

const props = withDefaults(
  defineProps<{
    item: DraftListItem;
    /** Show the ticket subject (the global list). */
    titled?: boolean;
    clickable?: boolean;
    loading?: boolean;
  }>(),
  { titled: false, clickable: true, loading: false }
);
const emit = defineEmits<{ open: []; delete: []; keep: [] }>();

const expiryText = computed(() => {
  if (!props.item.expiring_soon || !props.item.expires_on) return "";
  const days = daysUntil(props.item.expires_on, new Date());
  if (days <= 0) return __("Expires today");
  if (days === 1) return __("Expires tomorrow");
  return __("Expires in {0} days", [days]);
});
</script>
