<template>
  <div class="comm-area">
    <div
      class="flex justify-between gap-3 border-t px-6 md:px-5 py-4 md:py-2.5"
    >
      <div class="flex gap-1.5 items-center">
        <Button
          ref="sendEmailRef"
          variant="ghost"
          :label="__('Reply')"
          :class="[
            showEmailBox ? '!bg-surface-gray-4 hover:!bg-surface-gray-3' : '',
          ]"
          @click="toggleEmailBox()"
        >
          <template #prefix>
            <EmailIcon class="h-4" />
          </template>
          <template v-if="draftBadge" #suffix>
            <Tooltip :text="__('Your drafts on this ticket')">
              <span
                class="grid min-w-4 place-items-center rounded-full bg-surface-gray-7 px-1 text-[10px] leading-4 text-ink-white"
                data-testid="reply-drafts-badge"
              >
                {{ draftBadge }}
              </span>
            </Tooltip>
          </template>
        </Button>
        <Button
          variant="ghost"
          :label="__('Comment')"
          :class="[
            showCommentBox ? '!bg-surface-gray-4 hover:!bg-surface-gray-3' : '',
          ]"
          @click="toggleCommentBox()"
        >
          <template #prefix>
            <CommentIcon class="h-4" />
          </template>
        </Button>
        <Button
          v-if="authStore.isMaintainer"
          variant="ghost"
          :label="isMobileView ? __('Note') : __('Add note')"
          :aria-label="__('Add note')"
          :class="
            showNoteBox ? '!bg-surface-gray-4 hover:!bg-surface-gray-3' : ''
          "
          @click="showNoteBox = !showNoteBox"
        >
          <template #prefix><LucideLock class="h-4" /></template>
        </Button>
        <TypingIndicator :ticketId="ticketId" />
      </div>
    </div>
    <Transition name="slide">
      <div
        v-if="authStore.isMaintainer"
        v-show="showNoteBox"
        @keydown.ctrl.enter.capture.stop="noteEditorRef?.submit()"
        @keydown.meta.enter.capture.stop="noteEditorRef?.submit()"
        @keydown.esc.capture.stop="showNoteBox = false"
      >
        <div class="overflow-hidden">
          <MaintainerNoteEditor
            ref="noteEditorRef"
            :ticket-id="ticketId"
            :label="
              isMobileView
                ? __('Add note')
                : isMac
                ? __('Add note (⌘ + ⏎)')
                : __('Add note (Ctrl + ⏎)')
            "
            :placeholder="__('@John could you please look into this?')"
            @submit="showNoteBox = false"
            @discard="showNoteBox = false"
          />
        </div>
      </div>
    </Transition>
    <Transition name="slide">
      <div
        v-show="showEmailBox"
        ref="emailBoxRef"
        @keydown.ctrl.enter.capture.stop="submitEmail"
        @keydown.meta.enter.capture.stop="submitEmail"
        @keydown.esc.capture.stop="showEmailBox = false"
      >
        <div class="overflow-hidden">
          <EmailEditor
            ref="emailEditorRef"
            :label="
              isMobileView
                ? __('Send')
                : isMac
                ? __('Send (⌘ + ⏎)')
                : __('Send (Ctrl + ⏎)')
            "
            :placeholder="__('Hi John, we are looking into this issue.')"
            :ticketId="ticketId"
            :to-emails="toEmails"
            :cc-emails="ccEmails"
            :bcc-emails="bccEmails"
            @sending="
              () => {
                showEmailBox = false;
              }
            "
            @submit="() => emit('update')"
            @restore="
              () => {
                showEmailBox = true;
              }
            "
            @discard="
              () => {
                showEmailBox = false;
              }
            "
          />
        </div>
      </div>
    </Transition>
    <Transition name="slide">
      <div
        v-show="showCommentBox"
        ref="commentBoxRef"
        @keydown.ctrl.enter.capture.stop="submitComment"
        @keydown.meta.enter.capture.stop="submitComment"
        @keydown.esc.capture.stop="showCommentBox = false"
      >
        <div class="overflow-hidden">
          <CommentTextEditor
            ref="commentTextEditorRef"
            :label="
              isMobileView
                ? __('Comment')
                : isMac
                ? __('Comment (⌘ + ⏎)')
                : __('Comment (Ctrl + ⏎)')
            "
            :ticketId="ticketId"
            :editable="showCommentBox"
            :doctype="doctype"
            :placeholder="__('@John could you please look into this?')"
            @sending="
              () => {
                showCommentBox = false;
              }
            "
            @submit="() => emit('update')"
            @restore="
              () => {
                showCommentBox = true;
              }
            "
            @discard="
              () => {
                showCommentBox = false;
              }
            "
          />
        </div>
      </div>
    </Transition>
  </div>
</template>

<script setup lang="ts">
import { CommentTextEditor, EmailEditor, TypingIndicator } from "@/components";
import { CommentIcon, EmailIcon } from "@/components/icons/";
import MaintainerNoteEditor from "@/components/ticket-agent/maintainer-notes/MaintainerNoteEditor.vue";
import { useTicketDrafts } from "@/email-drafts/useTicketDrafts";
import { useAuthStore } from "@/stores/auth";
import { useConfigStore } from "@/stores/config";
import { isContentEmpty } from "@/utils";
import LucideLock from "~icons/lucide/lock";
import { useDevice } from "@/composables";
import { useScreenSize } from "@/composables/screen";
import { useShortcut } from "@/composables/shortcuts";
import { showCommentBox, showEmailBox } from "@/pages/ticket/modalStates";
import { onClickOutside } from "@vueuse/core";
import { Tooltip } from "frappe-ui";
import { storeToRefs } from "pinia";
import { computed, nextTick, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";

const emit = defineEmits(["update", "open-maintainer-notes"]);
const authStore = useAuthStore();
const content = defineModel("content");
const { isMac } = useDevice();
const { isMobileView } = useScreenSize();
let doc = defineModel();
// let doc = inject(TicketSymbol)?.value.doc
const emailEditorRef = ref(null);
const commentTextEditorRef = ref(null);
const emailBoxRef = ref(null);
const commentBoxRef = ref(null);
const noteEditorRef = ref<InstanceType<typeof MaintainerNoteEditor> | null>(
  null
);
const showNoteBox = ref(false);

function toggleEmailBox() {
  if (showCommentBox.value) {
    showCommentBox.value = false;
  }
  showEmailBox.value = !showEmailBox.value;
}

function toggleCommentBox() {
  if (showEmailBox.value) {
    showEmailBox.value = false;
  }
  showCommentBox.value = !showCommentBox.value;
}

// the editors emit `submit` once the write lands; reloading here too would
// fetch twice, and the guards' `false` never reaches this side anyway
function submitEmail() {
  emailEditorRef.value.submitMail();
}

function submitComment() {
  commentTextEditorRef.value.submitComment();
}

function splitIfString(str: string | string[]) {
  if (typeof str === "string") {
    return str.split(",");
  }
  return str;
}

function replyToEmail(data: object) {
  showEmailBox.value = true;

  emailEditorRef.value.addToReply(
    data.content,
    splitIfString(data.to),
    splitIfString(data.cc),
    splitIfString(data.bcc)
  );
}

const props = defineProps({
  doctype: {
    type: String,
    default: "HD Ticket",
  },
  ticketId: {
    type: String,
    default: null,
  },
  toEmails: {
    type: Array,
    default: () => [],
  },
  ccEmails: {
    type: Array,
    default: () => [],
  },
  bccEmails: {
    type: Array,
    default: () => [],
  },
});

// ─── Email drafts: badge, hide = keep, deep link ───────────────
const route = useRoute();
const router = useRouter();
const { emailDraftsEnabled } = storeToRefs(useConfigStore());
const ticketDrafts = useTicketDrafts(String(props.ticketId));
/** Number of drafts on this ticket, shown on the Reply button. Nothing when drafts are off. */
const draftBadge = computed(() =>
  emailDraftsEnabled.value ? ticketDrafts.items.length : 0
);

// hiding the box keeps the draft: the last changes go to the server now
watch(showEmailBox, (open) => {
  if (!open) void emailEditorRef.value?.flushDraft?.();
});

// `?draft=<name>` (from "My drafts"): open the box with that draft once drafts are ready
const pendingDraft = ref<string>(
  typeof route.query.draft === "string" ? route.query.draft : ""
);
watch(
  () => route.query.draft,
  (name) => {
    if (typeof name === "string" && name) pendingDraft.value = name;
  }
);
watch(
  [pendingDraft, emailDraftsEnabled, emailEditorRef],
  async ([name, enabled, editor]) => {
    if (!name || !enabled || !editor) return;
    pendingDraft.value = "";
    const { draft: _drop, ...query } = route.query;
    router.replace({ query });
    toggleEmailBoxOpen();
    await nextTick();
    await editor.openDraft?.(name);
  },
  { immediate: true }
);

function toggleEmailBoxOpen() {
  showCommentBox.value = false;
  showEmailBox.value = true;
}

watch(showNoteBox, async (open) => {
  if (!open) return;
  showEmailBox.value = false;
  showCommentBox.value = false;
  emit("open-maintainer-notes");
  await nextTick();
  noteEditorRef.value?.focus();
});

watch(
  () => props.ticketId,
  (ticketId) => {
    showNoteBox.value = Boolean(
      authStore.isMaintainer &&
        ticketId &&
        !isContentEmpty(
          localStorage.getItem("maintainerNoteContent" + ticketId) ?? ""
        )
    );
  },
  { immediate: true }
);

watch(
  () => showEmailBox.value,
  (value) => {
    if (value) {
      showNoteBox.value = false;
      emailEditorRef.value?.editor?.commands?.focus("start");
    }
  }
);

watch(
  () => showCommentBox.value,
  (value) => {
    if (value) {
      showNoteBox.value = false;
      commentTextEditorRef.value?.editor?.commands?.focus();
    }
  }
);

useShortcut("r", () => {
  toggleEmailBox();
});
useShortcut("c", () => {
  toggleCommentBox();
});

defineExpose({
  replyToEmail,
  toggleEmailBox,
  toggleCommentBox,
  editor: emailEditorRef,
});

const IGNORED_SELECTORS = [
  ".tippy-box",
  ".tippy-content",
  ".PopoverContent",
  '[role="dialog"]',
  '[role="presentation"]',
  '[role="menu"]',
  ".dialog-overlay",
  // Grammarly suggestions appear outside the box, allow them to stop collapsing.
  "grammarly-extension",
  "grammarly-popups",
  "[data-grammarly-part]",
];

// `ignore` is only consulted on pointerdown, which dialogs stop, so the click
// through has to be checked too. Without this a dialog button closes the box.
function isIgnored(event: Event): boolean {
  const target = event.target as HTMLElement | null;
  return Boolean(target?.closest?.(IGNORED_SELECTORS.join(", ")));
}

onClickOutside(
  emailBoxRef,
  (event) => {
    if (showEmailBox.value && !isIgnored(event)) {
      showEmailBox.value = false;
    }
  },
  {
    ignore: IGNORED_SELECTORS,
  }
);

onClickOutside(
  commentBoxRef,
  (event) => {
    if (showCommentBox.value && !isIgnored(event)) {
      showCommentBox.value = false;
    }
  },
  {
    ignore: IGNORED_SELECTORS,
  }
);
</script>

<style>
@media screen and (max-width: 640px) {
  .comm-area {
    width: 100vw;
  }
}

.slide-enter-active,
.slide-leave-active {
  display: grid;
  transition: grid-template-rows 0.25s ease;
}
.slide-enter-from,
.slide-leave-to {
  grid-template-rows: 0fr;
}
.slide-enter-to,
.slide-leave-from {
  grid-template-rows: 1fr;
}
</style>
