from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path

from viewflow import this
from viewflow.workflow import Flow, flow
from viewflow.workflow.flow import (
    FlowAppViewset,
    FlowViewset,
    WorkflowAppViewset,
    views as flow_views,
)
from viewflow.workflow.status import STATUS


class _OpenFlow(Flow):
    """Any logged in user can access the flow."""

    def has_view_permission(self, user, obj=None):
        return user.is_authenticated


class _RestrictedFlow(Flow):
    """Only bob can access the flow, tasks have no own permission."""

    def has_view_permission(self, user, obj=None):
        return user.is_authenticated and user.username == "bob"


class AssignOpenFlow(_OpenFlow):
    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()


class AssignRestrictedFlow(_RestrictedFlow):
    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()


class NestedOpenFlow(_OpenFlow):
    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()


class NestedRestrictedFlow(_RestrictedFlow):
    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()


urlpatterns = [
    # one application per flow
    path("open/", FlowAppViewset(AssignOpenFlow).urls),
    path("restricted/", FlowAppViewset(AssignRestrictedFlow).urls),
    # several flows in one application
    path(
        "app/",
        WorkflowAppViewset(
            flow_viewsets=[
                FlowViewset(NestedOpenFlow),
                FlowViewset(NestedRestrictedFlow),
            ]
        ).urls,
    ),
]

NO_SITE_MIDDLEWARE = [
    name for name in settings.MIDDLEWARE if "SiteMiddleware" not in name
]


def _task(flow_class):
    return flow_class.start.run().task_set.get(flow_task=flow_class.approve)


def _url(task, action):
    return task.flow_task.flow_class.instance.reverse(
        f"{task.flow_task.name}:{action}", args=[task.process_id, task.pk]
    )


class _BaseTest(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user("alice", password="pwd")
        self.bob = User.objects.create_superuser("bob", password="pwd")

    def login(self, username):
        self.assertTrue(self.client.login(username=username, password="pwd"))


@override_settings(ROOT_URLCONF=__name__)
class SeparateAppsTest(_BaseTest):
    """Bulk task actions of one flow must not reach tasks of another flow."""

    def test_bulk_assign_via_other_flow_route(self):
        task = _task(AssignRestrictedFlow)
        self.login("alice")

        self.client.post("/open/queue/assign/", {"pk": task.pk, "_confirm": "1"})

        task.refresh_from_db()
        self.assertIsNone(task.owner)
        self.assertEqual(task.status, STATUS.NEW)

    def test_bulk_unassign_via_other_flow_route(self):
        task = _task(AssignRestrictedFlow)
        task.owner = self.alice
        task.status = STATUS.ASSIGNED
        task.save()
        self.login("bob")  # a manager of both flows

        self.client.post("/open/inbox/unassign/", {"pk": task.pk, "_confirm": "1"})

        task.refresh_from_db()
        self.assertEqual(task.owner, self.alice)

    def test_bulk_assign_own_flow_task(self):
        restricted, opened = _task(AssignRestrictedFlow), _task(AssignOpenFlow)

        self.login("bob")
        response = self.client.post(
            "/restricted/queue/assign/", {"pk": restricted.pk, "_confirm": "1"}
        )
        self.assertEqual(response.status_code, 302)
        restricted.refresh_from_db()
        self.assertEqual(restricted.owner, self.bob)

        self.login("alice")
        response = self.client.post(
            "/open/queue/assign/", {"pk": opened.pk, "_confirm": "1"}
        )
        self.assertEqual(response.status_code, 302)
        opened.refresh_from_db()
        self.assertEqual(opened.owner, self.alice)

    @override_settings(MIDDLEWARE=NO_SITE_MIDDLEWARE)
    def test_assign_does_not_rely_on_site_middleware(self):
        task = _task(AssignRestrictedFlow)
        self.login("alice")

        response = self.client.post(_url(task, "assign"))

        self.assertEqual(response.status_code, 403)
        task.refresh_from_db()
        self.assertIsNone(task.owner)


@override_settings(ROOT_URLCONF=__name__)
class MultiFlowAppTest(_BaseTest):
    """A user allowed into the application by one flow must not claim the
    tasks of another flow of the same application."""

    def test_precondition_app_is_available(self):
        self.login("alice")
        task = _task(NestedOpenFlow)

        response = self.client.post(_url(task, "assign"))

        self.assertEqual(response.status_code, 302)
        task.refresh_from_db()
        self.assertEqual(task.owner, self.alice)

    def test_can_assign(self):
        task = _task(NestedRestrictedFlow)
        self.assertFalse(NestedRestrictedFlow.approve.can_assign(self.alice, task))
        self.assertTrue(NestedRestrictedFlow.approve.can_assign(self.bob, task))

    def test_assign_and_execute_task(self):
        task = _task(NestedRestrictedFlow)
        self.login("alice")

        response = self.client.post(_url(task, "assign"))
        self.assertEqual(response.status_code, 403)
        response = self.client.post(_url(task, "execute"))
        self.assertEqual(response.status_code, 403)

        task.refresh_from_db()
        self.assertIsNone(task.owner)
        self.assertEqual(task.status, STATUS.NEW)

    def test_bulk_assign_task(self):
        task = _task(NestedRestrictedFlow)
        self.login("alice")

        response = self.client.post(
            "/app/queue/assign/", {"pk": task.pk, "_confirm": "1"}
        )

        self.assertEqual(response.status_code, 403)
        task.refresh_from_db()
        self.assertIsNone(task.owner)

    def test_authorized_user_assign_and_execute_task(self):
        task = _task(NestedRestrictedFlow)
        self.login("bob")

        response = self.client.post(_url(task, "assign"))
        self.assertEqual(response.status_code, 302)
        response = self.client.post(_url(task, "execute"))
        self.assertEqual(response.status_code, 302)

        task.refresh_from_db()
        self.assertEqual(task.owner, self.bob)
        self.assertEqual(task.status, STATUS.DONE)
