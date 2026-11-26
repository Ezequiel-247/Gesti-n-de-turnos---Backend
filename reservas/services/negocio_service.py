from django.db import transaction

from reservas.core.validadores import normalizar_telefono_internacional
from reservas.models import Negocio

from .comun import aplicar_cambios, bloquear_negocio, validar_y_guardar


def _cambia_el_telefono(datos: dict, negocio: Negocio) -> bool:
    """Se envió un teléfono distinto del guardado."""
    return "telefono" in datos and datos["telefono"] != negocio.telefono


@transaction.atomic
def actualizar_negocio(*, negocio: Negocio, datos: dict) -> Negocio:
    """Actualiza los datos y la configuración del negocio.

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        negocio: negocio del usuario autenticado.
        datos: campos validados por `NegocioForm`.

    Returns:
        El negocio guardado.

    Raises:
        ValidationError: teléfono nuevo no internacional, plazo o
            intervalo fuera de rango.
    """
    negocio = bloquear_negocio(negocio.pk)
    datos = datos.copy()
    if _cambia_el_telefono(datos, negocio):
        datos["telefono"] = normalizar_telefono_internacional(datos["telefono"])
    return validar_y_guardar(aplicar_cambios(negocio, datos))
