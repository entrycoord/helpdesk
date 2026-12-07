"""Server-side email drafts: the API of the agent composer (contract: docs/piszkozatok/email-draft-contract.md).

Personas: an agent who owns drafts, another agent, a plain customer, and a System Manager who is not an agent.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, change_settings

from helpdesk.api.config import get_config
from helpdesk.api.email_draft import (
    delete_draft,
    delete_drafts,
    get_draft,
    keep_draft,
    list_drafts,
    my_drafts,
    preview_cleanup,
    save_draft,
)
from helpdesk.extends.email_draft import on_ticket_rename
from helpdesk.helpdesk.doctype.hd_email_draft.hd_email_draft import (
    MAX_ATTACHMENTS,
    MAX_DRAFTS_PER_RECORD,
    draft_settings,
)
from helpdesk.test_utils import (
    backdate_email_draft,
    create_agent,
    create_contact,
    create_user,
    make_email_draft_values,
    make_private_file,
    make_team,
    make_ticket,
)

DRAFT = "HD Email Draft"
AGENT = "hd-draft-agent@example.com"
OTHER_AGENT = "hd-draft-other-agent@example.com"
CUSTOMER = "hd-draft-customer@example.com"
SYSTEM_MANAGER = "hd-draft-sysmgr@example.com"
# every value explicit: a Single stores no default until it is written
ON = {
    "enable_email_drafts": 1,
    "email_draft_autosave": 1,
    "email_draft_autosave_seconds": "5",
    "email_draft_retention_days": 90,
    "email_draft_expiry_warning_days": 14,
}


class EmailDraftTestCase(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        create_agent(AGENT)
        create_agent(OTHER_AGENT)
        create_contact("Draft Customer", CUSTOMER)
        create_user(SYSTEM_MANAGER)
        frappe.get_doc("User", SYSTEM_MANAGER).add_roles("System Manager")

    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 0)
        frappe.db.delete(DRAFT)
        self.ticket = make_ticket(subject="Draft ticket", raised_by=CUSTOMER).name

    def tearDown(self):
        frappe.set_user("Administrator")

    def save(self, user: str = AGENT, ticket: str | None = None, **values) -> dict:
        with self.set_user(user):
            return save_draft(make_email_draft_values(ticket or self.ticket, **values))

    def draft(self, user: str = AGENT, ticket: str | None = None, **values) -> str:
        result = self.save(user, ticket, **values)
        self.assertEqual(result["status"], "saved", result)
        return result["name"]


class TestEmailDraftApi(EmailDraftTestCase):
    def test_save_list_get_roundtrip(self):
        with change_settings("HD Settings", ON):
            name = self.draft(
                subject="Re: Your offer",
                recipients="a@example.com, b@example.com",
                cc="c@example.com",
                signature_mode="user",
                sender="support@example.com",
                content="<p>Hello <b>there</b></p>",
            )
            with self.set_user(AGENT):
                items = list_drafts("HD Ticket", self.ticket)
                draft = get_draft(name)
        self.assertEqual([i["name"] for i in items], [name])
        item = items[0]
        self.assertEqual(item["snippet"], "Hello there")
        self.assertEqual(
            (item["to_first"], item["to_count"], item["cc_count"]),
            ("a@example.com", 2, 1),
        )
        self.assertEqual(
            item["expires_on"], str(frappe.utils.add_days(frappe.utils.today(), 90))
        )
        self.assertFalse(item["expiring_soon"])
        self.assertEqual(draft["subject"], "Re: Your offer")
        self.assertEqual(draft["signature_mode"], "user")
        self.assertEqual(draft["sender"], "support@example.com")
        self.assertEqual(draft["owner"], AGENT)
        self.assertEqual(draft["warnings"], [])
        self.assertEqual(frappe.db.get_value(DRAFT, name, "owner"), AGENT)

    def test_update_returns_new_version_and_keeps_one_draft(self):
        with change_settings("HD Settings", ON):
            first = self.save()
            with self.set_user(AGENT):
                second = save_draft(
                    make_email_draft_values(self.ticket, content="<p>Second text</p>"),
                    name=first["name"],
                    expected_modified=first["modified"],
                    saved_by="Auto",
                )
                items = list_drafts("HD Ticket", self.ticket)
        self.assertEqual(second["status"], "saved")
        self.assertEqual(second["name"], first["name"])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["saved_by"], "Auto")
        self.assertEqual(items[0]["snippet"], "Second text")

    def test_conflict_keeps_the_server_copy(self):
        with change_settings("HD Settings", ON):
            first = self.save(last_edit_source="tab-1")
            with self.set_user(AGENT):
                save_draft(
                    make_email_draft_values(
                        self.ticket,
                        content="<p>Tab one wins</p>",
                        last_edit_source="tab-1",
                    ),
                    name=first["name"],
                    expected_modified=first["modified"],
                )
                stale = save_draft(
                    make_email_draft_values(
                        self.ticket, content="<p>Tab two is late</p>"
                    ),
                    name=first["name"],
                    expected_modified=first["modified"],
                )
                kept = get_draft(first["name"])
        self.assertEqual(stale["status"], "conflict")
        self.assertEqual(stale["server_edit_source"], "tab-1")
        self.assertEqual(stale["server_modified"], kept["modified"])
        self.assertIn("Tab one wins", kept["content"])

    def test_update_without_expected_version_is_refused(self):
        with change_settings("HD Settings", ON):
            first = self.save()
            with self.set_user(AGENT), self.assertRaises(frappe.ValidationError):
                save_draft(make_email_draft_values(self.ticket), name=first["name"])

    def test_empty_new_draft_is_not_stored_and_an_emptied_draft_is_hidden(self):
        with change_settings("HD Settings", ON):
            with self.set_user(AGENT):
                result = save_draft(
                    make_email_draft_values(self.ticket, content="<p><br></p>")
                )
            self.assertEqual(result, {"status": "empty"})
            self.assertEqual(frappe.db.count(DRAFT), 0)

            first = self.save()
            with self.set_user(AGENT):
                save_draft(
                    make_email_draft_values(self.ticket, content="<p></p>"),
                    name=first["name"],
                    expected_modified=first["modified"],
                )
                self.assertEqual(list_drafts("HD Ticket", self.ticket), [])
        self.assertTrue(frappe.db.exists(DRAFT, first["name"]))

    def test_content_is_sanitized_on_the_server(self):
        with change_settings("HD Settings", ON):
            name = self.draft(
                content='<p onclick="x()">Hi</p><script>alert(1)</script><img src=x onerror=alert(1)>'
            )
        content = frappe.db.get_value(DRAFT, name, "content")
        self.assertNotIn("script", content)
        self.assertNotIn("onclick", content)
        self.assertNotIn("onerror", content)
        self.assertIn("Hi", content)

    def test_limits_name_the_cause(self):
        with change_settings("HD Settings", ON):
            with self.assertRaisesRegex(frappe.ValidationError, "too large"):
                self.save(content="<p>" + "x" * 2_100_000 + "</p>")
            with self.assertRaisesRegex(frappe.ValidationError, "To is longer"):
                self.save(recipients="a@example.com," * 1000)
            with self.assertRaisesRegex(frappe.ValidationError, "subject"):
                self.save(subject="s" * 300)
            with self.assertRaisesRegex(frappe.ValidationError, "Unknown draft fields"):
                self.save(contnet="<p>typo</p>")
            with self.assertRaisesRegex(frappe.ValidationError, "must be text"):
                self.save(content=["<p>x</p>"])
            files = [
                make_private_file(AGENT, self.ticket)
                for _ in range(MAX_ATTACHMENTS + 1)
            ]
            with self.assertRaisesRegex(frappe.ValidationError, "attachments at most"):
                self.save(attachments=[{"file": f} for f in files])
        self.assertEqual(frappe.db.count(DRAFT), 0)

    def test_the_twenty_first_draft_on_a_ticket_is_refused_not_dropped(self):
        with change_settings("HD Settings", ON):
            for _ in range(MAX_DRAFTS_PER_RECORD):
                self.draft()
            with self.assertRaisesRegex(
                frappe.ValidationError, "Delete one before saving another"
            ):
                self.save()
            # the limit is per user and per ticket
            self.draft(user=OTHER_AGENT)
            self.draft(ticket=make_ticket(subject="Another", raised_by=CUSTOMER).name)
        self.assertEqual(
            frappe.db.count(DRAFT, {"owner": AGENT, "reference_name": self.ticket}),
            MAX_DRAFTS_PER_RECORD,
        )

    def test_rate_limit(self):
        with (
            change_settings("HD Settings", ON),
            patch("helpdesk.api.email_draft.SAVES_PER_MINUTE", 2),
        ):
            frappe.cache.delete_keys("hd_email_draft_saves")
            self.draft()
            self.draft()
            with self.assertRaises(frappe.RateLimitExceededError):
                self.save()

    def test_switched_off_refuses_saving_and_lists_nothing(self):
        with change_settings("HD Settings", ON):
            name = self.draft()
        with (
            change_settings("HD Settings", {"enable_email_drafts": 0}),
            self.set_user(AGENT),
        ):
            self.assertEqual(list_drafts("HD Ticket", self.ticket), [])
            self.assertEqual(my_drafts(), {"items": [], "total": 0})
            with self.assertRaisesRegex(frappe.ValidationError, "switched off"):
                save_draft(make_email_draft_values(self.ticket))
            # the own draft can still be deleted
            self.assertEqual(delete_draft(name), {"deleted": 1})

    def test_removed_settings_fields_count_as_default_off(self):
        with change_settings("HD Settings", {**ON, "email_draft_retention_days": 30}):
            self.assertEqual(draft_settings().email_draft_retention_days, 30)
        for fieldname in (
            "enable_email_drafts",
            "email_draft_retention_days",
            "email_draft_autosave",
        ):
            frappe.db.delete("Singles", {"doctype": "HD Settings", "field": fieldname})
        settings = draft_settings()
        self.assertEqual(settings.enable_email_drafts, 0)
        self.assertEqual(settings.email_draft_retention_days, 90)
        self.assertEqual(settings.email_draft_autosave, 1)
        with self.set_user(AGENT):
            self.assertEqual(list_drafts("HD Ticket", self.ticket), [])
            with self.assertRaisesRegex(frappe.ValidationError, "switched off"):
                save_draft(make_email_draft_values(self.ticket))

    def test_settings_are_exposed_to_the_composer_and_validated(self):
        with change_settings(
            "HD Settings", {**ON, "email_draft_autosave_seconds": "30"}
        ):
            config = get_config()
        self.assertEqual(
            (config.enable_email_drafts, config.email_draft_autosave_seconds), (1, "30")
        )
        settings = frappe.get_doc("HD Settings")
        settings.enable_email_drafts = 1
        settings.email_draft_retention_days = 10
        settings.email_draft_expiry_warning_days = 10
        with self.assertRaisesRegex(frappe.ValidationError, "shorter"):
            settings.validate_email_drafts()
        settings.email_draft_retention_days = 0
        settings.validate_email_drafts()


class TestEmailDraftPermissions(EmailDraftTestCase):
    def test_another_agent_sees_and_changes_nothing(self):
        with change_settings("HD Settings", ON):
            name = self.draft()
            modified = frappe.db.get_value(DRAFT, name, "modified")
            with self.set_user(OTHER_AGENT):
                self.assertEqual(list_drafts("HD Ticket", self.ticket), [])
                self.assertEqual(my_drafts()["total"], 0)
                with self.assertRaises(frappe.PermissionError):
                    get_draft(name)
                with self.assertRaises(frappe.PermissionError):
                    save_draft(
                        make_email_draft_values(self.ticket),
                        name=name,
                        expected_modified=str(modified),
                    )
                with self.assertRaises(frappe.PermissionError):
                    keep_draft(name)
                with self.assertRaises(frappe.PermissionError):
                    delete_draft(name)
                with self.assertRaises(frappe.PermissionError):
                    delete_drafts([name])
        self.assertTrue(frappe.db.exists(DRAFT, name))

    def test_rest_and_desk_routes_are_closed_too(self):
        with change_settings("HD Settings", ON):
            name = self.draft()
            with self.set_user(OTHER_AGENT):
                self.assertEqual(frappe.get_list(DRAFT, pluck="name"), [])
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(DRAFT, name).check_permission("read")
                self.assertFalse(frappe.client.get_value(DRAFT, "content", name))
                with self.assertRaises(frappe.PermissionError):
                    frappe.delete_doc(DRAFT, name)
                # a forged owner does not put a draft into the other person's list: the draft is the caller's own
                forged = frappe.get_doc(
                    {
                        **make_email_draft_values(self.ticket),
                        "doctype": DRAFT,
                        "owner": AGENT,
                    }
                ).insert()
                self.assertEqual(forged.owner, OTHER_AGENT)
            self.assertEqual(
                frappe.db.get_value(DRAFT, forged.name, "owner"), OTHER_AGENT
            )
            with self.set_user(AGENT):
                self.assertEqual(frappe.get_list(DRAFT, pluck="name"), [name])

    def test_customer_and_plain_user_are_refused(self):
        with change_settings("HD Settings", ON):
            name = self.draft()
            for user in (CUSTOMER, SYSTEM_MANAGER):
                with self.set_user(user):
                    with self.assertRaises(frappe.PermissionError):
                        list_drafts("HD Ticket", self.ticket)
                    with self.assertRaises(frappe.PermissionError):
                        save_draft(make_email_draft_values(self.ticket))
                    with self.assertRaises(frappe.PermissionError):
                        get_draft(name)

    def test_agent_who_may_not_open_the_ticket_cannot_draft_on_it(self):
        team = make_team("Draft Restricted Team", [OTHER_AGENT]).name
        with change_settings(
            "HD Settings", {**ON, "restrict_tickets_by_agent_group": 1}
        ):
            ticket = make_ticket(
                subject="Team ticket", raised_by=CUSTOMER, agent_group=team
            ).name
            mine = self.draft(user=OTHER_AGENT, ticket=ticket)
            with self.set_user(AGENT):
                with self.assertRaises(frappe.PermissionError):
                    list_drafts("HD Ticket", ticket)
                with self.assertRaises(frappe.PermissionError):
                    save_draft(make_email_draft_values(ticket))
            # an agent who loses the right no longer sees the own draft; it stays until its retention ends
            with self.set_user(OTHER_AGENT):
                self.assertEqual(my_drafts()["total"], 1)
            # (the team's assignment rule had assigned the ticket to its only member)
            frappe.db.set_value(
                "HD Ticket",
                ticket,
                {
                    "agent_group": make_team("Draft Other Team", [AGENT]).name,
                    "_assign": "[]",
                },
            )
            with self.set_user(OTHER_AGENT):
                self.assertEqual(my_drafts()["total"], 0)
        self.assertTrue(frappe.db.exists(DRAFT, mine))

    def test_missing_ticket_and_wrong_doctype_look_like_no_access(self):
        with change_settings("HD Settings", ON), self.set_user(AGENT):
            with self.assertRaises(frappe.PermissionError):
                save_draft(make_email_draft_values("999999999"))
            with self.assertRaises(frappe.PermissionError):
                save_draft(
                    make_email_draft_values(self.ticket, reference_doctype="User")
                )
            with self.assertRaises(frappe.PermissionError):
                get_draft("no-such-draft")

    def test_system_manager_may_delete_but_not_read(self):
        with change_settings("HD Settings", ON):
            name = self.draft()
            with self.set_user(SYSTEM_MANAGER):
                self.assertEqual(frappe.get_list(DRAFT, pluck="name"), [])
                with self.assertRaises(frappe.PermissionError):
                    frappe.get_doc(DRAFT, name).check_permission("read")
                self.assertTrue(frappe.has_permission(DRAFT, "delete", doc=name))
            with self.set_user(SYSTEM_MANAGER):
                frappe.delete_doc(DRAFT, name)
        self.assertFalse(frappe.db.exists(DRAFT, name))

    def test_preview_cleanup_is_for_system_managers(self):
        with change_settings("HD Settings", ON):
            with self.set_user(SYSTEM_MANAGER):
                self.assertTrue(preview_cleanup()["enabled"])
            with self.set_user(AGENT), self.assertRaises(frappe.PermissionError):
                preview_cleanup()


class TestEmailDraftRecordsAndFiles(EmailDraftTestCase):
    def test_delete_is_idempotent_and_keeps_files(self):
        file = make_private_file(AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            name = self.draft(attachments=[{"file": file}])
            with self.set_user(AGENT):
                self.assertEqual(delete_draft(name), {"deleted": 1})
                self.assertEqual(delete_draft(name), {"deleted": 0})
                self.assertEqual(delete_drafts([name, "never-existed"]), {"deleted": 0})
        self.assertTrue(frappe.db.exists("File", file))

    def test_deleting_the_ticket_deletes_its_drafts_and_never_blocks(self):
        file = make_private_file(AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            name = self.draft(attachments=[{"file": file}])
            other = self.draft(user=OTHER_AGENT)
        frappe.delete_doc("HD Ticket", self.ticket, force=True)
        self.assertFalse(frappe.db.exists(DRAFT, name))
        self.assertFalse(frappe.db.exists(DRAFT, other))
        self.assertFalse(
            frappe.db.exists("HD Email Draft Attachment", {"parent": name})
        )

    def test_renaming_the_ticket_moves_the_drafts(self):
        with change_settings("HD Settings", ON):
            name = self.draft()
        doc = frappe.get_doc("HD Ticket", self.ticket)
        on_ticket_rename(doc, "after_rename", self.ticket, "1234567")
        self.assertEqual(frappe.db.get_value(DRAFT, name, "reference_name"), "1234567")

    def test_attachments_are_re_read_from_the_file_record(self):
        mine = make_private_file(AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            name = self.draft(
                attachments=[
                    {"file": mine, "file_name": "forged.exe", "file_url": "/etc/passwd"}
                ]
            )
            row = frappe.get_doc(DRAFT, name).attachments[0]
            self.assertEqual(row.file, mine)
            self.assertEqual(
                row.file_url, frappe.db.get_value("File", mine, "file_url")
            )
            self.assertNotEqual(row.file_name, "forged.exe")
            self.assertEqual(row.is_private, 1)

    def test_missing_file_is_dropped_with_a_warning_and_resume_reports_it(self):
        gone = make_private_file(AGENT, self.ticket)
        kept = make_private_file(AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            name = self.draft(attachments=[{"file": gone}, {"file": kept}])
            frappe.delete_doc("File", gone, force=True)
            with self.set_user(AGENT):
                draft = get_draft(name)
                self.assertEqual(draft["warnings"], ["attachment_missing"])
                self.assertEqual(
                    [(a["file"], a["exists"]) for a in draft["attachments"]],
                    [(gone, False), (kept, True)],
                )
            # a file deleted before the save is dropped and reported
            result = self.save(attachments=[{"file": gone}, {"file": kept}])
        self.assertEqual(result["status"], "saved")
        self.assertEqual(result["warnings"], ["attachment_missing"])
        self.assertEqual(
            [r.file for r in frappe.get_doc(DRAFT, result["name"]).attachments], [kept]
        )

    def test_a_file_of_someone_else_cannot_be_put_into_a_draft(self):
        foreign = make_private_file(OTHER_AGENT)
        with (
            change_settings("HD Settings", ON),
            self.assertRaises(frappe.PermissionError),
        ):
            self.save(attachments=[{"file": foreign}])
        # a file already attached to the ticket may be used by any agent who can open the ticket
        shared = make_private_file(OTHER_AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            self.draft(attachments=[{"file": shared}])

    def test_resume_warns_about_a_missing_parent_mail_and_template(self):
        with change_settings("HD Settings", ON):
            name = self.draft(
                in_reply_to="no-such-communication", email_template="No Such Template"
            )
            with self.set_user(AGENT):
                draft = get_draft(name)
        self.assertEqual(
            draft["warnings"], ["email_template_missing", "in_reply_to_missing"]
        )
        self.assertIn("looking into it", draft["content"])

    def test_my_drafts_spans_tickets_newest_first(self):
        second = make_ticket(subject="Second ticket", raised_by=CUSTOMER).name
        with change_settings("HD Settings", ON):
            older = self.draft()
            newer = self.draft(ticket=second)
            backdate_email_draft(older, 2)
            with self.set_user(AGENT):
                result = my_drafts()
                page = my_drafts(limit=1, start=1)
        self.assertEqual([i["name"] for i in result["items"]], [newer, older])
        self.assertEqual(result["items"][0]["title"], "Second ticket")
        self.assertEqual(result["total"], 2)
        self.assertEqual([i["name"] for i in page["items"]], [older])

    def test_keep_restarts_the_expiry_clock_without_changing_the_version(self):
        with change_settings("HD Settings", {**ON, "email_draft_retention_days": 30}):
            name = self.draft()
            backdate_email_draft(name, 20, expiry_warned_on=frappe.utils.now_datetime())
            modified = str(frappe.db.get_value(DRAFT, name, "modified"))
            with self.set_user(AGENT):
                before = list_drafts("HD Ticket", self.ticket)[0]
                kept = keep_draft(name)
                after = list_drafts("HD Ticket", self.ticket)[0]
        self.assertTrue(before["expiring_soon"])
        self.assertFalse(after["expiring_soon"])
        self.assertEqual(
            kept["expires_on"], str(frappe.utils.add_days(frappe.utils.today(), 30))
        )
        self.assertEqual(str(frappe.db.get_value(DRAFT, name, "modified")), modified)
        self.assertIsNone(frappe.db.get_value(DRAFT, name, "expiry_warned_on"))

    def test_retention_zero_keeps_drafts_for_ever(self):
        with change_settings("HD Settings", {**ON, "email_draft_retention_days": 0}):
            name = self.draft()
            backdate_email_draft(name, 5000)
            with self.set_user(AGENT):
                item = list_drafts("HD Ticket", self.ticket)[0]
        self.assertEqual((item["expires_on"], item["expiring_soon"]), (None, False))
