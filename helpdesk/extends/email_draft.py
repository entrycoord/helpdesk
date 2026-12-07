"""Email drafts: ticket lifecycle hooks and the protected retention job.

The job deletes text people wrote, which cannot be brought back by the person. So it follows the shared rule for
irreversible work (plan 1.5, D27): warn first and delete only what was warned about on an earlier day, write the log
first, delete all or nothing, keep Frappe's Deleted Document copy, notify the people named in the settings (never one
message per draft), and never touch a File.
"""

from collections import Counter
from contextlib import contextmanager
from datetime import timedelta

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import (
    enqueue_create_notification,
)
from frappe.translate import get_user_lang
from frappe.utils import escape_html, get_datetime, now_datetime
from frappe.utils.user import get_users_with_role

from helpdesk.helpdesk.doctype.hd_email_draft.hd_email_draft import (
    DRAFT,
    EMPTY_DRAFT_DAYS,
    draft_is_empty,
    draft_settings,
    notify_recipients_of_settings,
)

LOG = "HD Email Draft Cleanup Log"
LOGGER = "helpdesk_email_draft"
SAVEPOINT = "hd_email_draft_cleanup"
DETAIL_LIMIT = 1000  # entries kept in the log's lists; the counts are exact
BATCH = 200
HEAD_CHARS = 50_000
FALLBACK_ROLE = (
    "System Manager"  # told about a failed run when nobody is named in the settings
)


def on_ticket_trash(doc, method: str | None = None):
    """Delete the ticket's drafts first, so a draft never blocks deleting the ticket."""
    for name in frappe.get_all(
        DRAFT,
        filters={"reference_doctype": doc.doctype, "reference_name": doc.name},
        pluck="name",
    ):
        frappe.delete_doc(DRAFT, name, ignore_permissions=True, force=True)


def on_ticket_rename(doc, method=None, old=None, new=None, merge=False):
    """The drafts follow a renamed ticket (the reference is data, not a Link)."""
    if old and new:
        frappe.db.set_value(
            DRAFT,
            {"reference_doctype": doc.doctype, "reference_name": old},
            "reference_name",
            new,
            update_modified=False,
        )


# ---- plan --------------------------------------------------------------------------------------------------------


def plan_cleanup(now=None) -> dict:
    """What a run does now, without writing anything: `to_delete` (expired, or empty for a day), `warned` (entered the
    warning window, or expired without a warning yet), and `kept_by_rule` (expired, warned today: deleted on a later run)."""
    now = get_datetime(now) if now else now_datetime()
    settings = draft_settings()
    plan = {
        "enabled": bool(settings.enable_email_drafts),
        "to_delete": [],
        "warned": [],
        "kept_by_rule": 0,
    }
    if not plan["enabled"]:
        return plan

    retention = settings.email_draft_retention_days
    warning_days = settings.email_draft_expiry_warning_days
    empty_cutoff = now - timedelta(days=EMPTY_DRAFT_DAYS)
    for row in iterate_drafts():
        basis = max(
            get_datetime(row.modified),
            get_datetime(row.retention_reset_on or row.modified),
        )
        item = {
            "name": row.name,
            "owner": row.owner,
            "reference_doctype": row.reference_doctype,
            "reference_name": row.reference_name,
            "modified": str(row.modified),
        }
        if basis <= empty_cutoff and draft_is_empty(
            row.content_head, row.attachment_count
        ):
            plan["to_delete"].append({**item, "reason": "empty"})
            continue
        if retention <= 0:
            continue
        expires = basis + timedelta(days=retention)
        warned = (
            bool(row.expiry_warned_on) and get_datetime(row.expiry_warned_on) >= basis
        )
        if now >= expires:
            if warning_days <= 0 or (
                warned and get_datetime(row.expiry_warned_on).date() < now.date()
            ):
                plan["to_delete"].append({**item, "reason": "expired"})
            elif not warned:
                plan["warned"].append({**item, "expires_on": str(expires.date())})
            else:
                plan["kept_by_rule"] += 1
        elif (
            warning_days > 0
            and now >= expires - timedelta(days=warning_days)
            and not warned
        ):
            plan["warned"].append({**item, "expires_on": str(expires.date())})
    return plan


def iterate_drafts():
    """All drafts in batches, with a head of the body and the attachment count (a body can be 2 MB)."""
    start = 0
    while True:
        rows = frappe.db.sql(
            f"""
            select d.name, d.owner, d.reference_doctype, d.reference_name, d.modified, d.retention_reset_on,
                d.expiry_warned_on, substring(d.content, 1, {HEAD_CHARS}) as content_head,
                (select count(*) from `tabHD Email Draft Attachment` a where a.parent = d.name) as attachment_count
            from `tab{DRAFT}` d
            order by d.creation, d.name
            limit {BATCH} offset {start}
            """,
            as_dict=True,
        )
        yield from rows
        if len(rows) < BATCH:
            return
        start += BATCH


# ---- the daily job -------------------------------------------------------------------------------------------------


def cleanup_expired_drafts() -> None:
    """Daily scheduler job. Does nothing while the feature is off."""
    plan = plan_cleanup()
    if not plan["enabled"] or not (plan["to_delete"] or plan["warned"]):
        return

    log = frappe.get_doc(
        {
            "doctype": LOG,
            "run_on": now_datetime(),
            "status": "Planned",
            "expired_count": sum(
                1 for i in plan["to_delete"] if i["reason"] == "expired"
            ),
            "empty_count": sum(1 for i in plan["to_delete"] if i["reason"] == "empty"),
            "deleted_count": 0,
            "warned_count": len(plan["warned"]),
            "details": frappe.as_json(
                {
                    "to_delete": plan["to_delete"][:DETAIL_LIMIT],
                    "warned": plan["warned"][:DETAIL_LIMIT],
                    "kept_by_rule": plan["kept_by_rule"],
                }
            ),
        }
    ).insert(ignore_permissions=True)
    # the plan is on record before anything is deleted (a test keeps its transaction open instead)
    commit_unless_testing()

    deleted_items: list[dict] = []
    error = None
    frappe.db.savepoint(SAVEPOINT)
    try:
        for item in plan["warned"]:
            frappe.db.set_value(
                DRAFT,
                item["name"],
                "expiry_warned_on",
                now_datetime(),
                update_modified=False,
            )
        deleted_items = delete_planned(plan["to_delete"])
    except Exception:  # noqa: BLE001 - all or nothing: any error rolls the whole run back, and is logged
        # neither the deletions nor the warning marks of this run stay
        frappe.db.rollback(save_point=SAVEPOINT)
        error = frappe.get_traceback(with_context=False)
        frappe.log_error(title=_("Email draft cleanup failed"), message=error)
        deleted_items = []

    deleted = len(deleted_items)
    log.db_set(
        {
            "status": "Failed" if error else "Done",
            "deleted_count": deleted,
            "warned_count": 0 if error else len(plan["warned"]),
            "error": error,
        },
        update_modified=False,
    )
    notified = notify(log, plan, deleted_items, error)
    log.db_set("notified", notified, update_modified=False)
    commit_unless_testing()


def delete_planned(items: list[dict]) -> list[dict]:
    """Delete the planned drafts that did not change since the plan was made (a person may have saved meanwhile).
    Returns the items that were really deleted. Any error propagates: the caller rolls everything back.
    The Deleted Document copy is kept."""
    deleted: list[dict] = []
    for item in items:
        modified = frappe.db.get_value(DRAFT, item["name"], "modified", for_update=True)
        if modified is None or get_datetime(modified) != get_datetime(item["modified"]):
            continue
        frappe.delete_doc(DRAFT, item["name"], ignore_permissions=True, force=True)
        deleted.append(item)
    frappe.logger(LOGGER).info("Deleted %s email drafts", len(deleted))
    return deleted


def commit_unless_testing() -> None:
    if not frappe.flags.in_test:
        frappe.db.commit()  # nosemgrep


# ---- notification --------------------------------------------------------------------------------------------------


@contextmanager
def in_language(lang: str):
    previous = getattr(frappe.local, "lang", "en")
    frappe.local.lang = lang
    try:
        yield
    finally:
        frappe.local.lang = previous


def notify(log, plan: dict, deleted_items: list[dict], error: str | None) -> str:
    """One summary per recipient, in the recipient's language. Returns who was told (for the log); a failure with nobody
    named in the settings goes to the enabled System Managers."""
    roles, users = notify_recipients_of_settings()
    recipients = enabled_users(set(users), roles)
    if error and not recipients:
        recipients = enabled_users(set(), [FALLBACK_ROLE])
    if not recipients:
        frappe.logger(LOGGER).warning("Email draft cleanup: nobody is named to be told")
        return _("Nobody is named in the settings.")

    deleted = len(deleted_items)
    owners = Counter(item["owner"] for item in deleted_items)
    warned_owners = Counter(item["owner"] for item in plan["warned"])
    by_language: dict[str, list[str]] = {}
    for user in recipients:
        by_language.setdefault(get_user_lang(user), []).append(user)
    for lang, group in by_language.items():
        with in_language(lang):
            # the log link only goes to people who may open the log (others would land on "not permitted")
            readers = [u for u in group if frappe.has_permission(LOG, "read", user=u)]
            for users_of_message, with_link in (
                (readers, True),
                ([u for u in group if u not in readers], False),
            ):
                if not users_of_message:
                    continue
                message = {
                    "type": "Alert",
                    "subject": subject_of(error, deleted, len(plan["warned"])),
                    "email_content": body_of(
                        deleted, owners, plan["warned"], warned_owners, error
                    ),
                }
                if with_link:
                    message["document_type"] = LOG
                    message["document_name"] = log.name
                enqueue_create_notification(users_of_message, message)
    return ", ".join(recipients)


def subject_of(error: str | None, deleted: int, warned: int) -> str:
    if error:
        return _("Email draft cleanup failed: nothing was deleted")
    return _("Email draft cleanup: {0} deleted, {1} will expire soon").format(
        deleted, warned
    )


def body_of(
    deleted: int,
    owners: Counter,
    warned: list[dict],
    warned_owners: Counter,
    error: str | None,
) -> str:
    lines = []
    if error:
        lines.append(
            _(
                "The daily cleanup of email drafts failed. Nothing was deleted; the next run tries again. The error is in the Error Log."
            )
        )
    if owners and not error:
        lines.append(_("Deleted drafts per owner:"))
        lines += [
            f"{escape_html(owner)}: {count}" for owner, count in sorted(owners.items())
        ]
    if warned_owners:
        first = min(item["expires_on"] for item in warned)
        lines.append(
            _("Drafts that expire soon (the first on {0}) per owner:").format(
                frappe.utils.formatdate(first)
            )
        )
        lines += [
            f"{escape_html(owner)}: {count}"
            for owner, count in sorted(warned_owners.items())
        ]
    return "<br>".join(lines)


def enabled_users(users: set[str], roles) -> list[str]:
    for role in roles:
        users.update(get_users_with_role(role))
    if not users:
        return []
    return sorted(
        frappe.get_all(
            "User", {"name": ["in", list(users)], "enabled": 1}, pluck="name"
        )
    )
