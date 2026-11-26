"""Lectura de la agenda que comparten la consulta de horarios, el calendario
y la reserva, para que nunca discrepen (Q-09)."""

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

from django.db.models import Q, QuerySet

from reservas.core.disponibilidad import (
    RangoHorario,
    fecha_limite_vencimiento_sena,
    obtener_horarios_libres,
)
from reservas.models import (
    ESTADOS_QUE_OCUPAN_AGENDA,
    DiaBloqueado,
    EstadoTurno,
    HorarioAtencion,
    Profesional,
    Turno,
)


def condicion_pendiente_vencido(*, ahora: datetime) -> Q:
    """Filtro de pendientes sin comprobante creados hace 24 horas o más (RN-08).

    Args:
        ahora: reloj de referencia, con zona horaria.

    Returns:
        Condición `Q` aplicable a consultas de `Turno`.

    Raises:
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
    """
    return Q(
        estado=EstadoTurno.PENDIENTE,
        comprobante="",
        creado_en__lte=fecha_limite_vencimiento_sena(ahora=ahora),
    )


def turnos_que_ocupan_agenda(*, ahora: datetime) -> QuerySet[Turno]:
    """Turnos que ocupan agenda: Pendiente, Confirmado y Atendido (RN-03).

    Args:
        ahora: reloj de referencia, con zona horaria.

    Returns:
        Consulta sin filtrar por negocio ni fecha, que excluye los
        pendientes vencidos (RN-08).
    """
    return Turno.objects.filter(estado__in=ESTADOS_QUE_OCUPAN_AGENDA).exclude(
        condicion_pendiente_vencido(ahora=ahora)
    )


@dataclass
class AgendaCargada:
    """Franjas, descansos, bloqueos y turnos ocupados de un rango de fechas."""

    horarios_por_dia: dict[int, list[HorarioAtencion]] = field(default_factory=dict)
    dias_bloqueados: set[date] = field(default_factory=set)
    turnos_por_fecha: dict[date, list[RangoHorario]] = field(default_factory=dict)

    def franjas(self, fecha: date) -> list[RangoHorario]:
        """Franjas de atención del día de la semana de `fecha`.

        Args:
            fecha: día consultado.

        Returns:
            Pares (inicio, fin) ordenados por hora de inicio.
        """
        return [
            (horario.hora_inicio, horario.hora_fin)
            for horario in self.horarios_por_dia.get(fecha.isoweekday(), [])
        ]

    def descansos(self, fecha: date) -> list[RangoHorario]:
        """Descansos de todas las franjas del día de la semana de `fecha`.

        Args:
            fecha: día consultado.

        Returns:
            Pares (inicio, fin) de cada descanso.
        """
        return [
            (descanso.hora_inicio, descanso.hora_fin)
            for horario in self.horarios_por_dia.get(fecha.isoweekday(), [])
            for descanso in horario.descansos.all()
        ]

    def esta_bloqueado(self, fecha: date) -> bool:
        """Indica si la fecha está bloqueada.

        Args:
            fecha: día consultado.

        Returns:
            True si hay un día bloqueado en esa fecha.
        """
        return fecha in self.dias_bloqueados

    def turnos_ocupados(self, fecha: date) -> list[RangoHorario]:
        """Intervalos de los turnos que ocupan agenda en `fecha`.

        Args:
            fecha: día consultado.

        Returns:
            Pares (inicio, fin); vacía si no hay turnos.
        """
        return self.turnos_por_fecha.get(fecha, [])

    def horarios_libres(
        self,
        fecha: date,
        *,
        duracion_minutos: int,
        ahora: datetime,
        anticipacion_minima: timedelta,
        intervalo_minutos: int,
    ) -> list[time]:
        """Inicios libres de `fecha` según la lógica pura de disponibilidad.

        Args:
            fecha: día consultado, dentro del rango cargado.
            duracion_minutos: duración del servicio elegido.
            ahora: reloj de referencia, con zona horaria.
            anticipacion_minima: margen desde `ahora` (RN-05, RN-15).
            intervalo_minutos: paso entre inicios del negocio (RN-11).

        Returns:
            Horas de inicio ordenadas.

        Raises:
            IntervaloHorarioInvalido: parámetros o datos mal formados.
        """
        return obtener_horarios_libres(
            fecha=fecha,
            franjas=self.franjas(fecha),
            descansos=self.descansos(fecha),
            turnos_ocupados=self.turnos_ocupados(fecha),
            duracion_minutos=duracion_minutos,
            ahora=ahora,
            dia_bloqueado=self.esta_bloqueado(fecha),
            anticipacion_minima=anticipacion_minima,
            intervalo_minutos=intervalo_minutos,
        )


def _dias_de_semana(desde: date, hasta: date) -> set[int]:
    """Días ISO que abarca el rango; más de una semana los incluye a todos."""
    cantidad = min((hasta - desde).days + 1, 7)
    return {(desde + timedelta(days=n)).isoweekday() for n in range(cantidad)}


def _horarios_por_dia(profesional: Profesional, dias: set[int]) -> dict:
    """Franjas del profesional agrupadas por día ISO (RN-21)."""
    agrupados: dict[int, list[HorarioAtencion]] = {}
    horarios = (
        HorarioAtencion.objects.filter(profesional=profesional, dia_semana__in=dias)
        .prefetch_related("descansos")
        .order_by("dia_semana", "hora_inicio")
    )
    for horario in horarios:
        agrupados.setdefault(horario.dia_semana, []).append(horario)
    return agrupados


def _fechas_bloqueadas(profesional: Profesional, desde: date, hasta: date) -> set:
    """Fechas bloqueadas para el local completo o para el profesional (RN-21)."""
    del_local_o_propio = Q(profesional__isnull=True) | Q(profesional=profesional)
    return set(
        DiaBloqueado.objects.filter(
            del_local_o_propio,
            negocio_id=profesional.negocio_id,
            fecha__range=(desde, hasta),
        ).values_list("fecha", flat=True)
    )


def _turnos_por_fecha(turnos: QuerySet[Turno]) -> dict:
    """Intervalos de los turnos agrupados por fecha."""
    agrupados: dict[date, list[RangoHorario]] = {}
    for fecha, inicio, fin in turnos.values_list("fecha", "hora_inicio", "hora_fin"):
        agrupados.setdefault(fecha, []).append((inicio, fin))
    return agrupados


def cargar_agenda(
    *,
    profesional: Profesional,
    desde: date,
    hasta: date,
    ahora: datetime,
    excluir_turno_id: int | None = None,
) -> AgendaCargada:
    """Lee la agenda de un profesional para un día o un rango (RN-22).

    Usa cuatro consultas, sin importar el largo del rango.

    Args:
        profesional: profesional cuya agenda se consulta.
        desde: primera fecha, inclusive.
        hasta: última fecha, inclusive.
        ahora: reloj de referencia para excluir pendientes vencidos.
        excluir_turno_id: turno que no cuenta como ocupado; se usa al
            reprogramar ese mismo turno.

    Returns:
        La agenda cargada, lista para calcular horarios libres.

    Raises:
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
    """
    turnos = turnos_que_ocupan_agenda(ahora=ahora).filter(
        profesional=profesional, fecha__range=(desde, hasta)
    )
    if excluir_turno_id is not None:
        turnos = turnos.exclude(pk=excluir_turno_id)
    return AgendaCargada(
        horarios_por_dia=_horarios_por_dia(profesional, _dias_de_semana(desde, hasta)),
        dias_bloqueados=_fechas_bloqueadas(profesional, desde, hasta),
        turnos_por_fecha=_turnos_por_fecha(turnos),
    )
