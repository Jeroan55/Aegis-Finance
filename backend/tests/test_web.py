import unittest

from app import web
from app.main import app


class DashboardPageTests(unittest.TestCase):
    def test_dashboard_served_at_root(self):
        response = web.dashboard()
        self.assertEqual(200, response.status_code)
        self.assertIn("text/html", response.media_type)
        html = response.body.decode("utf-8")
        self.assertIn("<title>Aegis Finance", html)
        for endpoint in ("/net-worth", "/net-worth/history", "/accounts"):
            self.assertIn(endpoint, html)

    def test_dashboard_not_in_api_docs(self):
        self.assertNotIn("/", app.openapi()["paths"])


if __name__ == "__main__":
    unittest.main()
