from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.routes.api import cortar_si_falta, leer_fecha_o_hoy, vista_api
from reservas.services.reporte_service import obtener_reporte_diario


@require_http_methods(["GET"])
@vista_api()
def reporte_diario_panel(request) -> JsonResponse:
    """`GET /api/panel/reportes/diario/`: resumen del día (RF-23, CU-07).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel. Parámetro opcional `fecha`; sin ella, hoy.

    Returns:
        200 con `reporte`; 400 si la fecha es inválida.
    """
    fecha = cortar_si_falta(
        leer_fecha_o_hoy(request.GET.get("fecha")),
        "invalid_query",
        "Indicá una fecha válida.",
    )
    reporte = obtener_reporte_diario(negocio=request.user.negocio, fecha=fecha)
    return JsonResponse({"reporte": reporte})
