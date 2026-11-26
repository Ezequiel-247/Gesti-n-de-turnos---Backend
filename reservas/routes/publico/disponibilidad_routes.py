from django.http import JsonResponse
from django.views.decorators.http import require_GET

from reservas.core import reloj
from reservas.core.http import error_response
from reservas.routes.api import (
    RespuestaDeError,
    leer_entero,
    leer_entero_opcional,
    leer_fecha,
    vista_api,
)
from reservas.routes.helpers import TRADUCCION_DE_RESERVA_PUBLICA
from reservas.services.disponibilidad_service import (
    obtener_calendario_disponibilidad,
    obtener_horarios_disponibles,
)


def _leer_consulta(request) -> tuple[int, object]:
    """RF-02: servicio y fecha obligatorios y bien formados."""
    servicio_id = leer_entero(request.GET.get("servicio_id"))
    fecha = leer_fecha(request.GET.get("fecha"))
    if None in (servicio_id, fecha):
        raise RespuestaDeError(
            error_response(
                "invalid_query", "Indicá un servicio y una fecha válidos.", 400
            )
        )
    return servicio_id, fecha


@require_GET
@vista_api(TRADUCCION_DE_RESERVA_PUBLICA)
def horarios_disponibles(request) -> JsonResponse:
    """`GET /api/publico/disponibilidad/`: horarios libres del servicio (RF-02).

    Args:
        request: solicitud pública con `servicio_id`, `fecha` y
            `profesional_id` (opcional en agenda única, RN-20).

    Returns:
        200 con los `horarios` del profesional; 400 con parámetros
        inválidos, fecha fuera del horizonte o sin profesional habiendo
        varios; 404 si el servicio no existe; 409 si está inactivo o el
        profesional no lo atiende.
    """
    servicio_id, fecha = _leer_consulta(request)
    profesional_id = leer_entero_opcional(request, "profesional_id")
    horarios = obtener_horarios_disponibles(
        servicio_id=servicio_id,
        fecha=fecha,
        ahora=reloj.ahora(),
        profesional_id=profesional_id,
    )
    return JsonResponse(
        {
            "servicio_id": servicio_id,
            "profesional_id": profesional_id,
            "fecha": fecha.isoformat(),
            "horarios": [hora.isoformat(timespec="minutes") for hora in horarios],
        }
    )


@require_GET
@vista_api(TRADUCCION_DE_RESERVA_PUBLICA)
def calendario_disponibilidad(request) -> JsonResponse:
    """`GET /api/publico/disponibilidad/dias/`: días completos del horizonte.

    Args:
        request: solicitud pública; no se usa.

    Returns:
        200 con `servicio_id` y `dias` (RN-04, RN-12).
    """
    calendario = obtener_calendario_disponibilidad(
        ahora=reloj.ahora(),
        servicio_id=leer_entero_opcional(request, "servicio_id"),
        profesional_id=leer_entero_opcional(request, "profesional_id"),
    )
    return JsonResponse(calendario)
