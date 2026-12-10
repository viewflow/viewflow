from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path

from viewflow import this
from viewflow.workflow import Flow, flow
from viewflow.workflow.flow import FlowAppViewset, views as flow_views


class ChartScopedFlow(Flow):
    denied_process_pks = set()

    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()

    def has_view_permission(self, user, obj=None):
        if obj is not None and obj.pk in self.denied_process_pks:
            return False
        return super().has_view_permission(user, obj)


urlpatterns = [path("", FlowAppViewset(ChartScopedFlow).urls)]


@override_settings(ROOT_URLCONF=__name__)
class Test(TestCase):
    """The process chart shows task statuses, it needs the same per-process
    view permission as the process detail page."""

    def setUp(self):
        User.objects.create_superuser("admin", password="pwd")
        self.assertTrue(self.client.login(username="admin", password="pwd"))
        self.allowed = ChartScopedFlow.start.run()
        self.denied = ChartScopedFlow.start.run()
        ChartScopedFlow.denied_process_pks = {self.denied.pk}
        self.addCleanup(setattr, ChartScopedFlow, "denied_process_pks", set())

    def test_process_chart(self):
        self.assertEqual(self.client.get(f"/{self.denied.pk}/").status_code, 403)
        self.assertEqual(self.client.get(f"/{self.denied.pk}/chart/").status_code, 403)
        self.assertEqual(self.client.get(f"/{self.allowed.pk}/chart/").status_code, 200)

    def test_flow_chart(self):
        self.assertEqual(self.client.get("/chart/").status_code, 200)

    def test_missing_process_chart(self):
        self.assertEqual(self.client.get("/100500/chart/").status_code, 404)

    def test_user_without_flow_access(self):
        User.objects.create_user("nobody", password="pwd")
        self.assertTrue(self.client.login(username="nobody", password="pwd"))

        self.assertEqual(self.client.get(f"/{self.allowed.pk}/chart/").status_code, 403)
        self.assertEqual(self.client.get("/100500/chart/").status_code, 403)
