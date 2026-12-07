from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from helpdesk.www.helpdesk.index import get_boot


class TestBootSocketioPort(IntegrationTestCase):
    """The page boot hands the site's socketio_port to the desk, which builds the realtime URL from it
    (site config first, so a dev proxy can publish the websocket service on the page port)."""

    def test_boot_carries_the_site_socketio_port(self):
        with patch.dict(frappe.conf, {"socketio_port": 8280}):
            self.assertEqual(get_boot().socketio_port, 8280)

    def test_boot_without_a_socketio_port_is_none_not_an_error(self):
        """Removed setting: the desk falls back to the page origin (socketUrl), the page still loads."""
        with patch.dict(frappe.conf, clear=False):
            frappe.conf.pop("socketio_port", None)
            self.assertIsNone(get_boot().socketio_port)
