<template>
  <Dialog v-model:open="show" size="4xl" bare @after-leave="onAfterLeave">
    <template #default>
      <div
        class="flex max-h-[575px] flex-col"
        :style="{ height: 'calc(100vh - 8rem)' }"
        data-testid="email-drafts-modal"
      >
        <div class="flex w-full items-center justify-between gap-3 p-4 pb-2">
          <div class="min-w-0 truncate text-2xl-semibold">
            {{ __("Drafts") }}
          </div>
          <Button
            icon-left="lucide-plus"
            :label="__('New email')"
            @click="startNew"
          />
        </div>
        <div class="p-4">
          <div class="relative w-full">
            <TextInput
              ref="searchInput"
              v-model="search"
              :placeholder="__('Search')"
              type="text"
              class="border-outline-gray-2 focus:ring-0"
              autofocus
            >
              <template #prefix>
                <LucideSearch class="size-4" />
              </template>
            </TextInput>
            <Button
              v-if="search"
              icon="lucide-x"
              variant="ghost"
              :aria-label="__('Clear')"
              class="absolute end-1 top-1/2 -translate-y-1/2"
              @click="search = ''"
            />
          </div>
        </div>
        <div class="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-4">
          <div
            v-if="drafts.ticketDrafts.loading && !cards.length"
            class="mt-24 flex items-center justify-center"
          >
            <LoadingIndicator class="size-4" />
          </div>
          <div
            v-else-if="drafts.ticketDrafts.failed && !cards.length"
            class="flex h-56 flex-col items-center justify-center gap-3"
          >
            <div class="text-p-sm text-ink-gray-5">
              {{ __("The drafts could not be loaded.") }}
            </div>
            <Button
              icon-left="lucide-refresh-cw"
              :label="__('Try again')"
              @click="drafts.ticketDrafts.reload()"
            />
          </div>
          <div
            v-else-if="cards.length"
            class="grid grid-cols-1 gap-3 pb-6 md:grid-cols-3"
          >
            <EmailDraftCard
              v-for="item in cards"
              :key="item.name"
              :item="item"
              :loading="busy === item.name"
              @open="open(item.name)"
              @delete="confirmDelete(item)"
              @keep="keep(item)"
            />
          </div>
          <div
            v-else
            class="flex h-56 items-center justify-center text-p-sm text-ink-gray-4"
          >
            {{
              search
                ? __("No draft matches your search")
                : __("No other drafts on this ticket")
            }}
          </div>
        </div>
      </div>
    </template>
  </Dialog>
</template>

<script setup lang="ts">
import { createDialog } from "@/components/dialogs";
import { __ } from "@/translation";
import { Button, Dialog, LoadingIndicator, TextInput, toast } from "frappe-ui";
import { computed, nextTick, ref, watch } from "vue";
import LucideSearch from "~icons/lucide/search";
import EmailDraftCard from "./EmailDraftCard.vue";
import { deleteDraft, keepDraft, type DraftListItem } from "./emailDraftApi";
import type { useEmailDraft } from "./useEmailDraft";

const props = defineProps<{ drafts: ReturnType<typeof useEmailDraft> }>();
const show = defineModel<boolean>();

const search = ref("");
const searchInput = ref<InstanceType<typeof TextInput>>();
const busy = ref("");
// what to do once the dialog is gone: the composer is rewritten behind it
const pending = ref<null | (() => void)>(null);

/** The draft in the composer is not in the list: it is open already. */
const cards = computed(() => {
  const query = search.value.trim().toLowerCase();
  return props.drafts.ticketDrafts.items.filter(
    (item) =>
      item.name !== props.drafts.currentName.value &&
      (!query ||
        `${item.snippet} ${item.to_first ?? ""} ${item.subject ?? ""}`
          .toLowerCase()
          .includes(query))
  );
});

function onAfterLeave() {
  const run = pending.value;
  pending.value = null;
  run?.();
}

function open(name: string) {
  pending.value = () => void props.drafts.resume(name);
  show.value = false;
}

function startNew() {
  pending.value = () => void props.drafts.startNew();
  show.value = false;
}

function confirmDelete(item: DraftListItem) {
  createDialog({
    title: __("Delete this draft?"),
    message: __("The draft is deleted for good."),
    actions: [
      { label: __("Cancel"), iconLeft: "lucide-x" },
      {
        label: __("Delete"),
        variant: "solid",
        theme: "red",
        iconLeft: "lucide-trash-2",
        onClick: async ({ close }: { close: () => void }) => {
          busy.value = item.name;
          try {
            await deleteDraft(item.name);
            props.drafts.ticketDrafts.remove(item.name);
          } catch {
            toast.error(__("The draft could not be deleted."));
          } finally {
            busy.value = "";
          }
          close();
        },
      },
    ],
  });
}

async function keep(item: DraftListItem) {
  busy.value = item.name;
  try {
    await keepDraft(item.name);
    await props.drafts.ticketDrafts.reload();
  } catch {
    toast.error(__("The draft could not be kept. Try again in a moment."));
  } finally {
    busy.value = "";
  }
}

watch(show, (open) => {
  if (!open) return;
  search.value = "";
  void props.drafts.ticketDrafts.reload();
  nextTick(() => searchInput.value?.focus());
});
</script>
