import frappe

# Email draft settings whose default is not 0. A Single DocType does not store a default until the field is
# written, so without a row every read returns 0 (autosave off, drafts kept for ever, no warning period) instead of
# the declared default.
DEFAULTS = {
    "email_draft_autosave": 1,
    "email_draft_autosave_seconds": "5",
    "email_draft_retention_days": 90,
    "email_draft_expiry_warning_days": 14,
}


def seed_email_draft_defaults():
    for fieldname, value in DEFAULTS.items():
        # frappe.db.exists() cannot be used here: tabSingles has no name column
        has_row = frappe.db.sql(
            "select 1 from tabSingles where doctype = %s and field = %s",
            ("HD Settings", fieldname),
        )
        if not has_row:
            frappe.db.set_single_value("HD Settings", fieldname, value)
