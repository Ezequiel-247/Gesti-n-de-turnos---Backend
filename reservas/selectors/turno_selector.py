from datetime import date

from django.db.models import QuerySet

from reservas.models import ESTADOS_QUE_OCUPAN_AGENDA, Negocio, Profesional, Turno


def _filtrar_por_fechas(turnos, *, fecha, desde, hasta) -> "QuerySet[Turno]":
    """Una fecha puntual o un rango completo; sin ninguno, no filtra."""
    if fecha is not None:
        filtrados = turnos.filter(fecha=fecha)
    elif None in (desde, hasta):
        filtrados = turnos
    else:
        filtrados = turnos.filter(fecha__range=(desde, hasta))
    return filtrados


def obtener_turnos_del_negocio(
    *,
    negocio: Negocio,
    fecha: date | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    estado: str | None = None,
    profesional_id: int | None = None,
) -> "QuerySet[Turno]":
    """Turnos del negocio para la agenda, el listado y la exportación (RF-16).

    Args:
        negocio: negocio del usuario autenticado.
        fecha: un día puntual; tiene prioridad sobre el rango.
        desde: inicio del rango, inclusive.
        hasta: fin del rango, inclusive.
        estado: filtra por estado si se indica.
        profesional_id: filtra por profesional si se indica (RF-28).

    Returns:
        Consulta con cliente, servicio y profesional precargados (Q-08),
        ordenada por fecha y hora.
    """
    turnos = Turno.objects.filter(servicio__negocio=negocio).select_related(
        "cliente", "servicio", "profesional"
    )
    turnos = _filtrar_por_fechas(turnos, fecha=fecha, desde=desde, hasta=hasta)
    if estado is not None:
        turnos = turnos.filter(estado=estado)
    if profesional_id is not None:
        turnos = turnos.filter(profesional_id=profesional_id)
    return turnos.order_by("fecha", "hora_inicio")


def contar_turnos_que_ocupan_fecha(
    *, negocio: Negocio, fecha: date, profesional: Profesional | None = None
) -> int:
    """Cantidad de turnos que ocupan agenda en una fecha (RN-17).

    Args:
        negocio: negocio del día bloqueado.
        fecha: fecha a revisar.
        profesional: si el bloqueo es de un profesional, cuenta solo sus
            turnos (RN-21); None cuenta los de todo el local.

    Returns:
        Turnos Pendientes, Confirmados o Atendidos de esa fecha.
    """
    del_profesional = {"profesional": profesional} if profesional else {}
    return Turno.objects.filter(
        servicio__negocio=negocio,
        fecha=fecha,
        estado__in=ESTADOS_QUE_OCUPAN_AGENDA,
        **del_profesional,
    ).count()


def obtener_turno_del_negocio(*, negocio: Negocio, turno_id: int) -> Turno | None:
    """Turno del negocio autenticado, o None si no existe o es ajeno (R-04).

    Args:
        negocio: negocio del usuario autenticado.
        turno_id: id interno del turno.

    Returns:
        El turno con cliente, servicio y profesional precargados, o None.
    """
    return (
        Turno.objects.select_related("cliente", "servicio", "profesional")
        .filter(pk=turno_id, servicio__negocio=negocio)
        .first()
    )


def obtener_turno_por_codigo(codigo: str) -> Turno | None:
    """Turno identificado por su código público (R-03), o None.

    Args:
        codigo: código de cancelación entregado al reservar.

    Returns:
        El turno con servicio, negocio y profesional precargados, o None.
    """
    return (
        Turno.objects.select_related("servicio__negocio", "profesional")
        .filter(codigo_cancelacion=codigo)
        .first()
    )
