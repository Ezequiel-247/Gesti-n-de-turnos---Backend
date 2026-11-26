"""Operaciones puras sobre horas e intervalos del día."""

from datetime import date, datetime, time, timedelta

from .excepciones import IntervaloHorarioInvalido


def es_hora_local(valor: object) -> bool:
    """Indica si `valor` es una hora sin zona (las horas del turno son locales).

    Args:
        valor: objeto a evaluar.

    Returns:
        True si es un `time` sin `tzinfo` (RNF-08).
    """
    return isinstance(valor, time) and valor.tzinfo is None


def es_entero_positivo(valor: object) -> bool:
    """Indica si `valor` es un entero mayor que cero.

    Args:
        valor: objeto a evaluar; `bool` se rechaza aunque sea subclase de int.

    Returns:
        True si `type(valor) is int` y es mayor que cero.
    """
    return type(valor) is int and valor > 0


def se_superponen(inicio_a: time, fin_a: time, inicio_b: time, fin_b: time) -> bool:
    """Indica si dos intervalos semiabiertos se superponen (RN-14).

    Args:
        inicio_a: inicio del primer intervalo.
        fin_a: fin del primer intervalo (excluido).
        inicio_b: inicio del segundo intervalo.
        fin_b: fin del segundo intervalo (excluido).

    Returns:
        True si comparten algún instante; compartir un extremo no cuenta.
    """
    return inicio_a < fin_b and fin_a > inicio_b


def sumar_minutos(hora: time, minutos: int) -> time:
    """Hora de fin de un turno que empieza en `hora` y dura `minutos` (RN-01).

    Args:
        hora: inicio local, sin zona.
        minutos: duración, entero positivo.

    Returns:
        La hora de fin en el mismo día.

    Raises:
        IntervaloHorarioInvalido: hora con zona, duración no positiva o
            un turno que cruzaría la medianoche (no admitido en v1).
    """
    if not es_hora_local(hora):
        raise IntervaloHorarioInvalido("La hora debe ser una hora local sin zona.")
    if not es_entero_positivo(minutos):
        raise IntervaloHorarioInvalido("La duración debe ser un entero positivo.")
    inicio = datetime.combine(date(2000, 1, 1), hora)
    fin = inicio + timedelta(minutes=minutos)
    if fin.date() != inicio.date():
        raise IntervaloHorarioInvalido("El turno no puede cruzar la medianoche.")
    return fin.time()
