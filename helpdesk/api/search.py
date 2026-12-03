# Copyright (c) 2025, Frappe Technologies Pvt. Ltd. and Contributors
# MIT License. See license.txt

import json

import frappe
from frappe import _
from frappe.search.sqlite_search import SQLiteSearchIndexMissingError

from helpdesk.search_sqlite import ArticleSearch, HelpdeskSearch

TICKET_DOCTYPES = frozenset({"HD Ticket", "Comment", "Communication"})
ARTICLE_FILTER_KEYS = frozenset({"visibility", "category", "author"})
TICKET_ONLY_FILTER_KEYS = frozenset(
    {
        "agent_group",
        "priority",
        "status",
        "customer",
        "reference_doctype",
        "reference_name",
        "reference_ticket",
    }
)


def _parse_doctypes(raw_doctypes) -> set[str]:
    if isinstance(raw_doctypes, str):
        return {raw_doctypes} if raw_doctypes else set()
    if isinstance(raw_doctypes, (list, tuple, set)):
        return {d for d in raw_doctypes if d}
    return set()


def _merge_search_results(
    responses: list[dict], limit: int, title_only: bool, applied_filters: dict
) -> dict:
    all_results = []
    total_matches = 0
    filtered_matches = 0
    duration = 0.0
    corrected_words = {}
    corrected_queries = []

    for res in responses:
        all_results.extend(res.get("results") or [])
        summary = res.get("summary") or {}
        total_matches += summary.get("total_matches") or 0
        filtered_matches += summary.get("filtered_matches") or 0
        duration += summary.get("duration") or 0.0
        if summary.get("corrected_words"):
            corrected_words.update(summary["corrected_words"])
        if summary.get("corrected_query"):
            corrected_queries.append(summary["corrected_query"])

    all_results.sort(key=lambda r: -(r.get("score") or 0))
    merged = all_results[:limit]
    return {
        "results": merged,
        "summary": {
            "duration": round(duration, 3),
            "total_matches": total_matches,
            "returned_matches": len(merged),
            "corrected_words": corrected_words or None,
            "corrected_query": corrected_queries[0] if corrected_queries else None,
            "title_only": title_only,
            "filtered_matches": filtered_matches,
            "applied_filters": applied_filters,
        },
    }


@frappe.whitelist()
def search(
    query: str, filters: str | None = None, limit: int = 20, title_only: bool = False
):
    """Main search endpoint for the dedicated search page"""
    if not query or len(query.strip()) < 2:
        frappe.throw(_("Search query must be at least 2 characters"))

    try:
        limit = min(int(limit or 20), 100)
    except (ValueError, TypeError):
        limit = 20

    _filters = {}
    if isinstance(filters, dict):
        _filters = filters
    elif isinstance(filters, str):
        try:
            _filters = json.loads(filters) if filters else {}
        except json.JSONDecodeError:
            _filters = {}

    requested_doctypes = _parse_doctypes(_filters.get("doctype"))
    want_tickets = not requested_doctypes or bool(requested_doctypes & TICKET_DOCTYPES)
    has_ticket_only_filters = any(_filters.get(k) for k in TICKET_ONLY_FILTER_KEYS)
    want_articles = (
        not requested_doctypes or "HD Article" in requested_doctypes
    ) and not has_ticket_only_filters

    ticket_search = HelpdeskSearch()
    article_search = ArticleSearch()
    ticket_exists = ticket_search.index_exists()
    article_exists = article_search.index_exists()

    if (want_tickets or want_articles) and not (
        (want_tickets and ticket_exists) or (want_articles and article_exists)
    ):
        if "System Manager" in frappe.get_roles():
            frappe.throw(
                _(
                    "Search index not available. Build it by running helpdesk.search_sqlite.build_index."
                )
            )
        frappe.throw(_("Search is temporarily unavailable. Please try again later."))

    responses = []
    try:
        if want_tickets and ticket_exists:
            ticket_filters = dict(_filters)
            if requested_doctypes:
                ticket_filters["doctype"] = list(requested_doctypes & TICKET_DOCTYPES)
            responses.append(
                ticket_search.search(query, filters=ticket_filters, title_only=title_only)
            )
        if want_articles and article_exists:
            article_filters = {
                k: v for k, v in _filters.items() if k in ARTICLE_FILTER_KEYS
            }
            responses.append(
                article_search.search(
                    query, filters=article_filters, title_only=title_only
                )
            )
    except SQLiteSearchIndexMissingError:
        if "System Manager" in frappe.get_roles():
            frappe.throw(
                _(
                    "Search index not available. Build it by running helpdesk.search_sqlite.build_index."
                )
            )
        frappe.throw(_("Search is temporarily unavailable. Please try again later."))

    return _merge_search_results(responses, limit, title_only, _filters)


@frappe.whitelist()
def get_filter_options():
    """Get available filter options for search interface"""
    ticket_search = HelpdeskSearch()
    article_search = ArticleSearch()

    options = (
        ticket_search.get_filter_options()
        if ticket_search.index_exists()
        else {
            "teams": {},
            "statuses": {},
            "priorities": {},
            "customers": {},
            "doctypes": {},
        }
    )

    if article_search.index_exists():
        article_count = article_search.get_indexed_count()
        if article_count:
            options["doctypes"]["HD Article"] = article_count

    return options
