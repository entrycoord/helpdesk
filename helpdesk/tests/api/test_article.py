import tempfile
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.api.article import NUM_RESULTS, get_article_stats, search
from helpdesk.search_sqlite import ArticleSearch
from helpdesk.test_utils import (
    create_agent,
    create_contact,
    make_agent_manager,
    make_article,
    make_article_feedback,
    unique_email,
)


class TestGetArticleStats(FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.published = make_article()
        self.draft = make_article(status="Draft")

    def test_counts_views_likes_and_dislikes_of_one_article(self) -> None:
        frappe.db.set_value("HD Article", self.published, "views", 7)
        for feedback in (1, 1, 2, 0):
            make_article_feedback(self.published, feedback)
        make_article_feedback(self.draft, 1)

        stats = get_article_stats(self.published)

        self.assertEqual(stats, {"views": 7, "likes": 2, "dislikes": 1})

    def test_administrator_reads_stats_of_draft(self) -> None:
        self.assertEqual(get_article_stats(self.draft)["likes"], 0)

    def test_agent_reads_stats_of_draft(self) -> None:
        with self.set_user(create_agent(unique_email("article-agent")).name):
            self.assertEqual(get_article_stats(self.draft)["dislikes"], 0)

    def test_agent_manager_reads_stats_of_draft(self) -> None:
        user = make_agent_manager("article-manager")

        with self.set_user(user):
            self.assertEqual(get_article_stats(self.draft)["likes"], 0)

    def test_customer_reads_stats_of_published_article(self) -> None:
        make_article_feedback(self.published, 1)

        customer = create_contact("Article Customer", unique_email("article-customer"))

        with self.set_user(customer["user"]):
            self.assertEqual(get_article_stats(self.published)["likes"], 1)

    def test_customer_cannot_read_stats_of_unpublished_article(self) -> None:
        archived = make_article(status="Archived")
        customer = create_contact("Article Customer", unique_email("article-customer"))

        for article in (self.draft, archived, "missing-article"):
            with self.subTest(article=article), self.set_user(customer["user"]):
                with self.assertRaises(frappe.PermissionError):
                    get_article_stats(article)

    def test_inactive_agent_cannot_read_stats_of_draft(self) -> None:
        agent = create_agent(unique_email("article-agent")).name
        frappe.db.set_value("HD Agent", agent, "is_active", 0)

        with self.set_user(agent), self.assertRaises(frappe.PermissionError):
            get_article_stats(self.draft)


class TestSearchArticles(FrappeTestCase):
    def setUp(self) -> None:
        frappe.set_user("Administrator")
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        site_patch = patch("frappe.get_site_path", return_value=self.tmpdir.name)
        site_patch.start()
        self.addCleanup(site_patch.stop)
        self.articles = [
            make_article(title=f"Password reset guide {i}")
            for i in range(NUM_RESULTS + 1)
        ]

    def test_empty_query_returns_empty_list(self) -> None:
        self.assertEqual(search(""), [])
        self.assertEqual(search("   "), [])

    def test_limits_results_to_num_results(self) -> None:
        ArticleSearch().build_index()

        result = search("password reset")

        self.assertEqual(len(result), NUM_RESULTS)
        for item in result:
            self.assertIn("name", item)
            self.assertIn("subject", item)
            self.assertIn("description", item)
            self.assertEqual(item["visibility"], "Public")

    def test_no_match_returns_empty_list(self) -> None:
        ArticleSearch().build_index()

        self.assertEqual(search("nonexistentxyzterm"), [])

    def test_customer_never_sees_unpublished_or_internal_article(self) -> None:
        published = self.articles[0]
        draft = make_article(title="Password draft", status="Draft")
        archived = make_article(title="Password archived", status="Archived")
        internal = make_article(title="Password internal", status="Published")
        frappe.db.set_value("HD Article", internal, "visibility", "Internal")

        idx = ArticleSearch()
        idx.build_index()
        # Simulate stale index row for draft/archived as well.
        idx._index_documents(
            [
                {
                    "id": f"HD Article:{draft}",
                    "doctype": "HD Article",
                    "name": draft,
                    "title": "Password draft",
                    "content": "reset",
                    "status": "Published",
                    "visibility": "Public",
                    "category": "",
                    "author": "Administrator",
                }
            ]
        )

        customer = create_contact("Article Customer", unique_email("article-customer"))
        with self.set_user(customer["user"]):
            names = [r["name"] for r in search("password")]

        self.assertIn(published, names)
        self.assertNotIn(draft, names)
        self.assertNotIn(archived, names)
        self.assertNotIn(internal, names)
