from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.models import DiaBloqueado
from reservas.routes.api import datos_del_formulario, obtener_o_404, vista_api
from reservas.schemas.dia_bloqueado_schema import (
    DiaBloqueadoForm,
    serialize_blocked_day,
)
from reservas.selectors.turno_selector import contar_turnos_que_ocupan_fecha
from reservas.services.dia_bloqueado_service import (
    eliminar_dia_bloqueado,
    guardar_dia_bloqueado,
)


def _respuesta_dia_bloqueado(dia, negocio, *, status: int = 200) -> JsonResponse:
    """RN-17: informa cuántos turnos ya ocupan la fecha bloqueada."""
    turnos = contar_turnos_que_ocupan_fecha(
        negocio=negocio, fecha=dia.fecha, profesional=dia.profesional
    )
    return JsonResponse(
        {"dia_bloqueado": serialize_blocked_day(dia), "turnos_existentes": turnos},
        status=status,
    )


def _listar(request) -> JsonResponse:
    """Días bloqueados del negocio, por fecha."""
    dias = DiaBloqueado.objects.filter(negocio=request.user.negocio).order_by("fecha")
    return JsonResponse(
        {"dias_bloqueados": [serialize_blocked_day(item) for item in dias]}
    )


def _crear(request) -> JsonResponse:
    """Bloquea una fecha (RF-14)."""
    negocio = request.user.negocio
    datos = datos_del_formulario(request, DiaBloqueadoForm, negocio=negocio)
    dia = guardar_dia_bloqueado(negocio=negocio, datos=datos)
    return _respuesta_dia_bloqueado(dia, negocio, status=201)


def _editar(request, dia_bloqueado_id) -> JsonResponse:
    """Edita fecha o motivo de un bloqueo."""
    negocio = request.user.negocio
    actual = obtener_o_404(
        DiaBloqueado.objects, "día bloqueado", pk=dia_bloqueado_id, negocio=negocio
    )
    datos = datos_del_formulario(
        request, DiaBloqueadoForm, instance=actual, negocio=negocio
    )
    dia = guardar_dia_bloqueado(
        negocio=negocio, dia_bloqueado_id=dia_bloqueado_id, datos=datos
    )
    return _respuesta_dia_bloqueado(dia, negocio)


def _eliminar(request, dia_bloqueado_id) -> HttpResponse:
    """Quitar el bloqueo no modifica ni cancela turnos."""
    eliminar_dia_bloqueado(
        negocio=request.user.negocio, dia_bloqueado_id=dia_bloqueado_id
    )
    return HttpResponse(status=204)


@require_http_methods(["GET", "POST"])
@vista_api()
def dias_bloqueados_panel(request) -> HttpResponse:
    """`GET|POST /api/panel/dias-bloqueados/`: lista o bloquea fechas (CU-05).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.

    Returns:
        GET: 200 con `dias_bloqueados`. POST: 201 con el día y
        `turnos_existentes` (RN-17); 400 con datos inválidos o fecha ya
        bloqueada para el local o el profesional (RN-21).
    """
    return {"GET": _listar, "POST": _crear}[request.method](request)


@require_http_methods(["PATCH", "DELETE"])
@vista_api()
def dia_bloqueado_panel(request, dia_bloqueado_id) -> HttpResponse:
    """`PATCH|DELETE /api/panel/dias-bloqueados/{id}/`: edita o quita un bloqueo.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        dia_bloqueado_id: bloqueo del negocio.

    Returns:
        PATCH: 200 con el día y `turnos_existentes`. DELETE: 204.
        404 si no existe o es de otro negocio.
    """
    return {"PATCH": _editar, "DELETE": _eliminar}[request.method](
        request, dia_bloqueado_id
    )
