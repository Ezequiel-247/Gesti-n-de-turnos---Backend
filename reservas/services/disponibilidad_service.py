from datetime import date, datetime, time, timedelta
from functools import partial

from django.db.models import Subquery

from reservas.core.disponibilidad import (
    ANTICIPACION_MINIMA_RESERVA,
    HORIZONTE_RESERVA_DIAS,
    ZONA_HORARIA_NEGOCIO,
    OrigenReserva,
    validar_fecha_local,
    validar_fecha_reservable,
)
from reservas.core.excepciones import IntervaloHorarioInvalido
from reservas.core.reloj import validar_reloj_con_zona
from reservas.models import Negocio, Profesional, Servicio
from reservas.selectors.agenda_selector import AgendaCargada, cargar_agenda

from .profesional_service import profesionales_del_servicio, resolver_profesional
from .servicio_service import obtener_servicio_activo

# RN-05 y RN-15: solo la reserva pública exige anticipación mínima.
ANTICIPACION_POR_ORIGEN = {
    "publico": ANTICIPACION_MINIMA_RESERVA,
    "panel": timedelta(0),
}


def _validar_consulta(*, fecha: date, ahora: datetime, origen: OrigenReserva) -> None:
    """Fecha local, origen conocido y horizonte si es pública."""
    validar_fecha_local(fecha)
    if origen not in ANTICIPACION_POR_ORIGEN:
        raise IntervaloHorarioInvalido("El origen de la reserva no es válido.")
    if origen == "publico":
        validar_fecha_reservable(fecha=fecha, ahora=ahora)  # RN-12
        return
    validar_reloj_con_zona(ahora)  # RN-15: el panel no tiene horizonte


def obtener_horarios_disponibles(
    *,
    servicio_id: int,
    fecha: date,
    ahora: datetime,
    excluir_turno_id: int | None = None,
    origen: OrigenReserva = "publico",
    profesional_id: int | None = None,
) -> list[time]:
    """Horarios en los que se puede reservar el servicio ese día (RF-02, RN-02).

    Es la misma consulta que usan la reserva y la reprogramación, para
    que nunca discrepen (Q-09).

    Args:
        servicio_id: servicio elegido.
        fecha: día consultado, local.
        ahora: reloj de referencia, con zona horaria.
        excluir_turno_id: turno que no cuenta como ocupado (reprogramar).
        origen: "publico" aplica anticipación y horizonte; "panel" no
            (RN-05, RN-12, RN-15).
        profesional_id: profesional elegido; opcional en agenda única.

    Returns:
        Horas de inicio libres del profesional, ordenadas (RN-22).

    Raises:
        IntervaloHorarioInvalido: fecha u origen inválidos o reloj sin
            zona.
        FechaReservaFueraDeHorizonte: consulta pública fuera de los 20
            días.
        EntidadNoEncontrada: el servicio no existe.
        ServicioInactivo: el servicio está desactivado.
        ValidationError: falta elegir profesional entre varios.
        ProfesionalNoDisponible: el profesional no atiende el servicio.
    """
    _validar_consulta(fecha=fecha, ahora=ahora, origen=origen)
    servicio = obtener_servicio_activo(
        Servicio.objects.select_related("negocio"), servicio_id
    )
    agenda = cargar_agenda(
        profesional=resolver_profesional(servicio, profesional_id),
        desde=fecha,
        hasta=fecha,
        ahora=ahora,
        excluir_turno_id=excluir_turno_id,
    )
    return agenda.horarios_libres(
        fecha,
        duracion_minutos=servicio.duracion_servicio,
        ahora=ahora,
        anticipacion_minima=ANTICIPACION_POR_ORIGEN[origen],
        intervalo_minutos=servicio.negocio.intervalo_inicios_minutos,
    )


def _fechas_del_horizonte(ahora: datetime) -> list[date]:
    """RN-12: desde hoy hasta 20 días hacia adelante, inclusive."""
    hoy = ahora.astimezone(ZONA_HORARIA_NEGOCIO).date()
    return [hoy + timedelta(days=n) for n in range(HORIZONTE_RESERVA_DIAS + 1)]


def _servicio_del_calendario(servicio_id: int | None) -> Servicio | None:
    """El servicio pedido o, sin pedirlo, el activo más corto (RN-04)."""
    if servicio_id is None:
        negocio_publico = Negocio.objects.order_by("pk").values("pk")[:1]
        servicio = (
            Servicio.objects.select_related("negocio")
            .filter(negocio_id=Subquery(negocio_publico), esta_activo=True)
            .order_by("duracion_servicio", "pk")
            .first()
        )
    else:
        servicio = obtener_servicio_activo(
            Servicio.objects.select_related("negocio"), servicio_id
        )
    return servicio


def _profesionales_del_calendario(
    servicio: Servicio, profesional_id: int | None
) -> list[Profesional]:
    """RN-24: el elegido; sin elegir, todos los que hacen el servicio."""
    elegido = [resolver_profesional(servicio, profesional_id)] if profesional_id else []
    return elegido or profesionales_del_servicio(servicio)


def _hay_horario_libre(
    agendas: list[AgendaCargada], fecha: date, *, servicio: Servicio, ahora: datetime
) -> bool:
    """Algún profesional tiene al menos un inicio libre ese día."""
    return any(
        agenda.horarios_libres(
            fecha,
            duracion_minutos=servicio.duracion_servicio,
            ahora=ahora,
            anticipacion_minima=ANTICIPACION_MINIMA_RESERVA,
            intervalo_minutos=servicio.negocio.intervalo_inicios_minutos,
        )
        for agenda in agendas
    )


def _calendario(
    servicio: Servicio, profesional_id: int | None, ahora: datetime
) -> dict:
    """Días del horizonte marcados para el servicio y los profesionales."""
    fechas = _fechas_del_horizonte(ahora)
    agendas = [
        cargar_agenda(profesional=p, desde=fechas[0], hasta=fechas[-1], ahora=ahora)
        for p in _profesionales_del_calendario(servicio, profesional_id)
    ]
    libre = partial(_hay_horario_libre, agendas, servicio=servicio, ahora=ahora)
    dias = [{"fecha": f.isoformat(), "completo": not libre(f)} for f in fechas]
    return {"servicio_id": servicio.pk, "profesional_id": profesional_id, "dias": dias}


def obtener_calendario_disponibilidad(
    *,
    ahora: datetime,
    servicio_id: int | None = None,
    profesional_id: int | None = None,
) -> dict:
    """Días reservables del horizonte, marcando los completos (RN-04, RN-12).

    Args:
        ahora: reloj de referencia, con zona horaria.
        servicio_id: servicio elegido; sin él, el activo más corto.
        profesional_id: profesional elegido (RN-24); sin él, un día está
            completo solo si ningún profesional del servicio tiene lugar.

    Returns:
        `servicio_id`, `profesional_id` y `dias` con `fecha` y `completo`;
        vacío sin negocio o sin servicios activos.

    Raises:
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
        EntidadNoEncontrada: el servicio pedido no existe.
        ServicioInactivo: el servicio pedido está desactivado.
        ProfesionalNoDisponible: el profesional no atiende el servicio.
    """
    validar_reloj_con_zona(ahora)
    servicio = _servicio_del_calendario(servicio_id)
    vacio = {"servicio_id": None, "profesional_id": None, "dias": []}
    return _calendario(servicio, profesional_id, ahora) if servicio else vacio
