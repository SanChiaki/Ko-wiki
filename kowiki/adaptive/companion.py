"""Studio handles material permissions before invoking the shared serializers."""

from ..agent.artifacts.companion import render


def export(project, fmt, *, rendered=None):
    from ..tasks import material
    from ..workspace import model

    material.check(project)
    return render(project, fmt, rendered=rendered or model.resolve(project))
