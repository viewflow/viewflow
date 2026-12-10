from django.core.exceptions import PermissionDenied
from django.views.decorators.http import last_modified
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import generic
from ... import chart


process_start_time = timezone.now()


class FlowChartView(generic.View):
    """Flow and Process chart View."""

    flow_class = None

    def dispatch(self, request, *args, **kwargs):
        if not self.flow_class.instance.has_view_permission(request.user):
            raise PermissionDenied
        if "process_pk" in kwargs:
            # the chart shows task statuses of the process, same permission
            # as for the process detail page
            process = get_object_or_404(
                self.flow_class.process_class._default_manager.filter(
                    flow_class=self.flow_class
                ),
                pk=kwargs["process_pk"],
            )
            if not self.flow_class.instance.has_view_permission(
                request.user, obj=process
            ):
                raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    @method_decorator(
        last_modified(
            lambda *args, **kwargs: (
                None if "process_pk" in kwargs else process_start_time
            )
        )
    )
    def get(self, request, *args, **kwargs):
        process_pk = kwargs.get("process_pk")

        grid = chart.calc_layout_data(self.flow_class)
        if process_pk is not None:
            chart.calc_cell_status(self.flow_class, grid, process_pk)

        if request.GET.get("format") == "bpmn":
            filename = self.flow_class.instance.flow_label.replace("/", "_")
            response = HttpResponse(
                chart.grid_to_bpmn(grid), content_type="application/xml"
            )
            response["Content-Disposition"] = f'attachment; filename="{filename}.bpmn"'
            return response

        svg = chart.grid_to_svg(grid)

        return HttpResponse(svg, content_type="image/svg+xml")
