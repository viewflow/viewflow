from django import forms
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils.functional import cached_property
from django.utils.translation import gettext_lazy as _
from django.views import generic

from viewflow.views import BaseBulkActionView
from viewflow.workflow.activation import _can_cancel
from viewflow.workflow.exceptions import FlowRuntimeError
from viewflow.workflow.models import Task
from viewflow.workflow.status import PROCESS, STATUS
from . import mixins


class AssignTaskView(
    mixins.SuccessMessageMixin,
    mixins.TaskSuccessUrlMixin,
    mixins.TaskViewTemplateNames,
    generic.FormView,
):
    """
    Default assign view for flow task.

    Get confirmation from user, assigns task and redirects to task pages
    """

    form_class = forms.Form
    template_filename = "task_assign.html"
    success_message = _("Task {task} has been assigned.")

    def form_valid(self, *args, **kwargs):
        """If the form is valid, save the associated model and finish the task."""
        self.request.activation.assign(self.request.user)
        return super().form_valid(*args, **kwargs)


class UnassignTaskView(
    mixins.SuccessMessageMixin,
    mixins.TaskSuccessUrlMixin,
    mixins.TaskViewTemplateNames,
    generic.FormView,
):
    """
    Default unassign view for flow task.

    Get confirmation from user, and unassign task
    """

    form_class = forms.Form
    template_filename = "task_unassign.html"
    success_message = _("Task {task} has been unassigned.")

    def form_valid(self, *args, **kwargs):
        """If the form is valid, save the associated model and unassign the task."""
        self.request.activation.unassign()
        return super().form_valid(*args, **kwargs)


class CancelTaskView(
    mixins.SuccessMessageMixin,
    mixins.TaskViewTemplateNames,
    generic.FormView,
):
    """
    Default unassign view for flow task.

    Get confirmation from user, and unassign task
    """

    form_class = forms.Form
    template_filename = "task_cancel.html"
    success_message = _("Task {task} has been canceled.")

    def form_valid(self, *args, **kwargs):
        """If the form is valid, save the associated model and cancels the task."""
        self.request.activation.cancel()
        return super().form_valid(*args, **kwargs)

    def get_success_url(self):
        """Continue on task or redirect back to task list."""
        activation = self.request.activation
        return activation.flow_task.reverse(
            "detail", args=[activation.process.pk, activation.task.pk]
        )


class UndoTaskView(
    mixins.SuccessMessageMixin,
    mixins.TaskViewTemplateNames,
    generic.FormView,
):
    """
    Default undo view for flow task.

    Get confirmation from user, and undo the task
    """

    form_class = forms.Form
    template_filename = "task_undo.html"
    success_message = _("Task {task} has been undone.")

    def form_valid(self, *args, **kwargs):
        """If the form is valid, save the associated model and undo the task."""
        self.request.activation.undo()
        return super().form_valid(*args, **kwargs)

    def get_success_url(self):
        """Continue on task or redirect back to task list."""
        activation = self.request.activation
        return activation.flow_task.reverse(
            "detail", args=[activation.process.pk, activation.task.pk]
        )


class ReviveTaskView(
    mixins.SuccessMessageMixin,
    mixins.TaskSuccessUrlMixin,
    mixins.TaskViewTemplateNames,
    generic.FormView,
):
    """
    Default review view for flow task.

    Get confirmation from user, and revives task
    """

    form_class = forms.Form
    template_filename = "task_revive.html"
    success_message = _("Task {task} has been revived.")

    def get_success_url(self):
        if hasattr(self, "new_task"):
            return self.new_task.flow_task.reverse(
                "index", args=[self.new_task.process_id, self.new_task.pk]
            )
        return super().get_success_url()

    def form_valid(self, *args, **kwargs):
        """If the form is valid, save the associated model and revives the task."""
        self.new_task = self.request.activation.revive()
        return super().form_valid(*args, **kwargs)


class CancelProcessView(mixins.ProcessViewTemplateNames, generic.DetailView):
    context_object_name = "process"
    flow_class = None
    pk_url_kwarg = "process_pk"
    template_filename = "process_cancel.html"

    def get_queryset(self):
        """Flow processes."""
        return self.flow_class.process_class._default_manager.filter(
            flow_class=self.flow_class
        )

    def dispatch(self, request, *args, **kwargs):
        """Canceling a process is a manage action, not a view action."""
        self.object = self.get_object()
        if not self.flow_class.instance.has_manage_permission(
            request.user, obj=self.object
        ):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    @cached_property
    def active_activations(self):
        return [
            task.flow_task.activation_class(task)
            for task in self.object.task_set.exclude(
                status__in=[STATUS.DONE, STATUS.CANCELED, STATUS.REVIVED]
            )
        ]

    @cached_property
    def uncancellable_activations(self):
        """Active tasks that can't be cancelled from their current status.

        A mid-execution task (e.g. a ``View`` a user still has open, in
        STARTED) or a custom node without a ``cancel`` transition can't be
        cancelled -- cancelling the process would raise ``FlowRuntimeError``.
        """
        return [act for act in self.active_activations if not _can_cancel(act)]

    @cached_property
    def can_cancel(self):
        return not self.uncancellable_activations

    def get_context_data(self, **kwargs):
        kwargs.setdefault("can_cancel", self.can_cancel)
        kwargs.setdefault("uncancellable_activations", self.uncancellable_activations)
        return super().get_context_data(**kwargs)

    def _cannot_cancel(self):
        messages.add_message(
            self.request,
            messages.ERROR,
            _("Process #%(pk)s can not be canceled.") % {"pk": self.object.pk},
            fail_silently=True,
        )
        return HttpResponseRedirect("../")

    def post(self, request, *args, **kwargs):
        """Cancel active tasks and the process."""
        self.object = self.get_object()

        if self.object.status in [PROCESS.DONE, PROCESS.CANCELED]:
            return self._cannot_cancel()
        elif "_cancel_process" in request.POST:
            # Don't allow the cancel when an active task can't be cancelled
            # -- refuse cleanly instead of letting FlowRuntimeError 500.
            if not self.can_cancel:
                return self._cannot_cancel()
            try:
                self.object.flow_class.instance.cancel(self.object)
            except FlowRuntimeError:
                # A task became uncancellable between the check and the
                # locked cancel (concurrent start); still refuse cleanly.
                return self._cannot_cancel()
            messages.add_message(
                self.request,
                messages.SUCCESS,
                _("Process #%(pk)s has been canceled.") % {"pk": self.object.pk},
                fail_silently=True,
            )
            return HttpResponseRedirect("../")
        else:
            return self.get(request, *args, **kwargs)


class FlowTasksQuerysetMixin:
    """Limit a bulk task action to the tasks of the viewset's own flows.

    The submitted pks are otherwise looked up in the shared Task table, so a
    route of one flow would act on tasks of any other flow.
    """

    flow_class = None
    flow_classes = None

    def get_queryset(self):
        queryset = super().get_queryset()
        flow_classes = self.flow_classes
        if flow_classes is None and self.flow_class is not None:
            flow_classes = [self.flow_class]
        if flow_classes is not None:
            queryset = queryset.filter(process__flow_class__in=flow_classes)
            self.object_list = queryset
        return queryset


class BulkUnassignTasksActionView(FlowTasksQuerysetMixin, BaseBulkActionView):
    model = Task
    template_name = "viewflow/workflow/tasks_unassign.html"
    template_name_suffix = "s_unassign"

    def form_valid(self, form):
        user = self.request.user
        with transaction.atomic():
            for task in self.get_queryset():
                with task.activation() as activation:
                    # The queryset is the unscoped Task table filtered by the
                    # submitted pks, and activation.unassign() does not enforce
                    # its declared permission. Re-check per task against the
                    # task's own flow node, exactly as the single-task view does.
                    can_unassign = getattr(task.flow_task, "can_unassign", None)
                    if not callable(can_unassign) or not can_unassign(
                        user, activation.task
                    ):
                        raise PermissionDenied
                    activation.unassign()
        self.message_user()
        return HttpResponseRedirect(self.get_success_url())

    def message_user(self):
        message = "Tasks was unassigned"
        messages.add_message(
            self.request, messages.SUCCESS, message, fail_silently=True
        )


class BulkAssignTasksActionView(FlowTasksQuerysetMixin, BaseBulkActionView):
    model = Task
    template_name = "viewflow/workflow/tasks_assign.html"
    template_name_suffix = "s_assign"

    def form_valid(self, form):
        user = self.request.user
        with transaction.atomic():
            for task in self.get_queryset():
                with task.activation() as activation:
                    # The queryset is the unscoped Task table filtered by the
                    # submitted pks, and activation.assign() does not enforce
                    # its declared permission. Re-check per task against the
                    # task's own flow node, exactly as the single-task view does.
                    can_assign = getattr(task.flow_task, "can_assign", None)
                    if not callable(can_assign) or not can_assign(
                        user, activation.task
                    ):
                        raise PermissionDenied
                    activation.assign(user)
        self.message_user()
        return HttpResponseRedirect(self.get_success_url())

    def message_user(self):
        message = "Tasks was assigned"
        messages.add_message(
            self.request, messages.SUCCESS, message, fail_silently=True
        )
