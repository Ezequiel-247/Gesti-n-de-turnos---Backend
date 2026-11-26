"""Quién se atiende y quién es el contacto de una reserva (ADR 0010).

Lógica pura: compara datos de cliente sin consultar la base de datos.
"""

import re
import unicodedata
from typing import Protocol

DIGITOS_MINIMOS_DE_TELEFONO = 8


class DatosDePersona(Protocol):
    """Datos de un cliente de turno: persona atendida y su contacto."""

    nombre: str
    apellido: str
    telefono: str
    email: str


def normalizar_nombre(texto: str) -> str:
    """Nombre comparable: sin acentos, en minúsculas y con espacios simples.

    Args:
        texto: nombre o apellido tal como se ingresó.

    Returns:
        El texto normalizado; vacío si no tenía letras.
    """
    sin_acentos = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore")
    return " ".join(sin_acentos.decode().lower().split())


def _digitos(telefono: str) -> str:
    """Solo los dígitos del teléfono."""
    return re.sub(r"\D", "", telefono)


def _es_sufijo_suficiente(corto: str, largo: str) -> bool:
    """El número corto termina al largo y tiene dígitos suficientes."""
    return len(corto) >= DIGITOS_MINIMOS_DE_TELEFONO and largo.endswith(corto)


def mismo_telefono(uno: str, otro: str) -> bool:
    """Indica si dos teléfonos son el mismo número.

    Tolera formato y prefijos: "+54 9 11 2233-4455" y "1122334455" son el
    mismo número.

    Args:
        uno: teléfono ingresado.
        otro: teléfono ingresado.

    Returns:
        True si los dígitos coinciden o uno termina al otro con al menos
        `DIGITOS_MINIMOS_DE_TELEFONO` dígitos.
    """
    corto, largo = sorted((_digitos(uno), _digitos(otro)), key=len)
    return _es_sufijo_suficiente(corto, largo)


def _mismo_email(uno: str, otro: str) -> bool:
    """Mismo email no vacío, sin distinguir mayúsculas."""
    return bool(uno) and uno.strip().lower() == otro.strip().lower()


def _mismo_contacto(uno: DatosDePersona, otro: DatosDePersona) -> bool:
    """Comparten teléfono o email."""
    return mismo_telefono(uno.telefono, otro.telefono) or _mismo_email(
        uno.email, otro.email
    )


def _nombre_completo(persona: DatosDePersona) -> str:
    """Nombre y apellido normalizados."""
    return normalizar_nombre(f"{persona.nombre} {persona.apellido}")


def es_la_misma_persona(uno: DatosDePersona, otro: DatosDePersona) -> bool:
    """Indica si dos clientes de turno son la misma persona (ADR 0010).

    Quien reserva para otra persona pone el nombre de quien se atiende y su
    propio contacto, así que el mismo contacto con otro nombre es otra
    persona.

    Args:
        uno: cliente de un turno.
        otro: cliente de otro turno.

    Returns:
        True si comparten el contacto y el nombre completo normalizado.
    """
    return _mismo_contacto(uno, otro) and _nombre_completo(uno) == _nombre_completo(
        otro
    )
