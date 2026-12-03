"""Unit and permission tests for HD Article visibility, attachments, and KB APIs."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.core.doctype.file.file import has_permission as file_has_permission

from helpdesk import hooks as helpdesk_hooks
from helpdesk.api import article as article_api
from helpdesk.api import knowledge_base as kb_api
from helpdesk.helpdesk.doctype.hd_article.hd_article import (
    HDArticle,
    can_access_internal_articles,
    has_permission,
    permission_query,
)

DOCTYPE_DIR = Path(__file__).resolve().parent.parent
ARTICLE_JSON = DOCTYPE_DIR / "hd_article" / "hd_article.json"
CATEGORY_JSON = DOCTYPE_DIR / "hd_article_category" / "hd_article_category.json"

PERSONAS = {
    "Administrator": {"roles": ["Administrator", "System Manager"], "agent_active": None},
    "sysmgr@example.com": {"roles": ["System Manager"], "agent_active": None},
    "agent@example.com": {"roles": ["Agent"], "agent_active": 1},
    "agent-mgr@example.com": {"roles": ["Agent Manager"], "agent_active": 1},
    "maintainer@example.com": {"roles": ["Helpdesk Maintainer"], "agent_active": None},
    "inactive-agent@example.com": {
        "roles": ["Agent", "Agent Manager", "Helpdesk Maintainer"],
        "agent_active": 0,
    },
    "customer@example.com": {"roles": ["HD Customer"], "agent_active": None},
    "customer-mgr@example.com": {"roles": ["HD Customer Manager"], "agent_active": None},
    "plain@example.com": {"roles": ["Desk User"], "agent_active": None},
    "Guest": {"roles": ["Guest"], "agent_active": None},
    "": {"roles": [], "agent_active": None},
}

INTERNAL_USERS = (
    "Administrator",
    "sysmgr@example.com",
    "agent@example.com",
    "agent-mgr@example.com",
    "maintainer@example.com",
)

NON_INTERNAL_USERS = (
    "inactive-agent@example.com",
    "customer@example.com",
    "customer-mgr@example.com",
    "plain@example.com",
    "Guest",
    "",
)

CUSTOMER_USERS = ("customer@example.com", "customer-mgr@example.com")


def _load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _docperm_allows(doctype_json: dict, user: str, ptype: str) -> bool:
    if not user:
        return False
    if user == "Administrator":
        return True
    roles = set(PERSONAS[user]["roles"])
    return any(
        perm.get("role") in roles and perm.get(ptype)
        for perm in doctype_json.get("permissions", [])
    )


class _ArticleStub(frappe._dict):
    """Minimal HD Article stub enforcing DocPerm + controller has_permission."""

    def __init__(self, article_json: dict, **kwargs):
        super().__init__(doctype="HD Article", **kwargs)
        self._article_json = article_json

    def has_permission(self, ptype: str = "read", debug: bool = False, user: str | None = None) -> bool:
        target_user = frappe.session.user if user is None else user
        if not _docperm_allows(self._article_json, target_user, ptype):
            return False
        return bool(has_permission(self, ptype=ptype, user=target_user))

    def check_permission(self, ptype: str = "read") -> None:
        if not self.has_permission(ptype=ptype, user=frappe.session.user):
            frappe.throw("Access denied", frappe.PermissionError)


class _BaseArticleTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        cls.article_json = _load_json(ARTICLE_JSON)
        cls.category_json = _load_json(CATEGORY_JSON)

    def setUp(self) -> None:
        super().setUp()
        frappe.local.flags = frappe._dict()
        frappe.local.message_log = []
        frappe.local.lang = "en"
        frappe.local.request = None
        self.addCleanup(self._cleanup_frappe_local)

        self.translations_patch = patch("frappe.translate.get_all_translations", return_value={})
        self.translations_patch.start()
        self.addCleanup(self.translations_patch.stop)

        self.session_patch = patch.object(frappe, "session", frappe._dict(user="Administrator"))
        self.session_patch.start()
        self.addCleanup(self.session_patch.stop)

        self.roles_patch = patch.object(
            frappe, "get_roles", side_effect=lambda user=None: list(PERSONAS[user or frappe.session.user]["roles"])
        )
        self.roles_patch.start()
        self.addCleanup(self.roles_patch.stop)

        def fake_db_get_value(doctype, filters, fieldname=None, *args, **kwargs):
            if doctype == "HD Agent":
                entry = PERSONAS.get(filters)
                return entry["agent_active"] if entry else None
            if doctype == "HD Article Category":
                return self._categories.get(filters, {}).get("category_name")
            if doctype == "HD Article Feedback":
                return None
            return None

        self._categories = {
            "CAT-PUBLIC": {"name": "CAT-PUBLIC", "category_name": "Public Docs", "modified": "2026-01-01"},
            "CAT-INTERNAL": {"name": "CAT-INTERNAL", "category_name": "Internal Runbooks", "modified": "2026-01-02"},
            "CAT-MIXED": {"name": "CAT-MIXED", "category_name": "Mixed Guides", "modified": "2026-01-03"},
            "CAT-DRAFT": {"name": "CAT-DRAFT", "category_name": "Draft Only", "modified": "2026-01-04"},
        }
        self._articles = {
            "ART-PUB-PUBLIC": self._make_stub(
                name="ART-PUB-PUBLIC",
                title="Public Article",
                status="Published",
                visibility="Public",
                category="CAT-PUBLIC",
                views=5,
            ),
            "ART-PUB-INTERNAL": self._make_stub(
                name="ART-PUB-INTERNAL",
                title="Internal Runbook",
                status="Published",
                visibility="Internal",
                category="CAT-INTERNAL",
                views=9,
            ),
            "ART-MIXED-PUBLIC": self._make_stub(
                name="ART-MIXED-PUBLIC",
                title="Mixed Public",
                status="Published",
                visibility="Public",
                category="CAT-MIXED",
                views=2,
            ),
            "ART-MIXED-INTERNAL": self._make_stub(
                name="ART-MIXED-INTERNAL",
                title="Mixed Internal",
                status="Published",
                visibility="Internal",
                category="CAT-MIXED",
                views=3,
            ),
            "ART-DRAFT": self._make_stub(
                name="ART-DRAFT",
                title="Draft Article",
                status="Draft",
                visibility="Public",
                category="CAT-DRAFT",
                views=1,
            ),
            "ART-ARCHIVED": self._make_stub(
                name="ART-ARCHIVED",
                title="Archived Article",
                status="Archived",
                visibility="Public",
                category=None,
                views=4,
            ),
        }

        self._fake_db = SimpleNamespace(
            get_value=fake_db_get_value,
            set_value=lambda *a, **kw: None,
            count=lambda *a, **kw: 0,
        )
        self.db_patch = patch.object(frappe, "db", self._fake_db)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)

    @staticmethod
    def _cleanup_frappe_local() -> None:
        for attr in ("flags", "message_log", "lang", "request"):
            if hasattr(frappe.local, attr):
                delattr(frappe.local, attr)

    def _make_stub(self, **overrides) -> _ArticleStub:
        base = {
            "name": "ART-1",
            "title": "Sample",
            "content": "<p>Body</p>",
            "author": "agent@example.com",
            "creation": "2026-01-01 10:00:00",
            "status": "Published",
            "visibility": "Public",
            "published_on": "2026-01-01 10:00:00",
            "modified": "2026-01-01 10:00:00",
            "category": "CAT-PUBLIC",
            "views": 0,
        }
        base.update(overrides)
        return _ArticleStub(self.article_json, **base)

    def _set_user(self, user: str) -> None:
        frappe.session.user = user


class TestHDArticleSchemaAndHooks(_BaseArticleTestCase):
    def test_hd_article_schema_visibility_attachments_and_perms(self) -> None:
        field_order = self.article_json["field_order"]
        self.assertEqual(field_order[field_order.index("status") + 1], "visibility")

        vis = next(f for f in self.article_json["fields"] if f["fieldname"] == "visibility")
        self.assertEqual(vis["fieldtype"], "Select")
        self.assertEqual(vis["options"], "Public\nInternal")
        self.assertEqual(vis["default"], "Public")
        self.assertEqual(vis["in_list_view"], 1)
        self.assertEqual(vis["in_standard_filter"], 1)
        self.assertEqual(vis["reqd"], 1)

        self.assertNotIn("make_attachments_public", self.article_json)
        self.assertEqual(self.article_json["modified"], "2026-12-03 14:30:00.000000")

        perms = {p["role"]: p for p in self.article_json["permissions"]}
        for role in ("Agent", "Agent Manager", "Helpdesk Maintainer"):
            for key in ("read", "write", "create", "delete", "share", "print", "email", "export", "report"):
                self.assertEqual(perms[role].get(key), 1, f"{role} missing {key} on HD Article")
        for customer_role in ("HD Customer", "HD Customer Manager"):
            self.assertNotIn("share", perms[customer_role])

    def test_hd_article_category_schema_and_perms(self) -> None:
        self.assertNotIn("allow_guest_to_view", self.category_json)
        self.assertEqual(self.category_json["modified"], "2026-12-03 14:30:00.000000")
        perms = {p["role"]: p for p in self.category_json["permissions"]}
        for role in ("Agent", "Agent Manager", "Helpdesk Maintainer"):
            for key in ("read", "write", "create", "delete"):
                self.assertEqual(perms[role].get(key), 1, f"{role} missing {key} on HD Article Category")

    def test_hooks_register_article_permissions(self) -> None:
        self.assertEqual(
            helpdesk_hooks.permission_query_conditions.get("HD Article"),
            "helpdesk.helpdesk.doctype.hd_article.hd_article.permission_query",
        )
        self.assertEqual(
            helpdesk_hooks.has_permission.get("HD Article"),
            "helpdesk.helpdesk.doctype.hd_article.hd_article.has_permission",
        )

    def test_default_list_data_includes_visibility_column(self) -> None:
        columns = HDArticle.default_list_data()["columns"]
        vis_col = next(c for c in columns if c["key"] == "visibility")
        self.assertEqual(
            vis_col,
            {"label": "Visibility", "type": "Data", "key": "visibility", "width": "8rem"},
        )

    def test_get_article_is_not_guest_whitelisted(self) -> None:
        self.assertIn(kb_api.get_article, frappe.whitelisted)
        self.assertNotIn(kb_api.get_article, frappe.guest_methods)


class TestHDArticlePermissions(_BaseArticleTestCase):
    def test_can_access_internal_articles_across_all_personas(self) -> None:
        for user in INTERNAL_USERS:
            with self.subTest(user=user):
                self.assertTrue(can_access_internal_articles(user))

        for user in NON_INTERNAL_USERS:
            with self.subTest(user=user):
                self.assertFalse(can_access_internal_articles(user))

        self._set_user("Guest")
        self.assertFalse(can_access_internal_articles())
        self._set_user("maintainer@example.com")
        self.assertTrue(can_access_internal_articles())

    def test_permission_query_for_internal_and_non_internal_users(self) -> None:
        for user in INTERNAL_USERS:
            with self.subTest(user=user):
                self.assertEqual(permission_query(user), "")

        expected = (
            "`tabHD Article`.status = 'Published' "
            "AND COALESCE(`tabHD Article`.visibility, 'Public') = 'Public'"
        )
        for user in NON_INTERNAL_USERS:
            with self.subTest(user=user):
                self.assertEqual(permission_query(user), expected)

    def test_has_permission_matrix_all_personas_and_states(self) -> None:
        states = (
            self._articles["ART-DRAFT"],
            self._articles["ART-PUB-PUBLIC"],
            self._articles["ART-PUB-INTERNAL"],
            self._articles["ART-ARCHIVED"],
        )
        for user in INTERNAL_USERS:
            for doc in states:
                for ptype in ("read", "write", "delete"):
                    with self.subTest(user=user, state=f"{doc.status}/{doc.visibility}", ptype=ptype):
                        self.assertTrue(has_permission(doc, ptype=ptype, user=user))
                        self.assertTrue(doc.has_permission(ptype=ptype, user=user))

        read_ptypes = ("read", "select", "report", "print", "export", "email")
        mutating_ptypes = ("write", "create", "delete", "share", "submit", "cancel", "amend")

        for user in CUSTOMER_USERS:
            for doc in states:
                expected_read = doc.status == "Published" and doc.visibility == "Public"
                with self.subTest(user=user, state=f"{doc.status}/{doc.visibility}"):
                    for ptype in read_ptypes:
                        self.assertEqual(has_permission(doc, ptype=ptype, user=user), expected_read)
                    self.assertEqual(doc.has_permission(ptype="read", user=user), expected_read)
                    for ptype in mutating_ptypes:
                        self.assertFalse(has_permission(doc, ptype=ptype, user=user))
                        self.assertFalse(doc.has_permission(ptype=ptype, user=user))

        # Unprivileged users, Guests, and deactivated agents cannot read via DocPerm/controller
        for user in ("plain@example.com", "Guest", ""):
            for doc in states:
                with self.subTest(user=user, state=f"{doc.status}/{doc.visibility}"):
                    self.assertFalse(doc.has_permission(ptype="read", user=user))

        # Inactive agent has no internal/draft/write access even if Agent role remains
        inactive = "inactive-agent@example.com"
        self.assertFalse(has_permission(self._articles["ART-PUB-INTERNAL"], ptype="read", user=inactive))
        self.assertFalse(has_permission(self._articles["ART-DRAFT"], ptype="read", user=inactive))
        self.assertFalse(has_permission(self._articles["ART-ARCHIVED"], ptype="read", user=inactive))
        self.assertFalse(has_permission(self._articles["ART-PUB-PUBLIC"], ptype="write", user=inactive))

    def test_file_has_permission_delegates_to_hd_article(self) -> None:
        files = {
            "ART-PUB-INTERNAL": frappe._dict(
                name="FILE-INT",
                is_private=1,
                owner="agent@example.com",
                attached_to_doctype="HD Article",
                attached_to_name="ART-PUB-INTERNAL",
            ),
            "ART-DRAFT": frappe._dict(
                name="FILE-DRF",
                is_private=1,
                owner="agent@example.com",
                attached_to_doctype="HD Article",
                attached_to_name="ART-DRAFT",
            ),
            "ART-PUB-PUBLIC": frappe._dict(
                name="FILE-PUB",
                is_private=1,
                owner="agent@example.com",
                attached_to_doctype="HD Article",
                attached_to_name="ART-PUB-PUBLIC",
            ),
        }

        with (
            patch.object(frappe.share, "get_shared", return_value=[]),
            patch.object(frappe, "get_lazy_doc", side_effect=lambda dt, name: self._articles[name]),
        ):
            for customer in CUSTOMER_USERS:
                self.assertFalse(file_has_permission(files["ART-PUB-INTERNAL"], "read", user=customer))
                self.assertFalse(file_has_permission(files["ART-DRAFT"], "read", user=customer))
                self.assertTrue(file_has_permission(files["ART-PUB-PUBLIC"], "read", user=customer))

            for staff in ("maintainer@example.com", "agent@example.com", "agent-mgr@example.com"):
                for key in ("ART-PUB-INTERNAL", "ART-DRAFT", "ART-PUB-PUBLIC"):
                    self.assertTrue(file_has_permission(files[key], "read", user=staff))

            for outsider in ("plain@example.com", "Guest"):
                self.assertFalse(file_has_permission(files["ART-PUB-PUBLIC"], "read", user=outsider))


class TestHDArticleControllerLifecycle(_BaseArticleTestCase):
    def test_validate_sets_default_visibility_via_method(self) -> None:
        doc = HDArticle.__new__(HDArticle)
        doc.visibility = None
        with (
            patch.object(doc, "validate_article_category"),
            patch.object(doc, "validate_published_content"),
        ):
            doc.validate()
        self.assertEqual(doc.visibility, "Public")

    def test_after_insert_and_on_update_call_attach_private_files(self) -> None:
        doc = HDArticle.__new__(HDArticle)
        with (
            patch.object(doc, "capture_article_created") as cap_mock,
            patch.object(doc, "attach_private_files_from_content") as attach_mock,
            patch.object(doc, "enqueue_search_index_sync") as sync_mock,
        ):
            doc.after_insert()
            doc.on_update()

        cap_mock.assert_called_once()
        self.assertEqual(attach_mock.call_count, 2)
        sync_mock.assert_called_once()

    def test_attach_private_files_from_content_filters_strictly(self) -> None:
        self._set_user("agent@example.com")
        doc = HDArticle.__new__(HDArticle)
        doc.name = "ART-NEW-1"
        doc.content = (
            '<p><img src="/private/files/own.png">'
            '<a href="/private/files/my%20doc.pdf">doc</a>'
            '<img src="https://demo.localhost/private/files/abs.png">'
            '<img src="https://evil.example/private/files/external.png">'
            '<img src="/files/public.png"></p>'
        )

        file_rows = [
            {
                "name": "F-OWN",
                "file_url": "/private/files/own.png",
                "is_private": 1,
                "is_folder": 0,
                "owner": "agent@example.com",
                "attached_to_doctype": None,
            },
            {
                "name": "F-SPACE",
                "file_url": "/private/files/my doc.pdf",
                "is_private": 1,
                "is_folder": 0,
                "owner": "agent@example.com",
                "attached_to_doctype": "",
            },
            {
                "name": "F-ABS",
                "file_url": "/private/files/abs.png",
                "is_private": 1,
                "is_folder": 0,
                "owner": "agent@example.com",
                "attached_to_doctype": None,
            },
            {
                "name": "F-PUBLIC",
                "file_url": "/files/public.png",
                "is_private": 0,
                "is_folder": 0,
                "owner": "agent@example.com",
                "attached_to_doctype": None,
            },
            {
                "name": "F-OTHER-USER",
                "file_url": "/private/files/own.png",
                "is_private": 1,
                "is_folder": 0,
                "owner": "maintainer@example.com",
                "attached_to_doctype": None,
            },
            {
                "name": "F-ATTACHED",
                "file_url": "/private/files/own.png",
                "is_private": 1,
                "is_folder": 0,
                "owner": "agent@example.com",
                "attached_to_doctype": "HD Ticket",
            },
            {
                "name": "F-EXT",
                "file_url": "/private/files/external.png",
                "is_private": 1,
                "is_folder": 0,
                "owner": "agent@example.com",
                "attached_to_doctype": None,
            },
        ]

        def fake_get_list(doctype, filters=None, pluck=None, **kwargs):
            self.assertEqual(doctype, "File")
            url_set = set(filters["file_url"][1])
            matches = [
                row["name"]
                for row in file_rows
                if row["file_url"] in url_set
                and row["is_private"] == filters["is_private"]
                and row["is_folder"] == filters["is_folder"]
                and row["owner"] == filters["owner"]
                and not row["attached_to_doctype"]
            ]
            return matches

        updates = []

        def fake_set_value(doctype, name, values, **kwargs):
            updates.append((doctype, name, values))

        with (
            patch("helpdesk.helpdesk.doctype.hd_article.hd_article.get_url", return_value="https://demo.localhost"),
            patch.object(frappe, "get_list", side_effect=fake_get_list),
            patch.object(frappe.db, "set_value", side_effect=fake_set_value),
        ):
            doc.attach_private_files_from_content()

        expected_payload = {
            "attached_to_doctype": "HD Article",
            "attached_to_name": "ART-NEW-1",
            "attached_to_field": "content",
        }
        self.assertEqual(
            updates,
            [
                ("File", "F-OWN", expected_payload),
                ("File", "F-SPACE", expected_payload),
                ("File", "F-ABS", expected_payload),
            ],
        )


class TestKnowledgeBaseAPIs(_BaseArticleTestCase):
    def _fake_get_doc(self, doctype: str, name: str):
        if doctype == "HD Article":
            if name not in self._articles:
                raise frappe.DoesNotExistError(f"HD Article {name} not found")
            return self._articles[name]
        raise KeyError(doctype)

    def _fake_get_list(self, doctype: str, filters=None, fields=None, limit=None, **kwargs):
        user = frappe.session.user
        if doctype == "HD Article Category":
            if not _docperm_allows(self.category_json, user, "read"):
                raise frappe.PermissionError("No read perm on HD Article Category")
            return [frappe._dict(c) for c in self._categories.values()]
        if doctype == "HD Article":
            if not _docperm_allows(self.article_json, user, "read"):
                raise frappe.PermissionError("No read perm on HD Article")
            filters = filters or {}
            allow_internal = can_access_internal_articles(user)
            matched = []
            for art in self._articles.values():
                if not allow_internal and (art.status != "Published" or (art.visibility or "Public") != "Public"):
                    continue
                if "status" in filters and art.status != filters["status"]:
                    continue
                if "category" in filters and art.category != filters["category"]:
                    continue
                matched.append(frappe._dict(art))
            return matched[:limit] if limit else matched
        return []

    def _fake_has_permission(self, doctype: str, ptype: str = "read", throw: bool = False, **kwargs) -> bool:
        target_json = self.category_json if doctype == "HD Article Category" else self.article_json
        allowed = _docperm_allows(target_json, frappe.session.user, ptype)
        if not allowed and throw:
            raise frappe.PermissionError(f"No {ptype} perm on {doctype}")
        return allowed

    def test_get_article_enforces_visibility_and_returns_visibility(self) -> None:
        with (
            patch.object(frappe, "get_doc", side_effect=self._fake_get_doc),
            patch.object(kb_api, "get_user_info_for_avatar", return_value={"name": "Agent"}),
        ):
            for user in INTERNAL_USERS:
                self._set_user(user)
                res_int = kb_api.get_article("ART-PUB-INTERNAL")
                self.assertEqual(res_int["visibility"], "Internal")
                res_draft = kb_api.get_article("ART-DRAFT")
                self.assertEqual(res_draft["status"], "Draft")

            for user in CUSTOMER_USERS:
                self._set_user(user)
                res_pub = kb_api.get_article("ART-PUB-PUBLIC")
                self.assertEqual(res_pub["visibility"], "Public")
                for hidden in ("ART-PUB-INTERNAL", "ART-DRAFT", "ART-ARCHIVED"):
                    with self.subTest(user=user, article=hidden), self.assertRaises(frappe.PermissionError):
                        kb_api.get_article(hidden)

            for user in ("plain@example.com", "Guest", "inactive-agent@example.com"):
                self._set_user(user)
                with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
                    kb_api.get_article("ART-PUB-INTERNAL")

            for user in ("plain@example.com", "Guest"):
                self._set_user(user)
                with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
                    kb_api.get_article("ART-PUB-PUBLIC")

            self._set_user("customer@example.com")
            with self.assertRaises(frappe.PermissionError):
                kb_api.get_article("missing-article")

            self._set_user("agent@example.com")
            with self.assertRaises(frappe.DoesNotExistError):
                kb_api.get_article("missing-article")

    def test_get_categories_hides_internal_only_categories_from_customers(self) -> None:
        with patch.object(frappe, "get_list", side_effect=self._fake_get_list):
            self._set_user("customer@example.com")
            cust_cats = {c["name"]: c["article_count"] for c in kb_api.get_categories()}
            self.assertEqual(cust_cats, {"CAT-PUBLIC": 1, "CAT-MIXED": 1})

            self._set_user("maintainer@example.com")
            maint_cats = {c["name"]: c["article_count"] for c in kb_api.get_categories()}
            self.assertEqual(maint_cats, {"CAT-MIXED": 2, "CAT-PUBLIC": 1, "CAT-INTERNAL": 1})

    def test_get_category_articles_includes_visibility_and_respects_perms(self) -> None:
        with (
            patch.object(frappe, "get_list", side_effect=self._fake_get_list),
            patch.object(kb_api, "get_user_info_for_avatar", return_value={"name": "Agent"}),
        ):
            self._set_user("customer@example.com")
            cust_articles = kb_api.get_category_articles("CAT-MIXED")
            self.assertEqual([a["name"] for a in cust_articles], ["ART-MIXED-PUBLIC"])
            self.assertEqual(cust_articles[0]["visibility"], "Public")

            self._set_user("agent@example.com")
            agent_articles = kb_api.get_category_articles("CAT-MIXED")
            self.assertEqual(
                {a["name"] for a in agent_articles},
                {"ART-MIXED-PUBLIC", "ART-MIXED-INTERNAL"},
            )

    def test_get_category_title_blocks_unprivileged_and_internal_only_for_customers(self) -> None:
        with (
            patch.object(frappe, "has_permission", side_effect=self._fake_has_permission),
            patch.object(frappe, "get_list", side_effect=self._fake_get_list),
        ):
            for outsider in ("Guest", "plain@example.com"):
                self._set_user(outsider)
                with self.assertRaises(frappe.PermissionError):
                    kb_api.get_category_title("CAT-PUBLIC")

            self._set_user("customer@example.com")
            self.assertEqual(kb_api.get_category_title("CAT-PUBLIC"), "Public Docs")
            for hidden_cat in ("CAT-INTERNAL", "CAT-DRAFT"):
                with self.assertRaises(frappe.PermissionError):
                    kb_api.get_category_title(hidden_cat)

            for staff in ("agent@example.com", "maintainer@example.com", "agent-mgr@example.com"):
                self._set_user(staff)
                self.assertEqual(kb_api.get_category_title("CAT-INTERNAL"), "Internal Runbooks")

    def test_increment_views_checks_read_permission(self) -> None:
        updated = []
        with (
            patch.object(frappe, "get_doc", side_effect=self._fake_get_doc),
            patch.object(frappe.db, "set_value", side_effect=lambda *a, **kw: updated.append(a)),
        ):
            self._set_user("customer@example.com")
            for hidden in ("ART-PUB-INTERNAL", "ART-DRAFT", "ART-ARCHIVED", "missing-article"):
                with self.assertRaises(frappe.PermissionError):
                    kb_api.increment_views(hidden)
            self.assertEqual(updated, [])

            kb_api.increment_views("ART-PUB-PUBLIC")
            self.assertEqual(updated, [("HD Article", "ART-PUB-PUBLIC", "views", 6)])

            self._set_user("agent@example.com")
            with self.assertRaises(frappe.DoesNotExistError):
                kb_api.increment_views("missing-article")

    def test_get_article_stats_checks_read_permission(self) -> None:
        with (
            patch.object(frappe, "get_doc", side_effect=self._fake_get_doc),
            patch.object(frappe.db, "count", return_value=2),
        ):
            self._set_user("customer@example.com")
            self.assertEqual(
                article_api.get_article_stats("ART-PUB-PUBLIC"),
                {"views": 5, "likes": 2, "dislikes": 2},
            )
            for denied in ("ART-PUB-INTERNAL", "ART-DRAFT", "ART-ARCHIVED", "missing-article"):
                with self.subTest(article=denied), self.assertRaises(frappe.PermissionError):
                    article_api.get_article_stats(denied)

            self._set_user("inactive-agent@example.com")
            with self.assertRaises(frappe.PermissionError):
                article_api.get_article_stats("ART-PUB-INTERNAL")

            self._set_user("maintainer@example.com")
            self.assertEqual(
                article_api.get_article_stats("ART-PUB-INTERNAL"),
                {"views": 9, "likes": 2, "dislikes": 2},
            )


if __name__ == "__main__":
    unittest.main()
