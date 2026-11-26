from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.models import Profesional
from reservas.routes.api import (
    exigir_formulario_valido,
    leer_payload,
    obtener_o_404,
    vista_api,
)
from reservas.schemas.profesional_schema import (
    ProfesionalForm,
    serialize_professional,
    valores_actuales,
)
from reservas.services.profesional_service import (
    eliminar_profesional,
    guardar_profesional,
)


def _respuesta(profesional, *, status: int = 200) -> JsonResponse:
    """Profesional en JSON con el estado indicado."""
    return JsonResponse(
        {"profesional": serialize_professional(profesional)}, status=status
    )


def _listar(request) -> JsonResponse:
    """Profesionales del negocio, por nombre."""
    profesionales = (
        Profesional.objects.filter(negocio=request.user.negocio)
        .prefetch_related("servicios")
        .order_by("nombre")
    )
    return JsonResponse(
        {"profesionales": [serialize_professional(p) for p in profesionales]}
    )


def _crear(request) -> JsonResponse:
    """RF-24: un profesional nuevo queda activo si no se indica lo contrario."""
    negocio = request.user.negocio
    payload = {"esta_activo": True} | leer_payload(request)
    datos = exigir_formulario_valido(ProfesionalForm(payload, negocio=negocio))
    return _respuesta(guardar_profesional(negocio=negocio, datos=datos), status=201)


def _editar(request, profesional_id) -> JsonResponse:
    """RF-25: `servicios`, si se envía, reemplaza la lista completa."""
    negocio = request.user.negocio
    actual = obtener_o_404(
        Profesional.objects, "profesional", pk=profesional_id, negocio=negocio
    )
    payload = valores_actuales(actual) | leer_payload(request)
    datos = exigir_formulario_valido(ProfesionalForm(payload, negocio=negocio))
    profesional = guardar_profesional(
        negocio=negocio, profesional_id=profesional_id, datos=datos
    )
    return _respuesta(profesional)


def _eliminar(request, profesional_id) -> HttpResponse:
    """Elimina un profesional del negocio."""
    eliminar_profesional(negocio=request.user.negocio, profesional_id=profesional_id)
    return HttpResponse(status=204)


@require_http_methods(["GET", "POST"])
@vista_api()
def profesionales_panel(request) -> HttpResponse:
    """`GET|POST /api/panel/profesionales/`: lista o crea profesionales (RF-24).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.

    Returns:
        GET: 200 con `profesionales`. POST: 201 con el profesional;
        400 con nombre repetido o servicios de otro negocio.
    """
    return {"GET": _listar, "POST": _crear}[request.method](request)


@require_http_methods(["PATCH", "DELETE"])
@vista_api()
def profesional_panel(request, profesional_id) -> HttpResponse:
    """`PATCH|DELETE /api/panel/profesionales/{id}/`: edita o elimina (RF-25).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        profesional_id: profesional del negocio.

    Returns:
        PATCH: 200 con el profesional. DELETE: 204. 404 si no existe
        o es de otro negocio.
    """
    return {"PATCH": _editar, "DELETE": _eliminar}[request.method](
        request, profesional_id
    )
