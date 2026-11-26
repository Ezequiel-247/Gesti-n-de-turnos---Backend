"""Validaciones de formato independientes de la base de datos."""

import re
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

TAMANO_MAXIMO_COMPROBANTE = 10 * 1024 * 1024
FIRMAS_COMPROBANTE = {
    ".pdf": b"%PDF-",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG\r\n\x1a\n",
}


def _son_digitos_internacionales_validos(digitos: str) -> bool:
    """Entre 8 y 15 dígitos y un código de país que no empieza en 0."""
    return 8 <= len(digitos) <= 15 and not digitos.startswith("0")


def normalizar_telefono_internacional(telefono: str) -> str:
    """Normaliza el teléfono del negocio al formato `+` y dígitos (wa.me).

    Args:
        telefono: texto ingresado; acepta espacios, guiones, puntos y
            paréntesis. Vacío está permitido porque el teléfono es opcional.

    Returns:
        `+` seguido solo de dígitos, o "" si el teléfono vino vacío.

    Raises:
        ValidationError: no empieza con `+`, tiene caracteres no permitidos
            o no tiene entre 8 y 15 dígitos.
    """
    telefono = telefono.strip()
    return _normalizar_no_vacio(telefono) if telefono else ""


def _normalizar_no_vacio(telefono: str) -> str:
    """Valida el formato y deja `+` con los dígitos."""
    if not re.fullmatch(r"\+[0-9 ()\-.]+", telefono):
        raise ValidationError("Usá un teléfono internacional con + y código de país.")
    digitos = re.sub(r"\D", "", telefono)
    if not _son_digitos_internacionales_validos(digitos):
        raise ValidationError(
            "El teléfono internacional debe tener entre 8 y 15 dígitos."
        )
    return f"+{digitos}"


def validar_comprobante(archivo: UploadedFile) -> str:
    """Valida el comprobante de seña por tamaño, extensión y contenido (A-01).

    Precondiciones:
        El archivo admite `read` y `seek` (archivo subido por Django).

    Args:
        archivo: archivo recibido del cliente.

    Returns:
        Nombre base seguro con la extensión original; el almacenamiento
        lo reemplaza por un UUID (M-07).

    Raises:
        ValidationError: vacío o mayor a 10 MB, extensión no permitida o
            firma de contenido distinta de la extensión.

    Postcondición:
        El puntero de lectura del archivo vuelve al inicio.
    """
    if not 0 < archivo.size <= TAMANO_MAXIMO_COMPROBANTE:
        raise ValidationError("El comprobante debe pesar entre 1 byte y 10 MB.")
    extension = Path(archivo.name).suffix.lower()
    firma_esperada = FIRMAS_COMPROBANTE.get(extension)
    if firma_esperada is None:
        raise ValidationError("El comprobante debe ser PDF, JPG/JPEG o PNG.")
    firma = archivo.read(len(firma_esperada))
    archivo.seek(0)
    if not firma.startswith(firma_esperada):
        raise ValidationError("El contenido del archivo no coincide con su formato.")
    return f"comprobante{extension}"
