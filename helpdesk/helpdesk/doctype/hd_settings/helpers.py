import frappe
from frappe import _
from frappe.utils import get_datetime


def is_email_content_empty(content: str | None) -> bool:
    return content is None or content.strip() == ""


def get_default_email_content(type: str) -> str:
    if type == "share_feedback":
        return f"""\
<p>{_("Hello,")}</p>
<p>{_("Thanks for reaching out to us. We’d love your feedback on your recent support experience with ticket #{{ doc.name }}.")}</p>
<a href="{{{{ url }}}}" class="btn btn-primary">{_("Share Feedback")}</a>

<p>{_("Thank you!")}<br>{_("Support Team")}</p>"""

    if type == "acknowledgement":
        return f"""\
<p>{_("Hi,")}</p>
<br />
<p>{_("Thank you for reaching out to us. We've received your request and created a support ticket.")}</p>
<p>
    <strong>{_("Ticket ID:")}</strong> {{{{ doc.name }}}}<br />
    <strong>{_("Subject:")}</strong> {{{{ doc.subject }}}}<br />
</p>
<p>{_("Our team is reviewing it and will get back to you shortly.")}</p>
<br />
<p>{_("Best,")}<br />{_("Support Team")}</p>
"""

    if type == "reply_to_agents":
        return f"""\
<div>
  <p>{_("Hello,")}</p>
  <p>{_("You have a new reply on the ticket <strong>#{{ doc.name }}</strong>.")}</p>
  <p><strong>{_("Subject:")}</strong> {{{{ doc.subject }}}}</p>
  <p><strong>{_("Raised By:")}</strong> {{{{ doc.raised_by }}}}</p>
  <p><strong>{_("Priority:")}</strong> {{{{ doc.priority }}}}</p>
   <div style="margin-bottom: 10px">
    <p style="margin-bottom: 20px">{_("Message")}</p>
    <div
      style="
        background: #f3f5f8;
        padding: 10px;
        border-radius: 4px;
        border: 1px solid #e5e9ee;
      "
    >
      {{{{ message }}}}
    </div>
  </div>
  <br />
  <p>
    {_('You can view and respond to this ticket by <a href="{{ ticket_url }}">clicking here</a>.')}
  </p>
  <p>{_("Regards,")}<br />{_("Support Team")}</p>
</div>
"""

    if type == "reply_via_agent":
        return f"""\
<div>
  <h2><strong>{_("Ticket #{{ doc.name }}")}</strong></h2>
  <h3>{_("You have a new reply on this ticket")}</h3>
  <br />
  <div style="margin-bottom: 10px">
    <h3 style="margin-bottom: 20px">{_("Message")}</h3>
    <div
      style="
        background: #f3f5f8;
        padding: 10px;
        border-radius: 4px;
        border: 1px solid #e5e9ee;
      "
    >
      {{{{ message }}}}
    </div>
  </div>
  <p>{_("Please visit the customer portal to reply to this message")}</p>
  <a
    class="btn btn-primary"
    href="{{{{ ticket_url }}}}"
    rel="noopener noreferrer"
    target="_blank"
  >{_("View in Portal")}</a>
  <br />
</div>
"""


def get_default_banner_msg() -> str:
    return _(
        "Thanks for reaching out 👋. This ticket was created outside our working hours. You can expect the next response by {{ next_working_day }}."
    )


default_banner_msg = "Thanks for reaching out 👋. This ticket was created outside our working hours. You can expect the next response by {{ next_working_day }}."


@frappe.whitelist()
def get_banner_msg():
    """Get current and default banner message for settings UI"""

    current_msg = frappe.db.get_single_value(
        "HD Settings", "outside_working_hours_message"
    )
    enabled = frappe.db.get_single_value("HD Settings", "enable_outside_hours_banner")

    return {
        "default": get_default_banner_msg(),
        "current": current_msg or None,
        "enabled": bool(enabled),
    }


def get_rendered_banner_msg(ticket_id):
    banner_msg = frappe.db.get_single_value(
        "HD Settings", "outside_working_hours_message"
    )
    ticket = frappe.get_doc("HD Ticket", ticket_id).as_dict()
    if not banner_msg:
        banner_msg = get_default_banner_msg()

    next_working_day = None
    next_working_date = None
    expected_response = None

    if ticket.get("response_by"):
        next_working_day_dt = get_datetime(ticket.get("response_by"))
        next_working_day = next_working_day_dt.strftime("%A, %d %b")
        next_working_date = next_working_day_dt.strftime("%d %b")
        expected_response = next_working_day_dt.strftime("%H:%M, %A, %d %b")

    context = {
        "ticket": ticket,
        "next_working_daytime": next_working_day_dt,
        "next_working_day": next_working_day,
        "next_working_date": next_working_date,
        "expected_response": expected_response,
    }

    rendered = frappe.render_template(banner_msg, context)  # nosemgrep

    return {
        "banner_msg": rendered,
    }
