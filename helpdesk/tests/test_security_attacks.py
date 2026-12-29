"""Attacks by portal users and agents on data they may not reach.

Every test performs the attack as the attacking role; the neighbouring tests
show that the allowed use still works. Self-contained (only `test_utils`
factories), so the same file runs against another branch.
"""

from unittest.mock import patch

import frappe
from frappe.desk.form.assign_to import add as assign_add
from frappe.tests.utils import FrappeTestCase, change_settings
from jinja2 import TemplateError

from helpdesk.api import email_draft, maintainer_note
from helpdesk.api.doc import get_list_data
from helpdesk.api.knowledge_base import get_article_versions, restore_article_version
from helpdesk.api.saved_replies import get_rendered_saved_reply
from helpdesk.api.signature import get_signature_preview
from helpdesk.helpdesk.doctype.hd_ticket.api import get_one, new, split_ticket
from helpdesk.search import build_index
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    create_customer,
    make_agent_manager,
    make_article,
    make_team,
    make_ticket,
    unique_email,
    unique_name,
)

# refusals the attack may end in; anything else is a crash the test must show
REFUSED = (frappe.PermissionError,)


def call_api(method: str, **kwargs):
    """Call a whitelisted method as a request would: hook overrides applied."""
    return frappe.get_attr(frappe.override_whitelisted_method(method))(**kwargs)


def make_portal_user(role: str = "HD Customer") -> frappe._dict:
    """A customer with a user and a contact: {user, contact}."""
    return frappe._dict(
        create_contact(unique_name("sec"), unique_email("sec"), role=role)
    )


def make_private_file(owner: str, **values) -> str:
    """A private File uploaded by `owner`; returns its name."""
    current = frappe.session.user
    frappe.set_user(owner)
    try:
        return (
            frappe.get_doc(
                {
                    "doctype": "File",
                    "file_name": f"{unique_name('secret')}.txt",
                    "is_private": 1,
                    "content": unique_name("content"),
                    **values,
                }
            )
            .insert(ignore_permissions=True)
            .name
        )
    finally:
        frappe.set_user(current)


def make_email(ticket: str, **values) -> str:
    """An email on a ticket, with a hidden recipient."""
    return (
        frappe.get_doc(
            {
                "doctype": "Communication",
                "communication_type": "Communication",
                "communication_medium": "Email",
                "sent_or_received": "Sent",
                "subject": "reply",
                "content": "<p>reply</p>",
                "sender": "Administrator",
                "recipients": "to@example.com",
                "cc": "cc@example.com",
                "bcc": "hidden-bcc@example.com",
                "reference_doctype": "HD Ticket",
                "reference_name": ticket,
                **values,
            }
        )
        .insert(ignore_permissions=True)
        .name
    )


class SecurityTestCase(FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")

    def tearDown(self) -> None:
        frappe.set_user("Administrator")


class TestGroupByLabelLeak(SecurityTestCase):
    """1: the group-by label lookup must not read what the caller cannot."""

    def group_by_subject(self, label_doc: str, label_field: str) -> str:
        view = {
            "view_type": "group_by",
            "group_by_field": "subject",
            "label_doc": label_doc,
            "label_field": label_field,
        }
        try:
            return repr(get_list_data("HD Ticket", view=view)["group_by_field"])
        except REFUSED:
            return ""

    def test_customer_cannot_read_a_user_secret_as_group_label(self):
        attacker, victim = make_portal_user(), make_portal_user()
        secret = unique_name("reset-key")
        frappe.db.set_value("User", victim.user, "reset_password_key", secret)
        make_ticket(subject=victim.user, raised_by=attacker.user)

        frappe.set_user(attacker.user)
        self.assertNotIn(secret, self.group_by_subject("User", "reset_password_key"))

    def test_customer_cannot_read_another_ticket_as_group_label(self):
        attacker, victim = make_portal_user(), make_portal_user()
        secret = unique_name("secret-subject")
        other = make_ticket(subject=secret, raised_by=victim.user)
        make_ticket(subject=str(other.name), raised_by=attacker.user)

        frappe.set_user(attacker.user)
        self.assertNotIn(secret, self.group_by_subject("HD Ticket", "subject"))

    def test_agent_still_gets_labels_of_readable_records(self):
        agent = create_agent(unique_email("sec-agent")).name
        category = frappe.get_doc(
            {
                "doctype": "HD Article Category",
                "category_name": unique_name("Category"),
            }
        ).insert()
        make_article(category=category.name)

        frappe.set_user(agent)
        result = get_list_data(
            "HD Article",
            filters=[["category", "=", category.name]],
            view={
                "view_type": "group_by",
                "group_by_field": "category",
                "label_doc": "HD Article Category",
                "label_field": "category_name",
            },
        )
        # the knowledge base adds more keys to a category option
        self.assertIn(
            (category.category_name, category.name),
            [(o["label"], o["value"]) for o in result["group_by_field"]["options"]],
        )


class TestSavedReplySandbox(SecurityTestCase):
    """2: a saved reply renders fields, never queries."""

    def render(self, agent: str, message: str) -> str:
        frappe.set_user("Administrator")
        ticket = make_ticket(subject="Sandbox subject")
        frappe.set_user(agent)
        reply = frappe.get_doc(
            {
                "doctype": "HD Saved Reply",
                "title": unique_name("reply"),
                "message": message,
                "scope": "Personal",
            }
        ).insert()
        return get_rendered_saved_reply(str(ticket.name), reply.name)["message"]

    def test_agent_cannot_query_the_database_from_a_template(self):
        agent = create_agent(unique_email("sec-agent")).name
        victim = make_portal_user()
        secret = unique_name("reset-key")
        frappe.db.set_value("User", victim.user, "reset_password_key", secret)
        name = victim.user
        attacks = [
            f'{{{{ frappe.db.get_value("User", "{name}", "reset_password_key") }}}}',
            f'{{{{ frappe.db.sql("select reset_password_key from tabUser where name=\'{name}\'") }}}}',
            f'{{{{ frappe.get_all("User", filters={{"name": "{name}"}}, fields=["reset_password_key"]) }}}}',
            f'{{{{ frappe.get_doc("User", "{name}").reset_password_key }}}}',
        ]
        for message in attacks:
            with self.subTest(message=message):
                try:
                    rendered = self.render(agent, message)
                except (TemplateError, frappe.ValidationError, *REFUSED):
                    continue
                self.assertNotIn(secret, rendered)

    def test_agent_cannot_reach_python_internals_from_a_template(self):
        agent = create_agent(unique_email("sec-agent")).name
        for message in (
            "{{ ''.__class__.__mro__ }}",
            "{{ frappe.utils.format_date.__globals__ }}",
            "{{ '{0.__globals__}'.format(frappe.utils.format_date) }}",
        ):
            with self.subTest(message=message):
                try:
                    rendered = self.render(agent, message)
                except (TemplateError, frappe.ValidationError, *REFUSED):
                    continue
                self.assertNotIn("__builtins__", rendered)
                self.assertNotIn("<class", rendered)

    def test_fields_still_render(self):
        # a saved reply renders the ticket's and the agent's fields, nothing else
        agent = create_agent(unique_email("sec-agent"), first_name="Sandra").name
        rendered = self.render(
            agent, "{{ subject }}|{{ first_name }}|{{ subject | length }}"
        )
        self.assertEqual(rendered, "Sandbox subject|Sandra|15")

    def test_formatting_helpers_render(self):
        # dates, numbers and money may be formatted in a saved reply
        agent = create_agent(unique_email("sec-agent")).name
        rendered = self.render(
            agent,
            '{{ frappe.utils.formatdate(frappe.utils.add_days("2026-12-29", 3), "yyyy-MM-dd") }}|'
            '{{ frappe.utils.flt("2.3456", 2) }}|{{ frappe.utils.cint("7") }}|'
            '{{ frappe.utils.fmt_money(1234.5, currency="EUR") }}',
        )
        money = frappe.utils.fmt_money(1234.5, currency="EUR")
        self.assertEqual(rendered, f"2027-01-01|2.35|7|{money}")

    def test_no_other_frappe_util_is_reachable(self):
        agent = create_agent(unique_email("sec-agent")).name
        for message in (
            '{{ frappe.utils.execute_in_shell("echo x") }}',
            '{{ frappe.utils.get_url() }}',
            '{{ frappe.utils.get_site_path("site_config.json") }}',
            '{{ frappe.utils.get_fullname("Administrator") }}',
        ):
            with self.subTest(message=message), self.assertRaises(TemplateError):
                self.render(agent, message)


class TestCustomerDeskForm(SecurityTestCase):
    """3: the desk loaders carry history, assignees and hidden recipients."""

    def make_answered_ticket(self):
        customer = make_portal_user()
        ticket = make_ticket(raised_by=customer.user)
        make_email(str(ticket.name))
        return customer, str(ticket.name)

    def test_customer_cannot_load_the_desk_form_of_own_ticket(self):
        customer, name = self.make_answered_ticket()
        frappe.set_user(customer.user)
        loaders = [
            ("frappe.desk.form.load.getdoc", {}),
            ("frappe.desk.form.load.get_docinfo", {}),
            ("frappe.desk.form.load.get_communications", {}),
        ]
        for method, extra in loaders:
            with self.subTest(method=method), self.assertRaises(frappe.PermissionError):
                call_api(method, doctype="HD Ticket", name=name, **extra)

    def test_customer_timeline_carries_no_internal_note_or_recipient(self):
        # the portal reads the ticket's emails through the timeline, so it stays open
        customer, name = self.make_answered_ticket()
        agent = create_agent(unique_email("sec-agent"), first_name="Notewriter").name
        frappe.set_user(agent)
        secret = unique_name("internal-note")
        frappe.get_doc("HD Ticket", name).new_comment(f"<p>{secret}</p>")
        assign_add({"doctype": "HD Ticket", "name": name, "assign_to": [agent]})
        frappe.set_user(customer.user)
        for method, extra in (
            ("frappe.desk.form.activity.get_activity_timeline", {}),
            ("frappe.desk.form.activity.get_more_email_activities", {"start": 0}),
        ):
            with self.subTest(method=method):
                timeline = repr(call_api(method, doctype="HD Ticket", name=name, **extra))
                for leak in (secret, "hidden-bcc@example.com", "cc@example.com"):
                    self.assertNotIn(leak, timeline)
                self.assertNotIn("assigned", timeline)

    def test_customer_timeline_carries_no_field_history(self):
        customer, name = self.make_answered_ticket()
        agent = create_agent(unique_email("sec-agent")).name
        frappe.set_user(agent)
        ticket = frappe.get_doc("HD Ticket", name)
        ticket.priority = "Urgent" if ticket.priority != "Urgent" else "Low"
        ticket.save(ignore_version=False)  # tests skip versions by default
        ticket.assign_agent(agent)
        method = "frappe.desk.form.activity.get_activity_timeline"

        rows = call_api(method, doctype="HD Ticket", name=name)["activities"]
        self.assertIn("version", {row["type"] for row in rows}, "the history exists")

        frappe.set_user(customer.user)
        timeline = call_api(method, doctype="HD Ticket", name=name)
        types = {row["type"] for row in timeline["activities"]}
        self.assertIn("email", types)
        self.assertLessEqual(types, {"email", "comment"})
        self.assertFalse(timeline["has_more_milestones"])
        with self.assertRaises(frappe.PermissionError):
            call_api(
                "frappe.desk.form.activity.get_more_milestone_activities",
                doctype="HD Ticket",
                name=name,
                start=0,
            )

    def test_docinfo_doctype_cannot_be_smuggled_past_the_check(self):
        customer, name = self.make_answered_ticket()
        frappe.set_user(customer.user)
        with self.assertRaises(frappe.PermissionError):
            call_api(
                "frappe.desk.form.load.get_docinfo",
                doc={"doctype": "HD Ticket", "name": name},
                doctype="ToDo",
            )

    def test_portal_ticket_page_sends_customers_no_recipients(self):
        customer, name = self.make_answered_ticket()
        frappe.set_user(customer.user)
        communications = get_one(name)["communications"]
        self.assertNotIn("hidden-bcc@example.com", repr(communications))
        self.assertNotIn("cc@example.com", repr(communications))

    def test_agent_still_loads_the_timeline_with_recipients(self):
        _customer, name = self.make_answered_ticket()
        frappe.set_user(create_agent(unique_email("sec-agent")).name)
        timeline = call_api(
            "frappe.desk.form.activity.get_activity_timeline",
            doctype="HD Ticket",
            name=name,
        )
        self.assertIn("hidden-bcc@example.com", repr(timeline))
        self.assertIn("hidden-bcc@example.com", repr(get_one(name)["communications"]))


class TestCustomerManagerWrites(SecurityTestCase):
    """4: a customer manager reads the organisation and cannot rewrite it."""

    def setUp(self) -> None:
        super().setUp()
        self.manager = make_portal_user("HD Customer Manager")
        self.customer = create_customer(
            unique_name("Sec Customer"),
            [{"contact_name": self.manager.contact, "is_manager": 1}],
        )

    def test_manager_cannot_add_a_contact_through_the_generic_api(self):
        outsider = make_portal_user()
        frappe.set_user(self.manager.user)
        doc = frappe.client.get("HD Customer", self.customer.name)
        doc["contacts"].append({"contact_name": outsider.contact, "is_manager": 1})
        with self.assertRaises(frappe.PermissionError):
            frappe.client.save(doc)

    def test_manager_cannot_change_the_organisation(self):
        frappe.set_user(self.manager.user)
        with self.assertRaises(frappe.PermissionError):
            frappe.client.set_value(
                "HD Customer", self.customer.name, "domain", "evil.example.com"
            )

    def test_manager_cannot_delete_the_organisation(self):
        frappe.set_user(self.manager.user)
        with self.assertRaises(frappe.PermissionError):
            frappe.client.delete("HD Customer", self.customer.name)

    def test_manager_still_reads_the_organisation(self):
        frappe.set_user(self.manager.user)
        self.assertEqual(
            frappe.client.get("HD Customer", self.customer.name)["name"],
            self.customer.name,
        )


class TestAttachmentTheft(SecurityTestCase):
    """5: only the caller's own, unclaimed files move onto a ticket."""

    def attached_to(self, file: str) -> tuple:
        return tuple(
            frappe.db.get_value(
                "File", file, ["attached_to_doctype", "attached_to_name"]
            )
        )

    def test_customer_cannot_take_a_file_through_a_new_ticket(self):
        attacker, victim = make_portal_user(), make_portal_user()
        theirs = make_private_file(victim.user)
        before = self.attached_to(theirs)

        frappe.set_user(attacker.user)
        new({"subject": "steal", "description": "x"}, [{"name": theirs}])

        self.assertEqual(self.attached_to(theirs), before)

    def test_customer_cannot_take_a_file_through_a_reply(self):
        attacker, victim = make_portal_user(), make_portal_user()
        other = make_ticket(raised_by=victim.user)
        theirs = make_private_file(
            victim.user,
            attached_to_doctype="HD Ticket",
            attached_to_name=str(other.name),
        )
        mine = make_ticket(raised_by=attacker.user)

        frappe.set_user(attacker.user)
        frappe.get_doc("HD Ticket", mine.name).create_communication_via_contact(
            "see attached", [{"name": theirs}]
        )

        self.assertEqual(self.attached_to(theirs), ("HD Ticket", str(other.name)))

    def test_customer_cannot_move_own_file_off_another_record(self):
        customer = make_portal_user()
        first = make_ticket(raised_by=customer.user)
        file = make_private_file(
            customer.user,
            attached_to_doctype="HD Ticket",
            attached_to_name=str(first.name),
        )
        second = make_ticket(raised_by=customer.user)

        frappe.set_user(customer.user)
        frappe.get_doc("HD Ticket", second.name).create_communication_via_contact(
            "see attached", [{"name": file}]
        )

        self.assertEqual(self.attached_to(file), ("HD Ticket", str(first.name)))

    def test_own_uploads_still_move_to_the_message(self):
        customer = make_portal_user()
        ticket = make_ticket(raised_by=customer.user)
        loose = make_private_file(customer.user)
        on_ticket = make_private_file(
            customer.user,
            attached_to_doctype="HD Ticket",
            attached_to_name=str(ticket.name),
        )

        frappe.set_user(customer.user)
        frappe.get_doc("HD Ticket", ticket.name).create_communication_via_contact(
            "see attached", [{"name": loose}, {"name": on_ticket}]
        )

        for file in (loose, on_ticket):
            self.assertEqual(self.attached_to(file)[0], "Communication")


class TestSplitTicketAccess(SecurityTestCase):
    """6: splitting needs write on the ticket the email belongs to."""

    SETTINGS = {
        "restrict_tickets_by_agent_group": 1,
        "do_not_restrict_tickets_without_an_agent_group": 0,
        "skip_email_workflow": 1,
    }

    def make_team_ticket(self):
        insider = create_agent(unique_email("sec-insider")).name
        outsider = create_agent(unique_email("sec-outsider")).name
        team = make_team(unique_name("Sec Team"), [insider]).name
        make_team(unique_name("Sec Other"), [outsider])
        ticket = make_ticket(agent_group=team, raised_by=unique_email("sec-raiser"))
        email = make_email(str(ticket.name))
        return insider, outsider, str(ticket.name), email

    def test_agent_of_another_team_cannot_split(self):
        with change_settings("HD Settings", self.SETTINGS):
            _insider, outsider, ticket, email = self.make_team_ticket()
            frappe.set_user(outsider)
            with self.assertRaises(frappe.PermissionError):
                split_ticket("stolen", email)
            frappe.set_user("Administrator")
            self.assertEqual(
                frappe.db.get_value("Communication", email, "reference_name"), ticket
            )

    def test_agent_of_the_team_still_splits(self):
        with change_settings("HD Settings", self.SETTINGS):
            insider, _outsider, _ticket, email = self.make_team_ticket()
            frappe.set_user(insider)
            new_ticket = split_ticket("split off", email)
            # the settings are restored on exit, which needs Administrator
            frappe.set_user("Administrator")
            self.assertEqual(
                str(frappe.db.get_value("Communication", email, "reference_name")),
                str(new_ticket),
            )


class TestSearchIndexRebuild(SecurityTestCase):
    """7: rebuilding the search index is an administrator's button."""

    def test_customer_and_agent_cannot_rebuild(self):
        customer = make_portal_user().user
        agent = create_agent(unique_email("sec-agent")).name
        for user in (customer, agent):
            frappe.set_user(user)
            with (
                self.subTest(user=user),
                patch("helpdesk.search.HelpdeskSearch") as search,
                self.assertRaises(frappe.PermissionError),
            ):
                build_index()
            search.assert_not_called()

    def test_agent_manager_still_rebuilds(self):
        frappe.set_user(make_agent_manager("sec-manager"))
        with patch("helpdesk.search.HelpdeskSearch") as search:
            build_index()
        search.return_value.build_index.assert_called_once()


class TestFeedbackIsFinal(SecurityTestCase):
    """8: feedback is given after the work, once."""

    def test_customer_cannot_raise_a_ticket_already_rated(self):
        customer = make_portal_user()
        frappe.set_user(customer.user)
        with self.assertRaises(frappe.PermissionError):
            new(
                {
                    "subject": "rated at birth",
                    "description": "x",
                    "feedback_rating": 1,
                    "feedback_extra": "great",
                }
            )

    def rate_by_mail(self, ticket: str, rating: float) -> None:
        key = frappe.db.get_value("HD Ticket", ticket, "key")
        frappe.set_user("Guest")
        try:
            frappe.get_doc(
                {
                    "doctype": "HD Email Feedback",
                    "key": key,
                    "feedback_rating": rating,
                }
            ).insert(ignore_permissions=True)
        finally:
            frappe.set_user("Administrator")

    def test_mail_link_cannot_change_a_given_rating(self):
        ticket = make_ticket(raised_by=make_portal_user().user)
        frappe.db.set_value(
            "HD Ticket", ticket.name, {"status": "Closed", "feedback_rating": 1}
        )
        with self.assertRaises(frappe.PermissionError):
            self.rate_by_mail(str(ticket.name), 0.2)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "feedback_rating"), 1
        )

    def test_mail_link_still_takes_the_first_rating(self):
        ticket = make_ticket(raised_by=make_portal_user().user)
        self.rate_by_mail(str(ticket.name), 0.4)
        self.assertEqual(
            frappe.db.get_value("HD Ticket", ticket.name, "feedback_rating"), 0.4
        )


class TestContactNameIsNotAUser(SecurityTestCase):
    """9: `contact` is a Contact name; access goes through the Contact's user."""

    def make_namesake_ticket(self):
        """The ticket's contact is named like the attacker's user id."""
        attacker, victim = make_portal_user(), make_portal_user()
        contact = frappe.get_doc(
            {"doctype": "Contact", "first_name": attacker.user}
        ).insert(ignore_permissions=True)
        self.assertEqual(contact.name, attacker.user)
        ticket = make_ticket(raised_by=victim.user)
        frappe.db.set_value("HD Ticket", ticket.name, "contact", contact.name)
        return attacker, str(ticket.name)

    def test_namesake_cannot_read_the_ticket(self):
        attacker, ticket = self.make_namesake_ticket()
        frappe.set_user(attacker.user)
        self.assertFalse(frappe.has_permission("HD Ticket", "read", ticket))
        self.assertNotIn(
            ticket, [str(n) for n in frappe.get_list("HD Ticket", pluck="name")]
        )

    def test_contact_of_the_ticket_reads_it(self):
        contact, raiser = make_portal_user(), make_portal_user()
        ticket = make_ticket(raised_by=raiser.user)
        frappe.db.set_value("HD Ticket", ticket.name, "contact", contact.contact)
        frappe.set_user(contact.user)
        self.assertTrue(frappe.has_permission("HD Ticket", "read", str(ticket.name)))
        self.assertIn(
            str(ticket.name),
            [str(n) for n in frappe.get_list("HD Ticket", pluck="name")],
        )


class TestArticleVoteForgery(SecurityTestCase):
    """9: one vote per reader, only through the article."""

    def test_customer_cannot_write_vote_rows(self):
        article = make_article()
        attacker, victim = make_portal_user(), make_portal_user()
        frappe.set_user(attacker.user)
        for user in (attacker.user, victim.user):
            with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
                frappe.client.insert(
                    {
                        "doctype": "HD Article Feedback",
                        "article": article,
                        "user": user,
                        "feedback": 2,
                    }
                )

    def test_customer_still_votes_once(self):
        article = make_article()
        customer = make_portal_user()
        frappe.set_user(customer.user)
        frappe.get_doc("HD Article", article).set_feedback(1)
        frappe.get_doc("HD Article", article).set_feedback(2)
        frappe.set_user("Administrator")
        self.assertEqual(
            frappe.get_all(
                "HD Article Feedback",
                filters={"article": article},
                fields=["user", "feedback"],
            ),
            [{"user": customer.user, "feedback": "2"}],
        )


class OwnAdditionsTestCase(SecurityTestCase):
    """Our own features against the same attackers: none of them found a way in."""

    def setUp(self) -> None:
        super().setUp()
        self.raiser = make_portal_user()
        self.manager = make_portal_user("HD Customer Manager")
        self.agent = create_agent(unique_email("sec-agent")).name
        self.ticket = str(make_ticket(raised_by=self.raiser.user).name)

    def assert_refused(self, users, call) -> None:
        for user in users:
            frappe.set_user(user)
            with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
                call()
        frappe.set_user("Administrator")


class TestMaintainerNotesStayClosed(OwnAdditionsTestCase):
    def test_nobody_but_maintainers_reads_or_writes_a_note(self):
        author = create_agent(unique_email("sec-maintainer")).name
        frappe.get_doc("User", author).add_roles("Helpdesk Maintainer")
        frappe.set_user(author)
        note = maintainer_note.add_note(self.ticket, "<p>internal only</p>")["name"]
        outsiders = (self.raiser.user, self.manager.user, self.agent)
        for call in (
            lambda: maintainer_note.get_notes(self.ticket),
            lambda: maintainer_note.add_note(self.ticket, "<p>x</p>"),
            lambda: maintainer_note.edit_note(note, "<p>x</p>"),
            lambda: maintainer_note.delete_note(note),
            lambda: maintainer_note.get_maintainers(),
            lambda: frappe.client.get("HD Maintainer Note", note),
            lambda: frappe.client.get_list("HD Maintainer Note"),
        ):
            self.assert_refused(outsiders, call)


class TestMaintainerNoteCarriesNoScript(SecurityTestCase):
    """The mention notification shows the note body as HTML."""

    def make_maintainer(self) -> str:
        user = create_agent(unique_email("sec-maintainer")).name
        frappe.get_doc("User", user).add_roles("Helpdesk Maintainer")
        return user

    def test_a_json_string_body_is_sanitized(self):
        # a body that is valid JSON passes the framework's field sanitizer untouched
        author, mentioned = self.make_maintainer(), self.make_maintainer()
        ticket = str(make_ticket().name)
        frappe.set_user(author)
        note = maintainer_note.add_note(
            ticket,
            f'"<span data-type=mention data-id={mentioned} data-label=m>@m</span>'
            '<img src=x onerror=alert(1)>"',
        )
        frappe.set_user("Administrator")
        notified = frappe.get_all(
            "Notification Log",
            filters={"for_user": mentioned, "document_name": ticket},
            pluck="description",
        )
        self.assertEqual(len(notified), 1)
        for body in (note["content"], notified[0]):
            self.assertIn('data-type="mention"', body)
            self.assertNotIn("onerror", body)


class TestEmailDraftsStayPrivate(OwnAdditionsTestCase):
    def test_a_draft_belongs_to_its_author(self):
        other = create_agent(unique_email("sec-other")).name
        with change_settings("HD Settings", {"enable_email_drafts": 1}):
            frappe.set_user(self.agent)
            draft = email_draft.save_draft(
                {
                    "reference_doctype": "HD Ticket",
                    "reference_name": self.ticket,
                    "content": "<p>half written</p>",
                }
            )
            name = draft["name"]
            attackers = (self.raiser.user, self.manager.user, other)
            for call in (
                lambda: email_draft.get_draft(name),
                lambda: email_draft.save_draft(
                    {"content": "<p>x</p>"}, name, draft["modified"]
                ),
                lambda: email_draft.delete_draft(name),
                lambda: frappe.client.get("HD Email Draft", name),
                lambda: frappe.client.set_value("HD Email Draft", name, "subject", "x"),
                lambda: frappe.client.delete("HD Email Draft", name),
            ):
                self.assert_refused(attackers, call)
            frappe.set_user(other)
            listed = frappe.client.get_list("HD Email Draft")
            self.assertNotIn(name, [str(row.name) for row in listed])
            # the settings are restored on exit, which needs Administrator
            frappe.set_user("Administrator")

    def test_a_draft_cannot_carry_a_file_of_somebody_else(self):
        theirs = make_private_file(self.raiser.user)
        with change_settings("HD Settings", {"enable_email_drafts": 1}):
            self.assert_refused(
                [self.agent],
                lambda: email_draft.save_draft(
                    {
                        "reference_doctype": "HD Ticket",
                        "reference_name": self.ticket,
                        "content": "<p>x</p>",
                        "attachments": [{"file": theirs}],
                    }
                ),
            )


class TestArticleHistoryIsInternal(OwnAdditionsTestCase):
    def test_customers_reach_no_article_version(self):
        article = make_article()
        portal = (self.raiser.user, self.manager.user)
        self.assert_refused(portal, lambda: get_article_versions(article))
        self.assert_refused(portal, lambda: restore_article_version(article, "x"))
        self.assert_refused(portal, lambda: frappe.client.get_list("Version"))


class TestSignatureAndReportSettings(OwnAdditionsTestCase):
    def test_signature_preview_is_for_agents_of_the_ticket(self):
        preview = lambda: get_signature_preview("HD Ticket", self.ticket)  # noqa: E731
        self.assert_refused((self.raiser.user, self.manager.user), preview)
        with change_settings(
            "HD Settings",
            {
                "restrict_tickets_by_agent_group": 1,
                "do_not_restrict_tickets_without_an_agent_group": 0,
            },
        ):
            self.assert_refused([self.agent], preview)

    def test_issue_report_settings_are_not_writable(self):
        self.assert_refused(
            (self.raiser.user, self.manager.user, self.agent),
            lambda: frappe.client.set_value(
                "HD Settings", "HD Settings", "issue_report_in_desk", 0
            ),
        )


class TestOutsideHoursBanner(SecurityTestCase):
    """The old fork's show_outside_hours_banner read any ticket without a permission check."""

    def test_no_endpoint_answers_for_a_ticket_without_the_read_check(self):
        ticket = str(make_ticket(raised_by=make_portal_user().user).name)
        attacker = make_portal_user()
        frappe.set_user(attacker.user)
        with self.assertRaises((AttributeError, frappe.ValidationError, *REFUSED)):
            call_api(
                "helpdesk.helpdesk.doctype.hd_ticket.api.show_outside_hours_banner",
                ticket_name=ticket,
            )
        # the banner now travels with the ticket page, which checks the reader
        with self.assertRaises(frappe.PermissionError):
            get_one(ticket)
