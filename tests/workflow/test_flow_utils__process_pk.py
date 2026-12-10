from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import path

from viewflow import this
from viewflow.workflow import Flow, flow
from viewflow.workflow.flow import FlowAppViewset, views as flow_views
from viewflow.workflow.status import STATUS


class ProcessPkFlow(Flow):
    start = flow.StartHandle().Next(this.approve)
    approve = flow.View(flow_views.UpdateProcessView.as_view(fields=[])).Next(this.end)
    end = flow.End()


urlpatterns = [path("", FlowAppViewset(ProcessPkFlow).urls)]


@override_settings(ROOT_URLCONF=__name__)
class Test(TestCase):
    """The process lock is taken by the `process_pk` from the URL, so a task
    must be reachable only under its own process."""

    def setUp(self):
        self.admin = User.objects.create_superuser("admin", password="pwd")
        self.assertTrue(self.client.login(username="admin", password="pwd"))
        self.process = ProcessPkFlow.start.run()
        self.other = ProcessPkFlow.start.run()
        self.task = self.process.task_set.get(flow_task=ProcessPkFlow.approve)

    def _url(self, process, action):
        return ProcessPkFlow.instance.reverse(
            f"approve:{action}", args=[process.pk, self.task.pk]
        )

    def test_task_action_with_foreign_process_pk(self):
        for action in ("detail", "assign", "cancel"):
            self.assertEqual(
                self.client.get(self._url(self.other, action)).status_code, 404, action
            )
            self.assertEqual(
                self.client.post(self._url(self.other, action)).status_code, 404, action
            )
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, STATUS.NEW)

    def test_task_execute_with_foreign_process_pk(self):
        self.task.owner = self.admin
        self.task.status = STATUS.ASSIGNED
        self.task.save()

        response = self.client.post(self._url(self.other, "execute"))

        self.assertEqual(response.status_code, 404)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, STATUS.ASSIGNED)

    def test_task_action_with_own_process_pk(self):
        self.assertEqual(
            self.client.get(self._url(self.process, "detail")).status_code, 200
        )
        self.assertEqual(
            self.client.post(self._url(self.process, "assign")).status_code, 302
        )
        self.assertEqual(
            self.client.post(self._url(self.process, "execute")).status_code, 302
        )
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, STATUS.DONE)
