from frappe.model.document import Document


class HDEmailDraftAttachment(Document):
    """A file reference of a draft: data, not a Link, so a draft never blocks deleting the file."""
