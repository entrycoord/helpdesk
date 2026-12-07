/**
 * Calls of the draft API (`helpdesk.api.email_draft`).
 *
 * Plain `fetch`, not the resource layer: a draft save runs in the background,
 * so a failure must become a state of the composer and never a toast, and the
 * last save of a closing tab needs `keepalive`. Every failure is a
 * `DraftApiError` (kind + whether a later try can work).
 */
import {
  DraftApiError,
  KEEPALIVE_MAX_BYTES,
  classifySaveFailure,
  type DraftTransport,
  type SaveOutcome,
  type SaveRequest,
  type ServerDraft,
} from "./emailDraftCore";

const API = "/api/method/helpdesk.api.email_draft.";

/** One row of `list_drafts` / `my_drafts` (contract section 3.1). */
export interface DraftListItem {
  name: string;
  reference_doctype: string;
  reference_name: string;
  related: boolean;
  subject: string | null;
  snippet: string;
  to_first: string | null;
  to_count: number;
  cc_count: number;
  bcc_count: number;
  attachment_count: number;
  in_reply_to: string | null;
  saved_by: "Manual" | "Auto";
  creation: string;
  modified: string;
  expires_on: string | null;
  expiring_soon: boolean;
  /** `my_drafts` only: the ticket subject. */
  title?: string | null;
}

/** The sentence Frappe put in the response, without markup. */
function serverSentence(body: any): string {
  try {
    const raw = body?._server_messages;
    if (raw) {
      const list = JSON.parse(raw) as string[];
      const first = JSON.parse(list[0]);
      return String(first.message || "")
        .replace(/<[^>]*>/g, " ")
        .replace(/\s+/g, " ")
        .trim();
    }
  } catch {
    // fall through to the plain text
  }
  return String(body?._error_message || "").trim();
}

async function post<T>(
  method: string,
  args: Record<string, unknown>,
  { keepalive = false, isUpdate = false } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": "application/json; charset=utf-8",
    "X-Frappe-Site-Name": window.location.hostname,
  };
  const token = (window as any).csrf_token;
  if (token && token !== "{{ csrf_token }}") {
    headers["X-Frappe-CSRF-Token"] = token;
  }
  const body = JSON.stringify(args);
  let response: Response;
  try {
    response = await fetch(API + method, {
      method: "POST",
      headers,
      body,
      credentials: "same-origin",
      keepalive: keepalive && body.length < KEEPALIVE_MAX_BYTES,
    });
  } catch {
    throw new DraftApiError("offline", true);
  }
  let data: any = {};
  try {
    data = await response.json();
  } catch {
    // an error page, not JSON: classified by status below
  }
  if (!response.ok) {
    const { kind, retryable } = classifySaveFailure(
      { status: response.status, excType: data?.exc_type },
      isUpdate
    );
    throw new DraftApiError(kind, retryable, serverSentence(data));
  }
  return data.message as T;
}

export const draftTransport: DraftTransport = {
  async save(request: SaveRequest): Promise<SaveOutcome> {
    const result = await post<any>(
      "save_draft",
      {
        payload: request.payload,
        name: request.name,
        expected_modified: request.expectedModified,
        saved_by: request.savedBy,
      },
      { keepalive: request.keepalive, isUpdate: Boolean(request.name) }
    );
    if (result?.status === "conflict") {
      return {
        status: "conflict",
        name: result.name,
        serverModified: result.server_modified,
        serverEditSource: result.server_edit_source ?? null,
      };
    }
    if (result?.status === "empty") return { status: "empty" };
    return {
      status: "saved",
      name: result.name,
      modified: result.modified,
      warnings: result.warnings || [],
    };
  },
};

export function listDrafts(ticket: string): Promise<DraftListItem[]> {
  return post("list_drafts", {
    reference_doctype: "HD Ticket",
    reference_name: ticket,
  });
}

export function getDraft(name: string): Promise<ServerDraft> {
  return post("get_draft", { name });
}

export function deleteDraft(name: string): Promise<{ deleted: number }> {
  return post("delete_draft", { name });
}

export function keepDraft(
  name: string
): Promise<{ expires_on: string | null }> {
  return post("keep_draft", { name });
}

export function myDrafts(
  limit: number,
  start: number
): Promise<{ items: DraftListItem[]; total: number }> {
  return post("my_drafts", { limit, start });
}
