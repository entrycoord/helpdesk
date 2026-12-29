"""Unit tests for Package 4 (HD-08, HD-09, HD-10, HD-11) without DB mutations."""

import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from helpdesk.api import knowledge_base as kb_api
from helpdesk.extends import comment as comment_ext
from helpdesk.helpdesk.doctype.hd_settings.helpers import get_default_email_content
from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import HDTicket
from helpdesk.ticket_fields import TicketFields

APPS_HELP = Path(__file__).resolve().parent.parent
HD_TICKET_JSON = APPS_HELP / "helpdesk" / "doctype" / "hd_ticket" / "hd_ticket.json"
HD_SETTINGS_JSON = APPS_HELP / "helpdesk" / "doctype" / "hd_settings" / "hd_settings.json"


def _load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


class _StandaloneFrappeTestCase(unittest.TestCase):
    """Provides isolated frappe.local and translation stubs without a DB site."""

    def setUp(self) -> None:
        super().setUp()
        frappe.local.flags = frappe._dict()
        frappe.local.message_log = []
        frappe.local.lang = "en"
        frappe.local.request = None
        self.addCleanup(self._cleanup_frappe_local)

        translations_patch = patch(
            "frappe.translate.get_all_translations", return_value={}
        )
        translations_patch.start()
        self.addCleanup(translations_patch.stop)

    @staticmethod
    def _cleanup_frappe_local() -> None:
        for attr in ("flags", "message_log", "lang", "request", "session"):
            if hasattr(frappe.local, attr):
                delattr(frappe.local, attr)


class TestKBVersionHistoryAndRestore(_StandaloneFrappeTestCase):
    """HD-08: Version listing & safe Draft restore for HD Article."""

    def test_get_article_versions_denies_customer_and_guest(self) -> None:
        with patch.object(kb_api, "can_access_internal_articles", return_value=False):
            with self.assertRaises(frappe.PermissionError):
                kb_api.get_article_versions("ART-001")

    def test_restore_article_version_denies_customer_and_guest(self) -> None:
        with patch.object(kb_api, "can_access_internal_articles", return_value=False):
            with self.assertRaises(frappe.PermissionError):
                kb_api.restore_article_version("ART-001", "VER-001")

    def test_get_article_versions_parses_changes_and_maps_owner(self) -> None:
        article_doc = MagicMock(name="ART-001")
        article_doc.name = "ART-001"
        rows = [
            frappe._dict(
                name="VER-002",
                owner="agent@example.com",
                creation="2026-12-03 10:00:00",
                data=json.dumps(
                    {
                        "changed": [
                            ["title", "Old Title", "New Title"],
                            ["status", "Draft", "Published"],
                        ]
                    }
                ),
            )
        ]

        with (
            patch.object(kb_api, "can_access_internal_articles", return_value=True),
            patch.object(kb_api, "_get_readable_article", return_value=article_doc),
            patch("frappe.get_all", return_value=rows) as mock_get_all,
            patch.object(
                kb_api,
                "get_user_info_for_avatar",
                return_value={"name": "Agent One", "image": None},
            ),
        ):
            result = kb_api.get_article_versions("ART-001")

        mock_get_all.assert_called_once()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "VER-002")
        self.assertEqual(result[0]["owner"]["name"], "Agent One")
        self.assertEqual(
            result[0]["changes"],
            [
                {"field": "title", "old": "Old Title", "new": "New Title"},
                {"field": "status", "old": "Draft", "new": "Published"},
            ],
        )

    def test_restore_article_version_restores_safe_fields_to_draft_and_ignores_status(
        self,
    ) -> None:
        article_doc = frappe._dict(
            doctype="HD Article",
            name="ART-001",
            title="Current Title",
            content="<p>Current</p>",
            category="CAT-NEW",
            visibility="Public",
            status="Published",
        )
        article_doc.check_permission = MagicMock()
        article_doc.save = MagicMock()

        version_doc = frappe._dict(
            doctype="Version",
            name="VER-001",
            ref_doctype="HD Article",
            docname="ART-001",
            data=json.dumps(
                {
                    "changed": [
                        ["title", "Previous Title", "Current Title"],
                        ["content", "<p>Previous</p>", "<p>Current</p>"],
                        ["category", "Old Category Name", "New Category Name"],
                        ["visibility", "Private", "Public"],
                        ["status", "Közzétéve", "Piszkozat"],
                    ]
                }
            ),
        )

        def get_doc_side_effect(doctype, name):
            if doctype == "HD Article" and name == "ART-001":
                return article_doc
            if doctype == "Version" and name == "VER-001":
                return version_doc
            raise AssertionError(f"Unexpected get_doc({doctype}, {name})")

        def db_get_value_side_effect(doctype, filters, fieldname):
            if (
                doctype == "HD Article Category"
                and filters == {"category_name": "Old Category Name"}
                and fieldname == "name"
            ):
                return "CAT-OLD"
            return None

        fake_db = SimpleNamespace(
            exists=lambda doctype, name: None,
            get_value=db_get_value_side_effect,
        )

        with (
            patch.object(kb_api, "can_access_internal_articles", return_value=True),
            patch("frappe.get_doc", side_effect=get_doc_side_effect),
            patch.object(frappe, "db", fake_db),
        ):
            res = kb_api.restore_article_version("ART-001", "VER-001")

        article_doc.check_permission.assert_called_once_with("write")
        article_doc.save.assert_called_once()
        self.assertEqual(article_doc.title, "Previous Title")
        self.assertEqual(article_doc.content, "<p>Previous</p>")
        self.assertEqual(article_doc.category, "CAT-OLD")
        self.assertEqual(article_doc.visibility, "Private")
        self.assertEqual(article_doc.status, "Draft")
        self.assertEqual(res["status"], "Draft")
        self.assertEqual(
            res["restored_fields"], ["title", "content", "category", "visibility"]
        )

    def test_restore_article_version_rejects_cross_document_version(self) -> None:
        article_doc = frappe._dict(doctype="HD Article", name="ART-001")
        article_doc.check_permission = MagicMock()
        version_doc = frappe._dict(
            doctype="Version",
            name="VER-OTHER",
            ref_doctype="HD Article",
            docname="ART-999",
            data="{}",
        )

        def get_doc_side_effect(doctype, name):
            return article_doc if doctype == "HD Article" else version_doc

        with (
            patch.object(kb_api, "can_access_internal_articles", return_value=True),
            patch("frappe.get_doc", side_effect=get_doc_side_effect),
        ):
            with self.assertRaises(frappe.ValidationError):
                kb_api.restore_article_version("ART-001", "VER-OTHER")


class TestAssignedAgentsAndEmailTemplates(_StandaloneFrappeTestCase):
    """HD-09: Role-based get_assigned_agents() and translatable fallback emails."""

    def test_get_assigned_agents_resolves_role_based_and_filters_invalid_users(
        self,
    ) -> None:
        ticket = HDTicket.__new__(HDTicket)
        assigned_pool = [
            "role-agent@example.com",
            "inactive-hd-agent@example.com",
            "disabled-agent@example.com",
            "customer@example.com",
            "maintainer@example.com",
            "Guest",
        ]
        enabled_pool = [
            "role-agent@example.com",
            "inactive-hd-agent@example.com",
            "customer@example.com",
            "maintainer@example.com",
        ]
        roles_map = {
            "role-agent@example.com": ["Agent"],
            "inactive-hd-agent@example.com": ["Agent", "Helpdesk Maintainer"],
            "customer@example.com": ["HD Customer"],
            "maintainer@example.com": ["Helpdesk Maintainer"],
        }
        hd_agent_active = {
            "role-agent@example.com": None,
            "inactive-hd-agent@example.com": 0,
            "customer@example.com": None,
            "maintainer@example.com": None,
        }

        def db_get_value_side_effect(doctype, name, fieldname):
            if doctype == "HD Agent" and fieldname == "is_active":
                return hd_agent_active.get(name)
            return None

        fake_db = SimpleNamespace(get_value=db_get_value_side_effect)

        with (
            patch.object(HDTicket, "get_assigned_users", return_value=set(assigned_pool)),
            patch("frappe.get_all", return_value=enabled_pool),
            patch("frappe.get_roles", side_effect=lambda u: roles_map.get(u, [])),
            patch.object(frappe, "db", fake_db),
        ):
            result = ticket.get_assigned_agents()

        names = {a.name for a in result}
        self.assertEqual(names, {"role-agent@example.com", "maintainer@example.com"})
        self.assertTrue(all(a.get("name") == a.name for a in result))

    def test_default_email_templates_call_translate_and_preserve_jinja(self) -> None:
        from helpdesk.helpdesk.doctype.hd_settings import helpers

        seen_strings: list[str] = []

        def fake_translate(text: str) -> str:
            seen_strings.append(text)
            return f"HU:{text}"

        with patch.object(helpers, "_", side_effect=fake_translate):
            feedback = get_default_email_content("share_feedback")
            ack = get_default_email_content("acknowledgement")
            reply_agent = get_default_email_content("reply_to_agents")
            reply_via = get_default_email_content("reply_via_agent")

        self.assertTrue(len(seen_strings) > 0)
        self.assertIn("{{ doc.name }}", feedback)
        self.assertIn("{{ url }}", feedback)
        self.assertIn("{{ doc.name }}", ack)
        self.assertIn("{{ doc.subject }}", ack)
        self.assertIn("{{ doc.name }}", reply_agent)
        self.assertIn("{{ message }}", reply_agent)
        self.assertIn("{{ ticket_url }}", reply_agent)
        self.assertIn("{{ doc.name }}", reply_via)
        self.assertIn("{{ message }}", reply_via)
        self.assertIn("{{ ticket_url }}", reply_via)
        self.assertIn("HU:Hello,", feedback)
        self.assertIn("HU:View in Portal", reply_via)


class TestInternalCommentNotifications(_StandaloneFrappeTestCase):
    """HD-10: Configurable internal comment notifications with deduplication."""

    def _make_comment_doc(
        self,
        owner: str = "author@example.com",
        content: str = "<p>Internal note</p>",
        reference_doctype: str = "HD Ticket",
        comment_type: str = "Comment",
    ):
        return frappe._dict(
            name="COMM-001",
            owner=owner,
            content=content,
            reference_doctype=reference_doctype,
            reference_name="HD-0001",
            comment_type=comment_type,
        )

    def test_notifies_assigned_agents_skips_author_mentions_and_non_agents(
        self,
    ) -> None:
        doc = self._make_comment_doc(
            owner="author@example.com",
            content=(
                '<p>Heads up <span class="mention" data-type="mention" '
                'data-id="mentioned@example.com" data-label="Mentioned">@mentioned</span></p>'
            ),
        )
        ticket = frappe._dict(name="HD-0001")
        ticket.get_assigned_agents = MagicMock(
            return_value=[
                frappe._dict(name="author@example.com"),
                frappe._dict(name="mentioned@example.com"),
                frappe._dict(name="agent2@example.com"),
                frappe._dict(name="customer@example.com"),
            ]
        )
        fake_db = SimpleNamespace(get_single_value=lambda dt, field: 1)

        with (
            patch.object(frappe, "db", fake_db),
            patch("frappe.get_doc", return_value=ticket),
            patch.object(
                comment_ext,
                "is_agent",
                side_effect=lambda u: u != "customer@example.com",
            ),
            patch.object(comment_ext, "notify_ticket_comment") as mock_notify,
            patch.object(frappe, "session", frappe._dict(user="author@example.com")),
        ):
            comment_ext.after_insert(doc)

        mock_notify.assert_called_once_with(
            doc, "HD-0001", ["agent2@example.com"], author="author@example.com"
        )

    def test_skips_when_setting_disabled(self) -> None:
        doc = self._make_comment_doc()
        fake_db = SimpleNamespace(get_single_value=lambda dt, field: 0)

        with (
            patch.object(frappe, "db", fake_db),
            patch("frappe.get_doc") as mock_get_doc,
            patch.object(comment_ext, "notify_ticket_comment") as mock_notify,
        ):
            comment_ext.after_insert(doc)

        mock_get_doc.assert_not_called()
        mock_notify.assert_not_called()

    def test_notify_ticket_comment_enqueues_expected_notification_log(self) -> None:
        from helpdesk import notifications

        comment = frappe._dict(name="COMM-009", owner="author@example.com")
        with (
            patch.object(notifications, "get_fullname", return_value="Author Name"),
            patch.object(
                notifications, "enqueue_create_notification"
            ) as mock_enqueue,
            patch.object(notifications, "_", side_effect=lambda s: s),
        ):
            notifications.notify_ticket_comment(
                comment, "HD-0042", ["agent2@example.com"]
            )

        mock_enqueue.assert_called_once()
        users, payload = mock_enqueue.call_args.args
        self.assertEqual(users, ["agent2@example.com"])
        self.assertEqual(payload["type"], "Alert")
        self.assertEqual(payload["document_type"], "HD Ticket")
        self.assertEqual(payload["document_name"], "HD-0042")
        self.assertEqual(payload["source_doctype"], "Comment")
        self.assertEqual(payload["source_name"], "COMM-009")
        self.assertEqual(payload["from_user"], "author@example.com")
        self.assertEqual(payload["subject"], "Author Name commented on ticket #HD-0042")
        self.assertEqual(payload["app"], "helpdesk")


class TestTargetDateAndSchema(_StandaloneFrappeTestCase):
    """HD-11 & schema checks: target_date agent-only, SLA-independent, bumped timestamps."""

    def test_schemas_have_expected_fields_and_modified_timestamps(self) -> None:
        ticket_json = _load_json(HD_TICKET_JSON)
        settings_json = _load_json(HD_SETTINGS_JSON)

        # migrate only reloads a doctype whose stamp is newer than the site's; a merge bumps it again
        self.assertGreaterEqual(ticket_json["modified"], "2026-12-03 15:00:00.000000")
        self.assertGreaterEqual(settings_json["modified"], "2026-12-03 15:00:00.000000")

        target_field = next(
            (f for f in ticket_json["fields"] if f["fieldname"] == "target_date"), None
        )
        self.assertIsNotNone(target_field)
        self.assertEqual(target_field["fieldtype"], "Date")
        self.assertEqual(target_field["permlevel"], 8)
        self.assertEqual(target_field.get("in_standard_filter"), 1)

        perm8_roles = {
            p["role"]: (p.get("read", 0), p.get("write", 0))
            for p in ticket_json["permissions"]
            if p.get("permlevel") == 8
        }
        self.assertEqual(perm8_roles.get("Agent"), (1, 1))
        self.assertEqual(perm8_roles.get("Agent Manager"), (1, 1))
        self.assertEqual(perm8_roles.get("System Manager"), (1, 1))
        self.assertNotIn("HD Customer", perm8_roles)
        self.assertNotIn("HD Customer Manager", perm8_roles)

        notify_field = next(
            (
                f
                for f in settings_json["fields"]
                if f["fieldname"] == "notify_assigned_agents_on_comment"
            ),
            None,
        )
        self.assertIsNotNone(notify_field)
        self.assertEqual(notify_field["fieldtype"], "Check")
        self.assertEqual(notify_field["default"], "1")

    def test_clear_sla_fields_preserves_target_date(self) -> None:
        ticket = HDTicket.__new__(HDTicket)
        ticket.sla = "Standard"
        ticket.response_by = "2026-12-04 10:00:00"
        ticket.resolution_by = "2026-12-05 10:00:00"
        ticket.on_hold_since = None
        ticket.status_category = "Open"
        ticket.agreement_status = "First Response Due"
        ticket.target_date = "2026-12-20"

        ticket.clear_sla_fields()

        self.assertIsNone(ticket.sla)
        self.assertEqual(ticket.target_date, "2026-12-20")

    def test_ticket_fields_exposes_target_date_to_agent_only(self) -> None:
        ticket_json = _load_json(HD_TICKET_JSON)
        fields = [
            f
            for f in ticket_json["fields"]
            if f["fieldtype"] not in ("Section Break", "Column Break", "Tab Break")
        ]
        all_columns = [f["fieldname"] for f in fields]
        customer_permitted = [
            f["fieldname"] for f in fields if f.get("permlevel", 0) <= 7
        ]

        meta = SimpleNamespace(get_valid_columns=lambda: all_columns)

        with (
            patch("frappe.get_meta", return_value=meta),
            patch("frappe.get_all", return_value=[]),
            patch("helpdesk.ticket_fields.is_agent", return_value=True),
            patch("frappe.model.get_permitted_fields", return_value=all_columns),
        ):
            agent_layout = [f.fieldname for f in TicketFields().get_layout()]
            agent_ticket = TicketFields().strip_hidden_fields(
                {"subject": "S", "target_date": "2026-12-20"}
            )

        self.assertIn("target_date", agent_layout)
        self.assertEqual(agent_ticket.get("target_date"), "2026-12-20")

        with (
            patch("frappe.get_meta", return_value=meta),
            patch("frappe.get_all", return_value=[]),
            patch("helpdesk.ticket_fields.is_agent", return_value=False),
            patch("frappe.model.get_permitted_fields", return_value=customer_permitted),
        ):
            customer_layout = [f.fieldname for f in TicketFields().get_layout()]
            customer_ticket = TicketFields().strip_hidden_fields(
                {"subject": "S", "target_date": "2026-12-20"}
            )

        self.assertNotIn("target_date", customer_layout)
        self.assertNotIn("target_date", customer_ticket)


if __name__ == "__main__":
    unittest.main()
