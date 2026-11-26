"""Cálculo puro de horarios libres: no consulta la base de datos (sección 4.2)."""

from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import date, datetime, time, timedelta
from functools import partial
from itertools import chain
from typing import Literal
from zoneinfo import ZoneInfo

from .excepciones import FechaReservaFueraDeHorizonte, IntervaloHorarioInvalido
from .intervalos import es_entero_positivo, es_hora_local, se_superponen
from .reloj import validar_reloj_con_zona

ZONA_HORARIA_NEGOCIO = ZoneInfo("America/Argentina/Buenos_Aires")
RangoHorario = tuple[time, time]
OrigenReserva = Literal["panel", "publico"]
ANTICIPACION_MINIMA_RESERVA = timedelta(hours=2)
HORIZONTE_RESERVA_DIAS = 20
PLAZO_VENCIMIENTO_SENA = timedelta(hours=24)
INTERVALO_INICIOS_PREDETERMINADO_MINUTOS = 30  # RN-11 / ADR 0008


def fecha_limite_vencimiento_sena(*, ahora: datetime) -> datetime:
    """Momento de creación a partir del cual un pendiente sin comprobante vence.

    Args:
        ahora: reloj de referencia, con zona horaria.

    Returns:
        `ahora` menos 24 horas: los creados hasta ese momento vencieron (RN-08).

    Raises:
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
    """
    validar_reloj_con_zona(ahora)
    return ahora - PLAZO_VENCIMIENTO_SENA


def es_fecha_local(valor: object) -> bool:
    """Indica si `valor` es una fecha sin hora.

    Args:
        valor: objeto a evaluar; `datetime` se excluye aunque sea subclase.

    Returns:
        True si es un `date` que no es `datetime`.
    """
    return isinstance(valor, date) and not isinstance(valor, datetime)


def validar_fecha_local(fecha: date) -> None:
    """Exige una fecha sin hora (las fechas del turno son locales, RNF-08).

    Args:
        fecha: fecha a validar.

    Raises:
        IntervaloHorarioInvalido: no es una fecha local.
    """
    if not es_fecha_local(fecha):
        raise IntervaloHorarioInvalido("La fecha debe ser una fecha local.")


def validar_fecha_reservable(*, fecha: date, ahora: datetime) -> None:
    """Exige que la fecha esté dentro del horizonte de reserva pública (RN-12).

    Args:
        fecha: día pedido por el cliente.
        ahora: reloj de referencia, con zona horaria.

    Raises:
        IntervaloHorarioInvalido: reloj sin zona o fecha que no es local.
        FechaReservaFueraDeHorizonte: antes de hoy o a más de 20 días.
    """
    validar_reloj_con_zona(ahora)
    validar_fecha_local(fecha)
    fecha_local = ahora.astimezone(ZONA_HORARIA_NEGOCIO).date()
    fecha_maxima = fecha_local + timedelta(days=HORIZONTE_RESERVA_DIAS)
    if not fecha_local <= fecha <= fecha_maxima:
        raise FechaReservaFueraDeHorizonte(
            f"Solo se puede reservar hasta {HORIZONTE_RESERVA_DIAS} días hacia adelante."
        )


def _es_rango_de_horas_locales(rango: object) -> bool:
    """Tupla de dos horas locales."""
    return (
        isinstance(rango, tuple)
        and len(rango) == 2
        and all(es_hora_local(hora) for hora in rango)
    )


def _validar_rango(rango: object, nombre: str) -> None:
    """Exige dos horas locales con el fin posterior al inicio."""
    if not _es_rango_de_horas_locales(rango):
        raise IntervaloHorarioInvalido(
            f"Cada {nombre} debe tener inicio y fin locales."
        )
    inicio, fin = rango
    if fin <= inicio:
        raise IntervaloHorarioInvalido(
            f"El fin de {nombre} debe ser posterior al inicio."
        )


def _validar_rangos(rangos: Sequence[RangoHorario], nombre: str) -> None:
    """Valida cada rango de la secuencia."""
    for rango in rangos:
        _validar_rango(rango, nombre)


def _validar_rangos_del_dia(
    franjas: Sequence[RangoHorario],
    descansos: Sequence[RangoHorario],
    turnos_ocupados: Sequence[RangoHorario],
) -> None:
    """Valida franjas, descansos y turnos ocupados del día."""
    _validar_rangos(franjas, "franja")
    _validar_rangos(descansos, "descanso")
    _validar_rangos(turnos_ocupados, "turno ocupado")


def _es_anticipacion_valida(valor: object) -> bool:
    """`timedelta` no negativo."""
    return isinstance(valor, timedelta) and valor >= timedelta(0)


def _validar_parametros(
    *,
    fecha: date,
    duracion_minutos: int,
    intervalo_minutos: int,
    ahora: datetime,
    anticipacion_minima: timedelta,
) -> None:
    """Valida los parámetros escalares del cálculo de horarios."""
    validar_fecha_local(fecha)
    if not es_entero_positivo(duracion_minutos):
        raise IntervaloHorarioInvalido("La duración debe ser un entero positivo.")
    if not es_entero_positivo(intervalo_minutos):
        raise IntervaloHorarioInvalido(
            "El intervalo entre inicios debe ser un entero positivo."
        )
    validar_reloj_con_zona(ahora)
    if not _es_anticipacion_valida(anticipacion_minima):
        raise IntervaloHorarioInvalido("La anticipación mínima debe ser no negativa.")


def _candidatos_de_la_franja(
    franja: RangoHorario, *, fecha: date, duracion: timedelta, paso: timedelta
) -> Iterator[RangoHorario]:
    """RN-11: inicios cada `paso` cuyo turno completo cabe antes del cierre."""
    inicio_franja, fin_franja = franja
    candidato = datetime.combine(fecha, inicio_franja)
    cierre = datetime.combine(fecha, fin_franja)
    while candidato + duracion <= cierre:
        yield candidato.time(), (candidato + duracion).time()
        candidato += paso


def _se_superpone_con_alguno(
    inicio: time, fin: time, rangos: Sequence[RangoHorario]
) -> bool:
    """El intervalo choca con alguno de los rangos (RN-14)."""
    return any(se_superponen(inicio, fin, desde, hasta) for desde, hasta in rangos)


def _esta_libre(
    candidato: RangoHorario,
    descansos: Sequence[RangoHorario],
    turnos_ocupados: Sequence[RangoHorario],
) -> bool:
    """RN-02: no se superpone con descansos ni con turnos que ocupan agenda."""
    return not (
        _se_superpone_con_alguno(*candidato, descansos)
        or _se_superpone_con_alguno(*candidato, turnos_ocupados)
    )


def _respeta_anticipacion(fecha: date, inicio: time, desde: datetime) -> bool:
    """RN-05: el inicio no es anterior a `ahora` más la anticipación mínima."""
    return datetime.combine(fecha, inicio, tzinfo=ZONA_HORARIA_NEGOCIO) >= desde


def _candidatos_del_dia(
    franjas: Sequence[RangoHorario], *, fecha: date, duracion_minutos: int, paso: int
) -> Iterator[RangoHorario]:
    """Candidatos de todas las franjas del día, en orden de franja."""
    duracion = timedelta(minutes=duracion_minutos)
    salto = timedelta(minutes=paso)
    return chain.from_iterable(
        _candidatos_de_la_franja(franja, fecha=fecha, duracion=duracion, paso=salto)
        for franja in franjas
    )


def _es_ofrecible(
    fecha: date,
    candidato: RangoHorario,
    *,
    desde: datetime,
    descansos: Sequence[RangoHorario],
    ocupados: Sequence[RangoHorario],
) -> bool:
    """El candidato respeta la anticipación y está libre."""
    return _respeta_anticipacion(fecha, candidato[0], desde) and _esta_libre(
        candidato, descansos, ocupados
    )


def _inicios_ofrecibles(
    candidatos: Iterable[RangoHorario], ofrecible: Callable[[RangoHorario], bool]
) -> list[time]:
    """Inicios ordenados y sin repetir de los candidatos que se pueden ofrecer."""
    return sorted({inicio for inicio, fin in candidatos if ofrecible((inicio, fin))})


def obtener_horarios_libres(
    *,
    fecha: date,
    franjas: Sequence[RangoHorario],
    descansos: Sequence[RangoHorario],
    turnos_ocupados: Sequence[RangoHorario],
    duracion_minutos: int,
    ahora: datetime,
    dia_bloqueado: bool = False,
    anticipacion_minima: timedelta = timedelta(0),
    intervalo_minutos: int = INTERVALO_INICIOS_PREDETERMINADO_MINUTOS,
) -> list[time]:
    """Inicios en los que cabe un turno del servicio ese día (RN-02, RN-11).

    Precondiciones:
        Los datos ya fueron cargados por el selector; esta función es pura.

    Args:
        fecha: día consultado, local.
        franjas: rangos de atención del día.
        descansos: rangos sin turnos dentro de las franjas.
        turnos_ocupados: rangos de turnos que ocupan agenda (RN-03).
        duracion_minutos: duración del servicio; define cuánto ocupa (RN-01).
        ahora: reloj de referencia, con zona horaria.
        dia_bloqueado: la fecha está bloqueada; no se ofrece nada.
        anticipacion_minima: margen desde `ahora` (2 h en la reserva pública).
        intervalo_minutos: paso entre inicios configurado por el negocio.

    Returns:
        Horas de inicio ordenadas y sin repetir; vacía si no hay ninguna.

    Raises:
        IntervaloHorarioInvalido: algún parámetro o rango mal formado.
    """
    _validar_parametros(
        fecha=fecha,
        duracion_minutos=duracion_minutos,
        intervalo_minutos=intervalo_minutos,
        ahora=ahora,
        anticipacion_minima=anticipacion_minima,
    )
    _validar_rangos_del_dia(franjas, descansos, turnos_ocupados)
    candidatos = _candidatos_del_dia(
        franjas, fecha=fecha, duracion_minutos=duracion_minutos, paso=intervalo_minutos
    )
    desde = ahora.astimezone(ZONA_HORARIA_NEGOCIO) + anticipacion_minima
    ofrecible = partial(
        _es_ofrecible, fecha, desde=desde, descansos=descansos, ocupados=turnos_ocupados
    )
    return [] if dia_bloqueado else _inicios_ofrecibles(candidatos, ofrecible)
