from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path

from viewflow import this
from viewflow.workflow import Flow, flow
from viewflow.workflow.flow import FlowAppViewset, views as flow_views
from viewflow.workflow.status import STATUS


class ScopedManageFlow(Flow):
    """A manager is allowed into the flow, but not to manage some processes."""

    denied_process_pks = set()

    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()

    def has_manage_permission(self, user, obj=None):
        if obj is not None and obj.pk in self.denied_process_pks:
            return False
        return super().has_manage_permission(user, obj)


urlpatterns = [path("", FlowAppViewset(ScopedManageFlow).urls)]


@override_settings(ROOT_URLCONF=__name__)
class Test(TestCase):
    """Task management actions must pass the task's process to
    `Flow.has_manage_permission`, same as the process-level cancel view."""

    def setUp(self):
        self.manager = User.objects.create_superuser("manager", password="pwd")
        self.owner = User.objects.create_user("owner", password="pwd")
        self.assertTrue(self.client.login(username="manager", password="pwd"))

        self.allowed = ScopedManageFlow.start.run()
        self.denied = ScopedManageFlow.start.run()
        ScopedManageFlow.denied_process_pks = {self.denied.pk}
        self.addCleanup(setattr, ScopedManageFlow, "denied_process_pks", set())

    def _task(self, process, flow_task=ScopedManageFlow.approve):
        return process.task_set.get(flow_task=flow_task)

    def _assign(self, task):
        task.owner = self.owner
        task.status = STATUS.ASSIGNED
        task.save()

    def _url(self, task, action):
        return f"/{task.process_id}/{task.flow_task.name}/{task.pk}/{action}/"

    def test_precondition_policy(self):
        instance = ScopedManageFlow.instance
        self.assertTrue(instance.has_manage_permission(self.manager))
        self.assertTrue(instance.has_manage_permission(self.manager, self.allowed))
        self.assertFalse(instance.has_manage_permission(self.manager, self.denied))

    def test_cancel_task(self):
        denied, allowed = self._task(self.denied), self._task(self.allowed)

        response = self.client.post(self._url(denied, "cancel"))
        self.assertEqual(response.status_code, 403)
        denied.refresh_from_db()
        self.assertEqual(denied.status, STATUS.NEW)

        response = self.client.post(self._url(allowed, "cancel"))
        self.assertEqual(response.status_code, 302)
        allowed.refresh_from_db()
        self.assertEqual(allowed.status, STATUS.CANCELED)

    def test_revive_task(self):
        denied, allowed = self._task(self.denied), self._task(self.allowed)
        for task in (denied, allowed):
            with task.activation() as activation:
                activation.cancel()

        response = self.client.post(self._url(denied, "revive"))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.denied.task_set.filter(status=STATUS.NEW).count(), 0)

        response = self.client.post(self._url(allowed, "revive"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.allowed.task_set.filter(status=STATUS.NEW).count(), 1)

    def test_undo_task(self):
        for process in (self.denied, self.allowed):
            with self._task(process).activation() as activation:
                activation.cancel()
        denied = self._task(self.denied, ScopedManageFlow.start)
        allowed = self._task(self.allowed, ScopedManageFlow.start)

        response = self.client.post(self._url(denied, "undo"))
        self.assertEqual(response.status_code, 403)
        denied.refresh_from_db()
        self.assertEqual(denied.status, STATUS.DONE)

        response = self.client.post(self._url(allowed, "undo"))
        self.assertEqual(response.status_code, 302)
        allowed.refresh_from_db()
        self.assertEqual(allowed.status, STATUS.CANCELED)

    def test_unassign_task(self):
        denied, allowed = self._task(self.denied), self._task(self.allowed)
        self._assign(denied)
        self._assign(allowed)

        response = self.client.post(self._url(denied, "unassign"))
        self.assertEqual(response.status_code, 403)
        denied.refresh_from_db()
        self.assertEqual(denied.owner, self.owner)

        response = self.client.post(self._url(allowed, "unassign"))
        self.assertEqual(response.status_code, 302)
        allowed.refresh_from_db()
        self.assertIsNone(allowed.owner)

    def test_reassign_task(self):
        # no reassign view by default, the route and the transition share
        # can_unassign
        denied, allowed = self._task(self.denied), self._task(self.allowed)
        self._assign(denied)
        self._assign(allowed)

        self.assertFalse(ScopedManageFlow.approve.can_unassign(self.manager, denied))
        self.assertTrue(ScopedManageFlow.approve.can_unassign(self.manager, allowed))
        activation = ScopedManageFlow.approve.activation_class(denied)
        self.assertFalse(activation.reassign.has_perm(self.manager))

    def test_bulk_unassign_tasks(self):
        denied, allowed = self._task(self.denied), self._task(self.allowed)
        self._assign(denied)
        self._assign(allowed)

        response = self.client.post(
            "/inbox/unassign/", {"pk": [denied.pk, allowed.pk], "_confirm": "1"}
        )
        self.assertEqual(response.status_code, 403)
        denied.refresh_from_db()
        allowed.refresh_from_db()
        self.assertEqual(denied.owner, self.owner)
        self.assertEqual(allowed.owner, self.owner)

        response = self.client.post(
            "/inbox/unassign/", {"pk": [allowed.pk], "_confirm": "1"}
        )
        self.assertEqual(response.status_code, 302)
        allowed.refresh_from_db()
        self.assertIsNone(allowed.owner)

    def test_owner_can_still_unassign_own_task(self):
        denied = self._task(self.denied)
        self._assign(denied)

        self.assertTrue(ScopedManageFlow.approve.can_unassign(self.owner, denied))

    def test_transition_permission_is_process_scoped(self):
        # activation transitions (available actions in the UI / REST API) use
        # the same hook
        for process, expected in ((self.denied, False), (self.allowed, True)):
            activation = ScopedManageFlow.approve.activation_class(self._task(process))
            self.assertEqual(
                activation.cancel.has_perm(self.manager), expected, process.pk
            )
