from django import forms

from reservas.models import DiaBloqueado

from .profesional_schema import ConProfesionalDelNegocio


class DiaBloqueadoForm(ConProfesionalDelNegocio, forms.ModelForm):
    class Meta:
        model = DiaBloqueado
        fields = ["profesional", "fecha", "motivo"]


def serialize_blocked_day(blocked_day) -> dict:
    """Representación JSON de un día bloqueado del panel.

    Args:
        blocked_day: día bloqueado del negocio.

    Returns:
        `id`, `profesional_id` (null si bloquea todo el local, RN-21),
        `fecha` (YYYY-MM-DD) y `motivo`.
    """
    return {
        "id": blocked_day.pk,
        "profesional_id": blocked_day.profesional_id,
        "fecha": blocked_day.fecha.isoformat(),
        "motivo": blocked_day.motivo,
    }
