from django.db import transaction

from reservas.models import DiaBloqueado, Negocio

from .comun import (
    aplicar_cambios,
    bloquear_negocio,
    obtener_o_no_existe,
    validar_y_guardar,
)

NOMBRE = "día bloqueado"


def _obtener_dia_bloqueado(*, negocio: Negocio, dia_bloqueado_id: int) -> DiaBloqueado:
    """Día bloqueado del negocio, bloqueado para escribir."""
    return obtener_o_no_existe(
        DiaBloqueado.objects.select_for_update(),
        NOMBRE,
        pk=dia_bloqueado_id,
        negocio=negocio,
    )


@transaction.atomic
def guardar_dia_bloqueado(
    *,
    negocio: Negocio,
    datos: dict,
    dia_bloqueado_id: int | None = None,
) -> DiaBloqueado:
    """Crea o edita un día bloqueado del negocio (RF-14, CU-05).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        negocio: negocio del usuario autenticado.
        datos: `profesional` (None bloquea todo el local, RN-21), `fecha` y
            `motivo` validados.
        dia_bloqueado_id: id a editar; None crea uno nuevo.

    Returns:
        El día bloqueado guardado.

    Raises:
        EntidadNoEncontrada: el id no existe o es de otro negocio.
        ValidationError: la fecha ya está bloqueada para el local o para ese
            profesional.

    Postcondición:
        Los turnos de esa fecha no se modifican (RN-17). Un bloqueo del local
        quita los horarios de todos; uno de un profesional, solo los suyos.
    """
    bloquear_negocio(negocio.pk)
    if dia_bloqueado_id is None:
        dia_bloqueado = DiaBloqueado(negocio=negocio)
    else:
        dia_bloqueado = _obtener_dia_bloqueado(
            negocio=negocio, dia_bloqueado_id=dia_bloqueado_id
        )
    return validar_y_guardar(aplicar_cambios(dia_bloqueado, datos))


@transaction.atomic
def eliminar_dia_bloqueado(*, negocio: Negocio, dia_bloqueado_id: int) -> None:
    """Quita un bloqueo; no modifica ni cancela turnos.

    Args:
        negocio: negocio del usuario autenticado.
        dia_bloqueado_id: bloqueo a quitar.

    Raises:
        EntidadNoEncontrada: el id no existe o es de otro negocio.
    """
    bloquear_negocio(negocio.pk)
    _obtener_dia_bloqueado(negocio=negocio, dia_bloqueado_id=dia_bloqueado_id).delete()
