"""The fork's knowledge base access rules on top of article visibility: maintainers read like
agents, only internal readers write, private attachments, version history and the value migration."""

import json
from pathlib import Path

import frappe
from frappe.core.doctype.file.file import has_permission as file_has_permission
from frappe.tests import IntegrationTestCase

from helpdesk import hooks as helpdesk_hooks
from helpdesk.api import knowledge_base as kb_api
from helpdesk.consts import MAINTAINER_ROLE
from helpdesk.helpdesk.doctype.hd_article.hd_article import (
    can_access_internal_articles,
    has_permission,
    permission_query,
)
from helpdesk.patches.map_article_visibility import execute as map_visibility
from helpdesk.test_utils import (
    create_agent,
    get_or_make_user,
    make_agent_manager,
    make_article,
    make_article_category,
    make_contact,
    make_private_file,
    unique_email,
    unique_name,
)

# with this ERP the generated test records of User reach Payment Gateway, an app the stack lacks
IGNORE_TEST_RECORD_DEPENDENCIES = ["User"]

DOCTYPE_DIR = Path(__file__).resolve().parent.parent
ARTICLE_JSON = DOCTYPE_DIR / "hd_article" / "hd_article.json"
CATEGORY_JSON = DOCTYPE_DIR / "hd_article_category" / "hd_article_category.json"

STAFF_ROLES = ("Agent", "Agent Manager", MAINTAINER_ROLE)


def make_maintainer(prefix: str = "maintainer") -> str:
    user = get_or_make_user(unique_email(prefix), first_name="Maintainer")
    user.add_roles(MAINTAINER_ROLE)
    return user.name


class TestHDArticleSchema(IntegrationTestCase):
    def test_article_visibility_attachments_and_perms(self) -> None:
        article = json.loads(ARTICLE_JSON.read_text(encoding="utf-8"))
        visibility = next(
            f for f in article["fields"] if f["fieldname"] == "visibility"
        )

        self.assertEqual(visibility["options"], "Public\nCustomers\nPrivate")
        self.assertEqual(visibility["default"], "Customers")
        self.assertEqual(visibility["reqd"], 1)
        self.assertNotIn("make_attachments_public", article)
        perms = {p["role"]: p for p in article["permissions"]}
        for role in STAFF_ROLES:
            for key in ("read", "write", "create", "delete"):
                self.assertEqual(perms[role].get(key), 1, f"{role} misses {key}")
        for role in ("HD Customer", "HD Customer Manager"):
            self.assertNotIn("share", perms[role])

    def test_category_perms(self) -> None:
        category = json.loads(CATEGORY_JSON.read_text(encoding="utf-8"))

        self.assertNotIn("allow_guest_to_view", category)
        perms = {p["role"]: p for p in category["permissions"]}
        for role in STAFF_ROLES:
            for key in ("read", "write", "create", "delete"):
                self.assertEqual(perms[role].get(key), 1, f"{role} misses {key}")

    def test_hooks_register_article_permissions(self) -> None:
        self.assertIn("HD Article", helpdesk_hooks.permission_query_conditions)
        self.assertIn("HD Article", helpdesk_hooks.has_permission)


class TestHDArticleAccess(IntegrationTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        category = make_article_category(unique_name("Access")).name
        self.public = make_article(category=category)
        self.members = make_article(category=category, visibility="Customers")
        self.private = make_article(category=category, visibility="Private")
        self.draft = make_article(category=category, status="Draft")
        self.agent = create_agent(unique_email("kb-agent")).name
        self.manager = make_agent_manager("kb-manager")
        self.maintainer = make_maintainer()
        self.customer = make_contact("kb-customer")["user"]
        self.plain = get_or_make_user(unique_email("kb-plain"), first_name="Plain").name

    def article(self, name: str):
        return frappe.get_doc("HD Article", name)

    def test_staff_and_maintainers_are_internal_readers(self) -> None:
        for user in ("Administrator", self.agent, self.manager, self.maintainer):
            with self.subTest(user=user):
                self.assertTrue(can_access_internal_articles(user))
                self.assertIsNone(permission_query(user))
        for user in (self.customer, self.plain, "Guest", ""):
            with self.subTest(user=user):
                self.assertFalse(can_access_internal_articles(user))

    def test_deactivated_agent_loses_internal_access(self) -> None:
        frappe.get_doc("User", self.agent).add_roles(MAINTAINER_ROLE)
        frappe.db.set_value("HD Agent", self.agent, "is_active", 0)

        self.assertFalse(can_access_internal_articles(self.agent))

    def test_has_permission_by_reader_and_visibility(self) -> None:
        readable = {
            self.customer: {self.public, self.members},
            self.plain: {self.public},
            "Guest": {self.public},
            self.maintainer: {self.public, self.members, self.private, self.draft},
        }
        for user, expected in readable.items():
            for name in (self.public, self.members, self.private, self.draft):
                with self.subTest(user=user, article=name):
                    self.assertEqual(
                        has_permission(self.article(name), "read", user),
                        name in expected,
                    )

    def test_only_internal_readers_write(self) -> None:
        doc = self.article(self.public)

        for ptype in ("write", "create", "delete"):
            self.assertFalse(has_permission(doc, ptype, self.customer))
            self.assertTrue(has_permission(doc, ptype, self.maintainer))

    def test_private_article_file_follows_the_article(self) -> None:
        file = frappe.get_doc("File", make_private_file("Administrator"))
        file.attached_to_doctype = "HD Article"
        file.attached_to_name = self.private

        self.assertFalse(file_has_permission(file, "read", user=self.customer))
        self.assertTrue(file_has_permission(file, "read", user=self.maintainer))

    def test_saving_attaches_own_private_files_in_the_content(self) -> None:
        own = make_private_file("Administrator")
        other = make_private_file(self.agent)
        urls = [frappe.db.get_value("File", name, "file_url") for name in (own, other)]
        doc = self.article(self.public)
        doc.content = "".join(f'<p><img src="{url}"></p>' for url in urls)
        doc.save()

        self.assertEqual(
            frappe.db.get_value("File", own, "attached_to_name"), self.public
        )
        self.assertFalse(frappe.db.get_value("File", other, "attached_to_name"))


class TestHDArticleVersions(IntegrationTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.article = make_article(visibility="Private")

    def add_version(self, changes: list) -> str:
        return (
            frappe.get_doc(
                {
                    "doctype": "Version",
                    "ref_doctype": "HD Article",
                    "docname": self.article,
                    "data": json.dumps({"changed": changes}),
                }
            )
            .insert(ignore_permissions=True)
            .name
        )

    def test_restore_brings_old_values_back_as_a_draft(self) -> None:
        version = self.add_version(
            [["title", "Old title", "New"], ["visibility", "Customers", "Private"]]
        )

        result = kb_api.restore_article_version(self.article, version)

        self.assertEqual(result["status"], "Draft")
        self.assertEqual(
            frappe.db.get_value("HD Article", self.article, ["title", "visibility"]),
            ("Old title", "Customers"),
        )

    def test_customers_read_no_versions(self) -> None:
        with self.set_user(make_contact("kb-history")["user"]):
            with self.assertRaises(frappe.PermissionError):
                kb_api.get_article_versions(self.article)

    def test_migration_moves_article_and_version_values(self) -> None:
        public = make_article()
        frappe.db.set_value("HD Article", self.article, "visibility", "Internal")
        version = self.add_version([["visibility", "Public", "Internal"]])

        map_visibility()

        self.assertEqual(
            frappe.db.get_value("HD Article", self.article, "visibility"), "Private"
        )
        # the fork's "Public" never reached guests
        self.assertEqual(
            frappe.db.get_value("HD Article", public, "visibility"), "Customers"
        )
        data = json.loads(frappe.db.get_value("Version", version, "data"))
        self.assertEqual(data["changed"], [["visibility", "Customers", "Private"]])
