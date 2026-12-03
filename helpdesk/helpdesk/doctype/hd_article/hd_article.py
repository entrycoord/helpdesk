# Copyright (c) 2021, Frappe Technologies and contributors
# For license information, please see license.txt

from urllib.parse import unquote, urlparse

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, get_url

from helpdesk.consts import MAINTAINER_ROLE
from helpdesk.utils import capture_event, is_agent


class HDArticle(Document):
    def validate(self):
        self.set_default_visibility()
        self.validate_article_category()
        self.validate_published_content()

    def before_insert(self):
        self.set_author()

    def before_save(self):
        self.sync_published_fields()

    def after_insert(self):
        self.capture_article_created()
        self.attach_private_files_from_content()

    def on_update(self):
        self.attach_private_files_from_content()
        self.enqueue_search_index_sync()

    def on_trash(self):
        self.check_category_length()
        self.enqueue_search_index_delete()

    def set_default_visibility(self):
        if not self.visibility:
            self.visibility = "Public"

    def set_author(self):
        self.author = frappe.session.user

    def sync_published_fields(self):
        # set published date of the hd_article
        if self.status == "Published" and not self.published_on:
            self.published_on = frappe.utils.now()
        elif self.status == "Draft" and self.published_on:
            self.published_on = None

        if self.status == "Archived" and self.category is not None:
            self.category = None

        # index is only set if not already set so explicit order is preserved
        if self.status == "Published" and self.idx == -1:
            self.idx = cint(
                frappe.db.count(
                    "HD Article",
                    {"category": self.category, "status": "Published"},
                )
            )

    def capture_article_created(self):
        count = frappe.db.count("HD Article")
        if count == 1:
            return
        capture_event("article_created")

    def attach_private_files_from_content(self):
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

    def validate_article_category(self):
        if self.has_value_changed("category") and not self.is_new():
            old_category = self.get_doc_before_save().get("category")
            self.check_category_length(old_category)

    def validate_published_content(self):
        if self.status == "Published" and not self.content:
            frappe.throw(_("Published articles must have content."))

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

    def check_category_length(self, category=None):
        category = category or self.get("category")
        if not category:
            return
        category_articles = frappe.db.count("HD Article", {"category": category})
        if category_articles == 1:
            frappe.throw(_("Category must have atleast one article"))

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
                "type": "Data",
                "key": "visibility",
                "width": "8rem",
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

    @frappe.whitelist()
    def set_feedback(self, value: int):
        # 0 empty, 1 like, 2 dislike
        user = frappe.session.user

        feedback = frappe.db.exists(
            "HD Article Feedback", {"user": user, "article": self.name}
        )
        if feedback:
            current_value = frappe.db.get_value(
                "HD Article Feedback", feedback, "feedback"
            )
            if int(current_value) == value:
                return
            frappe.db.set_value("HD Article Feedback", feedback, "feedback", value)
            frappe.db.set_value("HD Article Feedback", feedback, "feedback", value)
        else:
            frappe.new_doc(
                "HD Article Feedback", user=user, article=self.name, feedback=value
            ).insert()

    @property
    def title_slug(self) -> str:
        """
        Generate slug from article title.
        Example: "Introduction to Frappe Helpdesk" -> "introduction-to-frappe-helpdesk"

        :return: Generated slug
        """
        return self.title.lower().replace(" ", "-")


def can_access_internal_articles(user: str | None = None) -> bool:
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


def permission_query(user: str | None = None, **kwargs) -> str:
    if can_access_internal_articles(user):
        return ""
    return (
        "`tabHD Article`.status = 'Published' "
        "AND COALESCE(`tabHD Article`.visibility, 'Public') = 'Public'"
    )


READ_ONLY_PTYPES = frozenset({"read", "select", "report", "print", "export", "email"})


def has_permission(
    doc, ptype: str | None = None, user: str | None = None, **kwargs
) -> bool:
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
    return (
        doc.status == "Published"
        and (doc.get("visibility") or "Public") == "Public"
    )
