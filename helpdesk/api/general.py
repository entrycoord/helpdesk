import frappe
from frappe.translate import get_all_translations


@frappe.whitelist(allow_guest=True, methods=["GET"], rate_limit=None)  # nosemgrep
def get_translations():
    """All translations for the current user's language, as a dict.
    Uses the system language for guests and users without one. Open to guests."""
    return get_all_translations(get_reader_language())


def get_reader_language() -> str | None:
    """The user's language; the system language for guests and users without one."""
    language = None
    if frappe.session.user != "Guest":
        language = frappe.db.get_value("User", frappe.session.user, "language")
    return language or frappe.db.get_single_value("System Settings", "language")
