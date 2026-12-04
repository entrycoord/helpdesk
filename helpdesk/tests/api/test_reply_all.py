from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api.reply_all import get_reply_all_recipients, parse_addresses
from helpdesk.test_utils import create_agent, create_contact, create_user, make_ticket

MAILBOX = "hd-reply-all-mailbox@example.com"
AGENT = "hd-reply-all-agent@example.com"
AGENT_ALIAS = "hd-reply-all-agent-alias@example.com"
PLAIN_USER = "hd-reply-all-plain@example.com"
CUSTOMER = "hd-reply-all-customer@example.com"


def make_email(ticket, sender=CUSTOMER, recipients="", cc="", bcc=""):
    return frappe.get_doc(
        {
            "doctype": "Communication",
            "communication_type": "Communication",
            "communication_medium": "Email",
            "sent_or_received": "Received",
            "sender": sender,
            "recipients": recipients,
            "cc": cc,
            "bcc": bcc,
            "subject": "Help",
            "content": "<p>Help</p>",
            "reference_doctype": "HD Ticket",
            "reference_name": ticket.name,
        }
    ).insert(ignore_permissions=True)


class TestReplyAllRecipients(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.addCleanup(frappe.db.rollback)
        self.addCleanup(frappe.set_user, "Administrator")
        create_agent(AGENT)
        self.make_account(MAILBOX, "HD Reply All Mailbox")
        alias = self.make_account(AGENT_ALIAS, "HD Reply All Alias")
        # create_agent leaves a stale copy behind, so the user is loaded again
        agent = frappe.get_doc("User", AGENT)
        agent.append("user_emails", {"email_account": alias.name})
        agent.save(ignore_permissions=True)
        self.ticket = make_ticket(subject="Reply all", raised_by=CUSTOMER)

    @staticmethod
    def make_account(address, name):
        return frappe.get_doc(
            {
                "doctype": "Email Account",
                "email_account_name": name,
                "email_id": address,
                "enable_outgoing": 1,
                "smtp_server": "localhost",
                "smtp_port": 25,
                "password": "unused",
            }
        ).insert(ignore_permissions=True)

    def recipients_of(self, communication, user=AGENT, reply_all=True):
        frappe.set_user(user)
        return get_reply_all_recipients(communication.name, reply_all=reply_all)

    def test_sender_and_recipients_without_own_addresses_and_mailboxes(self):
        email = make_email(
            self.ticket,
            recipients=f"{AGENT}, {MAILBOX}, partner@example.com",
            cc=f"boss@example.com, {AGENT_ALIAS}, {MAILBOX}",
            bcc="secret@example.com",
        )

        self.assertEqual(
            self.recipients_of(email),
            {
                "to": [CUSTOMER, "partner@example.com"],
                "cc": ["boss@example.com"],
                "bcc": ["secret@example.com"],
            },
        )

    def test_own_mailbox_as_sender_leaves_the_original_recipients(self):
        email = make_email(
            self.ticket, sender=MAILBOX, recipients=CUSTOMER, cc="boss@example.com"
        )

        result = self.recipients_of(email)

        self.assertEqual(result["to"], [CUSTOMER])
        self.assertEqual(result["cc"], ["boss@example.com"])

    def test_plain_reply_to_a_mailbox_sent_email_goes_to_the_customer(self):
        # an outgoing mail carries the brand mailbox as sender; a plain reply must not go back to our own mailbox
        email = make_email(
            self.ticket,
            sender=MAILBOX,
            recipients=CUSTOMER,
            cc="boss@example.com",
            bcc="secret@example.com",
        )

        self.assertEqual(
            self.recipients_of(email, reply_all=False),
            {"to": [CUSTOMER], "cc": [], "bcc": []},
        )

    def test_plain_reply_to_a_received_email_goes_to_its_sender_only(self):
        email = make_email(
            self.ticket, recipients=f"{MAILBOX}, partner@example.com", cc="boss@example.com"
        )

        self.assertEqual(
            self.recipients_of(email, reply_all=False),
            {"to": [CUSTOMER], "cc": [], "bcc": []},
        )

    def test_plain_reply_has_the_same_permission_check(self):
        create_user(PLAIN_USER)
        email = make_email(self.ticket, recipients=MAILBOX)

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email, PLAIN_USER, reply_all=False)

    def test_group_address_stays_and_named_addresses_are_split_correctly(self):
        email = make_email(
            self.ticket,
            recipients='"Sales, Team" <sales-group@example.com>',
        )

        self.assertEqual(
            self.recipients_of(email)["to"],
            [CUSTOMER, "sales-group@example.com"],
        )

    def test_duplicates_are_removed_ignoring_case_and_cc_does_not_repeat_to(self):
        email = make_email(
            self.ticket,
            sender="Hd-Reply-All-Customer@Example.com",
            recipients=f"{CUSTOMER.upper()}, partner@example.com",
            cc="Partner@Example.com, boss@example.com, BOSS@example.com",
        )

        result = self.recipients_of(email)

        self.assertEqual(
            result["to"], ["Hd-Reply-All-Customer@Example.com", "partner@example.com"]
        )
        self.assertEqual(result["cc"], ["boss@example.com"])

    def test_only_own_addresses_answer_the_sender_again(self):
        email = make_email(self.ticket, sender=MAILBOX, recipients=AGENT)

        self.assertEqual(self.recipients_of(email)["to"], [MAILBOX, AGENT])

    def test_missing_cc_bcc_and_recipients_are_fine(self):
        email = make_email(self.ticket)

        self.assertEqual(
            self.recipients_of(email), {"to": [CUSTOMER], "cc": [], "bcc": []}
        )

    def test_a_failing_mailbox_lookup_is_an_error_not_a_silent_answer(self):
        email = make_email(self.ticket, recipients=MAILBOX)
        frappe.set_user(AGENT)
        real = frappe.get_all

        def get_all(doctype, *args, **kwargs):
            if doctype == "Email Account":
                raise Exception("boom")
            return real(doctype, *args, **kwargs)

        with patch("helpdesk.api.reply_all.frappe.get_all", get_all):
            with self.assertRaises(Exception):
                get_reply_all_recipients(email.name)

    def test_user_who_is_no_agent_is_refused(self):
        create_user(PLAIN_USER)
        email = make_email(self.ticket, recipients=MAILBOX)

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email, PLAIN_USER)

    def test_customer_of_the_ticket_gets_nothing(self):
        create_contact("Reply All Customer", CUSTOMER)
        email = make_email(self.ticket, recipients=MAILBOX)

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email, CUSTOMER)

    def test_agent_who_is_a_website_user_gets_nothing(self):
        # Frappe turns a user with a desk role into a System User, so this one is built by hand
        frappe.db.set_value("User", AGENT, "user_type", "Website User")
        frappe.clear_document_cache("User", AGENT)
        email = make_email(self.ticket, recipients=MAILBOX)

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email)

        frappe.db.set_value("User", AGENT, "user_type", "System User")
        frappe.clear_document_cache("User", AGENT)
        self.assertEqual(self.recipients_of(email)["to"], [CUSTOMER])

    def test_guest_gets_nothing(self):
        email = make_email(self.ticket, recipients=MAILBOX)

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email, "Guest")

    def test_agent_who_may_not_see_the_ticket_is_refused(self):
        # a ticket outside the agent's team: the ticket permission decides, not the agent role alone
        frappe.db.set_single_value("HD Settings", "restrict_tickets_by_agent_group", 1)
        frappe.db.set_single_value(
            "HD Settings", "do_not_restrict_tickets_without_an_agent_group", 0
        )
        email = make_email(self.ticket, recipients=MAILBOX)

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email)

    def test_email_of_another_record_or_unknown_email_is_refused(self):
        email = make_email(self.ticket, recipients=MAILBOX)
        frappe.db.set_value("Communication", email.name, "reference_doctype", "User")
        frappe.db.set_value("Communication", email.name, "reference_name", "Administrator")

        with self.assertRaises(frappe.PermissionError):
            self.recipients_of(email)
        frappe.set_user(AGENT)
        with self.assertRaises(frappe.PermissionError):
            get_reply_all_recipients("no-such-communication")

    def test_a_group_header_turns_into_its_member_addresses(self):
        self.assertEqual(
            parse_addresses(
                'Friends: a@example.com, "B, C" <b@example.com>;, d@example.com'
            ),
            ["a@example.com", "b@example.com", "d@example.com"],
        )
        self.assertEqual(parse_addresses("undisclosed-recipients:;"), [])
        self.assertEqual(parse_addresses(None), [])
