import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_field
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.doc import get_filterable_fields, get_quick_filters, sort_options
from helpdesk.test_utils import create_contact, unique_email

INTERNAL = "probe_internal_order"  # marked "Agents" in the template
UNLISTED = "probe_unlisted_note"  # a custom field the template does not mention
SHARED = "probe_shared_model"  # marked "Everyone"
# agent reserved (permlevel 8), of staff, or technical: never offered to a customer
NEVER = {"target_date", "source", "__assigned_on", "modified_by", "_assign", "_user_tags"}
NEVER |= {"sla", "status_category", "template", "raised_by", "on_hold_since", "resolution_time"}


class TestPortalFields(FrappeTestCase):
    """What a customer's ticket list may offer as column, filter or sort."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        frappe.set_user("Administrator")
        for fieldname in (INTERNAL, UNLISTED, SHARED):
            create_custom_field(
                "HD Ticket",
                {"fieldname": fieldname, "fieldtype": "Data", "label": fieldname, "in_standard_filter": 1},
            )
        template = frappe.get_doc("HD Ticket Template", "Default")
        template.fields = [row for row in template.fields if row.fieldname not in (INTERNAL, SHARED)]
        template.append("fields", {"fieldname": INTERNAL, "visible_to": "Agents"})
        template.append("fields", {"fieldname": SHARED, "visible_to": "Everyone"})
        template.save()

    @classmethod
    def tearDownClass(cls) -> None:
        # creating a custom field commits, so the rollback does not take these back
        frappe.set_user("Administrator")
        template = frappe.get_doc("HD Ticket Template", "Default")
        template.fields = [row for row in template.fields if row.fieldname not in (INTERNAL, SHARED)]
        template.save()
        for fieldname in (INTERNAL, UNLISTED, SHARED):
            frappe.delete_doc("Custom Field", f"HD Ticket-{fieldname}", ignore_missing=True)
        frappe.db.commit()
        super().tearDownClass()

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def offered(self) -> dict[str, set[str]]:
        """Fieldnames per surface, as the session user gets them; the portal flag is left off."""
        frappe.response.docs = []
        frappe.get_attr(frappe.override_whitelisted_method("frappe.desk.form.load.getdoctype"))("HD Ticket")
        meta = next(doc for doc in frappe.response.docs if doc["name"] == "HD Ticket")
        return {
            # the portal's columns, quick filters and sort read the meta
            "meta": {field.get("fieldname") for field in meta["fields"]},
            "filters": {field["fieldname"] for field in get_filterable_fields("HD Ticket")},
            "quick": {field["name"] for field in get_quick_filters("HD Ticket")},
            "sort": {field["value"] for field in sort_options("HD Ticket")},
        }

    def test_a_customer_is_offered_no_internal_field(self) -> None:
        customer = create_contact("Portal Mezo", unique_email("portal-fields"))["user"]
        frappe.set_user(customer)
        for surface, fields in self.offered().items():
            with self.subTest(surface=surface):
                self.assertFalse(fields & (NEVER | {INTERNAL, UNLISTED}), fields)
                self.assertIn("subject", fields)
        offered = self.offered()
        for surface in ("meta", "filters", "sort"):
            self.assertIn(SHARED, offered[surface], surface)

    def test_a_customer_gets_the_field_labels_in_their_language(self) -> None:
        # the portal prints the meta labels as they come
        customer = create_contact("Portal Cimke", unique_email("portal-labels"))["user"]
        frappe.set_user(customer)
        frappe.local.lang = "hu"
        frappe.response.docs = []
        frappe.get_attr(frappe.override_whitelisted_method("frappe.desk.form.load.getdoctype"))("HD Ticket")
        frappe.local.lang = "en"
        labels = {field["fieldname"]: field.get("label") for field in frappe.response.docs[0]["fields"]}
        self.assertEqual(labels["subject"], frappe._("Subject", lang="hu"))
        self.assertNotEqual(labels["subject"], "Subject")

    def test_an_agent_is_still_offered_them(self) -> None:
        offered = self.offered()
        for surface in ("meta", "filters", "sort"):
            with self.subTest(surface=surface):
                self.assertLessEqual({INTERNAL, UNLISTED, SHARED, "target_date"}, offered[surface])
