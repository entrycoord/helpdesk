from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.utils import get_system_timezone

from helpdesk.helpdesk.hooks.studio_app import (
    escape_for_shell,
    get_boot,
    update_website_context,
)
from helpdesk.test_utils import make_contact


class TestPageShell(UnitTestCase):
    def test_a_brand_name_cannot_break_out_of_the_shell(self) -> None:
        # renderer.html prints it in <title> and inside a JS string
        escaped = escape_for_shell('Acme "Help" </title><script>\\\nx')
        for unsafe in ('"', "<", ">", "\\", "\n"):
            self.assertNotIn(unsafe, escaped)

    def test_an_empty_value_stays_empty(self) -> None:
        self.assertEqual(escape_for_shell(None), "")


class TestPortalHead(IntegrationTestCase):
    """The `/help` portal takes the same head hooks as the desk app."""

    def render(self, app: str, template: str) -> str:
        context = frappe._dict(
            doc=frappe._dict(doctype="Studio App", name=app),
            template=template,
            stylesheets=["/assets/portal.css"],
            script="/assets/portal.js",
            boot={},
            app_pages=[],
            app_home=None,
            is_guest=False,
            can_edit_app=False,
        )
        module = "helpdesk.helpdesk.hooks.studio_app"
        with (
            patch(f"{module}.get_head_stylesheets", return_value=["/theme.css"]),
            patch(f"{module}.get_head_scripts", return_value=["/extra.js?a=1&b=2"]),
        ):
            update_website_context(context)
        return frappe.get_template(context.template).render(context)

    def test_hook_assets_follow_the_portal_assets(self) -> None:
        html = self.render("helpdesk", "templates/generators/app_renderer.html")
        script = '<script src="/extra.js?a=1&amp;b=2" defer></script>'
        self.assertIn('<link rel="stylesheet" href="/theme.css">', html)
        self.assertIn(script, html)
        self.assertLess(html.index("/assets/portal.js"), html.index("/theme.css"))
        self.assertLess(html.index("/theme.css"), html.index(script))

    def test_another_studio_app_gets_none(self) -> None:
        html = self.render("other", "templates/generators/app_renderer.html")
        self.assertNotIn("/theme.css", html)
        self.assertNotIn("/extra.js", html)

    def test_the_published_portal_is_declared_to_the_ai_switch(self) -> None:
        hooks = frappe.get_hooks(
            "ai_functions_published_studio_apps", app_name="helpdesk"
        )
        self.assertEqual(hooks, ["helpdesk"])


class TestBoot(IntegrationTestCase):
    def tearDown(self) -> None:
        frappe.set_user("Administrator")

    def test_the_boot_carries_the_customer_timezone(self) -> None:
        customer = make_contact("boot_customer")["user"]
        frappe.db.set_value("User", customer, "time_zone", "Asia/Tokyo")
        frappe.set_user(customer)
        self.assertEqual(get_boot()["user_timezone"], "Asia/Tokyo")

    def test_without_a_timezone_the_boot_carries_the_system_one(self) -> None:
        customer = make_contact("boot_customer_without_zone")["user"]
        frappe.db.set_value("User", customer, "time_zone", None)
        frappe.db.set_value("User", "Guest", "time_zone", "Asia/Tokyo")
        for user in (customer, "Guest"):
            frappe.set_user(user)
            self.assertEqual(get_boot()["user_timezone"], get_system_timezone())
