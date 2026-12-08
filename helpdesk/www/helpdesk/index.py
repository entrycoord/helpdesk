import frappe
from frappe import _
from frappe.utils import cint, get_system_timezone
from frappe.utils.jinja_globals import is_rtl

from helpdesk.utils import get_agent_name

no_cache = 1


def get_context(context):
    frappe.db.commit()  # nosemgrep
    context.boot = get_boot()
    context.head_stylesheets = get_head_stylesheets()
    context.head_scripts = get_head_scripts()
    return context


@frappe.whitelist(methods=["POST"], allow_guest=True)
def get_context_for_dev():
    if not frappe.conf.developer_mode:
        frappe.throw(_("This method is only meant for developer mode"))
    return get_boot()


def get_boot():
    return frappe._dict(
        {
            "default_route": get_default_route(),
            "site_name": frappe.local.site,
            "socketio_port": frappe.conf.socketio_port,
            "read_only_mode": frappe.flags.read_only,
            "csrf_token": frappe.sessions.get_csrf_token(),
            "setup_complete": cint(frappe.get_system_settings("setup_complete")),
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
        }
    )


def get_default_route():
    return "/helpdesk"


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
