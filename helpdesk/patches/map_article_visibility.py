"""Move the fork's article visibility (Public, Internal) onto the upstream one (Public, Customers, Private)."""

import json

import frappe

# the fork's "Public" never let a guest in, so it becomes "Customers"; "Internal" was for staff only
VISIBILITY_MAP = {"Public": "Customers", "Internal": "Private"}


def execute():
    map_article_values()
    map_version_values()
    drop_article_search_index()


def map_article_values():
    article = frappe.qb.DocType("HD Article")
    # Internal first: it must never end up readable by a customer
    for old, new in (("Internal", "Private"), ("Public", "Customers")):
        frappe.qb.update(article).set(article.visibility, new).where(
            article.visibility == old
        ).run()
    frappe.qb.update(article).set(article.visibility, "Customers").where(
        article.visibility.isnull() | (article.visibility == "")
    ).run()


def map_version_values():
    """Version history restores the stored old values, so they move too."""
    for row in frappe.get_all(
        "Version",
        filters={"ref_doctype": "HD Article", "data": ["like", "%visibility%"]},
        fields=["name", "data"],
    ):
        data = json.loads(row.data)
        for change in data.get("changed") or []:
            if change[0] == "visibility":
                change[1:3] = [VISIBILITY_MAP.get(value, value) for value in change[1:3]]
        frappe.db.set_value(
            "Version", row.name, "data", json.dumps(data), update_modified=False
        )


def drop_article_search_index():
    """The index holds the old values; the framework rebuilds a missing one after migrate."""
    from helpdesk.search_sqlite import ArticleSearch

    ArticleSearch().drop_index()
