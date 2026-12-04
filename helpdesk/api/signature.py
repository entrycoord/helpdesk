"""Email signature of an agent reply.

The reply composer no longer puts the signature into the message body. It shows a preview (`get_signature_preview`)
and the server adds the signature once when the reply is sent (`sign_reply`).

Which signature is picked is asked from the apps that register the hook `email_signature_provider` (a list of dotted
paths to a function with the keyword arguments of `resolve_signature`). The first provider that returns a dict wins;
`None` means "no opinion". Without a provider (or when every provider has no opinion) the fallback below applies:
the signature of the sender (`User.email_signature`), else the signature of the Email Account when its `add_signature`
is on. The signature is marked with `class="signature" data-email-signature="..."`, so a provider that signs as well
sees it and does not add a second one.
"""

from collections.abc import Iterable

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.utils import cstr
from frappe.utils.html_utils import sanitize_html

from helpdesk.utils import agent_only

LOGGER = "helpdesk_email_signature"
MODES = ("default", "user", "account", "none")
MARKER_CLASS = "signature"
MARKER_ATTRIBUTE = "data-email-signature"
QUOTE_SEPARATOR = '<p class="reply-to-content"></p>'
TEXT_WINDOW = 200  # characters of slack after the signature text when looking for it at the end of the mail


def normalize_mode(mode: str | None) -> str:
    mode = cstr(mode).strip().lower()
    return mode if mode in MODES else "default"


def signature_result(
    html: str, source: str, label: str, warning: str | None = None
) -> dict:
    return {
        "html": html,
        "source": source,
        "label": label,
        "warning": warning,
        "show_preview": True,
    }


def resolve_signature(**kwargs) -> dict:
    """The signature the server adds to a manual reply now: a provider's answer, else the fallback."""
    for path in frappe.get_hooks("email_signature_provider") or []:
        try:
            result = frappe.get_attr(path)(**kwargs)
        except Exception:
            frappe.log_error(title="email_signature_provider failed")
            continue
        if isinstance(result, dict):
            return result
    return core_like_fallback(**kwargs)


def core_like_fallback(
    email_account: str | None = None,
    mode: str | None = "default",
    user: str | None = None,
    **_unused,
) -> dict:
    """Own signature, else the signature of the selected Email Account (when `add_signature` is on). Without a selected
    account: the default outgoing account that has `add_signature` on, as core does."""
    mode = normalize_mode(mode)
    own = (
        own_signature(user or frappe.session.user)
        if mode in ("default", "user")
        else ""
    )
    if own:
        return signature_result(own, "user", _("Your signature"))
    if mode in ("default", "account"):
        name, account_signature = account_signature_of(email_account)
        if account_signature:
            return signature_result(
                account_signature,
                "account",
                _("Signature of Email Account {0}").format(name),
            )
    return signature_result("", "none", _("No signature"))


def own_signature(user: str | None) -> str:
    if not user or not frappe.db.exists("User", user):
        return ""
    return _visible(frappe.db.get_value("User", user, "email_signature"))


def account_signature_of(email_account: str | None) -> tuple[str | None, str]:
    filters = {"name": email_account} if email_account else {"default_outgoing": 1}
    row = frappe.db.get_value(
        "Email Account",
        {**filters, "add_signature": 1},
        ["name", "signature"],
        as_dict=True,
    )
    return (row.name, _visible(row.signature)) if row else (None, "")


def _visible(html: str | None) -> str:
    """The HTML, or "" when it shows nothing (an empty editor leaves `<p></p>` behind)."""
    return cstr(html) if visible_text(html) or "<img" in cstr(html) else ""


def visible_text(html: str | None) -> str:
    return " ".join(BeautifulSoup(cstr(html), "html.parser").get_text(" ").split())


def is_signed(content: str | None, known_signatures: Iterable[str]) -> bool:
    """True when the content has a marked signature (outside quoted mail) or ends with the words of a known one."""
    soup = BeautifulSoup(cstr(content), "html.parser")
    for quote in soup.find_all(
        lambda tag: (
            tag.name == "blockquote"
            or "quote" in " ".join(tag.get("class") or []).lower()
        )
    ):
        if not quote.decomposed:
            quote.decompose()
    if soup.find(attrs={MARKER_ATTRIBUTE: True}) or soup.find(class_=MARKER_CLASS):
        return True
    text = " ".join(soup.get_text(" ").split())
    for signature in known_signatures:
        words = visible_text(signature)
        if words and words in text[-(len(words) + TEXT_WINDOW) :]:
            return True
    return False


def ticket_email_account(reference_doctype: str | None, reference_name: str | None):
    """The Email Account a reply to the ticket goes out from when the agent chose none (as the reply itself does)."""
    if reference_doctype != "HD Ticket" or not reference_name:
        return None
    account = frappe.get_doc("HD Ticket", reference_name).sender_email()
    return account.name if account else None


def sign_reply(
    message: str,
    reference_doctype: str,
    reference_name: str,
    email_account: str | None,
    sender: str | None,
    mode: str | None,
) -> str:
    """`message` with the signature, put before the quoted mail (or at the end), once. Never raises: a signature
    problem is logged and the reply goes out as it is."""
    try:
        signature = resolve_signature(
            reference_doctype=reference_doctype,
            reference_name=reference_name,
            email_account=email_account,
            mode=normalize_mode(mode),
            sender=sender,
            context="manual",
        )
        html = cstr(signature.get("html"))
        if not html:
            return message
        head, separator, quoted = message.partition(QUOTE_SEPARATOR)
        known = [html, own_signature(frappe.session.user)]
        if is_signed(head, known):
            return message
        marked = (
            f'<br><div class="{MARKER_CLASS}" {MARKER_ATTRIBUTE}="{signature.get("source") or "account"}">'
            f"{html}</div>"
        )
        return f"{head}{marked}{separator}{quoted}"
    except Exception:
        frappe.log_error(title="Email signature of a reply not added")
        return message


@frappe.whitelist()
@agent_only
def get_signature_preview(
    reference_doctype: str | None = None,
    reference_name: str | None = None,
    email_account: str | None = None,
    email_template: str | None = None,
    mode: str = "default",
    sender: str | None = None,
) -> dict:
    """The signature the server adds to a reply with these choices: {html, source, label, warning, show_preview}."""
    if reference_doctype and reference_name:
        frappe.has_permission(reference_doctype, "read", reference_name, throw=True)
    try:
        signature = resolve_signature(
            reference_doctype=reference_doctype,
            reference_name=reference_name,
            email_account=email_account
            or ticket_email_account(reference_doctype, reference_name),
            email_template=email_template,
            mode=normalize_mode(mode),
            sender=sender,
            context="manual",
        )
    except Exception:
        frappe.log_error(title="Email signature preview failed")
        signature = signature_result("", "none", _("No signature"))
    return {
        **signature,
        "html": sanitize_html(cstr(signature.get("html")), always_sanitize=True),
    }
