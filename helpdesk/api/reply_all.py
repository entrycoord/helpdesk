"""Recipients of "Reply all" on a ticket email.

The server decides, so the address list of the site's mailboxes never reaches the browser: a mail to one of our own
mailboxes would come back as a new incoming mail, so reply-all leaves them out.
"""

from email.utils import getaddresses

import frappe
from frappe import _

from helpdesk.utils import is_agent


@frappe.whitelist()
def get_reply_all_recipients(communication: str, reply_all: bool = True) -> dict:
    """To, Cc and Bcc for answering a ticket email, without the addresses of the current user and of every Email
    Account (shared mailboxes included). Group addresses (a distribution list) stay.

    `reply_all` (default): everyone, i.e. its sender and recipients. Otherwise a plain reply: the sender, or the
    original recipients when the sender is one of our own addresses; no Cc or Bcc.

    Needs the same right as sending an email on the ticket (`email`, which core requires in `make` as well, so there
    is no weaker fallback) and an agent: a customer or portal user gets nothing.
    """
    values = get_ticket_communication(communication)
    own = own_address_keys()

    senders = parse_addresses(values.sender)
    to = parse_addresses(values.recipients)
    cc = parse_addresses(values.cc)
    bcc = parse_addresses(values.bcc)

    if not reply_all:
        foreign_senders = [a for a in senders if a.lower() not in own]
        answered = foreign_senders or [a for a in to if a.lower() not in own]
        return {"to": unique_addresses(answered or senders), "cc": [], "bcc": []}

    reply_to = unique_addresses([a for a in senders + to if a.lower() not in own])
    # Our own email without anyone else to answer: send it to the sender again rather than to nobody
    if not reply_to:
        reply_to = unique_addresses(senders + to)
    taken = {a.lower() for a in reply_to}
    reply_cc = unique_addresses([a for a in cc if a.lower() not in own], taken)
    taken |= {a.lower() for a in reply_cc}
    reply_bcc = unique_addresses([a for a in bcc if a.lower() not in own], taken)
    return {"to": reply_to, "cc": reply_cc, "bcc": reply_bcc}


def get_ticket_communication(name: str):
    """The email's addresses, once the user is an agent allowed to email on its ticket; else PermissionError."""
    user = frappe.session.user
    if (
        user == "Guest"
        or frappe.get_cached_value("User", user, "user_type") != "System User"
        or not is_agent(user)
    ):
        frappe.throw(_("Not permitted"), frappe.PermissionError)

    values = frappe.db.get_value(
        "Communication",
        name,
        ["reference_doctype", "reference_name", "sender", "recipients", "cc", "bcc"],
        as_dict=True,
    )
    # one answer for "missing" and "not yours": the caller learns nothing about records it cannot use
    if (
        not values
        or values.reference_doctype != "HD Ticket"
        or not frappe.db.exists("HD Ticket", values.reference_name)
    ):
        frappe.throw(_("Not permitted"), frappe.PermissionError)
    frappe.has_permission("HD Ticket", "email", values.reference_name, throw=True)
    return values


def own_address_keys() -> set[str]:
    """Lower-cased addresses that reply-all must leave out: the current user's and every Email Account's."""
    user = frappe.session.user
    own = [user, frappe.db.get_value("User", user, "email")]
    own += frappe.get_all(
        "User Email", filters={"parent": user, "parenttype": "User"}, pluck="email_id"
    )
    own += frappe.get_all("Email Account", pluck="email_id")
    return {a.strip().lower() for a in own if a and "@" in a}


def parse_addresses(text: str | None) -> list[str]:
    """The addresses of an address list header; display names, quoted commas and group labels do not matter."""
    if not text:
        return []
    return [a.strip() for _name, a in getaddresses([text]) if a and "@" in a]


def unique_addresses(addresses: list[str], taken: set[str] | None = None) -> list[str]:
    """`addresses` without duplicates (case-insensitive), in order, and without the `taken` lower-cased ones."""
    seen = set(taken or ())
    unique = []
    for address in addresses:
        key = address.lower()
        if key not in seen:
            seen.add(key)
            unique.append(address)
    return unique
