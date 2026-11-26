from datetime import date

from django.http import HttpResponse
from django.views.decorators.http import require_http_methods

from reservas.core.http import error_response
from reservas.routes.api import RespuestaDeError, leer_fecha, vista_api
from reservas.selectors.turno_selector import obtener_turnos_del_negocio
from reservas.services.exportacion_service import generar_excel_turnos

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _mensaje_de_rango_invalido(desde, hasta) -> str | None:
    """Motivo por el que el rango no sirve, o None si es válido."""
    mensaje = None
    if None in (desde, hasta):
        mensaje = "Indicá desde y hasta en formato YYYY-MM-DD."
    elif hasta < desde:
        mensaje = "hasta no puede ser anterior a desde."
    return mensaje


def _leer_rango(request) -> "tuple[date, date]":
    """Rango `desde`/`hasta` válido, o corta con 400."""
    desde = leer_fecha(request.GET.get("desde"))
    hasta = leer_fecha(request.GET.get("hasta"))
    mensaje = _mensaje_de_rango_invalido(desde, hasta)
    if mensaje:
        raise RespuestaDeError(error_response("invalid_query", mensaje, 400))
    return desde, hasta


def _exigir_turnos(negocio, desde, hasta) -> None:
    """CU-07 2a: sin turnos en el rango no se genera un archivo vacío."""
    turnos = obtener_turnos_del_negocio(negocio=negocio, desde=desde, hasta=hasta)
    if not turnos.exists():
        raise RespuestaDeError(
            error_response("no_turnos", "No hay turnos en el rango solicitado.", 404)
        )


@require_http_methods(["GET"])
@vista_api()
def exportar_turnos_panel(request) -> HttpResponse:
    """`GET /api/panel/exportaciones/turnos/`: descarga .xlsx del rango (RF-22).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel. Parámetros `desde` y `hasta` (YYYY-MM-DD).

    Returns:
        200 con el archivo .xlsx; 400 con rango inválido; 404
        `no_turnos` si no hay turnos (CU-07 2a).
    """
    negocio = request.user.negocio
    desde, hasta = _leer_rango(request)
    _exigir_turnos(negocio, desde, hasta)
    respuesta = HttpResponse(
        generar_excel_turnos(negocio=negocio, desde=desde, hasta=hasta),
        content_type=TIPO_XLSX,
    )
    nombre = f"turnos_{desde.isoformat()}_{hasta.isoformat()}.xlsx"
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta
