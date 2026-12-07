"""Server-side email drafts of the agent composer (contract: `docs/piszkozatok/email-draft-contract.md`).

A draft is one half-written email on one ticket, private to its owner. The API is the same as in the CRM fork.
The send path (`reply_via_agent`) is not touched: the composer sends first and deletes the draft afterwards.
Files are never touched by any call here.
"""

import json
import time
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from helpdesk.helpdesk.doctype.hd_email_draft.hd_email_draft import (
    DRAFT,
    MAX_CONTENT_BYTES,
    REFERENCE_DOCTYPE,
    SAVED_BY,
    draft_is_empty,
    draft_settings,
    snippet_of,
    ticket_usable,
)
from helpdesk.utils import agent_only

SAVES_PER_MINUTE = 120
MY_DRAFTS_SCAN_LIMIT = 1000
HEAD_CHARS = 50_000  # enough to find the first visible text; the list never needs a whole 2 MB body

PAYLOAD_KEYS = frozenset(
    {
        "reference_doctype",
        "reference_name",
        "subject",
        "subject_mode",
        "in_reply_to",
        "sender",
        "recipients",
        "cc",
        "bcc",
        "content",
        "quoted_content",
        "signature_mode",
        "email_template",
        "attachments",
        "last_edit_source",
    }
)
PAYLOAD_SCALARS = PAYLOAD_KEYS - {"attachments"}


@frappe.whitelist()
@agent_only
def list_drafts(
    reference_doctype: str, reference_name: str, include_related: bool = True
) -> list[dict]:
    """The user's own drafts of a ticket, newest first, empty ones hidden. Helpdesk has no related record, so
    `include_related` has no effect (the CRM fork also lists the drafts of a Deal's Lead)."""
    require_usable_ticket(reference_doctype, reference_name)
    if not draft_settings().enable_email_drafts:
        return []
    rows = fetch_own_rows(
        "reference_doctype = %(dt)s and reference_name = %(name)s",
        {"dt": reference_doctype, "name": reference_name},
    )
    return [list_item(row) for row in rows if not row.is_empty]


@frappe.whitelist()
@agent_only
def get_draft(name: str) -> dict:
    """The whole draft, with `warnings` for pieces that no longer resolve. The text is always returned."""
    doc = load_own_draft(name, "read")
    warnings = []
    attachments = []
    for row in doc.attachments:
        exists = bool(row.file and frappe.db.exists("File", row.file))
        if not exists:
            warnings.append("attachment_missing")
        attachments.append(
            {
                "file": row.file,
                "file_name": row.file_name,
                "file_url": row.file_url,
                "is_private": row.is_private,
                "exists": exists,
            }
        )
    if doc.in_reply_to and not frappe.db.exists("Communication", doc.in_reply_to):
        warnings.append("in_reply_to_missing")
    if doc.email_template and not frappe.db.exists(
        "Email Template", doc.email_template
    ):
        warnings.append("email_template_missing")
    result = {key: doc.get(key) for key in sorted(PAYLOAD_SCALARS)}
    result.update(
        name=doc.name,
        owner=doc.owner,
        saved_by=doc.saved_by,
        creation=str(doc.creation),
        modified=str(doc.modified),
        attachments=attachments,
        warnings=sorted(set(warnings)),
    )
    result.update(expiry_of(doc.modified, doc.retention_reset_on, doc.expiry_warned_on))
    return result


@frappe.whitelist()
@agent_only
def save_draft(
    payload: dict,
    name: str | None = None,
    expected_modified: str | None = None,
    saved_by: str = "Manual",
) -> dict:
    """Create (no `name`) or update a draft.

    `status`: `saved` (with `name`, `modified`, `warnings`), `empty` (a new draft without content: nothing stored) or
    `conflict` (another tab or device saved in between: nothing is overwritten). An update must say which version it
    started from (`expected_modified`), so nothing is overwritten silently."""
    if isinstance(payload, str):
        payload = json.loads(payload)
    values = checked_payload(payload)
    if saved_by not in SAVED_BY:
        frappe.throw(
            _("Unknown save kind {0}.").format(saved_by), frappe.ValidationError
        )
    if not draft_settings().enable_email_drafts:
        frappe.throw(
            _("Email drafts are switched off in the Helpdesk settings."),
            frappe.ValidationError,
        )
    check_rate_limit()

    if not name:
        return create_draft(values, saved_by)
    return update_draft(name, values, expected_modified, saved_by)


@frappe.whitelist()
@agent_only
def delete_draft(name: str) -> dict:
    """Idempotent: a draft that is already gone counts as deleted. Used after a successful send and for the delete icon."""
    return {"deleted": delete_drafts_by_name([name])}


@frappe.whitelist()
@agent_only
def delete_drafts(names: list[str]) -> dict:
    return {"deleted": delete_drafts_by_name(names)}


@frappe.whitelist()
@agent_only
def keep_draft(name: str) -> dict:
    """ "Keep" on a draft that is about to expire: the expiry clock starts again (`modified` stays, so no editor sees a conflict)."""
    doc = load_own_draft(name, "write")
    doc.db_set(
        {"retention_reset_on": now_datetime(), "expiry_warned_on": None},
        update_modified=False,
    )
    doc.reload()
    return {
        "name": doc.name,
        "expires_on": expiry_of(doc.modified, doc.retention_reset_on, None)[
            "expires_on"
        ],
    }


@frappe.whitelist()
@agent_only
def my_drafts(limit: int = 50, start: int = 0) -> dict:
    """ "My drafts" page: own drafts on every ticket the user may still email on, newest first."""
    if not draft_settings().enable_email_drafts:
        return {"items": [], "total": 0}
    usable: dict[str, bool] = {}
    items = []
    for row in fetch_own_rows("1 = 1", {}, limit=MY_DRAFTS_SCAN_LIMIT):
        if row.is_empty:
            continue
        if row.reference_name not in usable:
            usable[row.reference_name] = ticket_usable(row.reference_name)
        if not usable[row.reference_name]:
            continue
        item = list_item(row)
        item["title"] = frappe.db.get_value(
            REFERENCE_DOCTYPE, row.reference_name, "subject"
        )
        items.append(item)
    return {"items": items[start : start + limit], "total": len(items)}


@frappe.whitelist()
def preview_cleanup() -> dict:
    """Dry run of the retention job for a System Manager: what the next run would warn about and delete. Writes nothing."""
    frappe.only_for("System Manager")
    from helpdesk.extends.email_draft import plan_cleanup

    return plan_cleanup()


# ---- create / update -------------------------------------------------------------------------------------------


def create_draft(values: dict, saved_by: str) -> dict:
    reference = values.get("reference_doctype"), values.get("reference_name")
    require_usable_ticket(*reference)
    if draft_is_empty(values.get("content"), len(values.get("attachments") or [])):
        return {"status": "empty"}
    doc = frappe.new_doc(DRAFT)
    apply_values(doc, values, saved_by)
    doc.insert()
    return saved_result(doc)


def update_draft(
    name: str, values: dict, expected_modified: str | None, saved_by: str
) -> dict:
    if not expected_modified:
        frappe.throw(
            _(
                "Say which version of the draft you edited (expected_modified); a draft is never overwritten silently."
            ),
            frappe.ValidationError,
        )
    doc = load_own_draft(name, "write", for_update=True)
    if get_datetime(doc.modified) != get_datetime(expected_modified):
        return conflict_result(doc)
    new_reference = values.get("reference_name")
    if new_reference and new_reference != doc.reference_name:
        require_usable_ticket(
            values.get("reference_doctype") or doc.reference_doctype, new_reference
        )
    apply_values(doc, values, saved_by)
    try:
        doc.save()
    except frappe.TimestampMismatchError:
        return conflict_result(frappe.get_doc(DRAFT, name))
    return saved_result(doc)


def apply_values(doc, values: dict, saved_by: str) -> None:
    for key in PAYLOAD_SCALARS & values.keys():
        doc.set(key, values[key])
    if "attachments" in values:
        doc.set(
            "attachments",
            [{"file": row.get("file")} for row in values["attachments"]],
        )
    doc.saved_by = saved_by


def saved_result(doc) -> dict:
    warnings = ["attachment_missing"] if doc.flags.dropped_attachments else []
    return {
        "status": "saved",
        "name": doc.name,
        "modified": str(doc.modified),
        "warnings": warnings,
    }


def conflict_result(doc) -> dict:
    return {
        "status": "conflict",
        "name": doc.name,
        "server_modified": str(doc.modified),
        "server_edit_source": doc.last_edit_source,
    }


def checked_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        frappe.throw(_("The draft must be an object."), frappe.ValidationError)
    unknown = sorted(set(payload) - PAYLOAD_KEYS)
    if unknown:
        frappe.throw(
            _("Unknown draft fields: {0}").format(", ".join(unknown)),
            frappe.ValidationError,
        )
    attachments = payload.get("attachments")
    if attachments is not None and (
        not isinstance(attachments, list)
        or any(not isinstance(row, dict) for row in attachments)
    ):
        frappe.throw(
            _("The attachments of a draft must be a list of files."),
            frappe.ValidationError,
        )
    for key in PAYLOAD_SCALARS & payload.keys():
        if payload[key] is not None and not isinstance(payload[key], str):
            frappe.throw(
                _("The field {0} of a draft must be text.").format(key),
                frappe.ValidationError,
            )
    # a body far over the limit is refused before the HTML parser has to read it
    if len((payload.get("content") or "").encode()) > MAX_CONTENT_BYTES * 2:
        frappe.throw(
            _("The draft is too large ({0} MB at most).").format(
                MAX_CONTENT_BYTES // 1_000_000
            ),
            frappe.ValidationError,
        )
    return payload


# ---- access and helpers ------------------------------------------------------------------------------------------


def require_usable_ticket(reference_doctype: str | None, reference_name: str | None):
    """One answer for "no such ticket" and "not yours": the caller learns nothing about tickets it cannot use."""
    if reference_doctype != REFERENCE_DOCTYPE or not ticket_usable(reference_name):
        frappe.throw(_("Not permitted"), frappe.PermissionError)


def load_own_draft(name: str, ptype: str, for_update: bool = False):
    """The draft when it is the user's and the ticket is still usable; else PermissionError, the same for "missing"."""
    try:
        doc = frappe.get_doc(DRAFT, name, for_update=for_update)
    except frappe.DoesNotExistError:
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    if doc.owner != frappe.session.user:
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    doc.check_permission(ptype)
    return doc


def delete_drafts_by_name(names: list[str]) -> int:
    deleted = 0
    for name in names:
        owner = frappe.db.get_value(DRAFT, name, "owner")
        if owner is None:
            continue
        if owner != frappe.session.user and "System Manager" not in frappe.get_roles():
            frappe.throw(_("Not permitted"), frappe.PermissionError)
        # permanently: the person asked for it, and a sent text is in the Communication anyway. (The retention job
        # keeps the Deleted Document copy instead.)
        frappe.delete_doc(DRAFT, name, delete_permanently=True)
        deleted += 1
    return deleted


def check_rate_limit() -> None:
    key = frappe.cache.make_key(
        f"hd_email_draft_saves:{frappe.session.user}:{int(time.time() // 60)}"
    )
    count = frappe.cache.incrby(key, 1)
    if count == 1:
        frappe.cache.expire(key, 120)
    if count > SAVES_PER_MINUTE:
        frappe.throw(
            _(
                "Too many draft saves in a minute. Wait a moment; your text is kept in this browser."
            ),
            frappe.RateLimitExceededError,
        )


def fetch_own_rows(where: str, values: dict, limit: int = 100) -> list[frappe._dict]:
    """Own drafts with a head of the body (for the snippet and the "empty" test) and the attachment count."""
    rows = frappe.db.sql(
        f"""
        select d.name, d.reference_doctype, d.reference_name, d.subject, d.in_reply_to, d.saved_by, d.recipients,
            d.cc, d.bcc, d.creation, d.modified, d.retention_reset_on, d.expiry_warned_on,
            substring(d.content, 1, {HEAD_CHARS}) as content_head,
            (select count(*) from `tabHD Email Draft Attachment` a where a.parent = d.name) as attachment_count
        from `tab{DRAFT}` d
        where d.owner = %(user)s and {where}
        order by d.modified desc
        limit {int(limit)}
        """,
        {"user": frappe.session.user, **values},
        as_dict=True,
    )
    for row in rows:
        row.is_empty = draft_is_empty(row.content_head, row.attachment_count)
    return rows


def list_item(row) -> dict:
    to = [part.strip() for part in (row.recipients or "").split(",") if part.strip()]
    return {
        "name": row.name,
        "reference_doctype": row.reference_doctype,
        "reference_name": row.reference_name,
        "related": False,
        "subject": row.subject,
        "snippet": snippet_of(row.content_head),
        "to_first": to[0] if to else None,
        "to_count": len(to),
        "cc_count": count_addresses(row.cc),
        "bcc_count": count_addresses(row.bcc),
        "attachment_count": row.attachment_count,
        "in_reply_to": row.in_reply_to,
        "saved_by": row.saved_by,
        "creation": str(row.creation),
        "modified": str(row.modified),
        **expiry_of(row.modified, row.retention_reset_on, row.expiry_warned_on),
    }


def count_addresses(value: str | None) -> int:
    return len([part for part in (value or "").split(",") if part.strip()])


def expiry_of(modified, reset_on, warned_on) -> dict:
    """`expires_on` (the day of deletion, null when the retention is 0) and `expiring_soon` (inside the warning window)."""
    settings = draft_settings()
    retention = settings.email_draft_retention_days
    if retention <= 0:
        return {"expires_on": None, "expiring_soon": False}
    basis = max(get_datetime(modified), get_datetime(reset_on or modified))
    expires = basis + timedelta(days=retention)
    warning = settings.email_draft_expiry_warning_days
    return {
        "expires_on": str(expires.date()),
        "expiring_soon": bool(
            warning > 0 and now_datetime() >= expires - timedelta(days=warning)
        ),
    }
