import secrets
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.utils.deconstruct import deconstructible


def generar_codigo_cancelacion() -> str:
    """Código público del turno para cancelar y consultar (M-06, S-10).

    Returns:
        Texto aleatorio de 43 caracteres URL-safe; no deriva del id ni
        de datos del cliente.
    """
    return secrets.token_urlsafe(32)


def ruta_comprobante(_instancia: models.Model, nombre_original: str) -> str:
    """Ruta privada con nombre generado para un comprobante (M-07).

    Args:
        _instancia: turno dueño del archivo; no se usa.
        nombre_original: nombre que envió el cliente; solo se conserva
            su extensión.

    Returns:
        `comprobantes/<uuid><extensión>` en minúsculas.
    """
    extension = Path(nombre_original).suffix.lower()
    return f"comprobantes/{uuid.uuid4().hex}{extension}"


@deconstructible
class AlmacenamientoPrivado(FileSystemStorage):
    def __init__(self) -> None:
        """Ubica el almacenamiento en `PRIVATE_MEDIA_ROOT` (A-02)."""
        super().__init__(location=settings.PRIVATE_MEDIA_ROOT)


almacenamiento_privado = AlmacenamientoPrivado()
