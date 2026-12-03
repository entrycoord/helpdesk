import frappe
from frappe import _
from frappe.search.sqlite_search import SQLiteSearchIndexMissingError

from helpdesk.helpdesk.doctype.hd_article.hd_article import (
    can_access_internal_articles,
)
from helpdesk.search_sqlite import ArticleSearch

NUM_RESULTS = 5


@frappe.whitelist()
def get_article_stats(article_name: str):
    try:
        doc = frappe.get_doc("HD Article", article_name)
    except frappe.DoesNotExistError:
        if not can_access_internal_articles():
            frappe.throw(_("Access denied"), frappe.PermissionError)
        raise
    doc.check_permission("read")
    views = doc.views

    likes = frappe.db.count(
        "HD Article Feedback",
        filters={
            "article": article_name,
            "feedback": 1,
        },
    )

    dislikes = frappe.db.count(
        "HD Article Feedback",
        filters={
            "article": article_name,
            "feedback": 2,
        },
    )

    return {
        "views": views,
        "likes": likes,
        "dislikes": dislikes,
    }


@frappe.whitelist()
def search(query: str) -> list:
    query = (query or "").strip()
    if not query:
        return []

    article_search = ArticleSearch()
    if not article_search.index_exists():
        try:
            article_search.build_index()
        except Exception:
            frappe.log_error("Article search index lazy build failed")
            return []

    if not article_search.index_exists():
        return []

    try:
        hits = article_search.search(query).get("results") or []
    except SQLiteSearchIndexMissingError:
        return []

    hits = hits[:NUM_RESULTS]
    names = [h["name"] for h in hits if h.get("name")]
    if not names:
        return []

    # Verify against DB via get_list so stale or unpermitted entries never leak.
    allowed_docs = {
        doc.name: doc
        for doc in frappe.get_list(
            "HD Article",
            filters={"name": ["in", names], "status": "Published"},
            fields=["name", "title", "category", "visibility"],
        )
    }
    categories = {d.category for d in allowed_docs.values() if d.get("category")}
    category_names = (
        dict(
            frappe.get_list(
                "HD Article Category",
                filters={"name": ["in", list(categories)]},
                fields=["name", "category_name"],
                as_list=True,
            )
        )
        if categories
        else {}
    )

    results = []
    for hit in hits:
        doc = allowed_docs.get(hit.get("name"))
        if not doc:
            continue
        results.append(
            {
                "id": hit.get("id") or f"HD Article:{doc.name}",
                "name": doc.name,
                "subject": doc.title,
                "headings": category_names.get(doc.get("category"), "") or "",
                "description": hit.get("content") or "",
                "visibility": doc.get("visibility") or "Public",
            }
        )
    return results
