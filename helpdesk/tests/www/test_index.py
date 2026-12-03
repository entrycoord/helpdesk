from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.www.helpdesk.index import get_head_stylesheets

TEST_UTILS = "helpdesk.test_utils"


class TestHeadStylesheets(FrappeTestCase):
    def collect(self, *hook_functions: str) -> list[str]:
        paths = [f"{TEST_UTILS}.{name}" for name in hook_functions]
        with patch.object(frappe, "get_hooks", return_value=paths) as get_hooks:
            hrefs = get_head_stylesheets()
        get_hooks.assert_called_once_with("helpdesk_head_stylesheets")
        return hrefs

    def test_no_hook_gives_no_hrefs(self):
        self.assertEqual(self.collect(), [])

    def test_keeps_only_safe_hrefs_without_duplicates(self):
        """Site-relative and https hrefs pass, in order and once; protocol-relative,
        bare https://, http, javascript, quote-injecting, empty and non-string values are dropped."""
        self.assertEqual(
            self.collect("head_stylesheets_theme", "head_stylesheets_second"),
            [
                "/api/method/example.theme?v=1",
                "https://cdn.example.com/theme.css",
                "/assets/example/second.css",
            ],
        )

    def test_broken_hook_is_logged_and_skipped(self):
        """A raising hook or a non-list result never breaks the page nor the other hooks."""
        with patch.object(frappe, "log_error") as log_error:
            hrefs = self.collect(
                "head_stylesheets_broken",
                "head_stylesheets_wrong_type",
                "head_stylesheets_second",
            )

        self.assertEqual(hrefs, ["/assets/example/second.css"])
        titles = [call.kwargs["title"] for call in log_error.call_args_list]
        self.assertEqual(len(titles), 2)
        self.assertIn("head_stylesheets_broken", titles[0])
        self.assertIn("head_stylesheets_wrong_type", titles[1])

    def test_failing_error_log_does_not_break_the_page(self):
        with patch.object(frappe, "log_error", side_effect=RuntimeError("log down")):
            hrefs = self.collect("head_stylesheets_broken", "head_stylesheets_second")

        self.assertEqual(hrefs, ["/assets/example/second.css"])
