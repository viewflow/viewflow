import re

from dash import dcc, html
from dash.dependencies import Input, Output
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path

from viewflow.contrib.plotly import Dashboard
from viewflow.urls import Site

dashboard = Dashboard(
    app_name="dashboard",
    title="Test dashboard",
    layout=html.Div(
        [
            dcc.Input(id="secret-input", value="hidden"),
            html.Div(id="secret-output"),
        ]
    ),
)


@dashboard.callback(
    Output("secret-output", "children"), [Input("secret-input", "value")]
)
def reveal_secret(value):
    return f"secret is {value}"


site = Site(
    title="Test site",
    # No wrapping Application/permission -- the realistic gap: a developer
    # who forgets to wrap a Dashboard in a permission-gated Application.
    viewsets=[dashboard],
)

urlpatterns = [path("", site.urls)]


@override_settings(ROOT_URLCONF=__name__)
class Test(TestCase):  # noqa: D101
    def test_layout_endpoint_requires_authentication(self):
        response = self.client.get("/dashboard/_dash-layout/")
        self.assertEqual(response.status_code, 403)

    def test_dependencies_endpoint_requires_authentication(self):
        response = self.client.get("/dashboard/_dash-dependencies/")
        self.assertEqual(response.status_code, 403)

    def test_update_component_endpoint_requires_authentication(self):
        response = self.client.post(
            "/dashboard/_dash-update-component",
            data='{"output":"secret-output.children","outputs":{"id":"secret-output","property":"children"},"inputs":[{"id":"secret-input","property":"value","value":"hidden"}]}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_authenticated_user_can_still_use_the_dashboard(self):
        # Regression guard: the fix must not lock out legitimate users.
        user = User.objects.create_user("dashuser", password="pwd")
        self.client.force_login(user)

        self.assertEqual(self.client.get("/dashboard/_dash-layout/").status_code, 200)
        self.assertEqual(
            self.client.get("/dashboard/_dash-dependencies/").status_code, 200
        )
        response = self.client.post(
            "/dashboard/_dash-update-component",
            data='{"output":"secret-output.children","outputs":{"id":"secret-output","property":"children"},"inputs":[{"id":"secret-input","property":"value","value":"hidden"}]}',
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"secret is hidden", response.content)

    def test_component_suites_endpoint_requires_authentication(self):
        response = self.client.get(
            "/dashboard/_dash-component-suites/dash/dcc/dash_core_components.js"
        )
        self.assertEqual(response.status_code, 403)

    def test_page_scripts_are_served_from_the_installed_dash(self):
        # Regression guard: the scripts used to be vendored as static files and
        # returned 404 after a Dash upgrade changed their names.
        self.client.force_login(User.objects.create_user("dashuser", password="pwd"))

        page = self.client.get("/dashboard/")
        urls = re.findall(
            r'src="([^"]*/_dash-component-suites/[^"]*)"', page.content.decode()
        )
        self.assertTrue(any("react-dom" in url for url in urls), urls)

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn("javascript", response["Content-Type"])
                self.assertIn("max-age=31536000", response["Cache-Control"])

    def test_component_suites_endpoint_serves_lazy_loaded_scripts(self):
        self.client.force_login(User.objects.create_user("dashuser", password="pwd"))

        # Not in the page: dash_core_components.js requests it for dcc.Graph.
        url = "/dashboard/_dash-component-suites/dash/dcc/async-graph.js"
        # Another worker could have rendered the page.
        dashboard.__dict__.pop("dash_app", None)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        response = self.client.get(url, headers={"if-none-match": response["ETag"]})
        self.assertEqual(response.status_code, 304)

    def test_component_suites_endpoint_serves_declared_files_only(self):
        self.client.force_login(User.objects.create_user("dashuser", password="pwd"))

        for path in (
            "dash/dash.py",
            "dash/../dash/dash.py",
            "os/path.py",
            "dash/no.js",
        ):
            with self.subTest(path=path):
                response = self.client.get(f"/dashboard/_dash-component-suites/{path}")
                self.assertEqual(response.status_code, 404)
