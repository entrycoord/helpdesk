import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from helpdesk.api.article import search as search_articles_api
from helpdesk.api.search import get_filter_options, search as unified_search
from helpdesk.helpdesk.doctype.hd_article.hd_article import HDArticle
from helpdesk.helpdesk.doctype.hd_ticket.api import (
    get_recent_similar_tickets,
    get_similar_tickets,
)
from helpdesk.search_sqlite import ArticleSearch, HelpdeskSearch
from helpdesk.test_utils import (
    CallbackCollector,
    make_search_article_doc,
    make_search_ticket_doc,
)


class TestArticleSearchSQLite(unittest.TestCase):
    """Real SQLite FTS5 tests for ArticleSearch, unified search, and HD-02 fixes."""

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.site_patch = patch("frappe.get_site_path", return_value=self.tmpdir.name)
        self.site_patch.start()
        self.addCleanup(self.site_patch.stop)

    def _init_empty_article_index(self) -> ArticleSearch:
        search = ArticleSearch()
        search._ensure_fts_table()
        return search

    def _init_empty_ticket_index(self) -> HelpdeskSearch:
        search = HelpdeskSearch()
        search._ensure_fts_table()
        return search

    def test_hungarian_diacritics_title_and_html_content_matching(self) -> None:
        search = self._init_empty_article_index()
        docs = [
            make_search_article_doc(
                name="ART-HU-1",
                title="Árvíztűrő tükörfúrógép karbantartás",
                content="<p>A <strong>garázskapu</strong> távirányító őrség beállítása.</p>",
            ),
            make_search_article_doc(
                name="ART-HU-2",
                title="Szállítási információk",
                content="<div>Billenőkapu szerelési útmutató <a href='https://example.com'>link</a></div>",
            ),
        ]
        prepared = [d for d in (search.prepare_document(doc) for doc in docs) if d]
        search._index_documents(prepared)

        with patch("helpdesk.search_sqlite.can_access_internal_articles", return_value=False):
            # Accented and unaccented queries match both title and HTML content body.
            for query, expected_name in (
                ("Árvíztűrő", "ART-HU-1"),
                ("arvizturo", "ART-HU-1"),
                ("tükörfúrógép", "ART-HU-1"),
                ("garázskapu", "ART-HU-1"),
                ("garazskapu", "ART-HU-1"),
                ("őrség", "ART-HU-1"),
                ("orseg", "ART-HU-1"),
                ("Billenőkapu", "ART-HU-2"),
            ):
                with self.subTest(query=query):
                    res = search.search(query)
                    names = [r["name"] for r in res["results"]]
                    self.assertIn(expected_name, names)

            res = search.search("garazskapu")
            self.assertIn("<mark>", res["results"][0]["content"])
            self.assertIn("</mark>", res["results"][0]["content"])

    def test_xss_payload_is_escaped_and_only_mark_tags_survive(self) -> None:
        search = self._init_empty_article_index()
        doc = make_search_article_doc(
            name="ART-XSS",
            title="Biztonság &lt;script&gt;alert(1)&lt;/script&gt; garázskapu",
            content=(
                "<p>Teszt &lt;script&gt;alert(1)&lt;/script&gt; "
                "<img src=x onerror=alert(1)> tükörfúrógép</p>"
            ),
        )
        search._index_documents([search.prepare_document(doc)])

        with patch("helpdesk.search_sqlite.can_access_internal_articles", return_value=True):
            res = search.search("tükörfúrógép")
            self.assertEqual(len(res["results"]), 1)
            row = res["results"][0]
            self.assertIn("<mark>", row["content"])
            self.assertNotIn("<script>", row["title"].lower())
            self.assertNotIn("<script>", row["content"].lower())
            self.assertNotIn("<img", row["content"].lower())
            self.assertIn("&lt;script&gt;", row["content"])

            title_res = search.search("garázskapu")
            self.assertIn("<mark>", title_res["results"][0]["title"])
            self.assertNotIn("<script>", title_res["results"][0]["title"].lower())
            self.assertIn("&lt;script&gt;", title_res["results"][0]["title"])

    def test_visibility_and_lifecycle_filtering(self) -> None:
        search = self._init_empty_article_index()
        public_doc = make_search_article_doc(
            name="ART-PUB",
            title="Kapunyitó programozás",
            content="<p>Publikus útmutató távirányítóhoz.</p>",
            status="Published",
            visibility="Public",
        )
        internal_doc = make_search_article_doc(
            name="ART-INT",
            title="Kapunyitó belső szervizkód",
            content="<p>Belső szerviz útmutató technikusoknak.</p>",
            status="Published",
            visibility="Private",
        )
        draft_doc = make_search_article_doc(
            name="ART-DRAFT",
            title="Kapunyitó piszkozat",
            content="<p>Nem publikált piszkozat.</p>",
            status="Draft",
            visibility="Public",
        )
        archived_doc = make_search_article_doc(
            name="ART-ARCH",
            title="Kapunyitó archivált",
            content="<p>Archivált cikk.</p>",
            status="Archived",
            visibility="Public",
        )

        # Draft and Archived must never be prepared or indexed.
        self.assertIsNone(search.prepare_document(draft_doc))
        self.assertIsNone(search.prepare_document(archived_doc))

        for d in (public_doc, internal_doc, draft_doc, archived_doc):
            search.sync_article(d)

        # Customer / non-internal user sees Public only.
        with patch("helpdesk.search_sqlite.can_access_internal_articles", return_value=False):
            cust_names = [r["name"] for r in search.search("Kapunyitó")["results"]]
            self.assertEqual(cust_names, ["ART-PUB"])

        # Agent / maintainer sees both Public and Internal, never Draft/Archived.
        with patch("helpdesk.search_sqlite.can_access_internal_articles", return_value=True):
            agent_names = [r["name"] for r in search.search("Kapunyitó")["results"]]
            self.assertEqual(set(agent_names), {"ART-PUB", "ART-INT"})

            # Unpublishing removes immediately from SQLite index.
            public_doc.status = "Draft"
            search.sync_article(public_doc)
            agent_names = [r["name"] for r in search.search("Kapunyitó")["results"]]
            self.assertEqual(agent_names, ["ART-INT"])

            # Deleting removes immediately from SQLite index.
            search.delete_article("ART-INT")
            self.assertEqual(search.search("Kapunyitó")["results"], [])

    def test_post_commit_sync_only_runs_after_commit(self) -> None:
        collector = CallbackCollector()
        article = HDArticle.__new__(HDArticle)
        article.name = "ART-COMMIT"

        with (
            patch("frappe.db", SimpleNamespace(after_commit=collector, exists=lambda *a: True), create=True),
            patch("frappe.get_doc", return_value=make_search_article_doc("ART-COMMIT", "Teszt", "<p>Body</p>")),
            patch.object(ArticleSearch, "sync_article") as sync_mock,
            patch.object(ArticleSearch, "delete_article") as delete_mock,
        ):
            article.enqueue_search_index_sync()
            # Before commit, nothing is synced; on rollback, callbacks are dropped.
            sync_mock.assert_not_called()
            collector.reset()
            collector.run()
            sync_mock.assert_not_called()

            # After commit, sync executes.
            article.enqueue_search_index_sync()
            sync_mock.assert_not_called()
            collector.run()
            sync_mock.assert_called_once()

            article.enqueue_search_index_delete()
            delete_mock.assert_not_called()
            collector.run()
            delete_mock.assert_called_once_with("ART-COMMIT")

    def test_helpdesk_search_prepare_document_fixes(self) -> None:
        search = self._init_empty_ticket_index()

        # Communication on HD Ticket sets both reference_name and reference_ticket.
        ticket_comm = frappe._dict(
            doctype="Communication",
            name="COMM-1",
            content="<p>Ügyfél válasz garázskapu ügyben</p>",
            modified="2026-12-03 12:00:00",
            reference_doctype="HD Ticket",
            reference_name="42",
            sender="customer@example.com",
            owner="customer@example.com",
        )
        prepared_comm = search.prepare_document(ticket_comm)
        self.assertIsNotNone(prepared_comm)
        self.assertEqual(prepared_comm["reference_name"], "42")
        self.assertEqual(prepared_comm["reference_ticket"], "42")

        # Non-ticket Communication and non-ticket/Info Comment return None.
        other_comm = frappe._dict(
            doctype="Communication",
            name="COMM-2",
            content="<p>Egyéb email</p>",
            modified="2026-12-03 12:00:00",
            reference_doctype="ToDo",
            reference_name="TODO-1",
            sender="a@example.com",
        )
        self.assertIsNone(search.prepare_document(other_comm))

        info_comment = frappe._dict(
            doctype="Comment",
            name="CMT-INFO",
            content="Status changed",
            modified="2026-12-03 12:00:00",
            reference_doctype="HD Ticket",
            reference_name="42",
            comment_type="Info",
            comment_email="agent@example.com",
        )
        self.assertIsNone(search.prepare_document(info_comment))

        other_comment = frappe._dict(
            doctype="Comment",
            name="CMT-OTHER",
            content="User note",
            modified="2026-12-03 12:00:00",
            reference_doctype="User",
            reference_name="user@example.com",
            comment_type="Comment",
            comment_email="agent@example.com",
        )
        self.assertIsNone(search.prepare_document(other_comment))

        # Prefilter matches Communication rows via reference_ticket.
        ticket_doc = make_search_ticket_doc(name="42", subject="Garázskapu hiba")
        search._index_documents([search.prepare_document(ticket_doc), prepared_comm])

        with (
            patch("helpdesk.search_sqlite.is_agent", return_value=False),
            patch("frappe.get_list", return_value=["42"]),
        ):
            res = search.search("válasz")
            self.assertEqual([r["name"] for r in res["results"]], ["COMM-1"])

    def test_unified_search_and_filter_options_merge_tickets_and_articles(self) -> None:
        ticket_search = self._init_empty_ticket_index()
        article_search = self._init_empty_article_index()

        ticket_doc = make_search_ticket_doc(
            name="101",
            subject="Garázskapu motor nem indul",
            description="<p>Motor hiba</p>",
            priority="High",
        )
        article_doc = make_search_article_doc(
            name="ART-101",
            title="Garázskapu motor hibaelhárítás",
            content="<p>Ellenőrizze a biztosítékot.</p>",
        )
        ticket_search._index_documents([ticket_search.prepare_document(ticket_doc)])
        article_search._index_documents([article_search.prepare_document(article_doc)])

        with (
            patch("helpdesk.search_sqlite.is_agent", return_value=True),
            patch("helpdesk.search_sqlite.can_access_internal_articles", return_value=True),
            patch("frappe.get_list", return_value=["101"]),
        ):
            merged = unified_search("Garázskapu")
            doctypes = {r["doctype"] for r in merged["results"]}
            self.assertEqual(doctypes, {"HD Ticket", "HD Article"})
            self.assertEqual(merged["summary"]["returned_matches"], 2)

            only_articles = unified_search(
                "Garázskapu", filters='{"doctype": ["HD Article"]}'
            )
            self.assertEqual(
                [r["doctype"] for r in only_articles["results"]], ["HD Article"]
            )

            only_tickets = unified_search(
                "Garázskapu", filters='{"doctype": ["HD Ticket"]}'
            )
            self.assertEqual(
                [r["doctype"] for r in only_tickets["results"]], ["HD Ticket"]
            )

            # Ticket-only filters exclude articles without raising SQLite column errors.
            high_prio = unified_search(
                "Garázskapu", filters='{"priority": ["High"]}'
            )
            self.assertEqual(
                [r["name"] for r in high_prio["results"]], ["101"]
            )

            options = get_filter_options()
            self.assertEqual(options["doctypes"].get("HD Article"), 1)
            self.assertEqual(options["doctypes"].get("HD Ticket"), 1)

    def test_caller_filters_cannot_bypass_article_permissions_or_clash_with_ticket_status(
        self,
    ) -> None:
        ticket_search = self._init_empty_ticket_index()
        article_search = self._init_empty_article_index()

        ticket_doc = make_search_ticket_doc(
            name="201",
            subject="Garázskapu nyitott jegy",
            description="<p>Nyitott hiba</p>",
            status="Open",
        )
        public_doc = make_search_article_doc(
            name="ART-PUB-2",
            title="Garázskapu nyilvános cikk",
            content="<p>Publikus leírás</p>",
            status="Published",
            visibility="Public",
        )
        internal_doc = make_search_article_doc(
            name="ART-INT-2",
            title="Garázskapu belső cikk",
            content="<p>Belső technikai leírás</p>",
            status="Published",
            visibility="Private",
        )
        ticket_search._index_documents([ticket_search.prepare_document(ticket_doc)])
        article_search._index_documents(
            [
                article_search.prepare_document(public_doc),
                article_search.prepare_document(internal_doc),
            ]
        )
        # Simulate a stale Draft row in FTS to prove status="Published" is enforced.
        article_search._index_documents(
            [
                {
                    "id": "HD Article:ART-DRAFT-STALE",
                    "doctype": "HD Article",
                    "name": "ART-DRAFT-STALE",
                    "title": "Garázskapu piszkozat",
                    "content": "Piszkozat szöveg",
                    "status": "Draft",
                    "visibility": "Public",
                    "category": "",
                    "author": "Administrator",
                }
            ]
        )

        with (
            patch("helpdesk.search_sqlite.is_agent", return_value=False),
            patch(
                "helpdesk.search_sqlite.can_access_internal_articles",
                return_value=False,
            ),
            patch("frappe.get_list", return_value=["201"]),
        ):
            for bad_filter in ({"visibility": "Private"}, {"status": "Draft"}):
                with self.subTest(bad_filter=bad_filter):
                    direct_names = {
                        r["name"]
                        for r in article_search.search("Garázskapu", filters=bad_filter)[
                            "results"
                        ]
                    }
                    self.assertNotIn("ART-INT-2", direct_names)
                    self.assertNotIn("ART-DRAFT-STALE", direct_names)
                    self.assertEqual(direct_names, {"ART-PUB-2"})

                    unified = unified_search(
                        "Garázskapu",
                        filters=frappe.as_json({"doctype": ["HD Article"], **bad_filter}),
                    )
                    unified_names = {r["name"] for r in unified["results"]}
                    self.assertNotIn("ART-INT-2", unified_names)
                    self.assertNotIn("ART-DRAFT-STALE", unified_names)

            # Ticket status="Open" must skip ArticleSearch cleanly.
            with patch.object(ArticleSearch, "search") as article_search_mock:
                status_res = unified_search(
                    "Garázskapu", filters='{"status": ["Open"]}'
                )
                article_search_mock.assert_not_called()
                self.assertEqual([r["name"] for r in status_res["results"]], ["201"])

    def test_article_api_search_formats_and_verifies_against_the_database(self) -> None:
        article_search = self._init_empty_article_index()
        article_search._index_documents(
            [
                article_search.prepare_document(
                    make_search_article_doc(
                        name="ART-1",
                        title="Tükörfúrógép használata",
                        content="<p>Árvíztűrő teszt &lt;script&gt;alert(1)&lt;/script&gt;</p>",
                        category="CAT-1",
                    )
                ),
                article_search.prepare_document(
                    make_search_article_doc(
                        name="ART-STALE",
                        title="Tükörfúrógép törölt",
                        content="<p>Árvíztűrő törölt cikk</p>",
                    )
                ),
            ]
        )

        real_get_all = frappe.get_all

        def fake_get_all(doctype, *args, **kwargs):
            if doctype != "HD Article":
                return real_get_all(doctype, *args, **kwargs)
            # ART-STALE is gone from the database
            if kwargs.get("pluck") == "name":
                return ["ART-1"]
            return [
                frappe._dict(
                    name="ART-1",
                    title="Tükörfúrógép használata",
                    category_name="Szerszámok",
                )
            ]

        with (
            patch("helpdesk.search_sqlite.can_access_internal_articles", return_value=False),
            patch("helpdesk.api.article.make_article_filters", return_value={}),
            patch("frappe.get_all", side_effect=fake_get_all),
        ):
            self.assertEqual(search_articles_api("   "), [])
            results = search_articles_api("Árvíztűrő")
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["name"], "ART-1")
            self.assertEqual(results[0]["subject"], "Tükörfúrógép használata")
            self.assertEqual(results[0]["headings"], "Szerszámok")
            self.assertIn("<mark>", results[0]["description"])
            self.assertNotIn("<script>", results[0]["description"].lower())

    def test_get_similar_tickets_excludes_self_and_handles_missing_index(self) -> None:
        # Missing index degrades gracefully to [].
        with (
            patch("frappe.db", SimpleNamespace(get_value=lambda *a, **kw: "Garázskapu hiba"), create=True),
        ):
            self.assertEqual(get_similar_tickets("1"), [])

        ticket_search = self._init_empty_ticket_index()
        docs = [
            make_search_ticket_doc(name="1", subject="Garázskapu távirányító nem nyit"),
            make_search_ticket_doc(name="2", subject="Garázskapu távirányító elem csere"),
            make_search_ticket_doc(name="3", subject="Garázskapu motor zúg"),
            make_search_ticket_doc(name="4", subject="Garázskapu sín akadozik"),
            make_search_ticket_doc(name="5", subject="Garázskapu fotocellás érzékelő"),
        ]
        ticket_search._index_documents([ticket_search.prepare_document(d) for d in docs])

        def fake_get_list(doctype, **kwargs):
            if doctype != "HD Ticket":
                return []
            filters = kwargs.get("filters") or {}
            if "name" in filters and isinstance(filters["name"], list):
                wanted = set(filters["name"][1])
                return [
                    frappe._dict(
                        name=d.name,
                        subject=d.subject,
                        status="Open",
                        priority="Medium",
                        creation=d.modified,
                        modified=d.modified,
                    )
                    for d in docs
                    if d.name in wanted
                ]
            return [d.name for d in docs]

        with (
            patch("helpdesk.search_sqlite.is_agent", return_value=True),
            patch("frappe.get_list", side_effect=fake_get_list),
            patch("frappe.has_permission", return_value=True),
            patch(
                "frappe.db",
                SimpleNamespace(
                    exists=lambda *a: True,
                    get_value=lambda dt, name, field, **kw: (
                        "Garázskapu távirányító nem nyit"
                        if field == "subject"
                        else [None, None]
                    ),
                ),
                create=True,
            ),
            patch(
                "helpdesk.helpdesk.doctype.hd_ticket.api.get_recent_tickets",
                return_value=[],
            ),
        ):
            payload = get_recent_similar_tickets("1")
            similar = payload["similar_tickets"]
            self.assertEqual(len(similar), 3)
            self.assertNotIn("1", [s["name"] for s in similar])
