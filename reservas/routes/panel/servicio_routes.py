from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.models import Servicio
from reservas.routes.api import datos_del_formulario, obtener_o_404, vista_api
from reservas.schemas.servicio_schema import (
    ServicioAdministracionForm,
    serialize_service,
)
from reservas.services.servicio_service import eliminar_servicio, guardar_servicio


def _listar(request) -> JsonResponse:
    """Servicios del negocio, activos e inactivos."""
    servicios = Servicio.objects.filter(negocio=request.user.negocio).order_by("nombre")
    return JsonResponse({"servicios": [serialize_service(item) for item in servicios]})


def _crear(request) -> JsonResponse:
    """Crea un servicio (RF-11)."""
    datos = datos_del_formulario(request, ServicioAdministracionForm)
    servicio = guardar_servicio(negocio=request.user.negocio, datos=datos)
    return JsonResponse({"servicio": serialize_service(servicio)}, status=201)


def _editar(request, servicio_id) -> JsonResponse:
    """Edita los campos enviados de un servicio."""
    negocio = request.user.negocio
    actual = obtener_o_404(
        Servicio.objects, "servicio", pk=servicio_id, negocio=negocio
    )
    datos = datos_del_formulario(request, ServicioAdministracionForm, instance=actual)
    servicio = guardar_servicio(negocio=negocio, servicio_id=servicio_id, datos=datos)
    return JsonResponse({"servicio": serialize_service(servicio)})


def _eliminar(request, servicio_id) -> HttpResponse:
    """Con turnos históricos responde conflicto: se desactiva (M-03)."""
    eliminar_servicio(negocio=request.user.negocio, servicio_id=servicio_id)
    return HttpResponse(status=204)


@require_http_methods(["GET", "POST"])
@vista_api()
def servicios_panel(request) -> HttpResponse:
    """`GET|POST /api/panel/servicios/`: lista o crea servicios (RF-11).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.

    Returns:
        GET: 200 con `servicios`. POST: 201 con el servicio; 400 con
        duración, precio o seña inválidos (RN-07).
    """
    return {"GET": _listar, "POST": _crear}[request.method](request)


@require_http_methods(["PATCH", "DELETE"])
@vista_api()
def servicio_panel(request, servicio_id) -> HttpResponse:
    """`PATCH|DELETE /api/panel/servicios/{id}/`: edita o elimina un servicio.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        servicio_id: servicio del negocio.

    Returns:
        PATCH: 200 con el servicio. DELETE: 204, o 409 si tiene
        turnos (se desactiva). 404 si no existe.
    """
    return {"PATCH": _editar, "DELETE": _eliminar}[request.method](request, servicio_id)
