# Copyright (c) 2025, Frappe Technologies and Contributors
# See license.txt

import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import frappe
from helpdesk.helpdesk.doctype.hd_ticket_status.hd_ticket_status import HDTicketStatus

MODULE_PATH = "helpdesk.helpdesk.doctype.hd_ticket_status.hd_ticket_status"


def _raise_validation_error(message, *args, **kwargs):
    raise frappe.ValidationError(message)


class TestHDTicketStatus(unittest.TestCase):
    def _make_status(
        self,
        *,
        name="Open",
        enabled=1,
        category="Open",
        color="Green",
        order=1,
        changed=None,
        before_save=None,
        is_new=False,
    ):
        changed_fields = set(changed or ())
        doc = HDTicketStatus.__new__(HDTicketStatus)
        doc.name = name
        doc.enabled = enabled
        doc.category = category
        doc.color = color
        doc.order = order
        doc.is_new = lambda: is_new
        doc.has_value_changed = lambda field: field in changed_fields
        doc.get_doc_before_save = lambda: before_save
        return doc

    def _run_with_mocks(self, fn, *, db=None):
        mock_db = db or MagicMock()
        with patch(f"{MODULE_PATH}._", side_effect=lambda text: text), patch(
            "frappe.throw", side_effect=_raise_validation_error
        ), patch.object(frappe, "db", mock_db):
            return fn(mock_db)

    def test_closed_noop_save_allowed(self):
        before = SimpleNamespace(name="Closed", category="Resolved")
        doc = self._make_status(
            name="Closed", category="Resolved", before_save=before, changed=set()
        )
        self._run_with_mocks(lambda _: doc.validate_closed_status_change())

    def test_closed_color_and_order_only_allowed(self):
        before = SimpleNamespace(name="Closed", category="Resolved")
        doc = self._make_status(
            name="Closed",
            category="Resolved",
            before_save=before,
            changed={"color", "order"},
        )
        self._run_with_mocks(lambda _: doc.validate_closed_status_change())

    def test_closed_protected_field_alone_blocked(self):
        before = SimpleNamespace(name="Closed", category="Resolved")
        for field in HDTicketStatus.CLOSED_PROTECTED_FIELDS:
            with self.subTest(field=field):
                doc = self._make_status(
                    name="Closed",
                    category="Resolved",
                    before_save=before,
                    changed={field},
                )
                with self.assertRaises(frappe.ValidationError):
                    self._run_with_mocks(lambda _: doc.validate_closed_status_change())

    def test_closed_protected_field_combined_with_color_or_order_blocked(self):
        before = SimpleNamespace(name="Closed", category="Resolved")
        for field in HDTicketStatus.CLOSED_PROTECTED_FIELDS:
            with self.subTest(field=field):
                doc = self._make_status(
                    name="Closed",
                    category="Resolved",
                    before_save=before,
                    changed={field, "color", "order"},
                )
                with self.assertRaises(frappe.ValidationError):
                    self._run_with_mocks(lambda _: doc.validate_closed_status_change())

    def test_editing_already_disabled_status_skips_disable_checks(self):
        doc = self._make_status(
            name="Legacy",
            enabled=0,
            category="Paused",
            changed={"color", "order"},
        )
        mock_db = MagicMock()
        self._run_with_mocks(lambda _: doc.validate_disabling_status(), db=mock_db)
        mock_db.count.assert_not_called()
        mock_db.exists.assert_not_called()
        mock_db.get_single_value.assert_not_called()

    def test_disabling_last_enabled_status_in_category_blocked(self):
        doc = self._make_status(
            name="Open",
            enabled=0,
            category="Open",
            changed={"enabled"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 0
        with self.assertRaises(frappe.ValidationError):
            self._run_with_mocks(lambda _: doc.validate_disabling_status(), db=mock_db)

    def test_disabling_status_linked_in_sla_blocked(self):
        doc = self._make_status(
            name="Triage",
            enabled=0,
            category="Open",
            changed={"enabled"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 1
        mock_db.exists.side_effect = ["Default SLA", None]
        with self.assertRaises(frappe.ValidationError):
            self._run_with_mocks(lambda _: doc.validate_disabling_status(), db=mock_db)

    def test_disabling_status_linked_in_hd_settings_blocked(self):
        doc = self._make_status(
            name="Triage",
            enabled=0,
            category="Open",
            changed={"enabled"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 1
        mock_db.exists.return_value = None
        mock_db.get_single_value.side_effect = ["Triage", "Open"]
        with self.assertRaises(frappe.ValidationError):
            self._run_with_mocks(lambda _: doc.validate_disabling_status(), db=mock_db)

    def test_disabling_unreferenced_status_with_other_enabled_allowed(self):
        doc = self._make_status(
            name="Waiting",
            enabled=0,
            category="Paused",
            changed={"enabled"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 1
        mock_db.exists.return_value = None
        mock_db.get_single_value.return_value = "Open"
        self._run_with_mocks(lambda _: doc.validate_disabling_status(), db=mock_db)

    def test_moving_last_status_out_of_category_blocked(self):
        before = SimpleNamespace(name="Open", category="Open")
        doc = self._make_status(
            name="Open",
            category="Paused",
            before_save=before,
            changed={"category"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 0
        with self.assertRaises(frappe.ValidationError):
            self._run_with_mocks(
                lambda _: doc.validate_required_categories(), db=mock_db
            )

    def test_moving_open_status_linked_in_hd_settings_out_of_open_blocked(self):
        before = SimpleNamespace(name="Open", category="Open")
        doc = self._make_status(
            name="Open",
            category="Paused",
            before_save=before,
            changed={"category"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 1
        mock_db.exists.return_value = None
        mock_db.get_single_value.side_effect = ["Open", "Reopened"]
        with self.assertRaises(frappe.ValidationError):
            self._run_with_mocks(
                lambda _: doc.validate_required_categories(), db=mock_db
            )

    def test_moving_open_status_linked_in_sla_out_of_open_blocked(self):
        before = SimpleNamespace(name="Triage", category="Open")
        doc = self._make_status(
            name="Triage",
            category="Resolved",
            before_save=before,
            changed={"category"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 1
        mock_db.exists.side_effect = [None, "VIP SLA"]
        with self.assertRaises(frappe.ValidationError):
            self._run_with_mocks(
                lambda _: doc.validate_required_categories(), db=mock_db
            )

    def test_moving_unreferenced_open_status_with_other_open_allowed(self):
        before = SimpleNamespace(name="Triage", category="Open")
        doc = self._make_status(
            name="Triage",
            category="Paused",
            before_save=before,
            changed={"category"},
        )
        mock_db = MagicMock()
        mock_db.count.return_value = 1
        mock_db.exists.return_value = None
        mock_db.get_single_value.return_value = "Open"
        self._run_with_mocks(lambda _: doc.validate_required_categories(), db=mock_db)


class TestTicketMetadataTranslationSchema(unittest.TestCase):
    def test_translated_doctype_and_modified_updated(self):
        doctype_dir = Path(__file__).resolve().parents[1]
        targets = (
            doctype_dir / "hd_ticket_status" / "hd_ticket_status.json",
            doctype_dir / "hd_ticket_type" / "hd_ticket_type.json",
            doctype_dir / "hd_ticket_priority" / "hd_ticket_priority.json",
        )
        for path in targets:
            with self.subTest(path=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(data.get("translated_doctype"), 1)
                self.assertGreaterEqual(
                    data.get("modified"), "2026-12-03 14:45:00.000000"
                )

        status_data = json.loads(targets[0].read_text(encoding="utf-8"))
        fields_by_name = {f["fieldname"]: f for f in status_data["fields"]}
        self.assertEqual(fields_by_name["label_agent"].get("translatable"), 1)
        self.assertEqual(fields_by_name["label_customer"].get("translatable"), 1)
