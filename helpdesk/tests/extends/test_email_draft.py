"""The protected retention job of email drafts (contract section 5): warn before deleting, log first, all or nothing,
notify one summary, never touch a File."""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, change_settings

from helpdesk.api.email_draft import save_draft
from helpdesk.extends import email_draft as job
from helpdesk.extends.email_draft import (
    LOG,
    cleanup_expired_drafts,
    delete_planned,
    plan_cleanup,
)
from helpdesk.test_utils import (
    backdate_email_draft,
    create_agent,
    create_contact,
    create_user,
    make_email_draft_values,
    make_private_file,
    make_ticket,
)

DRAFT = "HD Email Draft"
AGENT = "hd-clean-agent@example.com"
OTHER_AGENT = "hd-clean-other@example.com"
CUSTOMER = "hd-clean-customer@example.com"
NOTIFIED = "hd-clean-notified@example.com"
SYSTEM_MANAGER = "hd-clean-sysmgr@example.com"
NOTICE_SUBJECT = "Email draft cleanup%"
RETENTION = 30
WARNING = 7
ON = {
    "enable_email_drafts": 1,
    "email_draft_autosave": 1,
    "email_draft_autosave_seconds": "5",
    "email_draft_retention_days": RETENTION,
    "email_draft_expiry_warning_days": WARNING,
}


class TestEmailDraftCleanup(IntegrationTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        create_agent(AGENT)
        create_agent(OTHER_AGENT)
        create_contact("Clean Customer", CUSTOMER)
        create_user(NOTIFIED)
        create_user(SYSTEM_MANAGER)
        frappe.get_doc("User", SYSTEM_MANAGER).add_roles("System Manager")

    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.delete(DRAFT)
        frappe.db.delete(LOG)
        frappe.db.delete("Notification Log", {"subject": ["like", NOTICE_SUBJECT]})
        self.set_notified(users=[NOTIFIED], roles=[])
        self.ticket = make_ticket(subject="Cleanup ticket", raised_by=CUSTOMER).name
        self.addCleanup(self.set_notified, users=[], roles=[])

    def tearDown(self):
        frappe.set_user("Administrator")

    @staticmethod
    def set_notified(users: list[str], roles: list[str]) -> None:
        settings = frappe.get_doc("HD Settings")
        settings.set("email_draft_notify_users", [{"user": u} for u in users])
        settings.set("email_draft_notify_roles", [{"role": r} for r in roles])
        settings.save(ignore_permissions=True)

    def draft(self, age: float = 0, user: str = AGENT, **values) -> str:
        with self.set_user(user):
            result = save_draft(make_email_draft_values(self.ticket, **values))
        name = result["name"]
        if age:
            backdate_email_draft(name, age)
        return name

    @staticmethod
    def notices(fields=None, **filters):
        """The cleanup notifications, with or without the link to the log (found by subject)."""
        return frappe.get_all(
            "Notification Log",
            {"subject": ["like", NOTICE_SUBJECT], **filters},
            fields or ["for_user"],
        )

    def names(self, items: list[dict]) -> set[str]:
        return {item["name"] for item in items}

    def test_off_does_nothing_and_plans_nothing(self):
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 5)
        with change_settings("HD Settings", {**ON, "enable_email_drafts": 0}):
            self.assertFalse(plan_cleanup()["enabled"])
            cleanup_expired_drafts()
        self.assertTrue(frappe.db.exists(DRAFT, name))
        self.assertEqual(frappe.db.count(LOG), 0)

    def test_plan_sorts_drafts_by_age(self):
        with change_settings("HD Settings", ON):
            fresh = self.draft(age=1)
            entering = self.draft(age=RETENTION - 3)
            expired_unwarned = self.draft(age=RETENTION + 2)
            expired_warned = self.draft(age=RETENTION + 2)
            backdate_email_draft(
                expired_warned,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(frappe.utils.now_datetime(), -1),
            )
            warned_today = self.draft(age=RETENTION + 2)
            backdate_email_draft(
                warned_today,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.now_datetime(),
            )
            plan = plan_cleanup()
        self.assertEqual(self.names(plan["to_delete"]), {expired_warned})
        self.assertEqual(self.names(plan["warned"]), {entering, expired_unwarned})
        self.assertEqual(plan["kept_by_rule"], 1)
        self.assertNotIn(
            fresh, self.names(plan["to_delete"]) | self.names(plan["warned"])
        )
        reason = {i["name"]: i["reason"] for i in plan["to_delete"]}
        self.assertEqual(reason[expired_warned], "expired")

    def test_a_warning_older_than_the_last_change_does_not_count(self):
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 2)
            # warned long ago, then the person edited the draft and let it age again
            backdate_email_draft(
                name,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(
                    frappe.utils.now_datetime(), -(RETENTION + 20)
                ),
            )
            plan = plan_cleanup()
        self.assertEqual(plan["to_delete"], [])
        self.assertEqual(self.names(plan["warned"]), {name})

    def test_without_a_warning_period_expired_drafts_are_deleted_at_once(self):
        with change_settings(
            "HD Settings", {**ON, "email_draft_expiry_warning_days": 0}
        ):
            name = self.draft(age=RETENTION + 1)
            self.assertEqual(self.names(plan_cleanup()["to_delete"]), {name})

    def test_retention_zero_keeps_everything_but_empty_drafts(self):
        with change_settings("HD Settings", {**ON, "email_draft_retention_days": 0}):
            old = self.draft(age=4000)
            empty = self.draft()
            self.empty_out(empty, age=2)
            plan = plan_cleanup()
        self.assertEqual(self.names(plan["to_delete"]), {empty})
        self.assertEqual(plan["to_delete"][0]["reason"], "empty")
        self.assertEqual(plan["warned"], [])
        self.assertNotIn(old, self.names(plan["to_delete"]))

    def empty_out(self, name: str, age: float) -> None:
        """What the composer leaves when the person deleted the text, `age` days ago."""
        frappe.db.set_value(DRAFT, name, "content", "<p></p>", update_modified=False)
        backdate_email_draft(name, age)

    def test_empty_drafts_wait_one_day_and_an_attachment_makes_them_worth_keeping(self):
        file = make_private_file(AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            young = self.draft()
            self.empty_out(young, age=0.2)
            old = self.draft()
            self.empty_out(old, age=1.5)
            with_file = self.draft(attachments=[{"file": file}])
            frappe.db.set_value(DRAFT, with_file, "content", "", update_modified=False)
            backdate_email_draft(with_file, 3)
            plan = plan_cleanup()
        self.assertEqual(self.names(plan["to_delete"]), {old})

    def test_a_run_logs_first_deletes_keeps_files_and_the_deleted_document_and_notifies(
        self,
    ):
        file = make_private_file(AGENT, self.ticket)
        with change_settings("HD Settings", ON):
            doomed = self.draft(
                age=RETENTION + 2,
                attachments=[{"file": file}],
                content="<p>Precious text</p>",
            )
            backdate_email_draft(
                doomed,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(frappe.utils.now_datetime(), -1),
            )
            soon = self.draft(age=RETENTION - 2, user=OTHER_AGENT)
            cleanup_expired_drafts()

        self.assertFalse(frappe.db.exists(DRAFT, doomed))
        self.assertTrue(frappe.db.exists(DRAFT, soon))
        self.assertIsNotNone(frappe.db.get_value(DRAFT, soon, "expiry_warned_on"))
        self.assertTrue(frappe.db.exists("File", file))
        deleted_copy = frappe.db.get_value(
            "Deleted Document",
            {"deleted_doctype": DRAFT, "deleted_name": doomed},
            "data",
        )
        self.assertIn("Precious text", deleted_copy)

        log = frappe.get_doc(LOG, frappe.db.get_value(LOG, {}, "name"))
        self.assertEqual(
            (
                log.status,
                log.deleted_count,
                log.expired_count,
                log.empty_count,
                log.warned_count,
            ),
            ("Done", 1, 1, 0, 1),
        )
        details = json.loads(log.details)
        self.assertEqual([i["name"] for i in details["to_delete"]], [doomed])
        self.assertEqual(details["to_delete"][0]["owner"], AGENT)
        self.assertEqual([i["name"] for i in details["warned"]], [soon])
        self.assertEqual(log.notified, NOTIFIED)

        notice = self.notices(["for_user", "subject", "email_content"])
        self.assertEqual([n.for_user for n in notice], [NOTIFIED])
        self.assertIn("1 deleted, 1 will expire", notice[0].subject)
        self.assertIn(AGENT, notice[0].email_content)
        self.assertIn(OTHER_AGENT, notice[0].email_content)

    def test_one_summary_not_one_message_per_draft(self):
        with change_settings("HD Settings", ON):
            for _ in range(4):
                name = self.draft(age=RETENTION + 2)
                backdate_email_draft(
                    name,
                    RETENTION + 2,
                    expiry_warned_on=frappe.utils.add_days(
                        frappe.utils.now_datetime(), -1
                    ),
                )
            cleanup_expired_drafts()
        self.assertEqual(len(self.notices()), 1)
        self.assertEqual(frappe.db.get_value(LOG, {}, "deleted_count"), 4)

    def test_roles_in_the_settings_are_told_too(self):
        self.set_notified(users=[], roles=["System Manager"])
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 2)
            backdate_email_draft(
                name,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(frappe.utils.now_datetime(), -1),
            )
            cleanup_expired_drafts()
        told = {n.for_user for n in self.notices()}
        self.assertIn(SYSTEM_MANAGER, told)

    def test_a_failure_deletes_nothing_logs_the_error_and_tells_the_system_managers(
        self,
    ):
        self.set_notified(users=[], roles=[])
        real_delete = frappe.delete_doc

        def delete_one_then_break(doctype, name, *args, **kwargs):
            real_delete(doctype, name, *args, **kwargs)
            raise RuntimeError("disk on fire")

        with change_settings("HD Settings", ON):
            first = self.draft(age=RETENTION + 2)
            second = self.draft(age=RETENTION + 2)
            for name in (first, second):
                backdate_email_draft(
                    name,
                    RETENTION + 2,
                    expiry_warned_on=frappe.utils.add_days(
                        frappe.utils.now_datetime(), -1
                    ),
                )
            soon = self.draft(age=RETENTION - 2)
            with (
                patch.object(job.frappe, "delete_doc", delete_one_then_break),
                patch.object(job.frappe, "log_error") as log_error,
            ):
                cleanup_expired_drafts()

        self.assertTrue(frappe.db.exists(DRAFT, first))
        self.assertTrue(frappe.db.exists(DRAFT, second))
        # the warning mark of the failed run was rolled back with the rest
        self.assertIsNone(frappe.db.get_value(DRAFT, soon, "expiry_warned_on"))
        self.assertFalse(
            frappe.db.exists(
                "Deleted Document", {"deleted_doctype": DRAFT, "deleted_name": first}
            )
        )
        log = frappe.get_doc(LOG, frappe.db.get_value(LOG, {}, "name"))
        self.assertEqual(
            (log.status, log.deleted_count, log.warned_count), ("Failed", 0, 0)
        )
        self.assertIn("disk on fire", log.error)
        log_error.assert_called_once()
        told = {n.for_user for n in self.notices()}
        self.assertIn(SYSTEM_MANAGER, told)
        self.assertNotIn(NOTIFIED, told)
        self.assertIn(SYSTEM_MANAGER, log.notified)

    def test_nobody_named_is_recorded_in_the_log(self):
        self.set_notified(users=[], roles=[])
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 2)
            backdate_email_draft(
                name,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(frappe.utils.now_datetime(), -1),
            )
            cleanup_expired_drafts()
        self.assertFalse(frappe.db.exists(DRAFT, name))
        log = frappe.get_doc(LOG, frappe.db.get_value(LOG, {}, "name"))
        self.assertEqual(log.status, "Done")
        self.assertEqual(log.notified, "Nobody is named in the settings.")
        self.assertEqual(self.notices(), [])

    def test_a_draft_saved_after_the_plan_is_not_deleted(self):
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 2)
            backdate_email_draft(
                name,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(frappe.utils.now_datetime(), -1),
            )
            plan = plan_cleanup()
            self.assertEqual(self.names(plan["to_delete"]), {name})
            # the person saves it between the plan and the deletion
            frappe.db.set_value(DRAFT, name, "content", "<p>Still working</p>")
            self.assertEqual(delete_planned(plan["to_delete"]), [])
        self.assertTrue(frappe.db.exists(DRAFT, name))

    def test_the_per_owner_counts_follow_what_was_really_deleted(self):
        self.set_notified(users=[NOTIFIED], roles=[])
        real_delete_planned = job.delete_planned
        names: list[str] = []

        def one_is_saved_meanwhile(items):
            # the second draft of OTHER_AGENT is saved between the plan and the deletion: skipped, not counted
            frappe.db.set_value(DRAFT, names[1], "content", "<p>Still here</p>")
            return real_delete_planned(items)

        with change_settings("HD Settings", ON):
            names += [self.draft(age=RETENTION + 2, user=OTHER_AGENT) for _ in range(2)]
            names.append(self.draft(age=RETENTION + 2, user=AGENT))
            for name in names:
                backdate_email_draft(
                    name,
                    RETENTION + 2,
                    expiry_warned_on=frappe.utils.add_days(
                        frappe.utils.now_datetime(), -1
                    ),
                )
            with patch.object(job, "delete_planned", one_is_saved_meanwhile):
                cleanup_expired_drafts()

        log = frappe.get_doc(LOG, frappe.db.get_value(LOG, {}, "name"))
        self.assertTrue(frappe.db.exists(DRAFT, names[1]))
        self.assertFalse(frappe.db.exists(DRAFT, names[0]))
        self.assertFalse(frappe.db.exists(DRAFT, names[2]))
        self.assertEqual(log.deleted_count, 2)
        body = self.notices(["email_content"])[0].email_content
        # per-owner sum equals the number really deleted: one draft of each owner
        self.assertIn(f"{AGENT}: 1", body)
        self.assertIn(f"{OTHER_AGENT}: 1", body)

    def test_the_log_link_goes_only_to_people_who_may_open_the_log(self):
        self.set_notified(users=[NOTIFIED, SYSTEM_MANAGER], roles=[])
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 2)
            backdate_email_draft(
                name,
                RETENTION + 2,
                expiry_warned_on=frappe.utils.add_days(frappe.utils.now_datetime(), -1),
            )
            cleanup_expired_drafts()
        notices = {
            n.for_user: n
            for n in self.notices(["for_user", "document_type", "document_name"])
        }
        self.assertEqual(set(notices), {NOTIFIED, SYSTEM_MANAGER})
        self.assertEqual(notices[SYSTEM_MANAGER].document_type, LOG)
        self.assertFalse(notices[NOTIFIED].document_type)
        self.assertFalse(notices[NOTIFIED].document_name)

    def test_nothing_to_do_writes_no_log(self):
        with change_settings("HD Settings", ON):
            self.draft(age=2)
            cleanup_expired_drafts()
        self.assertEqual(frappe.db.count(LOG), 0)
        self.assertEqual(self.notices(), [])

    def test_a_dry_run_changes_nothing(self):
        with change_settings("HD Settings", ON):
            name = self.draft(age=RETENTION + 2)
            frappe.db.get_value(DRAFT, name, "expiry_warned_on")
            plan = plan_cleanup()
        self.assertEqual(self.names(plan["warned"]), {name})
        self.assertIsNone(frappe.db.get_value(DRAFT, name, "expiry_warned_on"))
        self.assertEqual(frappe.db.count(LOG), 0)

    def test_the_list_cap_keeps_counts_exact(self):
        with change_settings("HD Settings", ON), patch.object(job, "DETAIL_LIMIT", 1):
            for _ in range(3):
                name = self.draft(age=RETENTION + 2)
                backdate_email_draft(
                    name,
                    RETENTION + 2,
                    expiry_warned_on=frappe.utils.add_days(
                        frappe.utils.now_datetime(), -1
                    ),
                )
            cleanup_expired_drafts()
        log = frappe.get_doc(LOG, frappe.db.get_value(LOG, {}, "name"))
        self.assertEqual(log.deleted_count, 3)
        self.assertEqual(len(json.loads(log.details)["to_delete"]), 1)
