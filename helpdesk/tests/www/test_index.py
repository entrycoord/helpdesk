import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from helpdesk.www.helpdesk.index import (
    get_head_scripts,
    get_head_stylesheets,
    get_sidebar_items,
)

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


class TestSidebarItems(FrappeTestCase):
    def collect(self, *hook_functions: str) -> list[dict]:
        paths = [f"{__name__}.{name}" for name in hook_functions]
        with patch.object(frappe, "get_hooks", return_value=paths):
            return get_sidebar_items()

    def test_no_hook_gives_no_items(self):
        self.assertEqual(self.collect(), [])

    def test_keeps_valid_items_once_and_skips_broken_hooks(self):
        with patch.object(frappe, "log_error") as log_error:
            items = self.collect("sidebar_items_good", "sidebar_items_broken", "sidebar_items_twice")
        self.assertEqual([(i["key"], i["tooltip"]) for i in items], [("calendar", "Calendar")])
        self.assertEqual(log_error.call_count, 1)


def sidebar_items_good():
    return [{"key": "calendar", "label": "Calendar", "icon": "calendar"}]


def sidebar_items_broken():
    return [{"key": "x y", "label": "Broken", "icon": "calendar"}]


def sidebar_items_twice():
    return [{"key": "calendar", "label": "Second", "icon": "calendar"}]


class TestHeadScripts(FrappeTestCase):
    def collect(self, *hook_functions: str) -> list[str]:
        paths = [f"{TEST_UTILS}.{name}" for name in hook_functions]
        with patch.object(frappe, "get_hooks", return_value=paths) as get_hooks:
            srcs = get_head_scripts()
        get_hooks.assert_called_once_with("helpdesk_head_scripts")
        return srcs

    def test_no_hook_gives_no_srcs(self):
        self.assertEqual(self.collect(), [])

    def test_keeps_only_safe_srcs_without_duplicates(self):
        """Site-relative and https srcs pass, in order and once; protocol-relative,
        bare https://, http, javascript, data, tag-breaking, empty and non-string values are dropped."""
        self.assertEqual(
            self.collect("head_scripts_loader", "head_scripts_second"),
            [
                "/assets/example/loader.js?v=1",
                "https://cdn.example.com/loader.js",
                "/assets/example/second.js",
            ],
        )

    def test_broken_hook_is_logged_and_skipped(self):
        with patch.object(frappe, "log_error") as log_error:
            srcs = self.collect(
                "head_scripts_broken", "head_scripts_wrong_type", "head_scripts_second"
            )

        self.assertEqual(srcs, ["/assets/example/second.js"])
        titles = [call.kwargs["title"] for call in log_error.call_args_list]
        self.assertEqual(len(titles), 2)
        self.assertIn("Helpdesk head script hook failed", titles[0])
        self.assertIn("head_scripts_broken", titles[0])
        self.assertIn("head_scripts_wrong_type", titles[1])

    def test_failing_error_log_does_not_break_the_page(self):
        with patch.object(frappe, "log_error", side_effect=RuntimeError("log down")):
            srcs = self.collect("head_scripts_broken", "head_scripts_second")

        self.assertEqual(srcs, ["/assets/example/second.js"])


def head_template_loops() -> str:
    """The Jinja loops desk/vite.config.js adds to the end of <head> in the built index.html."""
    config = Path(
        frappe.get_app_path("helpdesk"), "..", "desk", "vite.config.js"
    ).read_text()
    return "".join(re.findall(r"`(\{% for [^`]*\{% endfor %\})`", config))


class TestHeadTemplateLoops(FrappeTestCase):
    def test_loops_come_from_the_vite_config(self):
        self.assertEqual(head_template_loops().count("{% for"), 2)

    def test_no_registered_hook_renders_nothing(self):
        """Without a hook the page is byte-identical to the one before the hooks existed."""
        template = head_template_loops()
        self.assertEqual(frappe.render_template(template, {}), "")
        self.assertEqual(
            frappe.render_template(
                template, {"head_stylesheets": [], "head_scripts": []}
            ),
            "",
        )

    def test_scripts_are_deferred_external_escaped_and_after_stylesheets(self):
        out = frappe.render_template(
            head_template_loops(),
            {"head_stylesheets": ["/a.css"], "head_scripts": ["/a.js?x=1&y=2"]},
        )
        self.assertEqual(
            out,
            '<link rel="stylesheet" href="/a.css"><script src="/a.js?x=1&amp;y=2" defer></script>',
        )
