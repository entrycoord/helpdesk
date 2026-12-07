<template>
  <div class="flex h-full flex-col">
    <LayoutHeader>
      <template #left-header>
        <div class="text-lg-medium text-ink-gray-9">{{ __("My drafts") }}</div>
      </template>
    </LayoutHeader>
    <div
      class="min-h-0 flex-1 overflow-y-auto overflow-x-hidden px-5 py-4"
      data-testid="my-drafts"
    >
      <div
        v-if="!emailDraftsEnabled"
        class="flex h-56 flex-col items-center justify-center gap-2 text-ink-gray-5"
      >
        <LucideFilePenLine class="size-6" />
        <p class="text-p-sm">
          {{ __("Email drafts are switched off in the settings.") }}
        </p>
      </div>
      <div
        v-else-if="loading && !items.length"
        class="mt-24 flex items-center justify-center"
      >
        <LoadingIndicator class="size-4" />
      </div>
      <div
        v-else-if="failed && !items.length"
        class="flex h-56 flex-col items-center justify-center gap-3"
      >
        <p class="text-p-sm text-ink-gray-5">
          {{ __("The drafts could not be loaded.") }}
        </p>
        <Button
          icon-left="lucide-refresh-cw"
          :label="__('Try again')"
          @click="load(true)"
        />
      </div>
      <div
        v-else-if="!items.length"
        class="flex h-56 flex-col items-center justify-center gap-2 text-ink-gray-5"
      >
        <LucideFilePenLine class="size-6" />
        <p class="text-p-sm">{{ __("You have no drafts.") }}</p>
      </div>
      <template v-else>
        <div class="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          <EmailDraftCard
            v-for="item in items"
            :key="item.name"
            :item="item"
            titled
            :loading="busy === item.name"
            @open="open(item)"
            @delete="confirmDelete(item)"
            @keep="keep(item)"
          />
        </div>
        <div v-if="items.length < total" class="flex justify-center py-4">
          <Button
            :label="__('Load More')"
            icon-left="lucide-refresh-cw"
            :loading="loading"
            @click="load(false)"
          />
        </div>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { createDialog } from "@/components/dialogs";
import LayoutHeader from "@/components/LayoutHeader.vue";
import EmailDraftCard from "@/email-drafts/EmailDraftCard.vue";
import {
  deleteDraft,
  keepDraft,
  myDrafts,
  type DraftListItem,
} from "@/email-drafts/emailDraftApi";
import { useConfigStore } from "@/stores/config";
import { __ } from "@/translation";
import { Button, LoadingIndicator, toast } from "frappe-ui";
import { storeToRefs } from "pinia";
import { onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import LucideFilePenLine from "~icons/lucide/file-pen-line";

const PAGE = 24;

const router = useRouter();
const { emailDraftsEnabled } = storeToRefs(useConfigStore());

const items = ref<DraftListItem[]>([]);
const total = ref(0);
const loading = ref(false);
const failed = ref(false);
const busy = ref("");

/** `fresh` starts the list again (first load, retry, after a keep); otherwise the next page is added. */
async function load(fresh: boolean) {
  if (!emailDraftsEnabled.value || loading.value) return;
  loading.value = true;
  try {
    const page = await myDrafts(PAGE, fresh ? 0 : items.value.length);
    items.value = fresh ? page.items : [...items.value, ...page.items];
    total.value = page.total;
    failed.value = false;
  } catch (error) {
    failed.value = true;
    console.warn("The drafts could not be listed", error);
  } finally {
    loading.value = false;
  }
}

function open(item: DraftListItem) {
  router.push({
    name: "TicketAgent",
    params: { ticketId: item.reference_name },
    query: { draft: item.name },
  });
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
            items.value = items.value.filter((d) => d.name !== item.name);
            total.value = Math.max(0, total.value - 1);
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
    await load(true);
  } catch {
    toast.error(__("The draft could not be kept. Try again in a moment."));
  } finally {
    busy.value = "";
  }
}

onMounted(() => load(true));
// the settings arrive after a first page load on a fresh visit
watch(emailDraftsEnabled, (on) => on && load(true));
</script>
