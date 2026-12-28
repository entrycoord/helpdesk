# Copyright (c) 2021, Frappe Technologies and contributors
# For license information, please see license.txt

from urllib.parse import unquote, urlparse

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.desk.reportview import get_filters_cond
from frappe.model.document import Document
from frappe.types.filter import Filters
from frappe.utils import cint, evaluate_filters, get_url
from frappe.website.utils import cleanup_page_name

from helpdesk.consts import MAINTAINER_ROLE
from helpdesk.helpdesk.doctype.hd_article_category.hd_article_category import (
    get_joining_visibility,
    index_articles,
    validate_keeps_content,
)
from helpdesk.helpdesk.doctype.hd_customer.hd_customer import CUSTOMER_ROLES
from helpdesk.utils import capture_event, is_agent

PUBLIC = "Public"
CUSTOMERS = "Customers"
PRIVATE = "Private"
EXCERPT_LENGTH = 140
# the home page features this many; PIN_LIMITS in knowledgeBaseDraft.ts mirrors it
MAX_PINNED_ARTICLES = 5


class HDArticle(Document):
    def validate(self):
        # archived articles leave their category, so the length check sees it
        if self.status == "Archived":
            self.category = None
        self.validate_article_category()
        self.validate_published_content()
        self.validate_pin()

    def validate_pin(self):
        """Order is 1-based; 0 means unpinned. Only Published articles customers can read stay pinned."""
        if self.status != "Published" or self.visibility == PRIVATE:
            self.pinned = 0
        if not self.pinned:
            self.pinned_order = 0
            return
        before = self.get_doc_before_save()
        if not (before and before.pinned):
            # ponytail: count-then-pin races, a row lock if concurrent pins matter
            pins = frappe.db.count(
                "HD Article", {"pinned": 1, "name": ["!=", self.name]}
            )
            if pins >= MAX_PINNED_ARTICLES:
                throw_pin_limit()
        if cint(self.pinned_order) < 1:
            # pinned from the article itself: it goes last
            last = frappe.get_all(
                "HD Article",
                filters={"pinned": 1, "name": ["!=", self.name]},
                fields=[{"MAX": "pinned_order", "as": "last"}],
            )[0].last
            self.pinned_order = cint(last) + 1

    def validate_article_category(self):
        if self.has_value_changed("category") and not self.is_new():
            validate_keeps_content(
                self.get_doc_before_save().get("category"), leaving_article=self.name
            )

    def validate_published_content(self):
        if self.status == "Published" and not self.content:
            frappe.throw(_("Published articles must have content."))

    def before_insert(self):
        self.author = frappe.session.user
        self.inherit_category_visibility()

    def before_save(self):
        self.excerpt = get_excerpt(self.content)

        # set published date of the hd_article
        if self.status == "Published" and not self.published_on:
            self.published_on = frappe.utils.now()
        elif self.status == "Draft" and self.published_on:
            self.published_on = None

        # index is only set if its not set already, this allows defining index
        # at the time of creation itself if not set the index is set to the
        # last index + 1, i.e. the hd_article is added at the end
        if self.status == "Published" and self.idx == -1:
            self.idx = cint(
                frappe.db.count(
                    "HD Article",
                    {"category": self.category, "status": "Published"},
                )
            )

    def inherit_category_visibility(self):
        if (
            self.visibility == CUSTOMERS
            and self.category
            and get_joining_visibility(self.category) == PRIVATE
        ):
            self.visibility = PRIVATE

    def after_insert(self):
        self.attach_private_files_from_content()
        count = frappe.db.count("HD Article")
        if count == 1:
            return
        capture_event("article_created")

    def on_update(self):
        self.update_search_index()
        self.attach_private_files_from_content()
        self.enqueue_search_index_sync()

    def on_trash(self):
        validate_keeps_content(self.category, leaving_article=self.name)
        self.update_search_index()
        self.enqueue_search_index_delete()

    def update_search_index(self):
        index_articles([self.name], queue="short")

    def attach_private_files_from_content(self):
        """Readers get a private file only when it hangs off an article they can read."""
        urls = self._extract_private_file_urls()
        if not urls:
            return
        files = frappe.get_list(
            "File",
            filters={
                "file_url": ["in", urls],
                "is_private": 1,
                "is_folder": 0,
                "owner": frappe.session.user,
                "attached_to_doctype": ["is", "not set"],
            },
            pluck="name",
        )
        for file_name in files:
            frappe.db.set_value(
                "File",
                file_name,
                {
                    "attached_to_doctype": "HD Article",
                    "attached_to_name": self.name,
                    "attached_to_field": "content",
                },
            )

    def _extract_private_file_urls(self) -> list[str]:
        if not self.content:
            return []
        site_netloc = urlparse(get_url()).netloc
        urls: set[str] = set()
        soup = BeautifulSoup(self.content, "html.parser")
        for tag in soup.find_all(True):
            for attr in ("src", "href"):
                raw = tag.get(attr)
                if not raw:
                    continue
                parsed = urlparse(raw)
                if parsed.scheme or parsed.netloc:
                    if parsed.scheme not in ("http", "https") or parsed.netloc != site_netloc:
                        continue
                if parsed.path.startswith("/private/files/"):
                    urls.add(parsed.path)
                    urls.add(unquote(parsed.path))
        return list(urls)

    def enqueue_search_index_sync(self):
        article_name = self.name

        def sync():
            try:
                if not frappe.db.exists("HD Article", article_name):
                    return
                from helpdesk.search_sqlite import ArticleSearch

                doc = frappe.get_doc("HD Article", article_name)
                ArticleSearch().sync_article(doc)
            except Exception:
                frappe.log_error("HD Article search index sync failed")

        frappe.db.after_commit.add(sync)

    def enqueue_search_index_delete(self):
        article_name = self.name

        def delete():
            try:
                from helpdesk.search_sqlite import ArticleSearch

                ArticleSearch().delete_article(article_name)
            except Exception:
                frappe.log_error("HD Article search index delete failed")

        frappe.db.after_commit.add(delete)

    @staticmethod
    def default_list_data():
        columns = [
            {
                "label": "Title",
                "type": "Data",
                "key": "title",
                "width": "20rem",
            },
            {
                "label": "Status",
                "type": "status",
                "key": "status",
                "width": "10rem",
            },
            {
                "label": "Visibility",
                "type": "Select",
                "key": "visibility",
                "width": "10rem",
            },
            {
                "label": "Author",
                "type": "Link",
                "key": "author",
                "width": "17rem",
            },
            {
                "label": "Last Modified",
                "type": "Datetime",
                "key": "modified",
                "width": "8rem",
            },
        ]
        return {"columns": columns}

    def set_feedback(self, value: int, visitor_id: str | None = None):
        """0 none, 1 like, 2 dislike; guests are keyed by `visitor_id`."""
        value = cint(value)
        if value not in (0, 1, 2):
            frappe.throw(_("Invalid vote"))
        self.validate_voter(visitor_id)
        self.save_feedback(get_voter(visitor_id), value)

    def validate_voter(self, visitor_id: str | None):
        if frappe.session.user != "Guest":
            return
        if not frappe.db.get_single_value(
            "HD Settings", "allow_anonymous_article_voting"
        ):
            frappe.throw(_("Voting requires an account"), frappe.PermissionError)
        if not visitor_id:
            frappe.throw(_("Please enable cookies to vote"))

    def save_feedback(self, voter: dict, value: int):
        feedback = frappe.db.exists(
            "HD Article Feedback", {**voter, "article": self.name}
        )
        if feedback:
            frappe.db.set_value("HD Article Feedback", feedback, "feedback", value)
            return
        # guests lack create permission; validate_voter is the gate
        frappe.get_doc(
            {
                "doctype": "HD Article Feedback",
                "article": self.name,
                "feedback": value,
                **voter,
            }
        ).insert(ignore_permissions=True)

    @property
    def title_slug(self) -> str:
        """Display only; the server ignores the slug in URLs."""
        return cleanup_page_name(self.title)


def get_excerpt(html: str | None) -> str:
    """First paragraph only: headings and table cells would run into it."""
    soup = BeautifulSoup(html or "", "html.parser")
    paragraph = next((p for p in soup.find_all("p") if p.get_text(strip=True)), soup)
    return " ".join(paragraph.get_text().split())[:EXCERPT_LENGTH]


def can_access_internal_articles(user: str | None = None) -> bool:
    """Agents, System Managers and maintainers (unless deactivated) read every article."""
    if user is None:
        user = frappe.session.user
    if not user or user == "Guest":
        return False
    if user == "Administrator":
        return True
    roles = set(frappe.get_roles(user))
    if "System Manager" in roles:
        return True
    if is_agent(user):
        return True
    if MAINTAINER_ROLE in roles:
        active = frappe.db.get_value("HD Agent", user, "is_active")
        return True if active is None else bool(active)
    return False


def can_view_article(user: str, article) -> bool:
    if can_access_internal_articles(user):
        return True
    return evaluate_filters(
        article, Filters(make_article_filters(user), doctype="HD Article")
    )


def make_article_filters(user: str | None = None, **extra) -> dict:
    user = user or frappe.session.user
    filters = {"status": "Published", **extra}
    if not can_access_internal_articles(user):
        filters["visibility"] = ["in", get_readable_visibilities(user)]
    return filters


def get_readable_visibilities(user: str) -> list[str]:
    """Other apps' signed-in users lack a customer role: Public only."""
    if set(CUSTOMER_ROLES) & set(frappe.get_roles(user)):
        return [PUBLIC, CUSTOMERS]
    return [PUBLIC]


def get_voter(visitor_id: str | None) -> dict | None:
    if frappe.session.user != "Guest":
        return {"user": frappe.session.user}
    return {"visitor_id": visitor_id} if visitor_id else None


def permission_query(user: str | None = None) -> str | None:
    user = user or frappe.session.user
    if can_access_internal_articles(user):
        return None
    conditions = get_filters_cond(
        "HD Article", make_article_filters(user), [], ignore_permissions=True
    )
    return conditions.removeprefix(" and ")


READ_ONLY_PTYPES = frozenset({"read", "select", "report", "print", "export", "email"})


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
    """Only internal readers write; the rest read what `can_view_article` allows."""
    if user is None:
        user = frappe.session.user
    if not user:
        return False
    if can_access_internal_articles(user):
        return True
    if ptype and ptype not in READ_ONLY_PTYPES:
        return False
    if doc is None:
        return True
    return can_view_article(user, doc)


def throw_pin_limit():
    frappe.throw(
        _("You can pin up to {0} articles").format(MAX_PINNED_ARTICLES),
        title=_("Too many pinned articles"),
    )
