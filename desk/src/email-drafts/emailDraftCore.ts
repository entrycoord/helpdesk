/**
 * Engine of the server-side email drafts of the agent composer.
 *
 * Plain TypeScript with no Vue, no imports and no translated text, so the
 * rules (what counts as empty, when a save goes out, how it fails, how the
 * local copy is read) are covered by `emailDraftCore.test.mjs` with a fake
 * clock and a fake transport. The contract with the server and with the CRM
 * fork is `docs/piszkozatok/email-draft-contract.md`.
 *
 * Nothing here ever throws into the composer: a failed save is a state
 * (`error`, `conflict`, `gone`) the composer shows, and the text stays in the
 * browser.
 */

export type SignatureMode = "default" | "user" | "account" | "none";

export interface DraftFile {
  /** File name (the File record), the id the server stores. */
  name: string;
  file_name: string;
  file_url: string;
  is_private?: number | boolean;
}

/** Everything of the composer that a draft keeps, in the composer's own terms. */
export interface DraftSnapshot {
  content: string;
  quotedContent: string;
  to: string[];
  cc: string[];
  bcc: string[];
  sender: string;
  signatureMode: SignatureMode;
  attachments: DraftFile[];
}

export const SIGNATURE_MODES: SignatureMode[] = [
  "default",
  "user",
  "account",
  "none",
];

/** Seconds to wait before the n-th retry of a failed save; the last one repeats. */
export const BACKOFF_SECONDS = [5, 10, 30, 60];
/** After this many failed saves in a row the composer says so in words, once. */
export const FAILURES_BEFORE_MESSAGE = 3;
/** A save goes out at the latest this many times the idle time after the first change. */
export const MAX_WAIT_FACTOR = 4;
/** Browsers drop a keepalive request over 64 KB; stay below it. */
export const KEEPALIVE_MAX_BYTES = 60_000;

export function emptySnapshot(): DraftSnapshot {
  return {
    content: "",
    quotedContent: "",
    to: [],
    cc: [],
    bcc: [],
    sender: "",
    signatureMode: "default",
    attachments: [],
  };
}

const MEDIA_TAG = /<(img|video|iframe|audio|embed|object)\b/i;

/** True when the html shows text or media. The same rule the server uses for "empty". */
export function htmlHasContent(html: string | null | undefined): boolean {
  if (!html) return false;
  if (MEDIA_TAG.test(html)) return true;
  const text = html
    .replace(/<[^>]*>/g, " ")
    .replace(/&nbsp;|&#160;|&#xa0;/gi, " ")
    .replace(/\u00a0/g, " ")
    .trim();
  return text.length > 0;
}

/** Nothing worth saving: no visible text, no media, no attachment. Recipients and the quote do not count (pre-filled). */
export function snapshotIsEmpty(snapshot: DraftSnapshot): boolean {
  return !htmlHasContent(snapshot.content) && !snapshot.attachments.length;
}

/** Equal fingerprints mean "nothing to save". An empty editor document (`<p></p>`) equals no document. */
export function fingerprint(snapshot: DraftSnapshot): string {
  return JSON.stringify([
    htmlHasContent(snapshot.content) ? snapshot.content : "",
    htmlHasContent(snapshot.quotedContent) ? snapshot.quotedContent : "",
    snapshot.to,
    snapshot.cc,
    snapshot.bcc,
    snapshot.sender || "",
    snapshot.signatureMode,
    snapshot.attachments.map((file) => file.name),
  ]);
}

export interface DraftReference {
  doctype: string;
  name: string;
}

/** The `payload` of `save_draft`. Keys the composer does not own (subject, thread, template) are left out, so the server keeps them. */
export function toPayload(
  snapshot: DraftSnapshot,
  reference: DraftReference,
  source: string
): Record<string, unknown> {
  return {
    reference_doctype: reference.doctype,
    reference_name: reference.name,
    sender: snapshot.sender || "",
    recipients: snapshot.to.join(", "),
    cc: snapshot.cc.join(", "),
    bcc: snapshot.bcc.join(", "),
    content: snapshot.content || "",
    quoted_content: snapshot.quotedContent || "",
    signature_mode: snapshot.signatureMode,
    attachments: snapshot.attachments.map((file) => ({ file: file.name })),
    last_edit_source: source,
  };
}

export function splitAddresses(value: string | null | undefined): string[] {
  return (value || "")
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean);
}

export interface ServerDraft {
  name: string;
  modified: string;
  content?: string | null;
  quoted_content?: string | null;
  recipients?: string | null;
  cc?: string | null;
  bcc?: string | null;
  sender?: string | null;
  signature_mode?: string | null;
  attachments?: {
    file: string;
    file_name?: string;
    file_url?: string;
    is_private?: number;
    exists?: boolean;
  }[];
}

export interface ResumedDraft {
  snapshot: DraftSnapshot;
  /** Attachments of the draft that no longer exist: dropped, the person is told. */
  droppedAttachments: number;
}

/** Read a draft from `get_draft`. Each piece is checked on its own; the text is always kept. */
export function fromServerDraft(draft: ServerDraft): ResumedDraft {
  const files = draft.attachments || [];
  const kept = files.filter((file) => file.exists !== false && file.file);
  const mode = SIGNATURE_MODES.includes(draft.signature_mode as SignatureMode)
    ? (draft.signature_mode as SignatureMode)
    : "default";
  return {
    snapshot: {
      content: draft.content || "",
      quotedContent: draft.quoted_content || "",
      to: splitAddresses(draft.recipients),
      cc: splitAddresses(draft.cc),
      bcc: splitAddresses(draft.bcc),
      sender: draft.sender || "",
      signatureMode: mode,
      attachments: kept.map((file) => ({
        name: file.file,
        file_name: file.file_name || file.file,
        file_url: file.file_url || "",
        is_private: file.is_private,
      })),
    },
    droppedAttachments: files.length - kept.length,
  };
}

/** Whole days from `now` to the deletion day (`expires_on`, an ISO date). Negative once it has passed. */
export function daysUntil(isoDate: string, now: Date): number {
  const [year, month, day] = isoDate.slice(0, 10).split("-").map(Number);
  const target = Date.UTC(year, month - 1, day);
  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((target - today) / 86_400_000);
}

// ---- the local copy ----------------------------------------------------------

export interface LocalRecord {
  v: 1;
  snapshot: DraftSnapshot;
  /** The server draft this text belongs to, if one was saved. */
  draftName: string | null;
  /** `modified` of that draft when it was last in step with this copy. */
  baseModified: string | null;
  /** Changes the server has not seen yet. */
  dirty: boolean;
  localAt: number;
}

export function localKey(user: string, ticket: string): string {
  return `email-draft-local:${user}:${ticket}`;
}

function textList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

/** The stored local copy, or null when it is missing or unreadable. Never throws. */
export function parseLocalRecord(raw: string | null): LocalRecord | null {
  if (!raw) return null;
  try {
    const data = JSON.parse(raw);
    if (!data || data.v !== 1 || typeof data.snapshot !== "object") return null;
    const s = data.snapshot;
    return {
      v: 1,
      snapshot: {
        content: typeof s.content === "string" ? s.content : "",
        quotedContent:
          typeof s.quotedContent === "string" ? s.quotedContent : "",
        to: textList(s.to),
        cc: textList(s.cc),
        bcc: textList(s.bcc),
        sender: typeof s.sender === "string" ? s.sender : "",
        signatureMode: SIGNATURE_MODES.includes(s.signatureMode)
          ? s.signatureMode
          : "default",
        attachments: Array.isArray(s.attachments)
          ? s.attachments.filter(
              (file: any) => file && typeof file.name === "string"
            )
          : [],
      },
      draftName: typeof data.draftName === "string" ? data.draftName : null,
      baseModified:
        typeof data.baseModified === "string" ? data.baseModified : null,
      dirty: Boolean(data.dirty),
      localAt: typeof data.localAt === "number" ? data.localAt : 0,
    };
  } catch {
    return null;
  }
}

/** The text-only copy older versions kept in two keys, in the shape of the new one. */
export function legacyLocalRecord(
  content: string | null,
  quotedContent: string | null
): LocalRecord | null {
  if (!htmlHasContent(content) && !htmlHasContent(quotedContent)) return null;
  return {
    v: 1,
    snapshot: {
      ...emptySnapshot(),
      content: content || "",
      quotedContent: quotedContent || "",
    },
    draftName: null,
    baseModified: null,
    dirty: false,
    localAt: 0,
  };
}

// ---- failures ------------------------------------------------------------------

export type SaveErrorKind =
  | "offline" // no connection
  | "rate" // too many saves in a minute
  | "server" // the server failed; trying again may help
  | "session" // not logged in any more
  | "permission" // not allowed to save a draft here
  | "invalid" // refused: too large, limit reached, feature off, ...
  | "gone"; // the draft of an update is no longer there

export interface SaveFailureInfo {
  status?: number;
  excType?: string;
  offline?: boolean;
}

/** Which kind of failure it is, and whether a later try can succeed without the person doing anything. */
export function classifySaveFailure(
  info: SaveFailureInfo,
  isUpdate: boolean
): { kind: SaveErrorKind; retryable: boolean } {
  if (info.offline) return { kind: "offline", retryable: true };
  if (info.status === 429 || info.excType === "RateLimitExceededError")
    return { kind: "rate", retryable: true };
  if (info.status === 401 || (info.status === 403 && !info.excType))
    return { kind: "session", retryable: false };
  if (info.excType === "PermissionError" || info.status === 403) {
    // the server answers "not permitted" for a missing, a foreign and a no-longer-usable draft alike
    return isUpdate
      ? { kind: "gone", retryable: false }
      : { kind: "permission", retryable: false };
  }
  if (
    info.excType === "ValidationError" ||
    info.excType === "DoesNotExistError" ||
    info.status === 404 ||
    info.status === 417
  )
    return { kind: "invalid", retryable: false };
  return { kind: "server", retryable: true };
}

/** What a failed call carries. `reason` is the server's own (already translated) sentence, when it gave one. */
export class DraftApiError extends Error {
  kind: SaveErrorKind;
  retryable: boolean;
  reason: string;

  constructor(kind: SaveErrorKind, retryable: boolean, reason = "") {
    super(reason || kind);
    this.name = "DraftApiError";
    this.kind = kind;
    this.retryable = retryable;
    this.reason = reason;
  }
}

// ---- the save controller -------------------------------------------------------

export type DraftStatus =
  | "idle" // nothing to save
  | "dirty" // changes waiting for the next save
  | "saving"
  | "saved"
  | "error" // the last save failed; the local copy keeps the text
  | "conflict" // another tab or device saved in between
  | "gone"; // the draft was removed (e.g. sent elsewhere) while this tab edited it

export interface DraftSyncState {
  status: DraftStatus;
  /** The server draft this composer is writing to, null until the first save. */
  name: string | null;
  /** `modified` of that draft, sent back as `expected_modified`. */
  modified: string | null;
  /** Wall clock of the last successful save in this session (ms). */
  savedAt: number | null;
  error: { kind: SaveErrorKind; reason: string; retryable: boolean } | null;
  failures: number;
  /** Three failures in a row: the composer says so in words (once per run of failures). */
  persistentFailure: boolean;
  conflict: { serverModified: string; serverEditSource: string | null } | null;
  /** `warnings` of the last save (e.g. an attachment that is gone). */
  warnings: string[];
}

export interface SaveRequest {
  payload: Record<string, unknown>;
  name: string | null;
  expectedModified: string | null;
  savedBy: "Manual" | "Auto";
  keepalive: boolean;
}

export type SaveOutcome =
  | { status: "saved"; name: string; modified: string; warnings: string[] }
  | { status: "empty" }
  | {
      status: "conflict";
      name: string;
      serverModified: string;
      serverEditSource: string | null;
    };

export interface DraftTransport {
  /** Rejects with a `DraftApiError` (anything else counts as a server failure). */
  save(request: SaveRequest): Promise<SaveOutcome>;
}

export interface Clock {
  now(): number;
  setTimeout(callback: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
}

export const realClock: Clock = {
  now: () => Date.now(),
  setTimeout: (callback, ms) => setTimeout(callback, ms),
  clearTimeout: (handle) => clearTimeout(handle as any),
};

export interface ControllerOptions {
  transport: DraftTransport;
  reference: DraftReference;
  /** Id of this browser tab: names the other editor in a conflict. */
  source: string;
  autosave: () => { enabled: boolean; seconds: number };
  clock?: Clock;
  onState?: (state: DraftSyncState) => void;
  onPersistentFailure?: (error: DraftApiError) => void;
}

/** What a `save` call came to. */
export type SaveResult =
  | "saved"
  | "nothing" // nothing to save (empty, or already saved)
  | "failed"
  | "conflict"
  | "gone"
  | "suspended";

function initialState(): DraftSyncState {
  return {
    status: "idle",
    name: null,
    modified: null,
    savedAt: null,
    error: null,
    failures: 0,
    persistentFailure: false,
    conflict: null,
    warnings: [],
  };
}

/**
 * Decides when the composer's text goes to the server.
 *
 * Typing never waits for it: `update()` only schedules. One request is in flight
 * at a time and changes made meanwhile are saved by one follow-up (coalesced).
 * A failure backs off 5-10-30-60 s; a conflict or a vanished draft stops the
 * automatic saves until the person chooses. The composer's own text is never
 * touched here.
 */
export class DraftSyncController {
  state: DraftSyncState = initialState();

  private readonly options: ControllerOptions;
  private readonly clock: Clock;
  private current: DraftSnapshot | null = null;
  private savedFingerprint: string | null = null;
  private inFlight: Promise<SaveResult> | null = null;
  private idleTimer: unknown = null;
  private maxTimer: unknown = null;
  private retryTimer: unknown = null;
  private suspended = false;
  private disposed = false;
  /** Bumped by attach() and detach(): a save that finishes under an older number belongs to a letter the box no longer shows. */
  private generation = 0;

  constructor(options: ControllerOptions) {
    this.options = options;
    this.clock = options.clock ?? realClock;
  }

  /** The composer changed. Cheap: compares, schedules, returns. */
  update(snapshot: DraftSnapshot): void {
    this.current = snapshot;
    if (this.suspended || this.disposed) return;
    const print = fingerprint(snapshot);
    const { status, name } = this.state;

    if (print === this.savedFingerprint) {
      if (status === "dirty") this.patch({ status: name ? "saved" : "idle" });
      return;
    }
    // nothing worth a draft yet: do not create one from a blank box
    if (!name && snapshotIsEmpty(snapshot)) {
      if (status === "dirty") this.patch({ status: "idle" });
      return;
    }
    if (status === "conflict" || status === "gone") return;
    if (status === "idle" || status === "saved")
      this.patch({ status: "dirty" });
    this.schedule();
  }

  /** Save now (button, Ctrl+S, before another draft is opened). Resolves when the save is over. */
  async save(
    savedBy: "Manual" | "Auto" = "Manual",
    keepalive = false
  ): Promise<SaveResult> {
    if (this.disposed) return "nothing";
    this.clearTimers();
    while (this.inFlight) await this.inFlight;
    if (this.suspended) return "suspended";
    const run = this.run(savedBy, keepalive);
    this.inFlight = run;
    try {
      return await run;
    } finally {
      if (this.inFlight === run) this.inFlight = null;
      this.afterRun();
    }
  }

  /**
   * Resolves when no request is in flight. A send or discard calls this first so the
   * draft name of a create that is still on its way is known (otherwise the draft of a
   * sent letter would stay behind and could be sent twice).
   */
  async settle(): Promise<void> {
    while (this.inFlight) await this.inFlight.catch(() => undefined);
  }

  /** The tab is being hidden or left: one last save, best effort, never throws. */
  async flushOnLeave(): Promise<void> {
    if (this.disposed || this.suspended || this.inFlight) return;
    if (!this.hasUnsavedChanges()) return;
    await this.save("Auto", true).catch(() => undefined);
  }

  hasUnsavedChanges(): boolean {
    if (!this.current) return false;
    if (!this.state.name && snapshotIsEmpty(this.current)) return false;
    return fingerprint(this.current) !== this.savedFingerprint;
  }

  /** The composer now shows the server draft `name` (opened from the list, or restored from the local copy). */
  attach(
    name: string,
    modified: string,
    snapshot: DraftSnapshot,
    inStepWithServer: boolean
  ): void {
    this.clearTimers();
    this.generation += 1;
    this.current = snapshot;
    this.savedFingerprint = inStepWithServer ? fingerprint(snapshot) : null;
    this.state = {
      ...initialState(),
      name,
      modified,
      status: inStepWithServer ? "saved" : "dirty",
    };
    this.emit();
    if (!inStepWithServer && !this.suspended) this.schedule();
  }

  /** The composer no longer belongs to a server draft (new letter, copy, after a discard). */
  detach(): void {
    this.clearTimers();
    this.generation += 1;
    this.savedFingerprint = null;
    this.state = initialState();
    this.emit();
  }

  /** Conflict or vanished draft: write the text as a new draft. */
  async saveAsCopy(): Promise<SaveResult> {
    this.detach();
    return this.save("Manual");
  }

  /** During a send: the text is on its way out, so an empty box must not overwrite the draft. */
  suspend(): void {
    this.suspended = true;
    this.clearTimers();
  }

  resume(): void {
    this.suspended = false;
    if (this.current) this.update(this.current);
  }

  dispose(): void {
    this.disposed = true;
    this.clearTimers();
  }

  // ---- internals ----

  private async run(
    savedBy: "Manual" | "Auto",
    keepalive: boolean
  ): Promise<SaveResult> {
    const snapshot = this.current;
    if (!snapshot) return "nothing";
    const print = fingerprint(snapshot);
    const { name, modified, status } = this.state;
    if (name && print === this.savedFingerprint) {
      if (status === "dirty") this.patch({ status: "saved" });
      return "nothing";
    }
    if (!name && snapshotIsEmpty(snapshot)) {
      if (status === "dirty") this.patch({ status: "idle" });
      return "nothing";
    }
    if (status === "conflict") return "conflict";
    if (status === "gone") return "gone";

    this.patch({ status: "saving" });
    const generation = this.generation;
    let outcome: SaveOutcome;
    try {
      outcome = await this.options.transport.save({
        payload: toPayload(
          snapshot,
          this.options.reference,
          this.options.source
        ),
        name,
        expectedModified: modified,
        savedBy,
        keepalive,
      });
    } catch (error) {
      if (generation !== this.generation) return "nothing";
      return this.failed(error, Boolean(name));
    }

    // The box was detached or attached to another draft while the request ran: the answer is about
    // the old letter (its server draft stays, it is the person's text) and must not touch the new state.
    if (generation !== this.generation) return "nothing";

    if (outcome.status === "conflict") {
      this.patch({
        status: "conflict",
        conflict: {
          serverModified: outcome.serverModified,
          serverEditSource: outcome.serverEditSource,
        },
      });
      return "conflict";
    }
    if (outcome.status === "empty") {
      this.patch({ status: "idle" });
      return "nothing";
    }
    this.savedFingerprint = print;
    this.patch({
      status: "saved",
      name: outcome.name,
      modified: outcome.modified,
      savedAt: this.clock.now(),
      error: null,
      failures: 0,
      persistentFailure: false,
      conflict: null,
      warnings: outcome.warnings || [],
    });
    return "saved";
  }

  private failed(error: unknown, isUpdate: boolean): SaveResult {
    const known = error instanceof DraftApiError ? error : null;
    const kind = known?.kind ?? "server";
    if (kind === "gone" && isUpdate) {
      this.patch({ status: "gone" });
      return "gone";
    }
    const retryable = known?.retryable ?? true;
    const failures = this.state.failures + 1;
    const reason = known?.reason ?? "";
    this.patch({
      status: "error",
      error: { kind, reason, retryable },
      failures,
    });
    if (failures >= FAILURES_BEFORE_MESSAGE && !this.state.persistentFailure) {
      this.patch({ persistentFailure: true });
      this.options.onPersistentFailure?.(
        known ?? new DraftApiError("server", true)
      );
    }
    if (retryable && this.options.autosave().enabled) {
      const wait =
        BACKOFF_SECONDS[Math.min(failures - 1, BACKOFF_SECONDS.length - 1)];
      this.retryTimer = this.clock.setTimeout(() => {
        this.retryTimer = null;
        void this.save("Auto");
      }, wait * 1000);
    }
    return "failed";
  }

  /** Changes made while a request was in flight get their own follow-up. */
  private afterRun(): void {
    if (this.disposed || this.suspended || !this.current) return;
    const { status } = this.state;
    if (status === "error" || status === "conflict" || status === "gone")
      return;
    if (this.hasUnsavedChanges()) {
      if (status === "saved" || status === "idle")
        this.patch({ status: "dirty" });
      this.schedule();
    }
  }

  private schedule(): void {
    const { enabled, seconds } = this.options.autosave();
    if (!enabled || this.retryTimer || this.inFlight) return;
    const wait = Math.max(1, seconds) * 1000;
    if (this.idleTimer) this.clock.clearTimeout(this.idleTimer);
    this.idleTimer = this.clock.setTimeout(() => {
      this.idleTimer = null;
      void this.save("Auto");
    }, wait);
    if (!this.maxTimer) {
      this.maxTimer = this.clock.setTimeout(() => {
        this.maxTimer = null;
        void this.save("Auto");
      }, wait * MAX_WAIT_FACTOR);
    }
  }

  private clearTimers(): void {
    for (const key of ["idleTimer", "maxTimer", "retryTimer"] as const) {
      if (this[key]) this.clock.clearTimeout(this[key]);
      this[key] = null;
    }
  }

  private patch(change: Partial<DraftSyncState>): void {
    this.state = { ...this.state, ...change };
    this.emit();
  }

  private emit(): void {
    this.options.onState?.(this.state);
  }
}
