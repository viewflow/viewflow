from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path

from viewflow import this
from viewflow.workflow import Flow, flow
from viewflow.workflow.flow import FlowViewset, WorkflowAppViewset, views as flow_views


class StartOpenFlow(Flow):
    start = flow.Start(flow_views.CreateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()

    def has_view_permission(self, user, obj=None):
        return user.is_authenticated


class StartClosedFlow(Flow):
    start = flow.Start(flow_views.CreateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()

    def has_view_permission(self, user, obj=None):
        return user.is_authenticated and user.username == "bob"


urlpatterns = [
    path(
        "app/",
        WorkflowAppViewset(
            flow_viewsets=[FlowViewset(StartOpenFlow), FlowViewset(StartClosedFlow)]
        ).urls,
    ),
]


@override_settings(ROOT_URLCONF=__name__)
class Test(TestCase):
    """A user allowed into the application by one flow must not start a
    process of another flow of the same application."""

    def setUp(self):
        self.alice = User.objects.create_user("alice", password="pwd")
        self.bob = User.objects.create_user("bob", password="pwd")

    def _start(self, flow_class):
        return self.client.post(
            flow_class.instance.reverse("start:execute"),
            {"_viewflow_activation-started": "2000-01-01"},
        )

    def _count(self, flow_class):
        return flow_class.process_class.objects.filter(flow_class=flow_class).count()

    def test_can_execute(self):
        self.assertFalse(StartClosedFlow.start.can_execute(self.alice))
        self.assertTrue(StartClosedFlow.start.can_execute(self.bob))
        self.assertTrue(StartOpenFlow.start.can_execute(self.alice))

    def test_start_process_of_unavailable_flow(self):
        self.assertTrue(self.client.login(username="alice", password="pwd"))

        self.assertEqual(self._start(StartClosedFlow).status_code, 403)
        self.assertEqual(self._count(StartClosedFlow), 0)

        self.assertEqual(self._start(StartOpenFlow).status_code, 302)
        self.assertEqual(self._count(StartOpenFlow), 1)

    def test_start_process_of_available_flow(self):
        self.assertTrue(self.client.login(username="bob", password="pwd"))

        self.assertEqual(self._start(StartClosedFlow).status_code, 302)
        self.assertEqual(self._count(StartClosedFlow), 1)
