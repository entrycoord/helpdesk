/**
 * Email drafts in the agent composer: the glue between `EmailEditor.vue`, the
 * save engine (`emailDraftCore.ts`), the browser's local copy and the draft
 * list of the ticket.
 *
 * The composer owns its refs and hands over two functions: `getSnapshot()` reads
 * everything a draft keeps, `applySnapshot()` puts a draft back. Everything else
 * (when to save, what to tell the person, what a send or a discard does to the
 * draft) lives here. The send path itself is not touched: the composer sends
 * first and only then asks `afterSendSuccess()` to delete the draft.
 */
import { createDialog } from "@/components/dialogs";
import { useAuthStore } from "@/stores/auth";
import { useConfigStore } from "@/stores/config";
import { __ } from "@/translation";
import { dateFormat, getTimeFormat } from "@/utils";
import { useEventListener } from "@vueuse/core";
import { toast } from "frappe-ui";
import { storeToRefs } from "pinia";
import { computed, nextTick, shallowRef, watch } from "vue";
import { deleteDraft, draftTransport, getDraft } from "./emailDraftApi";
import {
  DraftSyncController,
  DraftApiError,
  fromServerDraft,
  htmlHasContent,
  legacyLocalRecord,
  localKey,
  parseLocalRecord,
  snapshotIsEmpty,
  type DraftSnapshot,
  type DraftSyncState,
  type LocalRecord,
  type SaveErrorKind,
} from "./emailDraftCore";
import { useTicketDrafts } from "./useTicketDrafts";

/** Names this browser tab in a conflict message ("edited in another tab"). */
const TAB_ID = Math.random().toString(36).slice(2, 10);

export interface EmailDraftOptions {
  ticketId: string;
  doctype: string;
  getSnapshot: () => DraftSnapshot;
  /** Put a draft into the composer (text, quote, recipients, sender, signature, attachments). */
  applySnapshot: (snapshot: DraftSnapshot) => void | Promise<void>;
  /** An empty composer for a new letter on the same ticket. */
  resetBlank: () => void | Promise<void>;
  /** The setting was switched on after the composer opened: bring back the rest of the local copy (recipients, attachments …) if the text is still untouched. */
  restoreLate: (record: LocalRecord) => void | Promise<void>;
}

export type IndicatorKind =
  | "idle"
  | "saved"
  | "saving"
  | "unsaved"
  | "error"
  | "conflict"
  | "gone";

export interface Indicator {
  kind: IndicatorKind;
  label: string;
  tooltip: string;
}

/** Why a save failed, in a sentence for a person. */
export function failureText(
  kind: SaveErrorKind | undefined,
  reason?: string
): string {
  switch (kind) {
    case "offline":
      return __("There is no connection to the server.");
    case "rate":
      return __("Too many saves in a minute. The next try follows soon.");
    case "session":
      return __("You are signed out. Sign in again to save drafts.");
    case "permission":
      return __("You may not save a draft on this ticket.");
    case "invalid":
      return reason || __("The server refused the draft.");
    case "gone":
      return __("This draft no longer exists on the server.");
    default:
      return reason || __("The server could not save the draft.");
  }
}

export function useEmailDraft(options: EmailDraftOptions) {
  const ticket = String(options.ticketId);
  const auth = useAuthStore();
  const { emailDraftsEnabled, emailDraftAutosave, emailDraftAutosaveSeconds } =
    storeToRefs(useConfigStore());
  const ticketDrafts = useTicketDrafts(ticket);

  const storageKey = localKey(auth.userId, ticket);
  const legacyBodyKey = "emailBoxContent" + ticket;
  const legacyQuoteKey = "quotedEmailBoxContent" + ticket;

  const active = computed(() => emailDraftsEnabled.value);
  let latest: DraftSnapshot | null = null;
  let sending = false;
  let missingAttachmentToldOnce = false;
  let listedName: string | null = null;

  const controller = new DraftSyncController({
    transport: draftTransport,
    reference: { doctype: options.doctype, name: ticket },
    source: TAB_ID,
    autosave: () => ({
      enabled: emailDraftAutosave.value,
      seconds: emailDraftAutosaveSeconds.value,
    }),
    onState: (next) => {
      state.value = next;
      afterStateChange(next);
    },
    onPersistentFailure: () =>
      toast.warning(
        __(
          "The draft is not saved on the server. Your text is kept in this browser."
        )
      ),
  });
  const state = shallowRef<DraftSyncState>(controller.state);

  // ---- the local copy ------------------------------------------------------

  /** The browser's copy of this composer, or null. Moves the text-only copy of older versions over once. */
  function readLocal(): LocalRecord | null {
    let record = parseLocalRecord(safeGet(storageKey));
    if (!record) {
      record = legacyLocalRecord(
        safeGet(legacyBodyKey),
        safeGet(legacyQuoteKey)
      );
      if (record) safeSet(storageKey, JSON.stringify(record));
    }
    // read once: whichever agent opens the ticket first keeps the text, nobody else reads it
    safeRemove(legacyBodyKey);
    safeRemove(legacyQuoteKey);
    return record;
  }

  function writeLocal() {
    if (!latest) return;
    const attached = active.value && !sending ? state.value.name : null;
    if (
      !attached &&
      snapshotIsEmpty(latest) &&
      !htmlHasContent(latest.quotedContent)
    ) {
      safeRemove(storageKey);
      return;
    }
    const record: LocalRecord = {
      v: 1,
      snapshot: latest,
      draftName: attached,
      baseModified: attached ? state.value.modified : null,
      dirty: active.value && !sending && controller.hasUnsavedChanges(),
      localAt: Date.now(),
    };
    safeSet(storageKey, JSON.stringify(record));
  }

  function afterStateChange(next: DraftSyncState) {
    writeLocal();
    // a draft that is new to this composer joins the list; the popup reloads the rest when it opens
    if (next.status === "saved" && next.name && next.name !== listedName) {
      listedName = next.name;
      void ticketDrafts.reload();
    }
    if (next.status === "saved" && next.warnings.includes("attachment_missing"))
      toldMissingAttachment();
  }

  function toldMissingAttachment() {
    if (missingAttachmentToldOnce) return;
    missingAttachmentToldOnce = true;
    toast.warning(
      __(
        "An attachment of this draft no longer exists on the server and was left out of the saved draft."
      )
    );
  }

  // ---- the composer tells us it changed ------------------------------------------

  function notifyChanged() {
    latest = options.getSnapshot();
    if (active.value) controller.update(latest);
    writeLocal();
  }

  /** Start (or restart, when the setting is switched on later) the server side of this composer. */
  function activate(local: LocalRecord | null) {
    latest = options.getSnapshot();
    missingAttachmentToldOnce = false;
    if (local?.draftName && local.baseModified) {
      controller.attach(
        local.draftName,
        local.baseModified,
        local.snapshot,
        !local.dirty
      );
    } else {
      controller.detach();
    }
    controller.update(latest);
    void ticketDrafts.reload();
  }

  function deactivate() {
    controller.detach();
    writeLocal();
  }

  // ---- saving ----------------------------------------------------------------------

  /** The button and Ctrl+S. Says what happened when the save did not go through. */
  async function saveNow(): Promise<void> {
    if (!active.value) return;
    latest = options.getSnapshot();
    controller.update(latest);
    const result = await controller.save("Manual");
    if (result === "nothing" && !state.value.name) {
      toast.info(__("There is nothing to save yet. Write something first."));
    } else if (result === "failed") {
      toast.error(
        failureText(state.value.error?.kind, state.value.error?.reason)
      );
    }
  }

  /** The composer is hidden: keep what was typed, without waiting for the idle timer. */
  async function flush(): Promise<void> {
    if (!active.value || sending) return;
    latest = options.getSnapshot();
    controller.update(latest);
    if (controller.hasUnsavedChanges()) await controller.save("Auto");
  }

  function leave() {
    if (!active.value || sending) return;
    latest = options.getSnapshot();
    controller.update(latest);
    void controller.flushOnLeave();
  }
  useEventListener(document, "visibilitychange", () => {
    if (document.visibilityState === "hidden") leave();
  });
  useEventListener(window, "pagehide", leave);

  // ---- opening, starting and discarding ---------------------------------------------

  /** Asks before the text of the composer is replaced although it could not be saved. */
  function confirmReplace(): Promise<boolean> {
    return new Promise((resolve) => {
      createDialog({
        title: __("Replace the text in the reply box?"),
        message: __(
          "The text you are writing could not be saved as a draft. Continuing replaces it."
        ),
        actions: [
          {
            label: __("Cancel"),
            iconLeft: "lucide-x",
            onClick: ({ close }: { close: () => void }) => {
              resolve(false);
              close();
            },
          },
          {
            label: __("Replace"),
            variant: "solid",
            iconLeft: "lucide-replace",
            onClick: ({ close }: { close: () => void }) => {
              resolve(true);
              close();
            },
          },
        ],
      });
    });
  }

  /** Saves what is in the composer as its own draft before it is replaced. False when the person said no. */
  async function keepCurrentText(): Promise<boolean> {
    if (!active.value) return true;
    latest = options.getSnapshot();
    controller.update(latest);
    const result = await controller.save("Manual");
    if (result === "failed" || result === "conflict" || result === "gone") {
      return confirmReplace();
    }
    return true;
  }

  /** Put the draft `name` into the composer. Whatever was there is saved as a draft first. */
  async function resume(name: string): Promise<boolean> {
    if (!active.value) return false;
    if (name === state.value.name) return true;
    if (!(await keepCurrentText())) return false;
    let draft;
    try {
      draft = await getDraft(name);
    } catch (error) {
      toast.error(
        error instanceof DraftApiError && error.kind === "permission"
          ? __("This draft is no longer available.")
          : __("The draft could not be opened. Try again in a moment.")
      );
      void ticketDrafts.reload();
      return false;
    }
    const { snapshot, droppedAttachments } = fromServerDraft(draft);
    missingAttachmentToldOnce = false;
    // while the composer is rewritten its watchers must not save into the previous draft
    controller.suspend();
    await options.applySnapshot(snapshot);
    controller.attach(draft.name, draft.modified, snapshot, true);
    controller.resume();
    latest = options.getSnapshot();
    writeLocal();
    if (droppedAttachments) {
      toast.warning(
        __(
          "{0} attachment(s) of the draft no longer exist and were left out.",
          [droppedAttachments]
        )
      );
    }
    void ticketDrafts.reload();
    return true;
  }

  /** A new, empty letter. The current text stays behind as its own draft. */
  async function startNew(): Promise<boolean> {
    if (!(await keepCurrentText())) return false;
    controller.detach();
    await options.resetBlank();
    await nextTick();
    notifyChanged();
    void ticketDrafts.reload();
    return true;
  }

  /** Before the composer's text is replaced by something that is not a draft (a reply to a mail). */
  async function keepBeforeReplace(): Promise<void> {
    if (!active.value) return;
    await keepCurrentText();
    controller.detach();
  }

  /** Asks for the draft (if it has a copy on the server) and removes it. False when the person said no. */
  async function discard(): Promise<boolean> {
    // a first save may still be in flight: wait so the draft it creates is deleted too
    await controller.settle();
    const name = active.value ? state.value.name : null;
    if (name && !(await confirmDiscard())) return false;
    controller.detach();
    if (name) {
      try {
        await deleteDraft(name);
        ticketDrafts.remove(name);
      } catch {
        toast.error(
          __("The draft could not be deleted. It stays in your list of drafts.")
        );
        void ticketDrafts.reload();
      }
    }
    return true;
  }

  function confirmDiscard(): Promise<boolean> {
    return new Promise((resolve) => {
      createDialog({
        title: __("Discard this draft?"),
        message: __(
          "The saved draft is deleted and the text in the reply box is cleared."
        ),
        actions: [
          {
            label: __("Cancel"),
            iconLeft: "lucide-x",
            onClick: ({ close }: { close: () => void }) => {
              resolve(false);
              close();
            },
          },
          {
            label: __("Discard"),
            variant: "solid",
            theme: "red",
            iconLeft: "lucide-trash-2",
            onClick: ({ close }: { close: () => void }) => {
              resolve(true);
              close();
            },
          },
        ],
      });
    });
  }

  // ---- conflict ------------------------------------------------------------------------

  /** "Load": the other version wins, this tab shows it. */
  async function loadServerVersion(): Promise<void> {
    const name = state.value.name;
    if (!name) return;
    try {
      const draft = await getDraft(name);
      const { snapshot, droppedAttachments } = fromServerDraft(draft);
      controller.suspend();
      await options.applySnapshot(snapshot);
      controller.attach(draft.name, draft.modified, snapshot, true);
      controller.resume();
      latest = options.getSnapshot();
      writeLocal();
      if (droppedAttachments) {
        toast.warning(
          __(
            "{0} attachment(s) of the draft no longer exist and were left out.",
            [droppedAttachments]
          )
        );
      }
    } catch {
      toast.error(__("The draft could not be loaded. Try again in a moment."));
    }
  }

  /** "Save as copy": this tab's text becomes a new draft; the other version stays as it is. */
  async function saveAsCopy(): Promise<void> {
    latest = options.getSnapshot();
    controller.update(latest);
    const result = await controller.saveAsCopy();
    if (result === "failed") {
      toast.error(
        failureText(state.value.error?.kind, state.value.error?.reason)
      );
    }
    void ticketDrafts.reload();
  }

  // ---- sending -------------------------------------------------------------------------

  let sendingName: string | null = null;

  /** Call before the composer is cleared for a send: an empty box must not overwrite the draft. */
  function beforeSend() {
    sending = true;
    sendingName = active.value ? state.value.name : null;
    controller.suspend();
  }

  /** The reply was sent: now (and only now) the draft goes. A failing delete is a warning, never a silent retry. */
  async function afterSendSuccess(): Promise<void> {
    // a first save may still be in flight: wait for it so its draft name is known
    await controller.settle();
    const name = sendingName ?? (active.value ? state.value.name : null);
    sendingName = null;
    controller.detach();
    sending = false;
    controller.resume();
    writeLocal();
    if (!name) return;
    try {
      await deleteDraft(name);
      ticketDrafts.remove(name);
    } catch {
      toast.warning(
        __(
          "The reply was sent, but its draft could not be deleted. Delete it from the list of drafts."
        )
      );
      void ticketDrafts.reload();
    }
  }

  /** The send failed and the composer got its text back: the draft is live again. */
  async function afterSendFailure(): Promise<void> {
    sendingName = null;
    await nextTick();
    sending = false;
    controller.resume();
    notifyChanged();
  }

  // ---- what the composer shows ------------------------------------------------------------

  const indicator = computed<Indicator>(() => {
    const current = state.value;
    switch (current.status) {
      case "saving":
        return { kind: "saving", label: __("Saving…"), tooltip: "" };
      case "saved": {
        const at = current.savedAt
          ? dateFormat(new Date(current.savedAt), getTimeFormat())
          : current.modified
          ? dateFormat(current.modified, getTimeFormat())
          : "";
        return {
          kind: "saved",
          label: at ? __("Saved {0}", [at]) : __("Saved"),
          tooltip: __("The draft is saved on the server."),
        };
      }
      case "dirty":
        return {
          kind: "unsaved",
          label: emailDraftAutosave.value ? "" : __("Not saved"),
          tooltip: emailDraftAutosave.value
            ? __("The latest changes are saved in a moment.")
            : __("Press Save draft to keep the latest changes."),
        };
      case "error":
        return {
          kind: "error",
          label: __("Not saved"),
          tooltip:
            failureText(current.error?.kind, current.error?.reason) +
            " " +
            __("Your text is kept in this browser."),
        };
      case "conflict":
        return {
          kind: "conflict",
          label: __("Changed elsewhere"),
          tooltip: __("This draft was saved from another tab or device."),
        };
      case "gone":
        return {
          kind: "gone",
          label: __("Draft removed"),
          tooltip: __("This draft no longer exists on the server."),
        };
      default:
        return { kind: "idle", label: "", tooltip: "" };
    }
  });

  /** Drafts of the ticket other than the one in the composer (the badge of the drafts button). */
  const otherDrafts = computed(
    () =>
      ticketDrafts.items.filter((item) => item.name !== state.value.name).length
  );

  watch(active, async (on, was) => {
    if (on === was) return;
    if (!on) return deactivate();
    const record = readLocal();
    if (record) await options.restoreLate(record);
    activate(record);
  });

  return {
    active,
    state,
    indicator,
    ticketDrafts,
    otherDrafts,
    currentName: computed(() => state.value.name),
    readLocal,
    activate,
    notifyChanged,
    saveNow,
    flush,
    resume,
    startNew,
    keepBeforeReplace,
    discard,
    loadServerVersion,
    saveAsCopy,
    beforeSend,
    afterSendSuccess,
    afterSendFailure,
    dispose: () => controller.dispose(),
  };
}

// localStorage can be full, blocked or missing: the composer works without it

function safeGet(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeSet(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch (error) {
    console.warn("The local copy of the draft could not be written", error);
  }
}

function safeRemove(key: string) {
  try {
    localStorage.removeItem(key);
  } catch {
    // nothing to remove
  }
}
