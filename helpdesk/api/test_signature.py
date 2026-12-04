from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.api import signature
from helpdesk.api.signature import (
    MARKER_ATTRIBUTE,
    MARKER_CLASS,
    QUOTE_SEPARATOR,
    core_like_fallback,
    get_signature_preview,
    is_signed,
    normalize_mode,
    sign_reply,
)
from helpdesk.test_utils import make_ticket

ACCOUNT = "HD Sig Test Account"
OTHER_ACCOUNT = "HD Sig Test Other"
ACCOUNT_SIGNATURE = "<p>Support team of the account</p>"
OWN_SIGNATURE = "<p>Kind regards, Administrator</p>"
CUSTOMER = "hd-sig-customer@example.com"
PROVIDER = "helpdesk.api.test_signature.provider_with_opinion"
QUIET_PROVIDER = "helpdesk.api.test_signature.provider_without_opinion"
BROKEN_PROVIDER = "helpdesk.api.test_signature.provider_that_raises"


def provider_with_opinion(**kwargs) -> dict:
    provider_with_opinion.calls.append(kwargs)
    return {
        "html": "<p>From the provider</p>",
        "source": "template",
        "label": "Provider label",
        "warning": None,
        "show_preview": False,
    }


provider_with_opinion.calls = []


def provider_without_opinion(**kwargs):
    return None


def provider_that_raises(**kwargs):
    raise RuntimeError("provider is broken")


def hooks_with(*paths: str):
    real = frappe.get_hooks

    def get_hooks(hook=None, *args, **kwargs):
        if hook == "email_signature_provider":
            return list(paths)
        return real(hook, *args, **kwargs)

    return patch("frappe.get_hooks", get_hooks)


class TestHelpdeskSignature(IntegrationTestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        provider_with_opinion.calls.clear()
        self.previous_own_signature = frappe.db.get_value(
            "User", "Administrator", "email_signature"
        )
        self.set_own_signature(OWN_SIGNATURE)
        for name, text, add in (
            (ACCOUNT, ACCOUNT_SIGNATURE, 1),
            (OTHER_ACCOUNT, "<p>Not wanted</p>", 0),
        ):
            if not frappe.db.exists("Email Account", name):
                frappe.get_doc(
                    {
                        "doctype": "Email Account",
                        "email_account_name": name,
                        "email_id": f"{name.lower().replace(' ', '-')}@example.com",
                        "enable_outgoing": 1,
                        "smtp_server": "localhost",
                        "smtp_port": 25,
                        "password": "unused",
                        "signature": text,
                        "add_signature": add,
                    }
                ).insert(ignore_permissions=True)
        self.account_address = frappe.db.get_value("Email Account", ACCOUNT, "email_id")

    def tearDown(self):
        frappe.set_user("Administrator")
        self.set_own_signature(self.previous_own_signature)
        for name in frappe.get_all(
            "Communication", {"recipients": CUSTOMER}, pluck="name"
        ):
            frappe.db.delete("Email Queue", {"communication": name})
            frappe.delete_doc(
                "Communication", name, force=True, ignore_permissions=True
            )
        for name in (ACCOUNT, OTHER_ACCOUNT):
            frappe.delete_doc(
                "Email Account", name, force=True, ignore_permissions=True
            )
        frappe.db.rollback()

    @staticmethod
    def set_own_signature(html: str | None) -> None:
        frappe.db.set_value("User", "Administrator", "email_signature", html)
        frappe.clear_document_cache("User", "Administrator")

    def signature_count(self, html: str) -> int:
        return html.count(f'{MARKER_ATTRIBUTE}="')

    def reply(self, ticket, **values):
        values.setdefault("to", CUSTOMER)
        values.setdefault(
            "from_email",
            {"email_account": ACCOUNT, "email_id": self.account_address},
        )
        communication = ticket.reply_via_agent(**values)
        return frappe.get_doc("Communication", communication)

    def queued_html(self, communication) -> str:
        message = frappe.db.get_value(
            "Email Queue", {"communication": communication.name}, "message"
        )
        return message or ""

    # --- fallback (no provider: the fork works alone) ----------------------------------------------------------

    def test_default_mode_prefers_the_own_signature(self):
        result = core_like_fallback(email_account=ACCOUNT)
        self.assertEqual(result["source"], "user")
        self.assertEqual(result["html"], OWN_SIGNATURE)
        self.assertTrue(result["show_preview"])

    def test_default_mode_uses_the_account_without_an_own_signature(self):
        self.set_own_signature("<p></p>")  # an emptied editor leaves this behind
        result = core_like_fallback(email_account=ACCOUNT)
        self.assertEqual(result["source"], "account")
        self.assertEqual(result["html"], ACCOUNT_SIGNATURE)
        self.assertIn(ACCOUNT, result["label"])

    def test_account_without_add_signature_gives_none(self):
        self.set_own_signature("")
        self.assertEqual(
            core_like_fallback(email_account=OTHER_ACCOUNT)["source"], "none"
        )

    def test_modes(self):
        self.assertEqual(
            core_like_fallback(email_account=ACCOUNT, mode="account")["source"],
            "account",
        )
        self.assertEqual(
            core_like_fallback(email_account=ACCOUNT, mode="USER")["source"], "user"
        )
        self.assertEqual(
            core_like_fallback(email_account=ACCOUNT, mode="none")["html"], ""
        )
        self.set_own_signature("")
        self.assertEqual(
            core_like_fallback(email_account=ACCOUNT, mode="user")["source"], "none"
        )
        self.assertEqual(normalize_mode("garbage"), "default")
        self.assertEqual(normalize_mode(None), "default")

    def test_missing_account_does_not_break(self):
        self.set_own_signature("")
        result = core_like_fallback(email_account="No such account")
        self.assertEqual(result["html"], "")

    # --- provider hook -----------------------------------------------------------------------------------------

    def test_provider_with_an_opinion_wins(self):
        with hooks_with(PROVIDER):
            result = signature.resolve_signature(email_account=ACCOUNT, mode="default")
        self.assertEqual(result["source"], "template")
        self.assertEqual(provider_with_opinion.calls[0]["email_account"], ACCOUNT)

    def test_without_any_provider_the_fork_signs_alone(self):
        with hooks_with():
            ticket = make_ticket()
            communication = self.reply(ticket, message="<p>Answer</p>")
        self.assertEqual(self.signature_count(communication.content), 1)
        self.assertIn("Kind regards", communication.content)

    def test_provider_without_opinion_or_raising_falls_back(self):
        with hooks_with(BROKEN_PROVIDER, QUIET_PROVIDER):
            result = signature.resolve_signature(email_account=ACCOUNT)
        self.assertEqual(result["source"], "user")

    # --- adding it to a message ---------------------------------------------------------------------------------

    def test_signature_goes_before_the_quoted_mail_once(self):
        message = (
            f"<p>Hello</p>{QUOTE_SEPARATOR}<blockquote><p>Earlier</p></blockquote>"
        )
        signed = sign_reply(message, "HD Ticket", "1", ACCOUNT, None, "default")
        self.assertEqual(self.signature_count(signed), 1)
        self.assertLess(signed.index("Kind regards"), signed.index("<blockquote>"))
        self.assertEqual(
            sign_reply(signed, "HD Ticket", "1", ACCOUNT, None, "default"), signed
        )

    def test_no_signature_mode_or_nothing_to_add_leaves_the_message(self):
        self.assertEqual(
            sign_reply("<p>Hi</p>", "HD Ticket", "1", ACCOUNT, None, "none"),
            "<p>Hi</p>",
        )
        self.set_own_signature("")
        self.assertEqual(
            sign_reply("<p>Hi</p>", "HD Ticket", "1", OTHER_ACCOUNT, None, None),
            "<p>Hi</p>",
        )

    def test_a_signature_pasted_into_the_body_is_not_doubled(self):
        pasted = f"<p>Hi</p><br>{OWN_SIGNATURE}"
        self.assertEqual(
            sign_reply(pasted, "HD Ticket", "1", ACCOUNT, None, "default"), pasted
        )

    def test_a_signature_inside_the_quoted_mail_does_not_count(self):
        message = f'<p>Hi</p>{QUOTE_SEPARATOR}<blockquote><div class="{MARKER_CLASS}">Old</div></blockquote>'
        self.assertFalse(is_signed(message.split(QUOTE_SEPARATOR)[0], []))
        self.assertEqual(
            self.signature_count(
                sign_reply(message, "HD Ticket", "1", ACCOUNT, None, None)
            ),
            1,
        )

    def test_a_broken_provider_result_does_not_stop_the_reply(self):
        with patch.object(
            signature, "resolve_signature", side_effect=RuntimeError("boom")
        ):
            self.assertEqual(
                sign_reply("<p>Hi</p>", "HD Ticket", "1", ACCOUNT, None, None),
                "<p>Hi</p>",
            )

    # --- endpoint -----------------------------------------------------------------------------------------------

    def test_preview_endpoint(self):
        ticket = make_ticket()
        result = get_signature_preview(
            "HD Ticket", ticket.name, ACCOUNT, mode="account"
        )
        self.assertEqual(result["source"], "account")
        self.assertIn("Support team", result["html"])
        self.assertEqual(
            set(result), {"html", "source", "label", "warning", "show_preview"}
        )
        self.assertEqual(
            get_signature_preview(email_account=ACCOUNT, mode="none")["html"], ""
        )

    def test_preview_is_sanitized_even_when_the_signature_is_a_json_string(self):
        # sanitize_html() returns a JSON-valid string untouched unless always_sanitize is set
        self.set_own_signature('"<img src=x onerror=alert(1)>"')
        html = get_signature_preview(email_account=ACCOUNT, mode="user")["html"]
        self.assertNotIn("onerror", html)

    def test_preview_passes_the_choice_to_a_provider_and_respects_show_preview(self):
        with hooks_with(PROVIDER):
            result = get_signature_preview(
                email_account=ACCOUNT, mode="user", sender="a@b.c"
            )
        self.assertFalse(result["show_preview"])
        self.assertEqual(provider_with_opinion.calls[0]["mode"], "user")
        self.assertEqual(provider_with_opinion.calls[0]["sender"], "a@b.c")

    def test_preview_is_for_agents_only(self):
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            get_signature_preview()

    # --- sending a reply ----------------------------------------------------------------------------------------

    def test_reply_is_signed_once_in_the_log_and_in_the_queued_mail(self):
        ticket = make_ticket()
        communication = self.reply(ticket, message="<p>Answer</p>")
        self.assertEqual(self.signature_count(communication.content), 1)
        self.assertIn("Kind regards", communication.content)
        queued = self.queued_html(communication)
        # the mail has a plain text and an HTML part; only the HTML part carries the marker
        self.assertEqual(queued.count(MARKER_ATTRIBUTE), 1)
        self.assertEqual(queued.count("Kind regards"), 2)

    def test_reply_with_the_account_mode_and_with_none(self):
        ticket = make_ticket()
        account = self.reply(ticket, message="<p>A</p>", signature_mode="account")
        self.assertIn("Support team of the account", account.content)
        self.assertNotIn("Kind regards", account.content)
        none = self.reply(ticket, message="<p>B</p>", signature_mode="none")
        self.assertEqual(self.signature_count(none.content), 0)

    def test_reply_with_the_signature_already_in_the_body_has_one(self):
        ticket = make_ticket()
        communication = self.reply(ticket, message=f"<p>Hi</p><br>{OWN_SIGNATURE}")
        self.assertEqual(communication.content.count("Kind regards"), 1)

    def test_reply_survives_a_failing_provider(self):
        ticket = make_ticket()
        with hooks_with(BROKEN_PROVIDER):
            communication = self.reply(ticket, message="<p>Answer</p>")
        self.assertEqual(self.signature_count(communication.content), 1)
