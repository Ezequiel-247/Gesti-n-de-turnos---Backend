from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.models import Descanso, HorarioAtencion
from reservas.routes.api import (
    datos_del_formulario,
    leer_entero,
    obtener_o_404,
    vista_api,
)
from reservas.schemas.horario_schema import (
    DescansoForm,
    HorarioAtencionForm,
    serialize_break,
    serialize_schedule,
)
from reservas.services.horario_service import (
    eliminar_descanso,
    eliminar_horario,
    guardar_descanso,
    guardar_horario,
)


# ---------- franjas de atención (RF-12) ----------


def _listar_horarios(request) -> JsonResponse:
    """Franjas del negocio con sus descansos; `?profesional=` filtra (RN-21)."""
    horarios = (
        HorarioAtencion.objects.filter(negocio=request.user.negocio)
        .filter(**_filtro_por_profesional(request))
        .prefetch_related("descansos")
        .order_by("dia_semana", "hora_inicio")
    )
    return JsonResponse({"horarios": [serialize_schedule(item) for item in horarios]})


def _filtro_por_profesional(request) -> dict:
    """Filtro opcional `profesional`; un valor que no es entero no filtra nada."""
    profesional_id = leer_entero(request.GET.get("profesional"))
    return {"profesional_id": profesional_id} if profesional_id else {}


def _crear_horario(request) -> JsonResponse:
    """Crea una franja de atención."""
    negocio = request.user.negocio
    datos = datos_del_formulario(request, HorarioAtencionForm, negocio=negocio)
    horario = guardar_horario(negocio=negocio, datos=datos)
    return JsonResponse({"horario": serialize_schedule(horario)}, status=201)


def _editar_horario(request, horario_id) -> JsonResponse:
    """Edita una franja del negocio."""
    negocio = request.user.negocio
    actual = obtener_o_404(
        HorarioAtencion.objects, "horario", pk=horario_id, negocio=negocio
    )
    datos = datos_del_formulario(
        request, HorarioAtencionForm, instance=actual, negocio=negocio
    )
    horario = guardar_horario(negocio=negocio, horario_id=horario_id, datos=datos)
    return JsonResponse({"horario": serialize_schedule(horario)})


def _eliminar_horario(request, horario_id) -> HttpResponse:
    """Elimina una franja y sus descansos."""
    eliminar_horario(negocio=request.user.negocio, horario_id=horario_id)
    return HttpResponse(status=204)


@require_http_methods(["GET", "POST"])
@vista_api()
def horarios_panel(request) -> HttpResponse:
    """`GET|POST /api/panel/horarios/`: lista o crea franjas (RF-12).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.

    Returns:
        GET: 200 con `horarios` (filtrables con `?profesional=`). POST: 201
        con la franja; 400 si se superpone con otra del mismo profesional,
        es inválida o falta `profesional` habiendo varios (RN-21).
    """
    return {"GET": _listar_horarios, "POST": _crear_horario}[request.method](request)


@require_http_methods(["PATCH", "DELETE"])
@vista_api()
def horario_panel(request, horario_id) -> HttpResponse:
    """`PATCH|DELETE /api/panel/horarios/{id}/`: edita o elimina una franja.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        horario_id: franja del negocio.

    Returns:
        PATCH: 200 con la franja. DELETE: 204. 404 si no existe o
        es de otro negocio.
    """
    operacion = {"PATCH": _editar_horario, "DELETE": _eliminar_horario}
    return operacion[request.method](request, horario_id)


# ---------- descansos (RF-13) ----------


def _respuesta_descanso(descanso, *, status: int = 200) -> JsonResponse:
    """Descanso en JSON, con su franja."""
    return JsonResponse(
        {"descanso": serialize_break(descanso, incluir_horario=True)}, status=status
    )


@require_http_methods(["POST"])
@vista_api()
def descansos_panel(request, horario_id) -> HttpResponse:
    """`POST /api/panel/horarios/{id}/descansos/`: crea un descanso (RF-13).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        horario_id: franja que contiene el descanso.

    Returns:
        201 con el descanso; 400 si sale de la franja o se superpone;
        404 si la franja no existe.
    """
    datos = datos_del_formulario(request, DescansoForm)
    descanso = guardar_descanso(
        negocio=request.user.negocio, horario_id=horario_id, datos=datos
    )
    return _respuesta_descanso(descanso, status=201)


def _editar_descanso(request, descanso_id) -> JsonResponse:
    """Edita un descanso del negocio."""
    negocio = request.user.negocio
    actual = obtener_o_404(
        Descanso.objects, "descanso", pk=descanso_id, horario__negocio=negocio
    )
    datos = datos_del_formulario(request, DescansoForm, instance=actual)
    descanso = guardar_descanso(
        negocio=negocio,
        horario_id=actual.horario_id,
        descanso_id=descanso_id,
        datos=datos,
    )
    return _respuesta_descanso(descanso)


def _eliminar_descanso(request, descanso_id) -> HttpResponse:
    """Elimina un descanso del negocio."""
    eliminar_descanso(negocio=request.user.negocio, descanso_id=descanso_id)
    return HttpResponse(status=204)


@require_http_methods(["PATCH", "DELETE"])
@vista_api()
def descanso_panel(request, descanso_id) -> HttpResponse:
    """`PATCH|DELETE /api/panel/descansos/{id}/`: edita o elimina un descanso.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        descanso_id: descanso del negocio.

    Returns:
        PATCH: 200 con el descanso. DELETE: 204. 404 si no existe.
    """
    operacion = {"PATCH": _editar_descanso, "DELETE": _eliminar_descanso}
    return operacion[request.method](request, descanso_id)
