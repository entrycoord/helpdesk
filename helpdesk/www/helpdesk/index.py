import re

import frappe
from frappe import _
from frappe.core.doctype.user.user import needs_password_setup
from frappe.utils import get_system_timezone
from frappe.utils.jinja_globals import is_rtl

from helpdesk.api.config import get_served_config
from helpdesk.api.setup import is_setup_pending
from helpdesk.helpdesk.doctype.hd_settings.helpers import get_customer_home_page
from helpdesk.utils import get_agent_name, is_agent

no_cache = 1

SIDEBAR_NAME = re.compile(r"^[A-Za-z0-9_-]+$")


def get_context(context):
    frappe.db.commit()  # nosemgrep
    redirect_customer_home()
    context.boot = get_boot()
    context.head_stylesheets = get_head_stylesheets()
    context.head_scripts = get_head_scripts()
    return context


def redirect_customer_home():
    """Customer roles keep `/helpdesk` as their home, so a user who is also an
    agent lands on the desk. Everyone else goes on to the portal from here."""
    # as `has_desk_access` in api/auth.py
    if (
        frappe.session.user == "Guest"
        or is_agent()
        or "System Manager" in frappe.get_roles()
    ):
        return
    # Deep links stay with the desk router, which sends customers to the same page on the portal
    if frappe.request.path.rstrip("/") not in ("", "/helpdesk"):
        return
    frappe.local.flags.redirect_location = get_customer_home_page()
    # 302: the target follows HD Settings and the user's roles, so browsers must not cache it
    raise frappe.Redirect(302)


@frappe.whitelist(methods=["POST"], allow_guest=True, rate_limit=None)  # nosemgrep
def get_context_for_dev():
    """The helpdesk app's boot data, for the frontend dev server.
    Session user, agent, site, formats, timezone, CSRF token and installed apps.
    Developer mode only."""
    if not frappe.conf.developer_mode:
        frappe.throw(_("This method is only meant for developer mode"))
    return get_boot()


def get_boot():
    return frappe._dict(
        {
            "default_route": get_default_route(),
            "customer_home_page": get_customer_home_page(),
            "site_name": frappe.local.site,
            "socketio_port": frappe.conf.socketio_port,
            "read_only_mode": frappe.flags.read_only,
            "csrf_token": frappe.sessions.get_csrf_token(),
            "setup_complete": frappe.is_setup_complete(),
            "setup_pending": is_setup_pending(),
            "needs_password_setup": frappe.session.user != "Guest"
            and needs_password_setup(),
            "session_user": frappe.session.user,
            "agent": get_agent_name(),
            "date_format": frappe.get_system_settings("date_format"),
            "time_format": frappe.get_system_settings("time_format"),
            "default_country": frappe.db.get_default("country"),
            "timezone": {
                "system": get_system_timezone(),
                "user": frappe.db.get_value("User", frappe.session.user, "time_zone")
                or get_system_timezone(),
            },
            "lang": frappe.local.lang,
            "dir": "rtl" if is_rtl() else "ltr",
            "apps": frappe.get_installed_apps(),
            "sidebar_items": get_sidebar_items(),
            "hd_config": get_served_config(),
        }
    )


def get_default_route():
    return "/helpdesk"


def get_sidebar_items() -> list[dict]:
    """Menu items of other apps from the `helpdesk_sidebar_items` hook.

    Each hook entry is a dotted path to a callable returning a list of
    `{"key", "label", "icon", "tooltip"}` (`icon`: an icon name as the views use). A broken
    entry is logged and skipped, and of two items with one key the first stays.
    """
    items: dict[str, dict] = {}
    for path in frappe.get_hooks("helpdesk_sidebar_items") or []:
        try:
            for raw in frappe.get_attr(path)():
                key, label, icon = raw["key"], raw["label"], raw["icon"]
                if not SIDEBAR_NAME.match(key) or not label or not SIDEBAR_NAME.match(icon):
                    raise ValueError(f"{path}: invalid sidebar item {raw!r}")
                items.setdefault(
                    key,
                    {"key": key, "label": label, "icon": icon, "tooltip": raw.get("tooltip") or label},
                )
        except Exception:
            try:
                frappe.log_error(title=f"Helpdesk sidebar item hook failed: {path}")
            except Exception:
                pass  # logging must not break the page load either
    return list(items.values())


def get_head_stylesheets() -> list[str]:
    """Collect stylesheet hrefs from the `helpdesk_head_stylesheets` hook.

    Each hook entry is a dotted path to a callable returning a list of hrefs.
    A broken entry is logged and skipped, so it can never break the page.
    Only site-relative ("/x") and "https://<host>" hrefs are kept, in first-seen order.
    """
    return collect_head_urls(
        "helpdesk_head_stylesheets", "Helpdesk head stylesheet hook failed"
    )


def get_head_scripts() -> list[str]:
    """Collect script srcs from the `helpdesk_head_scripts` hook.

    Same contract as `get_head_stylesheets`; index.html renders each src as a
    deferred `<script src>` at the end of <head> (no inline code).
    """
    return collect_head_urls(
        "helpdesk_head_scripts", "Helpdesk head script hook failed"
    )


def collect_head_urls(hook: str, error_title: str) -> list[str]:
    urls: list[str] = []
    for path in frappe.get_hooks(hook) or []:
        try:
            result = frappe.get_attr(path)()
            if not isinstance(result, (list, tuple)):
                raise TypeError(
                    f"{path} returned {type(result).__name__}, expected list"
                )
            for url in result:
                if is_allowed_head_url(url) and url not in urls:
                    urls.append(url)
        except Exception:
            try:
                frappe.log_error(title=f"{error_title}: {path}")
            except Exception:
                pass  # logging must not break the page load either
    return urls


def is_allowed_head_url(url) -> bool:
    if not isinstance(url, str) or any(c.isspace() or c in "\"'<>\\" for c in url):
        return False
    if url.startswith("https://"):
        return len(url) > len("https://")  # a bare scheme has no host
    return url.startswith("/") and not url.startswith("//")
