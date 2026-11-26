from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.routes.api import datos_del_formulario, vista_api
from reservas.schemas.negocio_schema import (
    NegocioForm,
    serialize_business_configuration,
)
from reservas.services.negocio_service import actualizar_negocio


def _consultar(request) -> JsonResponse:
    """Configuración del negocio con las opciones sugeridas."""
    return JsonResponse(serialize_business_configuration(request.user.negocio))


def _editar(request) -> JsonResponse:
    """Actualiza los campos enviados del negocio."""
    negocio = request.user.negocio
    datos = datos_del_formulario(request, NegocioForm, instance=negocio)
    negocio = actualizar_negocio(negocio=negocio, datos=datos)
    return JsonResponse(serialize_business_configuration(negocio))


@require_http_methods(["GET", "PATCH"])
@vista_api()
def negocio_panel(request) -> HttpResponse:
    """`GET|PATCH /api/panel/negocio/`: datos y configuración del negocio.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.

    Returns:
        200 con la configuración; PATCH responde 400 si el teléfono,
        el plazo (RN-06) o el intervalo (RN-11) son inválidos.
    """
    return {"GET": _consultar, "PATCH": _editar}[request.method](request)
