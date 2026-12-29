<template>
  <div
    ref="rootRef"
    class="max-sm:w-screen"
    :class="{ 'cursor-ns-resize': isResizing }"
  >
    <!-- the WhatsApp tab replies from its own open box -->
    <div v-if="inConversation && whatsapp?.enabled" class="bg-surface-white">
      <WhatsAppReplyBox
        ref="inlineReplyBoxRef"
        :whatsapp="whatsapp"
        @sent="emit('update')"
      />
    </div>
    <!-- maintainer note: a private layer of its own, never part of the thread -->
    <div
      v-if="authStore.isMaintainer && showNoteBox && !inConversation"
      class="border-t bg-surface-base"
      @keydown.ctrl.enter.capture.stop="noteEditorRef?.submit()"
      @keydown.meta.enter.capture.stop="noteEditorRef?.submit()"
      @keydown.esc.capture.stop="showNoteBox = false"
    >
      <MaintainerNoteEditor
        ref="noteEditorRef"
        :ticket-id="ticketId"
        :label="noteSubmitLabel"
        :placeholder="__('@John could you please look into this?')"
        @submit="showNoteBox = false"
        @discard="showNoteBox = false"
      />
    </div>
    <!-- minimized pill, the default state, opens the composer window -->
    <div
      v-show="!windowOpen && !inConversation && !showNoteBox"
      class="flex items-center gap-2 px-5 py-3"
    >
      <div
        ref="pillRef"
        role="button"
        tabindex="0"
        class="flex w-full min-w-0 cursor-pointer items-center gap-3 rounded-6 bg-surface-elevation-2 py-1 pl-2 pr-1 text-base text-ink-gray-5 shadow-md hover:bg-surface-elevation-3 focus:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3"
        @click="openComposer()"
        @keydown.enter.prevent="openComposer()"
        @keydown.space.prevent="openComposer()"
      >
        <Avatar :image="userImage" :label="userName" size="md" />
        <span class="min-w-0 flex-1 truncate py-1 text-left">
          {{ minimizedLabel }}
        </span>
        <TypingIndicator :ticketId="ticketId" />
        <Tooltip v-if="draftBadge" :text="__('Your drafts on this ticket')">
          <span
            class="grid min-w-4 shrink-0 place-items-center rounded-full bg-surface-gray-7 px-1 text-[10px] leading-4 text-ink-white"
            data-testid="reply-drafts-badge"
          >
            {{ draftBadge }}
          </span>
        </Tooltip>
        <Button
          v-if="!isMobileView"
          variant="ghost"
          class="group hover:bg-transparent active:bg-transparent"
          :label="__('Expand')"
          :tooltip="__('Expand')"
          @click.stop="openFloatingComposer"
        >
          <template #icon>
            <PopOutIcon
              class="size-4 text-ink-gray-5 group-hover:text-ink-gray-8"
            />
          </template>
        </Button>
      </div>
      <div
        v-if="!commentOnly"
        class="flex shrink-0 rounded-6 bg-surface-elevation-2 p-1 shadow-md"
      >
        <Button
          variant="ghost"
          class="group hover:bg-transparent active:bg-transparent"
          :label="channels[otherChannel].label"
          :tooltip="channels[otherChannel].label"
          @click="channel = otherChannel"
        >
          <template #icon>
            <component
              :is="channels[otherChannel].icon"
              class="size-4 text-ink-gray-5 group-hover:text-ink-gray-8"
            />
          </template>
        </Button>
      </div>
      <div
        v-if="authStore.isMaintainer"
        class="flex shrink-0 rounded-6 bg-surface-elevation-2 p-1 shadow-md"
      >
        <Button
          variant="ghost"
          :label="isMobileView ? __('Note') : __('Add note')"
          :aria-label="__('Add note')"
          @click="showNoteBox = true"
        >
          <template #prefix><LucideLock class="size-4" /></template>
        </Button>
      </div>
    </div>
    <Transition
      :enter-active-class="
        isResizing
          ? ''
          : 'transition-[opacity,transform] duration-100 ease-out motion-reduce:transition-none'
      "
      :enter-from-class="isResizing ? '' : 'opacity-0'"
      @leave="(_, done) => done()"
    >
      <div v-show="windowOpen" class="px-[9px] pb-3">
        <FloatingWindow
          v-model:mode="windowMode"
          :storage-key="WINDOW_STORAGE_KEY"
          class="ticket-composer-window group/composer"
          :data-composer="ticketId"
          :class="{ 'composer-resized': dockedHeight > 0 && !isMobileView }"
        >
          <!-- header area having switcher and actions left and right respectively -->
          <template #header="{ mode, dock, float }">
            <div
              class="flex w-full items-center justify-between gap-2 px-2.5 py-2"
            >
              <!-- handle to resize in docked state -->
              <div
                v-if="mode === 'docked'"
                role="separator"
                aria-orientation="horizontal"
                tabindex="0"
                class="absolute left-1/2 -top-0.5 z-10 hidden h-6 w-24 -translate-x-1/2 cursor-ns-resize touch-none items-center justify-center rounded-full opacity-60 transition-opacity hover:opacity-100 focus:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-outline-gray-3 group-hover/composer:opacity-100 sm:flex"
                :aria-label="__('Resize composer')"
                @pointerdown.stop.prevent="startDockedResize($event)"
                @keydown.up.prevent="resizeDockedBy(16)"
                @keydown.down.prevent="resizeDockedBy(-16)"
              >
                <span class="h-1 w-10 rounded-full bg-surface-gray-4" />
              </div>
              <!-- a WhatsApp ticket comments here; the WhatsApp tab holds the reply box -->
              <div v-if="commentOnly" class="flex min-w-0 items-center gap-2">
                <Avatar :image="userImage" :label="userName" size="sm" />
                <span class="truncate text-base font-medium text-ink-gray-8">
                  {{ userName }}
                </span>
              </div>
              <TabButtons
                v-else
                :key="tabsKey"
                v-model="channel"
                :options="channelOptions"
                class="[&_[data-slot=tab-buttons]]:ring-1 [&_[data-slot=tab-buttons]]:ring-inset [&_[data-slot=tab-buttons]]:ring-outline-gray-2"
              />
              <div class="min-w-0 flex-1">
                <TypingIndicator :ticketId="ticketId" />
              </div>

              <div class="mr-px flex shrink-0 items-center">
                <Button
                  v-if="!isMobileView"
                  variant="ghost"
                  :label="mode === 'floating' ? __('Dock') : __('Pop out')"
                  :tooltip="mode === 'floating' ? __('Dock') : __('Pop out')"
                  @click="mode === 'floating' ? dock() : float()"
                >
                  <template #icon>
                    <PopOutIcon :dock="mode === 'floating'" class="size-4" />
                  </template>
                </Button>
                <Button
                  variant="ghost"
                  :label="__('Close')"
                  :tooltip="__('Close')"
                  @click="collapseToPill"
                >
                  <template #icon><LucideX class="size-4" /></template>
                </Button>
              </div>
            </div>
          </template>
          <!-- Esc button and close button minmize and put composer in dockd state-->
          <div
            ref="columnRef"
            class="grid min-h-0 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)]"
            :class="windowMode === 'floating' ? 'h-full' : ''"
            :style="dockedBodyStyle"
            @keydown.esc.capture="onEscape"
          >
            <div
              v-if="!commentOnly"
              class="col-start-1 row-start-1 flex min-h-0 min-w-0 flex-col pt-2"
              :class="showEmailBox ? '' : 'invisible'"
              @keydown.capture="onEmailKeydown"
              @click.capture="onEmailClick"
            >
              <!-- Draft notices: conflict, failed saves, other drafts of the ticket -->
              <EmailDraftBar
                :drafts="drafts"
                :composer-empty="composerEmpty"
                @open-list="showDraftsModal = true"
              />
              <EmailComposer
                ref="emailComposerRef"
                v-model="emailBody"
                v-model:to="to"
                v-model:cc="cc"
                v-model:bcc="bcc"
                v-model:quoted="quotedContent"
                v-model:from="fromEmail"
                class="min-h-0 flex-1"
                :show-from="hasMultipleSenders"
                :senders="senders"
                :search-recipients="searchRecipients"
                :upload-function="uploadFile"
                :extensions="helpdeskExtensions"
                :toolbar="compactToolbar"
                :placeholder="__('Hi John, we are looking into this issue.')"
                :submit-label="emailSubmitLabel"
                :submitting="sendMail.loading || mediaUploading"
                @submit="onEmailSubmit"
                @remove-attachment="
                  (file) => removeAttachmentFromServer(file.name)
                "
              >
                <template #attachments="{ attachments, remove }">
                  <AttachmentMirror
                    :files="attachments"
                    @change="(files) => (draftAttachments = files)"
                  />
                  <AttachmentList :attachments="attachments" @remove="remove" />
                </template>
                <template #actions="{ addAttachment }">
                  {{ void setAddAttachment(addAttachment) }}
                  <template v-if="drafts.active.value">
                    <Button
                      variant="ghost"
                      size="xs"
                      data-testid="email-drafts-button"
                      :aria-label="__('Drafts')"
                      :tooltip="__('Drafts')"
                      @click="showDraftsModal = true"
                    >
                      <template #icon>
                        <LucideFilePenLine class="size-3.5" />
                      </template>
                    </Button>
                    <span
                      v-if="drafts.otherDrafts.value"
                      class="grid min-w-3.5 shrink-0 place-items-center rounded-full bg-surface-gray-7 px-1 text-[10px] leading-3.5 text-ink-white"
                      data-testid="email-drafts-badge"
                    >
                      {{ drafts.otherDrafts.value }}
                    </span>
                    <Button
                      variant="ghost"
                      size="xs"
                      icon="lucide-save"
                      :aria-label="__('Save draft')"
                      :tooltip="
                        isMac
                          ? __('Save draft (⌘ + S)')
                          : __('Save draft (Ctrl + S)')
                      "
                      data-testid="email-draft-save"
                      :loading="drafts.state.value.status === 'saving'"
                      @click="drafts.saveNow()"
                    />
                    <EmailDraftStatus :indicator="drafts.indicator.value" />
                  </template>
                  <Button
                    variant="ghost"
                    size="xs"
                    :label="__('Saved replies')"
                    :tooltip="__('Saved replies')"
                    @click="showSavedRepliesSelectorModal = true"
                  >
                    <template #icon><ZapIcon class="size-3.5" /></template>
                  </Button>
                </template>
                <!-- Saved reply actions, applied once the reply is sent -->
                <template #footer>
                  <ComposerSignature
                    v-model="signatureMode"
                    :ticket-id="ticketId"
                    :doctype="doctype"
                    :sender="selectedSender?.email_id"
                    :email-account="selectedSender?.email_account"
                  />
                  <SavedReplyActions
                    ref="savedReplyActionsRef"
                    class="mb-2"
                    :ticket-id="ticketId"
                    :doctype="doctype"
                  />
                </template>
              </EmailComposer>
            </div>
            <div
              class="col-start-1 row-start-1 flex min-h-0 min-w-0 flex-col pt-2"
              :class="showCommentBox ? '' : 'invisible'"
            >
              <CommentComposer
                ref="commentComposerRef"
                v-model="commentBody"
                class="min-h-0 flex-1"
                :mentions="mentionOptions"
                :upload-function="uploadFile"
                :extensions="helpdeskExtensions"
                :toolbar="compactToolbar"
                :placeholder="
                  commentOnly
                    ? __('Add a comment')
                    : __('@John could you please look into this?')
                "
                :submit-label="commentSubmitLabel"
                :submitting="sendComment.loading || mediaUploading"
                @submit="onCommentSubmit"
                @remove-attachment="
                  (file) => removeAttachmentFromServer(file.name)
                "
              >
                <template #attachments="{ attachments, remove }">
                  <AttachmentList :attachments="attachments" @remove="remove" />
                </template>
                <!-- maintainers also have private notes; comments are shared -->
                <template #footer>
                  <div
                    v-if="authStore.isMaintainer"
                    class="mx-5 flex items-center gap-1.5 py-1.5 text-sm text-ink-gray-5"
                  >
                    <LucideUsers class="size-3.5 shrink-0" />
                    {{ __("Client staff can see comments") }}
                  </div>
                </template>
              </CommentComposer>
            </div>
          </div>
        </FloatingWindow>
      </div>
    </Transition>
    <SavedRepliesSelectorModal
      v-model="showSavedRepliesSelectorModal"
      :doctype="doctype"
      :ticketId="ticketId"
      @apply="applySavedReplies"
    />
    <EmailDraftsModal
      v-if="drafts.active.value"
      v-model="showDraftsModal"
      :drafts="drafts"
    />
  </div>
</template>

<script setup lang="ts">
import {
  AttachmentList,
  SavedRepliesSelectorModal,
  TypingIndicator,
} from "@/components";
import { createDialog } from "@/components/dialogs";
import { CommentIcon } from "@/components/icons";
import MaintainerNoteEditor from "@/components/ticket-agent/maintainer-notes/MaintainerNoteEditor.vue";
import EmailDraftBar from "@/email-drafts/EmailDraftBar.vue";
import EmailDraftStatus from "@/email-drafts/EmailDraftStatus.vue";
import EmailDraftsModal from "@/email-drafts/EmailDraftsModal.vue";
import { helpdeskExtensions } from "@/components/editor/config";
import SavedReplyActions from "@/components/SavedReplyActions/SavedReplyActions.vue";
import { useTyping } from "@/composables/realtime";
import { useScreenSize } from "@/composables/screen";
import { getUserEmailInfo } from "@/composables/useUserEmailInfo";
import { useUploadTracker } from "@/composables/useUploadTracker";
import {
  replyComposer,
  showCommentBox,
  showEmailBox,
  toggleCommentBox,
  toggleEmailBox,
} from "@/pages/ticket/modalStates";
import { useAgentStore } from "@/stores/agent";
import { useAuthStore } from "@/stores/auth";
import { useConfigStore } from "@/stores/config";
import { __ } from "@/translation";
import { RenderedSavedReply, ReplyPayload, TicketSymbol } from "@/types";
import {
  htmlToText,
  isContentEmpty,
  removeAttachmentFromServer,
  uploadFunction,
} from "@/utils";
import type { TicketWhatsApp } from "@/components/whatsapp/useTicketWhatsApp";
import WhatsAppReplyBox from "@/components/whatsapp/WhatsAppReplyBox.vue";
import type { WhatsAppMessage } from "@whatsapp/ui";
import type {
  MentionOption,
  Recipient,
} from "@framework/ui/components/Composer/index.ts";
import {
  CommentComposer,
  EmailComposer,
  compactToolbar,
} from "@framework/ui/components/Composer/index.ts";
import { sanitizeEmailHtml } from "@helpdesk/shared/sanitize";
import { useShortcut } from "@helpdesk/shared/shortcuts";
import { isMac } from "@helpdesk/shared/utils";
import { useStorage } from "@vueuse/core";
import { Avatar, TabButtons, Tooltip } from "frappe-ui";
import { FloatingWindow } from "frappe-ui/experimental";
import { storeToRefs } from "pinia";
import {
  computed,
  inject,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import { useRoute, useRouter } from "vue-router";
import LucideFilePenLine from "~icons/lucide/file-pen-line";
import LucideLock from "~icons/lucide/lock";
import LucideMail from "~icons/lucide/mail";
import LucideUsers from "~icons/lucide/users";
import LucideX from "~icons/lucide/x";
import ZapIcon from "~icons/lucide/zap";
import {
  nameRecipients,
  searchRecipients,
  toRecipientList,
} from "./recipients";
import AttachmentMirror from "./AttachmentMirror.vue";
import ComposerSignature from "./ComposerSignature.vue";
import PopOutIcon from "./PopOutIcon.vue";
import { useComposerDrafts } from "./useComposerDrafts";
import { useComposerEmailDrafts } from "./useComposerEmailDrafts";
import { useComposerSend } from "./useComposerSend";
import { useComposerWindow } from "./useComposerWindow";

const ticket = inject(TicketSymbol)!;

const props = withDefaults(
  defineProps<{
    ticketId: string;
    doctype?: string;
    /** Set on a WhatsApp ticket: the composer only comments, replies go on WhatsApp */
    whatsapp?: TicketWhatsApp | null;
    /** The WhatsApp tab is open: reply from the inline box, not the floating one */
    conversation?: boolean;
  }>(),
  { doctype: "HD Ticket", whatsapp: null, conversation: false }
);

const emit = defineEmits(["update", "open-maintainer-notes"]);

const { isMobileView } = useScreenSize();
const authStore = useAuthStore();
const { userImage, userName } = authStore;
const { onUserType, cleanup } = useTyping(props.ticketId);

const rootRef = ref<HTMLElement | null>(null);
const pillRef = ref<HTMLElement | null>(null);
const columnRef = ref<HTMLElement | null>(null);
const emailComposerRef = ref<InstanceType<typeof EmailComposer> | null>(null);
const commentComposerRef = ref<InstanceType<typeof CommentComposer> | null>(
  null
);
const savedReplyActionsRef = ref<InstanceType<typeof SavedReplyActions>>();
const inlineReplyBoxRef = ref<InstanceType<typeof WhatsAppReplyBox> | null>(
  null
);
// a WhatsApp ticket replies from the WhatsApp tab, so the composer only comments
const commentOnly = computed(() => !!props.whatsapp);
const inConversation = computed(() => props.conversation && !!props.whatsapp);

// ─── Drafts ──────────────────────────────────────────────────
// declared first, the channel table and the pill read these
const userResource = getUserEmailInfo();
const {
  emailBody,
  quotedContent,
  commentBody,
  hasTypedEmail,
  hasEmailDraft,
  hasCommentDraft,
} = useComposerDrafts({
  ticketId: props.ticketId,
  // a draft restored into the closed box is not the agent typing
  onTyping: () => {
    if (showEmailBox.value || showCommentBox.value) onUserType();
  },
  onEmailCleared: () => savedReplyActionsRef.value?.clear(),
});

// ─── Window state ─────────────────────────────────────────────
const {
  WINDOW_STORAGE_KEY,
  windowOpen,
  windowMode,
  tabsKey,
  popOut,
  onEscape,
  collapseToPill,
  dockedHeight,
  dockedBodyStyle,
  isResizing,
  startDockedResize,
  resizeDockedBy,
} = useComposerWindow({
  ticketId: props.ticketId,
  isMobileView,
  pill: pillRef,
  root: rootRef,
  column: columnRef,
  // a held drag that closed the composer reopens the same channel
  onReopen: () => (channel.value = lastChannel.value),
});

// ─── Channel & pill ───────────────────────────────────────────
type Channel = "email" | "comment";

const channels = {
  email: {
    box: showEmailBox,
    label: __("Email"),
    icon: LucideMail,
    composer: emailComposerRef,
    hasDraft: hasEmailDraft,
  },
  comment: {
    box: showCommentBox,
    label: __("Comment"),
    icon: CommentIcon,
    composer: commentComposerRef,
    hasDraft: hasCommentDraft,
  },
};

const channelOptions = computed(() =>
  (commentOnly.value ? ["comment"] : (Object.keys(channels) as Channel[])).map(
    (value) => ({ label: channels[value as Channel].label, value })
  )
);

const channel = computed({
  get: (): Channel => (showCommentBox.value ? "comment" : "email"),
  set: (value: Channel) => {
    showEmailBox.value = value === "email";
    showCommentBox.value = value === "comment";
  },
});

function otherOf(name: Channel): Channel {
  return name === "email" ? "comment" : "email";
}

// The channel the agent last had open, kept per ticket like the drafts.
const lastChannel = useStorage<Channel>(
  "composerChannel" + props.ticketId,
  "email"
);

// Opening a channel records it and focuses its composer.
for (const [name, { box, composer }] of Object.entries(channels)) {
  watch(box, (open) => {
    if (!open) return;
    lastChannel.value = name as Channel;
    nextTick(() => composer.value?.focus());
  });
}

// Reopen where the agent left off, unless only the other channel holds a draft.
const nextChannel = computed<Channel>(() => {
  if (commentOnly.value) return "comment";
  const last = lastChannel.value;
  const other = otherOf(last);
  return !channels[last].hasDraft.value && channels[other].hasDraft.value
    ? other
    : last;
});
const otherChannel = computed(() => otherOf(nextChannel.value));

function openComposer() {
  channel.value = nextChannel.value;
}

// Pops straight out; an already open window keeps its channel.
function openFloatingComposer() {
  if (!windowOpen.value) openComposer();
  popOut();
}

const minimizedLabel = computed(() => {
  let draft: string | null = null;
  if (nextChannel.value === "comment") {
    draft = commentBody.value;
  } else if (hasEmailDraft.value) {
    // Quoted-only drafts (reply started, nothing typed) preview the quote.
    draft = hasTypedEmail.value ? emailBody.value : quotedContent.value;
  }
  if (sendMail.loading || sendComment.loading) return __("Sending…");
  const preview = draft ? htmlToText(draft).trim() : "";
  return (
    preview || (commentOnly.value ? __("Add a comment") : __("Send a reply"))
  );
});

// ─── Sender identities ────────────────────────────────────────
const fromEmail = useStorage<string>("from-email", "");

const outgoingEmails = computed<{ email_account: string; email_id: string }[]>(
  () => userResource.data?.outgoing_emails ?? []
);

const senders = computed<Recipient[]>(() => {
  if (!outgoingEmails.value.length) return [];
  if (
    outgoingEmails.value.length === 1 &&
    outgoingEmails.value[0].email_id === userResource.data?.email
  )
    return [];
  return outgoingEmails.value.map((e) => ({
    label: e.email_account + " <" + e.email_id + ">",
    email: e.email_id,
  }));
});

const hasMultipleSenders = computed(() => senders.value.length > 1);

watch(
  senders,
  (options) => {
    if (!options.find((option) => option.email === fromEmail.value)) {
      fromEmail.value = options.length ? options[0].email : "";
    }
  },
  { immediate: true }
);

// ─── Recipients ───────────────────────────────────────────────
const to = ref<Recipient[]>([]);
const cc = ref<Recipient[]>([]);
const bcc = ref<Recipient[]>([]);

// ─── Email drafts ─────────────────────────────────────────────
const showDraftsModal = ref(false);
const selectedSender = computed(() =>
  outgoingEmails.value.find((e) => e.email_id === fromEmail.value)
);
const {
  drafts,
  signatureMode,
  attachments: draftAttachments,
  uploadedHere,
  composerEmpty,
  afterSent,
  discard,
  setAddAttachment,
} = useComposerEmailDrafts({
  ticketId: String(props.ticketId),
  doctype: props.doctype,
  composer: emailComposerRef,
  emailBody,
  quotedContent,
  to,
  cc,
  bcc,
  fromEmail,
  senders,
  resetRecipients,
});

function onEmailKeydown(event: KeyboardEvent) {
  const isSaveKey =
    (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "s";
  if (!isSaveKey || !drafts.active.value) return;
  event.preventDefault();
  void drafts.saveNow();
}

// The framework composer's own Discard only empties the box: with drafts on, the
// saved draft has to go too, after asking.
function onEmailClick(event: MouseEvent) {
  if (!drafts.active.value) return;
  const button = (event.target as HTMLElement).closest?.("button");
  if (button?.textContent?.trim() !== __("Discard")) return;
  event.preventDefault();
  event.stopPropagation();
  void discard();
}

// Number of drafts on this ticket, shown on the pill. Nothing when drafts are off.
const draftBadge = computed(() =>
  drafts.active.value ? drafts.ticketDrafts.items.length : 0
);

// hiding the box keeps the draft: the last changes go to the server now
watch(showEmailBox, (open) => {
  if (!open) void drafts.flush();
});

// `?draft=<name>` (from "My drafts"): open the box with that draft once drafts are ready
const route = useRoute();
const router = useRouter();
const { emailDraftsEnabled } = storeToRefs(useConfigStore());
const pendingDraft = ref(
  typeof route.query.draft === "string" ? route.query.draft : ""
);
watch(
  () => route.query.draft,
  (name) => {
    if (typeof name === "string" && name) pendingDraft.value = name;
  }
);
watch(
  [pendingDraft, emailDraftsEnabled],
  async ([name, enabled]) => {
    if (!name || !enabled || commentOnly.value) return;
    pendingDraft.value = "";
    const { draft: _drop, ...query } = route.query;
    router.replace({ query });
    channel.value = "email";
    await nextTick();
    await drafts.resume(name);
  },
  { immediate: true }
);

// ─── Maintainer notes ─────────────────────────────────────────
const noteEditorRef = ref<InstanceType<typeof MaintainerNoteEditor> | null>(
  null
);
// a note left unfinished on this ticket opens again
const showNoteBox = ref(
  authStore.isMaintainer &&
    !isContentEmpty(
      localStorage.getItem("maintainerNoteContent" + props.ticketId) ?? ""
    )
);
const noteSubmitLabel = computed(() => {
  if (isMobileView.value) return __("Add note");
  return isMac ? __("Add note (⌘ + ⏎)") : __("Add note (Ctrl + ⏎)");
});

watch(showNoteBox, async (open) => {
  if (!open) return;
  showEmailBox.value = false;
  showCommentBox.value = false;
  emit("open-maintainer-notes");
  await nextTick();
  noteEditorRef.value?.focus();
});
watch(windowOpen, (open) => {
  if (open) showNoteBox.value = false;
});

// ─── Attachments ──────────────────────────────────────────────
const { isUploading: mediaUploading, track, dropUnused } = useUploadTracker();

// the editor passes options for its progress ring and cancel; the paperclip's attachments skip the tracker
function uploadFile(
  file: File,
  options?: { signal?: AbortSignal; onProgress?: (p: unknown) => void }
) {
  const upload = uploadFunction(
    file,
    props.doctype,
    props.ticketId,
    true,
    options
  );
  if (options) return track(upload);
  // a paperclip file: Discard of a draft may delete it
  upload.then(
    (file: { name?: string }) => file.name && uploadedHere.add(file.name),
    () => {}
  );
  return upload;
}

// ─── Saved replies ────────────────────────────────────────────
const showSavedRepliesSelectorModal = ref(false);

/** A reply is only replaced when another one is already applied. */
function applySavedReplies(reply: RenderedSavedReply) {
  const staged = savedReplyActionsRef.value?.stagedSummary();
  if (!staged) {
    insertSavedReply(reply);
    return;
  }
  createDialog({
    title: __("Replace saved reply"),
    message: __(
      'Applying "{0}" discards the reply you have now, along with its {1} action(s).',
      [reply.title, staged.count]
    ),
    actions: [
      { label: __("Cancel"), iconLeft: "lucide-x" },
      {
        label: __("Replace"),
        iconLeft: "lucide-replace",
        variant: "solid",
        onClick: ({ close }: { close: () => void }) => {
          replaceSavedReply(reply);
          close();
        },
      },
    ],
  });
}

/** First reply of a draft: added to whatever the agent has already written. */
function insertSavedReply(reply: RenderedSavedReply) {
  const editor = emailComposerRef.value?.editor;
  if (!editor) return;
  editor.chain().focus("start").insertContent(reply.message).run();
  savedReplyActionsRef.value?.add(reply);
}

/** Confirmed replace: the new reply's body and actions stand alone. */
function replaceSavedReply(reply: RenderedSavedReply) {
  emailBody.value = reply.message;
  savedReplyActionsRef.value?.add(reply);
  nextTick(() => emailComposerRef.value?.focus());
}

// ─── Sending ──────────────────────────────────────────────────
const {
  sendMail,
  sendComment,
  emailSubmitLabel,
  commentSubmitLabel,
  onEmailSubmit,
  onCommentSubmit,
} = useComposerSend({
  doctype: props.doctype,
  ticketId: props.ticketId,
  drafts: { emailBody, quotedContent, commentBody },
  uploads: { isUploading: mediaUploading, dropUnused },
  outgoingEmails,
  signatureMode,
  // the box is emptied only once the server has the reply: until then the draft must not change
  beforeEmailSend: () => drafts.beforeSend(),
  onEmailSent: () => {
    savedReplyActionsRef.value?.submit();
    // sent first, deleted after: a failing delete is a warning, the draft stays
    void afterSent();
    emit("update");
  },
  onEmailFailed: () => {
    void drafts.afterSendFailure();
    channel.value = "email";
  },
  onCommentSent: () => {
    commentComposerRef.value?.reset();
    emit("update");
  },
  onCommentFailed: () => (channel.value = "comment"),
});

function resetRecipients() {
  to.value = toRecipientList([ticket.value.doc?.raised_by]);
  cc.value = [];
  bcc.value = [];
  nameRecipients(to);
}
resetRecipients();

async function replyToEmail(data: ReplyPayload) {
  if (props.whatsapp) return;
  // what is already typed stays behind as its own draft; the reply starts a new one
  if (drafts.active.value) {
    await drafts.keepBeforeReplace();
    emailBody.value = "";
  }
  const wasComposing = showEmailBox.value;
  showCommentBox.value = false;
  showEmailBox.value = true;

  to.value = toRecipientList(data.to);
  cc.value = toRecipientList(data.cc);
  bcc.value = toRecipientList(data.bcc);
  nameRecipients(to, cc, bcc);

  // Plain-text emails (e.g. Thunderbird) have no HTML tags, so their
  // newlines/spacing would be lost in the quoted block.
  let body = data.content;
  const parsed = new DOMParser().parseFromString(body, "text/html");
  if (parsed.body.children.length === 0) {
    body = `<div style="white-space: pre-wrap; line-height: 1.5">${parsed.body.innerHTML}</div>`;
  }
  quotedContent.value = sanitizeEmailHtml(body);
  if (wasComposing) return;

  nextTick(() => {
    emailBody.value = "";
    emailComposerRef.value?.focus();
  });
}

// the quote button sits on the WhatsApp tab, next to the inline box
function replyToWhatsApp(message: WhatsAppMessage) {
  props.whatsapp?.messages.setReplyTo(message);
  inlineReplyBoxRef.value?.focus();
}

function openReply() {
  if (inConversation.value) inlineReplyBoxRef.value?.focus();
  else if (!commentOnly.value) toggleEmailBox();
}

function openComment() {
  if (!inConversation.value) toggleCommentBox();
}

// ─── Mentions ─────────────────────────────────────────────────
const agentStore = useAgentStore();
const { dropdown } = storeToRefs(agentStore);
const mentionOptions = computed<MentionOption[]>(() => dropdown.value ?? []);

// ─── Shortcuts ───────────────────────────────
useShortcut("r", openReply);
useShortcut("c", openComment);
useShortcut("e", () => {
  if (!inConversation.value) openFloatingComposer();
});

// the inline box takes over on the WhatsApp tab, so an open window closes without the shrink animation
watch(inConversation, (inline) => {
  if (inline) showCommentBox.value = false;
});

// the palette and onboarding open the email box directly; a WhatsApp ticket has none
watch(showEmailBox, (open) => {
  if (!open || !commentOnly.value) return;
  showEmailBox.value = false;
  if (inConversation.value) inlineReplyBoxRef.value?.focus();
});

onMounted(() => {
  // Published for the command palette (see modalStates.ts); the WhatsApp box publishes its own.
  if (!props.whatsapp) replyComposer.value = applySavedReplies;
  agentStore.loadOnce();
});

onBeforeUnmount(() => {
  if (replyComposer.value === applySavedReplies) replyComposer.value = null;
  cleanup();
  // the ticket is being left: one last save, then the draft engine stops
  void drafts.flush().finally(() => drafts.dispose());
  // the saved drafts still reference what they show, so only what they dropped goes
  dropUnused(
    `${emailBody.value}${quotedContent.value ?? ""}${commentBody.value ?? ""}`
  );
  if (isContentEmpty(commentBody.value)) {
    localStorage.removeItem("commentBoxContent" + props.ticketId);
  }
});

defineExpose({
  replyToEmail,
  replyToWhatsApp,
  toggleEmailBox: openReply,
  toggleCommentBox: openComment,
});
</script>

<style>
.ticket-composer-window[data-state="docked"] {
  border: 1px solid var(--outline-gray-2);
}

/* The framework composer scrolls its formatting row sideways; this app's rule is no horizontal
   scrolling (e2e/tests/horizontal-scroll.spec.ts), so the row wraps instead. */
.ticket-composer-window [class*="scrollbar-width:none"],
.ticket-composer-window [class*="scrollbar-width:none"] > * {
  flex-wrap: wrap;
  overflow: visible;
  mask-image: none !important;
  -webkit-mask-image: none !important;
}

.ticket-composer-window[data-state="floating"] .composer-body {
  max-height: none;
}

/* Docked state the composer CC and BCC rows grow the window upwards. */
.ticket-composer-window.composer-resized[data-state="docked"] .composer-body {
  max-height: none;
  flex: 1 1 auto;
  height: var(--composer-body-height);
}
</style>
