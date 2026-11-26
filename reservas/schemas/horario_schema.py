from django import forms

from reservas.models import Descanso, HorarioAtencion

from .profesional_schema import ConProfesionalDelNegocio


class HorarioAtencionForm(ConProfesionalDelNegocio, forms.ModelForm):
    class Meta:
        model = HorarioAtencion
        fields = ["profesional", "dia_semana", "hora_inicio", "hora_fin"]


class DescansoForm(forms.ModelForm):
    class Meta:
        model = Descanso
        fields = ["hora_inicio", "hora_fin"]


def _rango(registro) -> dict:
    """`hora_inicio` y `hora_fin` en formato HH:MM."""
    return {
        "hora_inicio": registro.hora_inicio.isoformat(timespec="minutes"),
        "hora_fin": registro.hora_fin.isoformat(timespec="minutes"),
    }


def serialize_break(descanso, *, incluir_horario: bool = False) -> dict:
    """Representación JSON de un descanso (RF-13).

    Args:
        descanso: descanso de una franja.
        incluir_horario: agrega `horario_id`; se usa cuando el descanso
            se devuelve solo, fuera de su franja.

    Returns:
        `id`, opcionalmente `horario_id`, `hora_inicio` y `hora_fin`.
    """
    identificacion = {"id": descanso.pk}
    if incluir_horario:
        identificacion["horario_id"] = descanso.horario_id
    return identificacion | _rango(descanso)


def serialize_schedule(schedule) -> dict:
    """Representación JSON de una franja de atención con sus descansos (RF-12).

    Precondiciones:
        Los descansos se precargan con `prefetch_related` en listados.

    Args:
        schedule: franja de atención.

    Returns:
        `id`, `profesional_id`, `dia_semana` (ISO 1-7), `hora_inicio`,
        `hora_fin` y `descansos`.
    """
    identificacion = {
        "id": schedule.pk,
        "profesional_id": schedule.profesional_id,
        "dia_semana": schedule.dia_semana,
    }
    return (
        identificacion
        | _rango(schedule)
        | {"descansos": [serialize_break(item) for item in schedule.descansos.all()]}
    )
