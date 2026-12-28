# Copyright (c) 2025, Frappe Technologies Pvt. Ltd. and Contributors
# MIT License. See license.txt

import html

import frappe
from frappe.search.sqlite_search import SQLiteSearch, SQLiteSearchIndexMissingError

from helpdesk.helpdesk.doctype.hd_article.hd_article import (
    PRIVATE,
    can_access_internal_articles,
    get_readable_visibilities,
)
from helpdesk.utils import is_agent

# Most tickets to bind as an exact IN (...) prefilter; past this the prefilter is
# skipped and results are permission-checked after the search instead, since an
# unbounded IN list hits SQLite's bound-variable ceiling.
PREFILTER_LIMIT = 500


class HelpdeskSearch(SQLiteSearch):
    INDEX_NAME = "helpdesk_search.db"

    # Resting value: core search() can bail before get_search_filters() runs.
    is_post_filter_required = False

    INDEX_SCHEMA = {
        "metadata_fields": [
            "agent_group",
            "customer",
            "status",
            "priority",
            "owner",
            "reference_doctype",
            "reference_name",
            "reference_ticket",
        ],
        "tokenizer": "unicode61 remove_diacritics 2 tokenchars '-_'",
    }

    INDEXABLE_DOCTYPES = {
        "HD Ticket": {
            "fields": [
                "name",
                {"title": "subject"},
                {"content": "description"},
                "modified",
                "agent_group",
                "status",
                "priority",
                "raised_by",
                "owner",
            ],
        },
        "Comment": {
            "fields": [
                "name",
                "content",
                "modified",
                "reference_doctype",
                "reference_name",
                "comment_type",
                "comment_email",
                "owner",
            ],
            "filters": {"reference_doctype": "HD Ticket", "comment_type": "Comment"},
        },
        "Communication": {
            "fields": [
                "name",
                "content",
                "modified",
                "reference_doctype",
                "reference_name",
                "sender",
                "owner",
            ],
            "filters": {"reference_doctype": "HD Ticket"},
        },
    }

    def search(self, query, title_only: bool = False, filters: dict | None = None):
        result = super().search(query, title_only=title_only, filters=filters)
        if not is_agent():
            # agent-internal comments never surface to portal users, even on
            # tickets they can read
            result["results"] = [
                r for r in result["results"] if r.get("doctype") != "Comment"
            ]
            result["summary"]["filtered_matches"] = len(result["results"])
        if self.is_post_filter_required:
            result["results"] = self._drop_unpermitted(result["results"])
            result["summary"]["filtered_matches"] = len(result["results"])
        return result

    def get_search_filters(self) -> dict:
        """Return permission filters based on accessible tickets."""
        accessible_tickets = self.get_accessible_tickets()
        self.is_post_filter_required = accessible_tickets is None
        if self.is_post_filter_required:
            return {}
        return {"reference_ticket": accessible_tickets}

    def get_accessible_tickets(self) -> list[str] | None:
        """Accessible tickets when few enough to prefilter, else None."""
        tickets = frappe.get_list(
            "HD Ticket", pluck="name", limit_page_length=PREFILTER_LIMIT + 1
        )
        if len(tickets) > PREFILTER_LIMIT:
            return None
        return tickets

    def _drop_unpermitted(self, results: list[dict]) -> list[dict]:
        """Permission gate for the unprefiltered branch: one get_list bounded by
        the result count, not table size. Rows without a ticket are dropped."""
        candidates = {self._ticket_of(row) for row in results}
        candidates.discard(None)
        if not candidates:
            return []
        allowed = set(
            frappe.get_list(
                "HD Ticket", filters={"name": ["in", list(candidates)]}, pluck="name"
            )
        )
        return [r for r in results if self._ticket_of(r) in allowed]

    @staticmethod
    def _ticket_of(result: dict) -> str | None:
        """Communication rows carry their ticket in reference_name, not reference_ticket."""
        return result.get("reference_ticket") or result.get("reference_name")

    def _get_accessible_tickets(self):
        """Get tickets accessible to current user based on helpdesk permissions."""
        return frappe.get_list("HD Ticket", pluck="name")

    def prepare_document(self, doc):
        """Prepare a document for indexing with helpdesk-specific handling."""
        config = self.doc_configs.get(getattr(doc, "doctype", None))
        if not config:
            return None
        for field, expected in (config.get("filters") or {}).items():
            val = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
            if val != expected:
                return None

        document = super().prepare_document(doc)
        if not document:
            return None

        if doc.doctype == "Comment":
            if doc.reference_name:
                document["reference_ticket"] = str(doc.reference_name)
            document["owner"] = doc.comment_email

        if doc.doctype == "Communication":
            document["reference_doctype"] = doc.reference_doctype
            if doc.reference_doctype == "HD Ticket" and doc.reference_name:
                ticket_id = str(doc.reference_name)
                document["reference_name"] = ticket_id
                document["reference_ticket"] = ticket_id
            document["owner"] = doc.sender

        if doc.doctype == "HD Ticket":
            document["reference_ticket"] = str(doc.name)

        return document

    def get_filter_options(self):
        """Get available filter options for search interface."""
        if not self.index_exists():
            return {
                "teams": {},
                "statuses": {},
                "priorities": {},
                "customers": {},
                "doctypes": {},
            }

        # Get accessible tickets first
        accessible_tickets = self._get_accessible_tickets()
        if not accessible_tickets:
            return {
                "teams": {},
                "statuses": {},
                "priorities": {},
                "customers": {},
                "doctypes": {},
            }

        # The ticket list binds as one json variable per column instead of 3N
        # placeholders, which hit SQLite's bound-variable ceiling. Three columns
        # because each row type stores its ticket in a different one.
        sql = """
			SELECT
				agent_group,
				status,
				priority,
				customer,
				doctype,
				COUNT(*) as count
			FROM search_fts
			WHERE (name IN (SELECT value FROM json_each(?))
				OR reference_name IN (SELECT value FROM json_each(?))
				OR reference_ticket IN (SELECT value FROM json_each(?)))
			GROUP BY agent_group, status, priority, customer, doctype
		"""

        tickets_json = frappe.as_json(accessible_tickets)
        results = self.sql(sql, [tickets_json] * 3, read_only=True)

        # Aggregate the results
        teams = {}
        statuses = {}
        priorities = {}
        customers = {}
        doctypes = {}

        for row in results:
            if row["agent_group"]:
                teams[row["agent_group"]] = (
                    teams.get(row["agent_group"], 0) + row["count"]
                )
            if row["status"]:
                statuses[row["status"]] = statuses.get(row["status"], 0) + row["count"]
            if row["priority"]:
                priorities[row["priority"]] = (
                    priorities.get(row["priority"], 0) + row["count"]
                )
            if row["customer"]:
                customers[row["customer"]] = (
                    customers.get(row["customer"], 0) + row["count"]
                )
            if row["doctype"]:
                doctypes[row["doctype"]] = (
                    doctypes.get(row["doctype"], 0) + row["count"]
                )

        return {
            "teams": teams,
            "statuses": statuses,
            "priorities": priorities,
            "customers": customers,
            "doctypes": doctypes,
        }


class ArticleSearch(SQLiteSearch):
    INDEX_NAME = "helpdesk_article_search.db"

    INDEX_SCHEMA = {
        "metadata_fields": ["status", "visibility", "category", "author"],
        "tokenizer": "unicode61 remove_diacritics 2 tokenchars '-_'",
    }

    INDEXABLE_DOCTYPES = {
        "HD Article": {
            "fields": [
                "name",
                "title",
                "content",
                "modified",
                "status",
                "visibility",
                "category",
                "author",
            ],
            "filters": {"status": "Published"},
        }
    }

    def search(self, query, title_only: bool = False, filters: dict | None = None):
        """Enforce Published status and readable visibilities for non-internal callers."""
        safe_filters = dict(filters or {})
        safe_filters.pop("status", None)
        if not can_access_internal_articles():
            safe_filters.pop("visibility", None)
        return super().search(query, title_only=title_only, filters=safe_filters)

    def get_search_filters(self) -> dict:
        """Restrict search to Published articles the user's visibility covers."""
        if can_access_internal_articles():
            return {"status": "Published"}
        return {
            "status": "Published",
            "visibility": get_readable_visibilities(frappe.session.user),
        }

    def prepare_document(self, doc):
        """Prepare a Published HD Article for indexing with HTML-escaped FTS text."""
        status = doc.get("status") if hasattr(doc, "get") else getattr(doc, "status", None)
        if status != "Published":
            return None

        document = super().prepare_document(doc)
        if not document:
            return None

        visibility = (
            doc.get("visibility")
            if hasattr(doc, "get")
            else getattr(doc, "visibility", None)
        )
        document["visibility"] = visibility or PRIVATE
        # Escape before FTS storage so SQLite highlight/snippet only emits <mark> tags.
        document["title"] = html.escape(document.get("title") or "")
        document["content"] = html.escape(document.get("content") or "")
        return document

    def index_doc(self, doctype, docname):
        """Index Published articles and remove unpublished ones."""
        doc = frappe.get_doc(doctype, docname)
        self.raise_if_not_indexed()
        document = self.prepare_document(doc)
        if document:
            self._index_documents([document])
        else:
            self.remove_doc(doctype, docname)

    def sync_article(self, doc) -> None:
        """Sync an HD Article document to SQLite after commit without breaking saves."""
        try:
            if not self.is_search_enabled():
                return
            if isinstance(doc, str):
                doc = frappe.get_doc("HD Article", doc)
            status = (
                doc.get("status") if hasattr(doc, "get") else getattr(doc, "status", None)
            )
            if not self.index_exists():
                if status == "Published":
                    self.build_index()
                return
            if status == "Published":
                document = self.prepare_document(doc)
                if document:
                    self._index_documents([document])
            else:
                self.remove_doc("HD Article", doc.name)
        except Exception:
            frappe.log_error("HD Article search index sync failed")

    def delete_article(self, name: str) -> None:
        """Remove a deleted HD Article from the SQLite index."""
        try:
            if not self.is_search_enabled() or not self.index_exists():
                return
            self.remove_doc("HD Article", name)
        except Exception:
            frappe.log_error("HD Article search index delete failed")

    def get_indexed_count(self) -> int:
        """Return permission-filtered count of indexed articles."""
        if not self.index_exists():
            return 0
        clauses, params = [], []
        for field, value in self.get_search_filters().items():
            values = value if isinstance(value, list) else [value]
            clauses.append(f"{field} IN ({', '.join('?' * len(values))})")
            params.extend(values)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.sql(
            f"SELECT COUNT(*) as count FROM search_fts {where_sql}",
            params,
            read_only=True,
        )
        return int(rows[0]["count"]) if rows else 0


def search_article_sections(query: str, qtype: str = "and") -> list[dict]:
    """Article hits in the shape of `helpdesk.search.search`, so upstream's article search and
    deflection run on the SQLite index. `qtype` is ignored; a missing index is built once."""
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
    names = [hit["name"] for hit in hits if hit.get("name")]
    if not names:
        return []

    # title and category come from the database: the index may be stale
    articles = {
        row.name: row
        for row in frappe.get_all(
            "HD Article",
            filters={"name": ["in", names]},
            fields=["name", "title", "category.category_name as category_name"],
        )
    }
    items = [
        {
            "id": hit.get("id") or f"HD Article:{hit['name']}",
            "name": hit["name"],
            "subject": articles[hit["name"]].title,
            "headings": articles[hit["name"]].category_name or "",
            "description": hit.get("content") or "",
            "score": hit.get("score") or 0,
        }
        for hit in hits
        if hit.get("name") in articles
    ]
    return [{"title": "Articles", "items": items}]


def build_index():
    """Build search indexes for tickets and KB articles."""
    HelpdeskSearch().build_index()
    ArticleSearch().build_index()


def build_article_index():
    """Build KB article search index."""
    ArticleSearch().build_index()
