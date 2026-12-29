import frappe
from frappe.tests.utils import FrappeTestCase, change_settings

from helpdesk.helpdesk.hooks.studio_app import get_boot
from helpdesk.test_utils import create_contact, unique_email


class TestPortalLanguage(FrappeTestCase):
    """The portal loads its date locale from the boot: it has to match the dictionary."""

    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_boot_carries_the_readers_language(self):
        customer = create_contact("Nyelv Próba", unique_email("lang"))["user"]
        frappe.db.set_value("User", customer, "language", "hu")
        frappe.set_user(customer)
        self.assertEqual(get_boot()["lang"], "hu")

    def test_a_guest_gets_the_site_language(self):
        with change_settings("System Settings", {"language": "hu"}):
            frappe.set_user("Guest")
            self.assertEqual(get_boot()["lang"], "hu")
            frappe.set_user("Administrator")
