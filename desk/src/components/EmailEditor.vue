<template>
  <Editor
    ref="editorRef"
    v-model="newEmail"
    :placeholder="placeholder"
    :editable="editable"
    :extensions="extensions"
    :upload-function="
      (file: any, options: any) =>
        track(uploadFunction(file, doctype, ticketId, true, options))
    "
  >
    <template #default>
      <div @keydown.capture="handleKeydown">
        <!-- Draft notices: conflict, failed saves, other drafts of the ticket -->
        <EmailDraftBar
          :drafts="drafts"
          :composer-empty="composerEmpty"
          @open-list="showDraftsModal = true"
        />
        <!-- Email headers -->
        <div
          v-if="hasMultipleSenders"
          class="mx-6 md:mx-5 flex items-center gap-2 border-t py-2.5 h-12.5"
        >
          <span class="text-p-xs text-ink-gray-4">{{ __("From") }}:</span>
          <FormControl
            v-model="fromEmail"
            type="select"
            variant="ghost"
            class="w-full"
            :placeholder="__('')"
            :options="from"
          />
        </div>
        <div
          class="mx-6 md:mx-5 flex flex-wrap items-center gap-2 border-y py-2.5"
          data-testid="composer-recipients"
        >
          <span class="text-p-xs text-ink-gray-4">{{ __("To") }}:</span>
          <EmailMultiSelect
            v-model="toEmailsClone"
            class="min-w-40 flex-1"
            scope="contact"
            variant="ghost"
            allow-custom-email
            copy-on-click
            :validate="validateEmailWithZod"
            :custom-email-label="__('Add to recipients')"
          />
          <div class="flex shrink-0 gap-1.5">
            <Button
              icon-left="lucide-copy"
              :label="__('Cc')"
              variant="ghost"
              :class="[
                cc || showCC
                  ? '!bg-surface-gray-4 hover:bg-surface-gray-3'
                  : '!text-ink-gray-4',
              ]"
              @click="toggleCC()"
            />
            <Button
              icon-left="lucide-eye-off"
              :label="__('Bcc')"
              variant="ghost"
              :class="[
                bcc || showBCC
                  ? '!bg-surface-gray-4 hover:bg-surface-gray-3'
                  : '!text-ink-gray-4',
              ]"
              @click="toggleBCC()"
            />
          </div>
        </div>
        <div
          v-if="showCC || cc"
          class="mx-5 flex items-center gap-2 py-2.5"
          :class="cc || showCC ? 'border-b' : ''"
        >
          <span class="text-xs text-ink-gray-4">{{ __("Cc:") }}</span>
          <EmailMultiSelect
            ref="ccInput"
            v-model="ccEmailsClone"
            class="min-w-0 flex-1"
            scope="contact"
            variant="ghost"
            allow-custom-email
            copy-on-click
            :validate="validateEmailWithZod"
            :custom-email-label="__('Add to recipients')"
          />
        </div>
        <div
          v-if="showBCC || bcc"
          class="mx-5 flex items-center gap-2 py-2.5"
          :class="bcc || showBCC ? 'border-b' : ''"
        >
          <span class="text-xs text-ink-gray-4">{{ __("Bcc:") }}</span>
          <EmailMultiSelect
            ref="bccInput"
            v-model="bccEmailsClone"
            class="min-w-0 flex-1"
            scope="contact"
            variant="ghost"
            allow-custom-email
            copy-on-click
            :validate="validateEmailWithZod"
            :custom-email-label="__('Add to recipients')"
          />
        </div>

        <!-- Editor content + quoted reply -->
        <div class="overflow-y-auto min-h-[7rem] max-h-[30vh] flex flex-col">
          <div class="flex-1">
            <EditorContent
              :class="[
                'prose-sm max-w-full mx-6 md:mx-5 py-3',
                getFontFamily(newEmail),
                '[&_p.reply-to-content]:hidden',
              ]"
            />
          </div>
          <div
            v-if="quotedContent"
            class="replied-content mx-6 md:mx-5 mb-2 mt-auto"
          >
            <label class="collapse" for="quoted-toggle">...</label>
            <input
              id="quoted-toggle"
              class="replyCollapser"
              type="checkbox"
              :checked="isQuoteExpanded"
            />
            <div
              ref="quotedContentRef"
              contenteditable="true"
              class="prose !max-w-full mx-1 my-2 border-s-4 border-outline-gray-2 ps-4 text-sm focus:outline-none"
              @input="onQuotedInput"
            />
          </div>
        </div>

        <!-- Signature the server adds when the reply is sent -->
        <div
          v-if="showSignature"
          class="mx-6 md:mx-5 mb-2 flex flex-col gap-1 border-t pt-2"
          data-testid="reply-signature"
        >
          <div class="flex items-center justify-between gap-2">
            <span
              class="min-w-0 flex-1 truncate text-p-xs text-ink-gray-5"
              data-testid="reply-signature-label"
            >
              {{ signature.data.label }}
            </span>
            <div
              class="w-44 min-w-0 max-w-[60%] shrink-0 [&_select]:truncate"
              :title="signatureModeLabel"
            >
              <FormControl
                v-model="signatureMode"
                type="select"
                variant="ghost"
                data-testid="reply-signature-mode"
                :options="signatureModeOptions"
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
            v-html="signature.data.html"
          />
        </div>

        <!-- Attachments -->
        <AttachmentList
          class="px-5 my-2"
          :attachments="attachments"
          @remove="removeAttachment"
        />
        <!-- Saved reply actions, applied once the reply is sent -->
        <SavedReplyActions
          ref="savedReplyActionsRef"
          class="mx-5 my-2"
          :ticket-id="ticketId"
          :doctype="doctype"
        />
        <!-- Fixed Menu -->
        <div
          class="flex flex-wrap justify-between gap-2 px-4 py-2.5 items-center border-t"
        >
          <div class="flex min-w-0 flex-1 basis-64 flex-wrap items-center" data-testid="composer-toolbar">
            <div class="inline-flex items-center gap-1.5 p-1">
              <FileUploader
                :doctype="doctype"
                :docname="ticketId"
                private
                @success="
                  (f) => {
                    attachments.push(f);
                    uploadedHere.add(f.name);
                  }
                "
              >
                <template #default="{ openFileSelector, uploading }">
                  {{ void (attachmentUploading = uploading) }}
                  <Tooltip :text="__('Attach file')">
                    <button
                      class="flex rounded-4 p-1 text-ink-gray-8 transition-colors focus-within:ring-0 hover:bg-surface-gray-3"
                      @click="openFileSelector()"
                      :disabled="uploading"
                    >
                      <LoadingIndicator v-if="uploading" class="h-4 w-4" />
                      <AttachmentIcon
                        v-else
                        class="h-4 w-4"
                        style="stroke-width: 1.5 !important"
                      />
                    </button>
                  </Tooltip>
                </template>
              </FileUploader>
              <Tooltip :text="__('Saved replies')">
                <button
                  class="flex rounded-4 p-1 text-ink-gray-8 transition-colors focus-within:ring-0 hover:bg-surface-gray-3"
                  @click="showSavedRepliesSelectorModal = true"
                >
                  <ZapIcon class="h-4 w-4" />
                </button>
              </Tooltip>
              <Tooltip v-if="drafts.active.value" :text="__('Drafts')">
                <button
                  class="relative flex rounded-4 p-1 text-ink-gray-8 transition-colors focus-within:ring-0 hover:bg-surface-gray-3"
                  data-testid="email-drafts-button"
                  :aria-label="__('Drafts')"
                  @click="showDraftsModal = true"
                >
                  <LucideFilePenLine class="h-4 w-4" />
                  <span
                    v-if="drafts.otherDrafts.value"
                    class="absolute -end-1 -top-1 grid min-w-3.5 place-items-center rounded-full bg-surface-gray-7 px-1 text-[10px] leading-3.5 text-ink-white"
                    data-testid="email-drafts-badge"
                  >
                    {{ drafts.otherDrafts.value }}
                  </span>
                </button>
              </Tooltip>
              <div class="h-4 w-[2px] border-s ml-1" />
            </div>
            <EditorFixedMenu :items="fullToolbar" class="min-w-0 flex-wrap" />
            <EditorTableMenu />
          </div>
          <div class="flex shrink-0 items-center justify-end gap-x-2">
            <EmailDraftStatus
              v-if="drafts.active.value"
              :indicator="drafts.indicator.value"
            />
            <Tooltip
              v-if="drafts.active.value"
              :text="
                isMac ? __('Save draft (⌘ + S)') : __('Save draft (Ctrl + S)')
              "
            >
              <Button
                icon="lucide-save"
                :aria-label="__('Save draft')"
                data-testid="email-draft-save"
                :loading="drafts.state.value.status === 'saving'"
                @click="drafts.saveNow()"
              />
            </Tooltip>
            <!-- icon only on a phone, where the toolbar has no room to spare -->
            <Button
              :label="isMobileView ? undefined : __('Discard')"
              :icon="isMobileView ? 'lucide-trash-2' : undefined"
              :icon-left="isMobileView ? undefined : 'lucide-trash-2'"
              :aria-label="__('Discard')"
              @click="handleDiscard"
            />
            <!-- A disabled button fires no pointer events, so the span
                 carries the hover for the tooltip -->
            <Tooltip
              :text="isUploading ? __('Please wait, media is uploading') : ''"
            >
              <span class="inline-flex">
                <Button
                  variant="solid"
                  :disabled="isDisabled"
                  :loading="sendMail.loading"
                  :label="label"
                  icon-left="lucide-send"
                  @click="
                    () => {
                      submitMail();
                    }
                  "
                />
              </span>
            </Tooltip>
          </div>
        </div>
      </div>
    </template>
  </Editor>
  <SavedRepliesSelectorModal
    v-model="showSavedRepliesSelectorModal"
    :doctype="doctype"
    @apply="applySavedReplies"
    :ticketId="ticketId"
  />
  <EmailDraftsModal
    v-if="drafts.active.value"
    v-model="showDraftsModal"
    :drafts="drafts"
  />
</template>

<script setup lang="ts">
import { AttachmentList, SavedRepliesSelectorModal } from "@/components";
import { buildEditorExtensions, fullToolbar } from "@/components/editor/config";
import EmailMultiSelect from "@/components/EmailMultiSelect.vue";
import { createDialog } from "@/components/dialogs";
import { AttachmentIcon } from "@/components/icons";
import SavedReplyActions from "@/components/SavedReplyActions/SavedReplyActions.vue";
import { useDevice } from "@/composables";
import { useTyping } from "@/composables/realtime";
import { useScreenSize } from "@/composables/screen";
import { getUserEmailInfo } from "@/composables/useUserEmailInfo";
import { useUploadTracker } from "@/composables/useUploadTracker";
import { replyComposer } from "@/pages/ticket/modalStates";
import { useAuthStore } from "@/stores/auth";
import { useUserStore } from "@/stores/user";
import { __ } from "@/translation";
import { RenderedSavedReply } from "@/types";
import {
  getFontFamily,
  isContentEmpty,
  removeAttachmentFromServer,
  uploadFunction,
  validateEmailWithZod,
} from "@/utils";
import EmailDraftBar from "@/email-drafts/EmailDraftBar.vue";
import EmailDraftStatus from "@/email-drafts/EmailDraftStatus.vue";
import EmailDraftsModal from "@/email-drafts/EmailDraftsModal.vue";
import {
  emptySnapshot,
  type DraftSnapshot,
  type LocalRecord,
} from "@/email-drafts/emailDraftCore";
import { useEmailDraft } from "@/email-drafts/useEmailDraft";
import { useStorage } from "@vueuse/core";
import {
  FileUploader,
  LoadingIndicator,
  Tooltip,
  createResource,
  dayjs,
  toast,
} from "frappe-ui";
import {
  Editor,
  EditorContent,
  EditorFixedMenu,
  EditorTableMenu,
} from "frappe-ui/editor";
import { addPendingActivity } from "@framework/ui/ActivityTimeline";
import { useOnboarding } from "@framework/ui";
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import LucideFilePenLine from "~icons/lucide/file-pen-line";
import ZapIcon from "~icons/lucide/zap";

// ─── Props & Emits ────────────────────────────────────────────
const props = defineProps({
  ticketId: {
    type: String,
    default: null,
  },
  placeholder: {
    type: String,
    default: null,
  },
  label: {
    type: String,
    default: () => __("Send"),
  },
  editable: {
    type: Boolean,
    default: true,
  },
  doctype: {
    type: String,
    default: "HD Ticket",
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

const emit = defineEmits(["submit", "discard", "sending", "restore"]);

const { updateOnboardingStep } = useOnboarding("helpdesk") ?? {};
const authStore = useAuthStore();
const { isManager } = authStore;
const { getUser } = useUserStore();
const { onUserType, cleanup } = useTyping(props.ticketId);

const extensions = buildEditorExtensions();

const editorRef = ref(null);
const editor = computed(() => editorRef.value?.editor);

function focusEditorAtStart() {
  setTimeout(() => {
    editorRef.value?.editor?.commands?.focus("start");
  }, 0);
}

// The text of the box and its quote. The browser's copy of both is restored
// further down, once everything a draft keeps is declared.
const newEmail = ref<null | string>(null);

const userResource = getUserEmailInfo();

const quotedContent = ref<null | string>(null);
const quotedContentRef = ref<HTMLElement | null>(null);
const isQuoteExpanded = ref(false);

function onQuotedInput() {
  const el = quotedContentRef.value;
  if (!el) return;
  quotedContent.value = el.innerHTML || null;
}

const toEmailsClone = ref([...props.toEmails]);
const ccEmailsClone = ref([...props.ccEmails]);
const bccEmailsClone = ref([...props.bccEmails]);
const showCC = ref(false);
const showBCC = ref(false);
const cc = computed(() => (ccEmailsClone.value?.length ? true : false));
const bcc = computed(() => (bccEmailsClone.value?.length ? true : false));
const ccInput = ref(null);
const bccInput = ref(null);

function toggleCC() {
  showCC.value = !showCC.value;
  showCC.value &&
    nextTick(() => {
      ccInput.value.setFocus();
    });
}

function toggleBCC() {
  showBCC.value = !showBCC.value;
  showBCC.value &&
    nextTick(() => {
      bccInput.value.setFocus();
    });
}

const fromEmail = useStorage<string | "">("from-email", "");

const outgoingEmails = computed<{ email_account: string; email_id: string }[]>(
  () => userResource.data?.outgoing_emails ?? []
);

// selected mail from the outgoing emails list
const selectedFromEmail = computed(() =>
  outgoingEmails.value.find((e) => e.email_id === fromEmail.value)
);

const from = computed(() => {
  if (!outgoingEmails.value.length) return [];
  if (
    outgoingEmails.value.length === 1 &&
    outgoingEmails.value[0].email_id === userResource.data?.email
  )
    return [];
  return outgoingEmails.value.map((e) => ({
    label: e.email_account + " <" + e.email_id + ">",
    value: e.email_id,
  }));
});

// The signature is not part of the message: the server adds it when the reply
// is sent. This only shows which one that will be.
type SignatureMode = "default" | "user" | "account" | "none";
const signatureMode = ref<SignatureMode>("default");
const signatureModeOptions = computed(() => [
  { label: __("Default"), value: "default" },
  { label: __("Own"), value: "user" },
  { label: __("Email Account"), value: "account" },
  { label: __("None"), value: "none" },
]);

// full text of the chosen mode as a tooltip: the select clips it on a narrow screen
const signatureModeLabel = computed(
  () =>
    signatureModeOptions.value.find((o) => o.value === signatureMode.value)
      ?.label ?? ""
);

const signature = createResource({
  url: "helpdesk.api.signature.get_signature_preview",
  // a failed preview only hides the block; the reply is still sent and signed
  onError: () => {},
});

const showSignature = computed(
  () => !!signature.data && signature.data.show_preview !== false
);

function loadSignature() {
  if (!props.ticketId) return;
  signature.submit({
    reference_doctype: props.doctype,
    reference_name: props.ticketId,
    email_account: selectedFromEmail.value?.email_account,
    sender: selectedFromEmail.value?.email_id,
    mode: signatureMode.value,
  });
}

const hasMultipleSenders = computed(() => (from?.value.length ?? 0) > 1);

const attachments = ref([]);
const attachmentUploading = ref(false);
const { isUploading: editorUploading, track, dropUnused } = useUploadTracker();

// The paperclip and the editor's own media buttons upload by different routes
const isUploading = computed(
  () => attachmentUploading.value || editorUploading.value
);

async function removeAttachment(attachment) {
  attachments.value = attachments.value.filter((a) => a !== attachment);
  await removeAttachmentFromServer(attachment.name);
}

const showSavedRepliesSelectorModal = ref(false);
const savedReplyActionsRef = ref<InstanceType<typeof SavedReplyActions>>();

// ─── Email drafts ─────────────────────────────────────────────
// Off unless the settings switch them on; then the box saves itself on the
// server and keeps a copy in this browser. Off, it behaves as it always did.
const { isMac } = useDevice();
const { isMobileView } = useScreenSize();
const showDraftsModal = ref(false);
/** Files the paperclip uploaded in this session: the only ones Discard deletes. */
const uploadedHere = new Set<string>();

const composerEmpty = computed(
  () =>
    isContentEmpty(newEmail.value ?? "") &&
    isContentEmpty(quotedContent.value ?? "")
);

function currentSnapshot(): DraftSnapshot {
  return {
    content: newEmail.value ?? "",
    quotedContent: quotedContent.value ?? "",
    to: [...toEmailsClone.value],
    cc: [...ccEmailsClone.value],
    bcc: [...bccEmailsClone.value],
    sender: selectedFromEmail.value?.email_id ?? "",
    signatureMode: signatureMode.value,
    attachments: attachments.value.map((file: any) => ({
      name: file.name,
      file_name: file.file_name,
      file_url: file.file_url,
      is_private: file.is_private,
    })),
  };
}

/** The quote is a contenteditable that only follows the ref when it goes from empty to filled. */
async function setQuote(html: string) {
  isQuoteExpanded.value = false;
  if (quotedContent.value) {
    quotedContent.value = null;
    await nextTick();
  }
  quotedContent.value = html || null;
  await nextTick();
}

/** Everything but the text, from a local copy or a draft. */
function applySnapshotParts(snapshot: DraftSnapshot) {
  if (snapshot.to.length || snapshot.cc.length || snapshot.bcc.length) {
    toEmailsClone.value = [...snapshot.to];
    ccEmailsClone.value = [...snapshot.cc];
    bccEmailsClone.value = [...snapshot.bcc];
  }
  if (snapshot.sender) {
    if (from.value.some((f) => f.value === snapshot.sender)) {
      fromEmail.value = snapshot.sender;
    } else {
      toast.warning(
        __(
          "The sender address of this draft is no longer available; the default is used."
        )
      );
    }
  }
  signatureMode.value = snapshot.signatureMode;
  attachments.value = snapshot.attachments.map((file) => ({ ...file }));
}

async function applySnapshot(snapshot: DraftSnapshot) {
  newEmail.value = snapshot.content || getInitialContent();
  await setQuote(snapshot.quotedContent);
  applySnapshotParts(snapshot);
  showCC.value = false;
  showBCC.value = false;
  focusEditorAtStart();
}

async function resetBlank() {
  const blank = emptySnapshot();
  newEmail.value = getInitialContent();
  await setQuote("");
  toEmailsClone.value = [...props.toEmails];
  ccEmailsClone.value = [...blank.cc];
  bccEmailsClone.value = [...blank.bcc];
  signatureMode.value = "default";
  attachments.value = [];
  showCC.value = false;
  showBCC.value = false;
  focusEditorAtStart();
}

/** The setting was switched on after this box opened: bring back the rest of the local copy, if the text is as it was. */
function restoreLate(record: LocalRecord) {
  if ((newEmail.value ?? "") === record.snapshot.content) {
    applySnapshotParts(record.snapshot);
  }
}

const drafts = useEmailDraft({
  ticketId: String(props.ticketId),
  doctype: props.doctype,
  getSnapshot: currentSnapshot,
  applySnapshot,
  resetBlank,
  restoreLate,
});

// The browser's copy, user-scoped: whoever sits at this computer next does not
// get this agent's text. Recipients, sender, signature and attachments come
// back only when drafts are on (as before, they were not kept).
const localCopy = drafts.readLocal();
if (localCopy) {
  newEmail.value = localCopy.snapshot.content || null;
  quotedContent.value = localCopy.snapshot.quotedContent || null;
  if (drafts.active.value) applySnapshotParts(localCopy.snapshot);
}
if (drafts.active.value) drafts.activate(localCopy);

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
  const textEditor = editorRef.value?.editor;
  if (!textEditor) return;
  textEditor.chain().focus("start").insertContent(reply.message).run();
  savedReplyActionsRef.value?.add(reply);
}

/** Confirmed replace: the new reply's body and actions stand alone. */
function replaceSavedReply(reply: RenderedSavedReply) {
  newEmail.value = reply.message;
  savedReplyActionsRef.value?.add(reply);
  focusEditorAtStart();
}

/** Set by submitMail, so the composer can be cleared before the request goes out. */
let pendingRow: ReturnType<typeof addPendingActivity> | null = null;
let sentDraft: {
  content: string | null;
  attachments: any[];
  quoted: string | null;
  quoteExpanded: boolean;
} | null = null;

const sendMail = createResource({
  url: "run_doc_method",
  makeParams: (params) => params,
  onSuccess: (res: { message?: string } | string) => {
    // run_doc_method answers with the whole body, since it always carries `docs`
    const name = typeof res === "string" ? res : res?.message;
    // the real row replaces the pending one the moment it arrives; unkeyed,
    // it would outlive it
    name ? pendingRow?.resolve(`email:${name}`) : pendingRow?.drop();
    pendingRow = null;
    sentDraft = null;
    // sent first, deleted after: a failing delete is a warning, the draft stays
    void drafts.afterSendSuccess();
    savedReplyActionsRef.value?.submit();
    emit("submit");

    if (isManager) {
      updateOnboardingStep?.("reply_on_ticket");
    }
  },
  onError: () => {
    toast.error(__("Could not send the reply"));
    pendingRow?.drop();
    pendingRow = null;
    if (sentDraft) {
      newEmail.value = sentDraft.content;
      attachments.value = sentDraft.attachments;
      quotedContent.value = sentDraft.quoted;
      isQuoteExpanded.value = sentDraft.quoteExpanded;
      sentDraft = null;
    }
    void drafts.afterSendFailure();
    emit("restore");
  },
  debounce: 300,
});

const label = computed(() =>
  sendMail.loading ? __("Sending...") : props.label
);

const isDisabled = computed(
  () =>
    (isContentEmpty(newEmail.value) && isContentEmpty(quotedContent.value)) ||
    sendMail.loading ||
    isUploading.value
);

function submitMail() {
  if (isContentEmpty(newEmail.value) && isContentEmpty(quotedContent.value)) {
    return false;
  }
  // The keyboard shortcut reaches here without passing the disabled button
  if (isUploading.value || sendMail.loading) return false;
  if (
    !toEmailsClone.value.length &&
    !ccEmailsClone.value.length &&
    !bccEmailsClone.value.length
  ) {
    toast.warning(
      __(
        "Email has no recipients. Please add at least one recipient (To, Cc, or Bcc) before sending."
      )
    );
    return false;
  }

  const message =
    newEmail.value +
    (quotedContentRef.value
      ? `<p class="reply-to-content"></p><blockquote>${quotedContentRef.value.innerHTML}</blockquote>`
      : "");
  const sender = selectedFromEmail.value?.email_id ?? authStore.userId;
  const ownEmail = getUser(authStore.userId).email;

  pendingRow?.drop();
  pendingRow = addPendingActivity(props.doctype, props.ticketId, {
    type: "email",
    timestamp: dayjs().format("YYYY-MM-DD HH:mm:ss"),
    author: {
      email: sender,
      // the users list may still be a stub with a guessed name and no avatar
      fullname: authStore.userName,
      image: sender === ownEmail ? authStore.userImage : undefined,
    },
    data: {
      name: "",
      sender,
      to: toEmailsClone.value.join(", "),
      cc: ccEmailsClone.value?.join(", "),
      bcc: bccEmailsClone.value?.join(", "),
      content: message,
      attachments: attachments.value.map((a) => ({
        file_url: a.file_url,
        file_name: a.file_name,
        is_private: a.is_private,
      })),
    },
  });
  sentDraft = {
    content: newEmail.value,
    attachments: attachments.value,
    quoted: quotedContent.value,
    quoteExpanded: isQuoteExpanded.value,
  };

  const params = {
    dt: props.doctype,
    dn: props.ticketId,
    method: "reply_via_agent",
    args: {
      attachments: attachments.value.map((x) => x.name),
      from_email: selectedFromEmail.value,
      to: toEmailsClone.value.join(","),
      cc: ccEmailsClone.value?.join(","),
      bcc: bccEmailsClone.value?.join(","),
      message,
      signature_mode: signatureMode.value,
    },
  };

  // drop before resetState clears, or an unmount mid-send deletes what it carries
  dropUnused(message);
  // the box is about to be emptied for the send: that must not overwrite the draft
  drafts.beforeSend();
  resetState();
  emit("sending");
  sendMail.submit(params);
}

function getInitialContent() {
  return "<p></p>";
}

async function addToReply(
  body: string,
  toEmails: string[],
  ccEmails: string[],
  bccEmails: string[]
) {
  // what is already typed stays behind as its own draft; the reply starts a new one
  await drafts.keepBeforeReplace();
  toEmailsClone.value = toEmails;
  ccEmailsClone.value = ccEmails;
  bccEmailsClone.value = bccEmails;

  // Plain-text emails (e.g. Thunderbird) have no HTML tags, so their newlines/spacing
  // thus lose formatting when added to replied content
  const doc = new DOMParser().parseFromString(body, "text/html");
  if (doc.body.children.length === 0) {
    body = `<div style="white-space: pre-wrap; line-height: 1.5">${doc.body.innerHTML}</div>`;
  }

  if (body !== quotedContent.value) {
    //trigger change for watch when replied to body data is different from current quoted content
    quotedContent.value = null;
    isQuoteExpanded.value = false;
    nextTick(() => {
      quotedContent.value = body;
    });
  }

  nextTick(() => {
    newEmail.value = getInitialContent();
  });
  focusEditorAtStart();
}

// Staged actions are left to `submit()`, which unstages them either way
function resetState() {
  newEmail.value = null;
  attachments.value = [];
  quotedContent.value = null;
  isQuoteExpanded.value = false;
  focusEditorAtStart();
}

async function handleDiscard() {
  // with a saved draft this asks first and deletes it; false = the person said no
  if (!(await drafts.discard())) return;
  if (drafts.active.value) {
    // the files this session uploaded for the draft go with it; older ones stay on the ticket
    await Promise.allSettled(
      attachments.value
        .filter((file: any) => uploadedHere.has(file.name))
        .map((file: any) => removeAttachmentFromServer(file.name))
    );
  }
  attachments.value = [];
  savedReplyActionsRef.value?.clear();
  newEmail.value = getInitialContent();
  quotedContent.value = null;
  ccEmailsClone.value = [];
  bccEmailsClone.value = [];
  showCC.value = false;
  showBCC.value = false;
  isQuoteExpanded.value = false;

  dropUnused(null);
  focusEditorAtStart();
  emit("discard");
}

function handleSelectAll(e: KeyboardEvent) {
  const active = document.activeElement;
  const editorContext = editorRef.value?.editor;
  const editorDom = editorContext?.view?.dom as HTMLElement | undefined;
  const quotedEl = quotedContentRef.value;
  const sel = window.getSelection();
  if (!sel || !editorDom) return;
  if (!editorDom.contains(active) && !(quotedEl && quotedEl.contains(active))) {
    return;
  }
  // after the focus check: select-all from a recipient field must not unfold
  // the quoted reply
  isQuoteExpanded.value = true;
  e.preventDefault();
  editorContext?.commands.selectAll();
  sel.removeAllRanges();
  const range = document.createRange();

  if (quotedEl) {
    range.setStartBefore(editorDom);
    range.setEndAfter(quotedEl);
  } else {
    range.selectNodeContents(editorDom);
  }
  sel.addRange(range);
}

function handleDelete(e: KeyboardEvent) {
  const sel = window.getSelection();
  const quotedEl = quotedContentRef.value;
  const editorDom = editorRef.value?.editor?.view?.dom as
    | HTMLElement
    | undefined;

  if (!sel || sel.isCollapsed || !quotedEl || !editorDom) return;

  const isSelectingEntireEditor = sel.containsNode(editorDom, true);
  const isSelectingEntireQuote = sel.containsNode(quotedEl, true);

  if (isSelectingEntireEditor && isSelectingEntireQuote) {
    e.preventDefault();

    editorRef.value?.editor?.commands?.clearContent();
    newEmail.value = null;
    quotedContent.value = null;

    sel.removeAllRanges();
  }
}

function handleKeydown(e: KeyboardEvent) {
  const key = e.key.toLowerCase();

  if ((e.metaKey || e.ctrlKey) && key === "a") {
    handleSelectAll(e);
    return;
  }

  if ((e.metaKey || e.ctrlKey) && key === "s" && drafts.active.value) {
    e.preventDefault();
    void drafts.saveNow();
    return;
  }

  if (key === "backspace" || key === "delete") {
    handleDelete(e);
    return;
  }
}

watch(newEmail, (newValue, oldValue) => {
  if (newValue !== oldValue && !isContentEmpty(newValue)) {
    onUserType();
  }
});

// every change of what a draft keeps: the local copy now, the server soon
watch(
  [
    newEmail,
    quotedContent,
    toEmailsClone,
    ccEmailsClone,
    bccEmailsClone,
    signatureMode,
    attachments,
    fromEmail,
  ],
  () => drafts.notifyChanged(),
  { deep: true }
);

watch(quotedContent, (newVal, oldVal) => {
  if (!oldVal && newVal) {
    nextTick(() => {
      if (quotedContentRef.value) {
        quotedContentRef.value.innerHTML = newVal;
      }
    });
  }
});

// the chosen sender decides which Email Account signature applies
watch(
  () => [selectedFromEmail.value?.email_id, signatureMode.value],
  loadSignature,
  { immediate: true }
);

watch(
  from,
  (fromOptions) => {
    if (!fromOptions.find((f) => f.value === fromEmail.value)) {
      fromEmail.value = fromOptions.length ? fromOptions[0].value : "";
    }
  },
  { immediate: true }
);

onMounted(() => {
  // Published for the command palette, which cannot reach `editorRef` from
  // module scope. See modalStates.ts.
  replyComposer.value = applySavedReplies;
  if (quotedContent.value) {
    nextTick(() => {
      if (quotedContentRef.value) {
        quotedContentRef.value.innerHTML = quotedContent.value;
      }
    });
  }
});

onBeforeUnmount(() => {
  replyComposer.value = null;
  cleanup();
  // the ticket is being left: one last save, then the engine stops
  void drafts.flush().finally(() => drafts.dispose());
  // the saved draft still references what it shows, so only what it dropped goes
  dropUnused(`${newEmail.value ?? ""}${quotedContent.value ?? ""}`);
});

defineExpose({
  addToReply,
  editor,
  isUploading,
  submitMail,
  /** Keep what was typed; the box is being hidden. */
  flushDraft: () => drafts.flush(),
  /** Continue a draft (global list, link). */
  openDraft: (name: string) => drafts.resume(name),
  openDraftsList: () => (showDraftsModal.value = true),
  drafts,
});
</script>
