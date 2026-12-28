import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.banners import (
    BANNERS,
    get_banners,
    get_scripts_using_old_source_field,
)
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    dismiss_banner_as,
    make_agent_manager,
    make_sla,
    show_only_banners,
    unique_email,
)

PORTAL_BANNER = "customer_portal_permission"
FIELD_BANNER = "ticket_field_permission"
SOURCE_BANNER = "ticket_source"


def banner_names() -> list[str]:
    return [banner["name"] for banner in get_banners()]


class TestBanners(FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")

    def test_manager_sees_only_banners_that_are_on(self) -> None:
        manager = make_agent_manager("banner-manager")
        show_only_banners(PORTAL_BANNER)
        with self.set_user(manager):
            self.assertEqual(banner_names(), [PORTAL_BANNER])

    def test_flag_never_saved_counts_as_off(self) -> None:
        # the patches set only their own flag, so an upgraded site can lack a row
        show_only_banners(FIELD_BANNER)
        frappe.db.delete(
            "Singles", {"doctype": "HD Settings", "field": BANNERS[PORTAL_BANNER]}
        )
        self.assertEqual(banner_names(), [FIELD_BANNER])

    def test_agents_and_customers_see_no_banners(self) -> None:
        agent = create_agent(unique_email("banner-agent")).name
        customer = create_contact("Banner Customer", unique_email("banner-customer"))
        show_only_banners(PORTAL_BANNER, FIELD_BANNER, SOURCE_BANNER)
        for user in (agent, customer["user"]):
            with self.subTest(user=user), self.set_user(user):
                self.assertEqual(banner_names(), [])

    def test_dismissing_hides_the_banner_and_notifies_clients(self) -> None:
        show_only_banners(PORTAL_BANNER, FIELD_BANNER)
        publish_realtime = dismiss_banner_as("Administrator", FIELD_BANNER)

        self.assertEqual(banner_names(), [PORTAL_BANNER])
        publish_realtime.assert_called_once()
        self.assertEqual(
            publish_realtime.call_args.args[0], "helpdesk:settings-updated"
        )

    def test_source_banner_lists_scripts_using_the_old_field(self) -> None:
        # the test site may already hold leftovers of its own
        existing = get_scripts_using_old_source_field()
        old_check = "if doc.via_customer_portal: pass"
        form_script = make_script("HD Form Script", "Old Form Script", old_check)
        sla = make_sla("Old Field SLA", condition="doc.via_customer_portal == 1")
        sla_item = {"doctype": "HD Service Level Agreement", "name": sla.name}
        desk_scripts = [
            make_script("Client Script", "Old Client Script", old_check),
            make_script("Server Script", "Old API Script", old_check, dt=None),
            make_script("Server Script", "Old Server Script", old_check),
        ]
        make_script("Server Script", "Updated Server Script", "doc.source == 'Portal'")
        # `_` is a LIKE wildcard, so the spaced words must not match
        make_script("Server Script", "Comment Only", "# raised via customer portal")
        has_issue = frappe.db.exists("DocType", "Issue")
        if has_issue and frappe.get_meta("Issue").has_field("via_customer_portal"):
            # ERPNext's Issue still has its own field, so these scripts work
            make_script("Client Script", "Issue Client Script", old_check, dt="Issue")
            make_script("Server Script", "Issue Server Script", old_check, dt="Issue")
        alerts = [make_notification("Old Notification"), make_webhook("Old Webhook")]
        show_only_banners(SOURCE_BANNER)

        banners = get_banners()
        self.assertEqual([banner["name"] for banner in banners], [SOURCE_BANNER])
        self.assertCountEqual(
            banners[0]["scripts"],
            [form_script, *desk_scripts, sla_item, *alerts, *existing],
        )
        # a plain manager only gets what they can open
        manager = make_agent_manager("source-banner-manager")
        with self.set_user(manager):
            self.assertEqual(get_banners()[0]["scripts"], [form_script, sla_item])
        dismiss_banner_as(manager, SOURCE_BANNER)
        self.assertEqual(banner_names(), [])

    def test_unknown_banner_is_rejected(self) -> None:
        with self.assertRaises(frappe.ValidationError):
            dismiss_banner_as("Administrator", "no_such_banner")

    def test_agents_and_customers_cannot_dismiss(self) -> None:
        agent = create_agent(unique_email("dismiss-agent")).name
        customer = create_contact("Dismiss Customer", unique_email("dismiss-cust"))
        show_only_banners(PORTAL_BANNER)
        for user in (agent, customer["user"]):
            with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
                dismiss_banner_as(user, PORTAL_BANNER)
        self.assertEqual(banner_names(), [PORTAL_BANNER])

    def test_no_trial_banner_is_ever_offered(self) -> None:
        # Frappe Cloud billing is not part of this product: only the
        # settings-backed notices can appear, nothing is read from a vendor
        show_only_banners(PORTAL_BANNER, FIELD_BANNER)
        self.assertEqual(set(banner_names()), {PORTAL_BANNER, FIELD_BANNER})
        with self.assertRaises(frappe.ValidationError):
            dismiss_banner_as("Administrator", "trial")


def make_script(
    doctype: str, name: str, script: str, dt: str | None = "HD Ticket"
) -> dict:
    """Insert a script of `doctype` on `dt` (an API script when None) and
    return it as the banner lists it."""
    doc = {"doctype": doctype, "script": script, "__newname": name}
    # an enabled server script stays in the cached script map after rollback
    if doctype == "Server Script" and dt:
        doc.update(
            disabled=1,
            script_type="DocType Event",
            reference_doctype=dt,
            doctype_event="Before Save",
        )
    elif doctype == "Server Script":
        doc.update(disabled=1, script_type="API", api_method=frappe.scrub(name))
    else:
        doc.update(dt=dt, enabled=0)
    frappe.get_doc(doc).insert(set_name=name)
    return {"doctype": doctype, "name": name}


def make_notification(name: str) -> dict:
    frappe.get_doc(
        doctype="Notification",
        subject=name,
        document_type="HD Ticket",
        event="New",
        channel="System Notification",
        condition="doc.via_customer_portal",
        enabled=0,
    ).insert(set_name=name)
    return {"doctype": "Notification", "name": name}


def make_webhook(name: str) -> dict:
    # validate() evaluates the condition, so skip it as a pre-migration row would
    frappe.get_doc(
        doctype="Webhook",
        name=name,
        webhook_doctype="HD Ticket",
        webhook_docevent="after_insert",
        request_url="http://localhost",
        condition="doc.via_customer_portal",
        enabled=0,
    ).db_insert()
    return {"doctype": "Webhook", "name": name}
