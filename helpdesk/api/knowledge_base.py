import json
from collections import Counter

import frappe
from bs4 import BeautifulSoup
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import get_user_info_for_avatar

from helpdesk.helpdesk.doctype.hd_article.hd_article import (
    can_access_internal_articles,
)

RESTORABLE_ARTICLE_FIELDS = frozenset({"title", "content", "category", "visibility"})


def _parse_version_changes(data: str | None) -> list[dict]:
    if not data:
        return []
    try:
        parsed = json.loads(data)
    except (TypeError, ValueError):
        return []
    changed = parsed.get("changed") if isinstance(parsed, dict) else []
    if not isinstance(changed, list):
        return []
    return [
        {"field": entry[0], "old": entry[1], "new": entry[2]}
        for entry in changed
        if isinstance(entry, (list, tuple)) and len(entry) >= 3
    ]


def _resolve_restorable_field_value(field: str, value):
    if field == "category":
        if not value:
            return True, None
        if frappe.db.exists("HD Article Category", value):
            return True, value
        resolved = frappe.db.get_value(
            "HD Article Category", {"category_name": value}, "name"
        )
        return (True, resolved) if resolved else (False, None)
    if field == "visibility":
        allowed = ("Public", "Internal")
        if value in allowed:
            return True, value
        translated = {_(opt): opt for opt in allowed}
        return (True, translated[value]) if value in translated else (False, None)
    if field == "title":
        return (True, value) if value else (False, None)
    if field == "content":
        return True, value or ""
    return False, None


@frappe.whitelist()
def get_article_versions(name: str) -> list[dict]:
    if not can_access_internal_articles():
        frappe.throw(_("Access denied"), frappe.PermissionError)
    doc = _get_readable_article(name)
    rows = frappe.get_all(
        "Version",
        filters={"ref_doctype": "HD Article", "docname": doc.name},
        fields=["name", "owner", "creation", "data"],
        order_by="creation desc",
        limit_page_length=50,
    )
    return [
        {
            "name": row.name,
            "owner": get_user_info_for_avatar(row.owner),
            "creation": row.creation,
            "changes": _parse_version_changes(row.data),
        }
        for row in rows
    ]


@frappe.whitelist()
def restore_article_version(name: str, version_name: str) -> dict:
    if not can_access_internal_articles():
        frappe.throw(_("Access denied"), frappe.PermissionError)
    doc = frappe.get_doc("HD Article", name)
    doc.check_permission("write")

    version = frappe.get_doc("Version", version_name)
    if version.ref_doctype != "HD Article" or version.docname != doc.name:
        frappe.throw(
            _("Version does not belong to this article"), frappe.ValidationError
        )

    changes = _parse_version_changes(version.data)
    restored_fields: list[str] = []
    for entry in changes:
        field = entry["field"]
        if field not in RESTORABLE_ARTICLE_FIELDS:
            continue
        ok, resolved = _resolve_restorable_field_value(field, entry["old"])
        if not ok:
            continue
        setattr(doc, field, resolved)
        if field not in restored_fields:
            restored_fields.append(field)

    doc.status = "Draft"
    doc.save()
    return {
        "name": doc.name,
        "status": doc.status,
        "restored_fields": restored_fields,
    }


def _get_readable_article(name: str):
    try:
        doc = frappe.get_doc("HD Article", name)
    except frappe.DoesNotExistError:
        if not can_access_internal_articles():
            frappe.throw(_("Access denied"), frappe.PermissionError)
        raise
    doc.check_permission("read")
    return doc


@frappe.whitelist()
def get_article(name: str):
    doc = _get_readable_article(name)

    author = get_user_info_for_avatar(doc.author)
    feedback = (
        frappe.db.get_value(
            "HD Article Feedback",
            {"article": name, "user": frappe.session.user},
            "feedback",
        )
        or 0
    )

    return {
        "name": doc.name,
        "title": doc.title,
        "content": doc.content,
        "author": author,
        "creation": doc.creation,
        "status": doc.status,
        "visibility": doc.visibility or "Public",
        "published_on": doc.published_on,
        "modified": doc.modified,
        "category_name": frappe.db.get_value(
            "HD Article Category", doc.category, "category_name"
        ),
        "category_id": doc.category,
        "feedback": int(feedback),
    }


@frappe.whitelist()
def delete_articles(articles: list[str]):
    for article in articles:
        frappe.delete_doc("HD Article", article)


@frappe.whitelist()
def create_category(title: str):
    if title.strip().lower() == "general":
        frappe.throw(
            _(
                "General is a reserved category name. Please use a different name to proceed."
            )
        )
    category = frappe.new_doc("HD Article Category", category_name=title).insert()
    article = frappe.new_doc(
        "HD Article", title="New Article", category=category.name
    ).insert()
    return {"article": article.name, "category": category.name}


@frappe.whitelist()
def move_to_category(category: str, articles: list[str]):
    frappe.has_permission("HD Article", "write", throw=True)

    for article in articles:
        try:
            article_category = frappe.db.get_value("HD Article", article, "category")
            category_existing_articles = frappe.db.count(
                "HD Article", {"category": article_category}
            )
            if category_existing_articles == 1:
                frappe.throw(_("Category must have atleast one article"))
                return
            else:
                frappe.db.set_value(
                    "HD Article", article, "category", category, update_modified=False
                )
        except Exception as e:
            frappe.db.rollback()
            frappe.throw(_("Error moving article to category"))


@frappe.whitelist()
def get_categories():
    categories = frappe.get_list(
        "HD Article Category",
        fields=["name", "category_name", "modified"],
        limit_page_length=0,
    )
    articles = frappe.get_list(
        "HD Article",
        filters={"status": "Published"},
        fields=["category"],
        limit_page_length=0,
    )
    counts = Counter(a.category for a in articles if a.category)
    for c in categories:
        c["article_count"] = counts.get(c.name, 0)

    categories.sort(key=lambda c: c["article_count"], reverse=True)
    categories = [c for c in categories if c["article_count"] > 0]
    return categories


@frappe.whitelist()
def get_category_articles(category: str):
    articles = frappe.get_list(
        "HD Article",
        filters={"category": category, "status": "Published"},
        fields=[
            "name",
            "title",
            "visibility",
            "published_on",
            "modified",
            "author",
            "content",
        ],
    )
    for article in articles:
        article["author"] = get_user_info_for_avatar(article["author"])
        soup = BeautifulSoup(article["content"] or "", "html.parser")
        article["content"] = str(soup.text)[:100]

    return articles


@frappe.whitelist()
def merge_category(source: str, target: str):
    frappe.has_permission("HD Article Category", "delete", throw=True)

    if source == target:
        frappe.throw(_("Source and target category cannot be same"))
    general_category = get_general_category()
    if source == general_category:
        frappe.throw(_("Cannot merge General category"))
    source_articles = frappe.get_all(
        "HD Article",
        filters={"category": source},
        pluck="name",
    )
    for article in source_articles:
        frappe.db.set_value(
            "HD Article", article, "category", target, update_modified=False
        )

    frappe.delete_doc("HD Article Category", source)


@frappe.whitelist()
def get_general_category():
    return frappe.db.get_value(
        "HD Article Category", {"category_name": "General"}, "name"
    )


@frappe.whitelist()
def get_category_title(category: str):
    frappe.has_permission("HD Article Category", "read", throw=True)
    if not can_access_internal_articles():
        visible = frappe.get_list(
            "HD Article",
            filters={"category": category, "status": "Published"},
            limit=1,
        )
        if not visible:
            frappe.throw(_("Access denied"), frappe.PermissionError)
    return frappe.db.get_value("HD Article Category", category, "category_name")


@frappe.whitelist()
@rate_limit(key="article", seconds=60 * 60)
def increment_views(article: str):
    doc = _get_readable_article(article)
    views = (doc.views or 0) + 1
    frappe.db.set_value("HD Article", article, "views", views, update_modified=False)
