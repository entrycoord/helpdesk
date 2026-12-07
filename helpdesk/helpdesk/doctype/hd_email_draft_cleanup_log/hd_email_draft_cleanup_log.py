# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class HDEmailDraftCleanupLog(Document):
    """One run of the daily draft cleanup that warned about or deleted something. Written by the job only."""
