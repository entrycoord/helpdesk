import frappe
from frappe import _
from frappe.desk.form import activity, load
from frappe.utils.user import is_website_user

from helpdesk.ticket_fields import TicketFields
from helpdesk.utils import is_agent

# A customer's timeline is the conversation: no field history, assignees or logs.
CUSTOMER_ACTIVITY_TYPES = ("email", "comment")
# Who else an email went to; a customer never sees it, so the response must not carry it.
RECIPIENT_FIELDS = ("to", "cc", "bcc")


@frappe.whitelist()
def get_activity_timeline(
    doctype: str,
    name: str | int,
    visible_types: list[str | dict[str, list[str]]] | str | None = None,
) -> dict:
    """Desk's activity timeline for a document.
    On HD Ticket, non-agents get emails and comments only, without to, cc and bcc."""
    result = activity.get_activity_timeline(doctype, name, visible_types)
    return as_seen_by_customer(doctype, result)


@frappe.whitelist()
def get_more_email_activities(doctype: str, name: str | int, start: int) -> dict:
    """Desk's email activities from `start`.
    On HD Ticket, non-agents get them without to, cc and bcc."""
    result = activity.get_more_email_activities(doctype, name, start)
    return as_seen_by_customer(doctype, result)


@frappe.whitelist()
def get_more_milestone_activities(doctype: str, name: str | int, start: int) -> dict:
    """Desk's older field milestones, refused on HD Ticket to non-agents."""
    deny_ticket_form_to_customers(doctype)
    return activity.get_more_milestone_activities(doctype, name, start)


def as_seen_by_customer(doctype: str, result: dict) -> dict:
    if doctype != "HD Ticket" or is_agent():
        return result
    rows = [row for row in result["activities"] if row["type"] in CUSTOMER_ACTIVITY_TYPES]
    for row in rows:
        if row["type"] == "email":
            for field in RECIPIENT_FIELDS:
                row["data"].pop(field, None)
    result["activities"] = rows
    if "has_more_milestones" in result:
        result["has_more_milestones"] = False
    return result


# The desk form loaders send docinfo (recipients, assignments, versions); customers have no desk form.
@frappe.whitelist()
def getdoc(doctype: str, name: str | int):
    """Desk's getdoc (document plus docinfo), refused on HD Ticket to non-agents."""
    deny_ticket_form_to_customers(doctype)
    return load.getdoc(doctype, name)


@frappe.whitelist()
def getdoctype(doctype: str, with_parent: int | bool = False):
    """Desk's getdoctype: a doctype's meta, with its linked doctypes and scripts.
    Portal users asking for HD Ticket get only its own meta, with the fields meant for them."""
    if doctype != "HD Ticket" or not is_website_user():
        return load.getdoctype(doctype, with_parent)
    meta = frappe.get_meta(doctype).as_dict(no_nulls=True)
    # the portal's columns, quick filters and sort are built from these rows, labels as they come
    offered = TicketFields().customer_list_fields
    meta["fields"] = [field for field in meta["fields"] if field.get("fieldname") in offered]
    for field in meta["fields"]:
        if field.get("label"):
            field["label"] = _(field["label"])
    frappe.response.docs.append(meta)


@frappe.whitelist()
def get_docinfo(
    doc: str | dict | None = None,
    doctype: str | None = None,
    name: str | int | None = None,
):
    """Desk's docinfo for a document: versions, assignments, emails and more.
    Refused on HD Ticket to non-agents."""
    # core reads `doc` when given, so both spellings are checked
    if isinstance(doc, dict):
        deny_ticket_form_to_customers(doc.get("doctype"))
    deny_ticket_form_to_customers(doctype)
    return load.get_docinfo(doc, doctype, name)


@frappe.whitelist()
def get_communications(
    doctype: str, name: str | int, start: str | int = 0, limit: str | int = 20
):
    """Desk's communications for a document, `limit` of them from `start`.
    Refused on HD Ticket to non-agents."""
    deny_ticket_form_to_customers(doctype)
    return load.get_communications(doctype, name, start, limit)


def deny_ticket_form_to_customers(doctype: str | None) -> None:
    if doctype == "HD Ticket" and not is_agent():
        frappe.throw(_("Not permitted"), frappe.PermissionError)
