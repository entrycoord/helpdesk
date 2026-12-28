import { nameRecipients, toRecipientList } from "./recipients";
import {
  emptySnapshot,
  type DraftSnapshot,
  type LocalRecord,
  type SignatureMode,
} from "@/email-drafts/emailDraftCore";
import { useEmailDraft } from "@/email-drafts/useEmailDraft";
import { __ } from "@/translation";
import { isContentEmpty, removeAttachmentFromServer } from "@/utils";
import type {
  EmailComposer,
  Recipient,
  UploadedFile,
} from "@framework/ui/components/Composer/index.ts";
import { toast } from "frappe-ui";
import { computed, nextTick, onMounted, ref, watch, type Ref } from "vue";

/**
 * Email drafts in the floating composer: what a draft keeps is read from and
 * written back to the composer here. Off unless the settings switch them on;
 * then the box saves itself on the server and keeps a copy in this browser
 * (the browser copy is kept either way).
 */
export function useComposerEmailDrafts(options: {
  ticketId: string;
  doctype: string;
  composer: Ref<InstanceType<typeof EmailComposer> | null>;
  emailBody: Ref<string>;
  quotedContent: Ref<string | null>;
  to: Ref<Recipient[]>;
  cc: Ref<Recipient[]>;
  bcc: Ref<Recipient[]>;
  fromEmail: Ref<string>;
  senders: Readonly<Ref<Recipient[]>>;
  /** The recipients of a new letter on this ticket. */
  resetRecipients: () => void;
}) {
  const { composer, emailBody, quotedContent, to, cc, bcc, fromEmail } =
    options;

  const signatureMode = ref<SignatureMode>("default");
  /** The composer's attachment list, mirrored by `AttachmentMirror`. */
  const attachments = ref<UploadedFile[]>([]);
  /** Set from the composer's actions slot: the only way to put a file back. */
  let addAttachment: ((file: UploadedFile) => void) | null = null;
  /** Files uploaded in this session: the only ones Discard deletes. */
  const uploadedHere = new Set<string>();

  const composerEmpty = computed(
    () =>
      isContentEmpty(emailBody.value) &&
      isContentEmpty(quotedContent.value ?? "")
  );

  const emails = (list: Recipient[]) => list.map((r) => r.email);

  function getSnapshot(): DraftSnapshot {
    return {
      content: emailBody.value,
      quotedContent: quotedContent.value ?? "",
      to: emails(to.value),
      cc: emails(cc.value),
      bcc: emails(bcc.value),
      sender: fromEmail.value,
      signatureMode: signatureMode.value,
      attachments: attachments.value.map((file: any) => ({
        name: file.name,
        file_name: file.file_name,
        file_url: file.file_url,
        is_private: file.is_private ?? 1,
      })),
    };
  }

  /** Everything but the text and the quote. */
  async function applySnapshotParts(snapshot: DraftSnapshot) {
    if (snapshot.to.length || snapshot.cc.length || snapshot.bcc.length) {
      to.value = toRecipientList(snapshot.to);
      cc.value = toRecipientList(snapshot.cc);
      bcc.value = toRecipientList(snapshot.bcc);
      void nameRecipients(to, cc, bcc);
    }
    if (snapshot.sender && snapshot.sender !== fromEmail.value) {
      if (options.senders.value.some((s) => s.email === snapshot.sender)) {
        fromEmail.value = snapshot.sender;
      } else if (options.senders.value.length) {
        toast.warning(
          __(
            "The sender address of this draft is no longer available; the default is used."
          )
        );
      }
    }
    signatureMode.value = snapshot.signatureMode;
    // the editor of the composer mounts after the host
    for (let i = 0; i < 3 && !addAttachment; i++) await nextTick();
    for (const file of snapshot.attachments) {
      addAttachment?.({ ...file, file_type: "" });
    }
    attachments.value = snapshot.attachments.map((file) => ({
      ...file,
      file_type: "",
    }));
  }

  /** Empty the box, recipients and attachments included. */
  function clearComposer() {
    composer.value?.reset();
    emailBody.value = "";
    quotedContent.value = null;
    attachments.value = [];
  }

  async function applySnapshot(snapshot: DraftSnapshot) {
    clearComposer();
    await nextTick();
    options.resetRecipients();
    emailBody.value = snapshot.content;
    quotedContent.value = snapshot.quotedContent || null;
    await applySnapshotParts(snapshot);
  }

  async function resetBlank() {
    clearComposer();
    await nextTick();
    options.resetRecipients();
    signatureMode.value = emptySnapshot().signatureMode;
  }

  /** The setting was switched on after this box opened: bring back the rest of the local copy, if the text is as it was. */
  async function restoreLate(record: LocalRecord) {
    if (emailBody.value === record.snapshot.content) {
      await applySnapshotParts(record.snapshot);
    }
  }

  const drafts = useEmailDraft({
    ticketId: options.ticketId,
    doctype: options.doctype,
    getSnapshot,
    applySnapshot,
    resetBlank,
    restoreLate,
  });

  // The browser's copy, user-scoped: whoever sits at this computer next does not
  // get this agent's text. Recipients, sender, signature and attachments come
  // back only when drafts are on.
  const localCopy = drafts.readLocal();
  if (localCopy) {
    emailBody.value = localCopy.snapshot.content;
    quotedContent.value = localCopy.snapshot.quotedContent || null;
  }

  onMounted(async () => {
    if (!drafts.active.value) return;
    if (localCopy) await applySnapshotParts(localCopy.snapshot);
    drafts.activate(localCopy);
  });

  // every change of what a draft keeps: the local copy now, the server soon
  watch(
    [
      emailBody,
      quotedContent,
      to,
      cc,
      bcc,
      signatureMode,
      attachments,
      fromEmail,
    ],
    () => drafts.notifyChanged(),
    { deep: true }
  );

  /** The reply is sent: empty the box first, then drop its draft. */
  async function afterSent() {
    clearComposer();
    options.resetRecipients();
    signatureMode.value = "default";
    drafts.notifyChanged();
    await drafts.afterSendSuccess();
  }

  /** The Discard button: asks first when the draft is saved; false = the person said no. */
  async function discard(): Promise<void> {
    if (!(await drafts.discard())) return;
    if (drafts.active.value) {
      // the files this session uploaded for the draft go with it; older ones stay on the ticket
      await Promise.allSettled(
        attachments.value
          .filter((file) => uploadedHere.has(file.name))
          .map((file) => removeAttachmentFromServer(file.name))
      );
    }
    await resetBlank();
  }

  return {
    drafts,
    signatureMode,
    attachments,
    uploadedHere,
    composerEmpty,
    afterSent,
    discard,
    setAddAttachment: (add: (file: UploadedFile) => void) => {
      addAttachment = add;
    },
  };
}
