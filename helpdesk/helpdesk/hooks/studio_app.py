import frappe
from frappe import _
from frappe.utils import escape_html, get_system_timezone
from frappe.website.utils import get_home_page

from helpdesk.api.config import get_favicon, get_served_config
from helpdesk.api.general import get_reader_language
from helpdesk.utils import can_read_knowledge_base, capture_customer_event
from helpdesk.www.helpdesk.index import get_head_scripts, get_head_stylesheets


def get_boot() -> dict:
    """In boot so the timezone is there before the first date renders."""
    # Guest has a zone too, set at install, which says nothing about the visitor.
    user = (
        frappe.session.user != "Guest"
        and frappe.db.get_value(
            "User", frappe.session.user, ["time_zone", "email"], as_dict=True
        )
    ) or {}
    return {
        # the language of the dictionary, so dates read in it too
        "lang": get_reader_language(),
        "system_timezone": get_system_timezone(),
        # The zone the customer picked in Settings, else the system's, as on the desk.
        "user_timezone": user.get("time_zone") or get_system_timezone(),
        "user_email": user.get("email"),
        # Read before the first render, so a private knowledge base never flashes for a guest
        "send_guest_to_login": not can_read_knowledge_base(),
        # Frappe renders the home page at `/` instead of redirecting to it
        "home_page": "/" + get_home_page().lstrip("/"),
        # Pages put it in their tab title before get_config answers
        "brand_name": get_brand_name(),
    }


def update_website_context(context):
    """The portal shows the desk's brand name and favicon before its scripts load.
    A favicon set on the Studio app itself wins."""
    doc = context.get("doc")
    if doc and doc.doctype == "Studio App" and doc.name == "helpdesk":
        context.app_title = escape_for_shell(get_brand_name())
        context.favicon = context.favicon or escape_for_shell(get_favicon())
        add_head_assets(context)
        # Once a day per customer, for daily active customers
        if frappe.session.user != "Guest":
            capture_customer_event("customer_portal_visited", interval="1d")


def add_head_assets(context):
    """The `helpdesk_head_stylesheets` and `helpdesk_head_scripts` hooks, as on the desk.
    Frappe's published renderer has no slot for them, so the page extends it."""
    # the editor's own renderer (preview, unbuilt app) stays as it is
    if context.template != "templates/generators/app_renderer.html":
        return
    context.head_stylesheets = get_head_stylesheets()
    context.head_scripts = get_head_scripts()
    context.template = "templates/generators/helpdesk_portal.html"


def escape_for_shell(value: str | None) -> str:
    """Frappe's renderer.html prints these unescaped, inside HTML and a JS string."""
    value = escape_html(value or "").replace("\\", "&#92;")
    return " ".join(value.splitlines())


def get_brand_name() -> str:
    # translated default name; another app's brand override of get_config wins
    return get_served_config().get("brand_name") or _("Helpdesk")
