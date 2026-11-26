from datetime import date
from decimal import Decimal

from django.db.models import Count, Q, Sum

from reservas.models import EstadoTurno, Negocio, Turno


def obtener_reporte_diario(*, negocio: Negocio, fecha: date) -> dict:
    """Resumen del día para el emprendedor (RF-23, CU-07).

    Args:
        negocio: negocio del usuario autenticado.
        fecha: día a resumir.

    Returns:
        Cantidad de turnos, atendidos, cancelados, señas cobradas y el
        total del día (precios de los Atendidos; la seña es parte del
        precio, ADR 0007). Importes como cadenas decimales.
    """
    resumen = Turno.objects.filter(
        servicio__negocio=negocio,
        fecha=fecha,
    ).aggregate(
        cantidad=Count("pk"),
        atendidos=Count("pk", filter=Q(estado=EstadoTurno.ATENDIDO)),
        cancelados=Count("pk", filter=Q(estado=EstadoTurno.CANCELADO)),
        senas_cobradas=Sum(
            "monto_sena",
            filter=Q(sena_recibida=True),
            default=Decimal("0.00"),
        ),
        total_dia=Sum(
            "precio_cobrado",
            filter=Q(estado=EstadoTurno.ATENDIDO),
            default=Decimal("0.00"),
        ),
    )
    return {
        "fecha": fecha.isoformat(),
        "cantidad_turnos": resumen["cantidad"],
        "atendidos": resumen["atendidos"],
        "cancelados": resumen["cancelados"],
        "senas_cobradas": format(resumen["senas_cobradas"], ".2f"),
        "total_dia": format(resumen["total_dia"], ".2f"),
    }
