"""Único punto de acceso al reloj del sistema (B-11)."""

from datetime import datetime

from django.utils import timezone

from reservas.core.excepciones import IntervaloHorarioInvalido


def ahora() -> datetime:
    """Momento actual; las pruebas reemplazan esta función para fijar el reloj.

    Returns:
        Fecha y hora actuales con zona horaria (UTC).
    """
    return timezone.now()


def tiene_zona_horaria(valor: object) -> bool:
    """Indica si `valor` es un `datetime` con zona horaria utilizable.

    Args:
        valor: objeto a evaluar; puede ser de cualquier tipo.

    Returns:
        True si es un `datetime` con `tzinfo` y desplazamiento definidos.
    """
    return (
        isinstance(valor, datetime)
        and valor.tzinfo is not None
        and valor.utcoffset() is not None
    )


def validar_reloj_con_zona(ahora: datetime) -> datetime:
    """Exige que el reloj inyectado tenga zona horaria (B-11, RNF-08).

    Args:
        ahora: momento usado como referencia por la lógica de negocio.

    Returns:
        El mismo `ahora`, para encadenar conversiones.

    Raises:
        IntervaloHorarioInvalido: `ahora` no es un `datetime` con zona.
    """
    if not tiene_zona_horaria(ahora):
        raise IntervaloHorarioInvalido("El reloj debe incluir una zona horaria.")
    return ahora
