from django.http import JsonResponse
from django.views.decorators.http import require_GET

from reservas.models import Negocio, Servicio
from reservas.schemas.negocio_schema import serialize_business
from reservas.schemas.servicio_schema import serialize_service
from reservas.services.profesional_service import profesionales_con_servicios


@require_GET
def servicios_publicos(request) -> JsonResponse:
    """`GET /api/publico/servicios/`: negocio y servicios activos (RF-01).

    Args:
        request: solicitud pública; no se usa.

    Returns:
        200 con `negocio` (o null), `servicios` activos por nombre y
        `profesionales` activos con los servicios que atiende cada uno
        (RF-27).
    """
    del request
    negocio = Negocio.objects.first()
    servicios = list(
        Servicio.objects.filter(esta_activo=True, negocio=negocio).order_by("nombre")
    )
    profesionales = (
        profesionales_con_servicios(negocio, [s.pk for s in servicios])
        if negocio
        else []
    )
    return JsonResponse(
        {
            "negocio": serialize_business(negocio) if negocio else None,
            "servicios": [serialize_service(servicio) for servicio in servicios],
            "profesionales": [
                {"id": p.pk, "nombre": p.nombre, "servicios": ids}
                for p, ids in profesionales
            ],
        },
    )
