from django.db import transaction
from django.db.models import QuerySet

from reservas.core.excepciones import ServicioInactivo, TransicionInvalida
from reservas.models import Negocio, Servicio

from .comun import (
    aplicar_cambios,
    bloquear_negocio,
    obtener_o_no_existe,
    validar_y_guardar,
)


def _obtener_servicio(*, negocio: Negocio, servicio_id: int) -> Servicio:
    """Servicio del negocio, bloqueado para escribir."""
    return obtener_o_no_existe(
        Servicio.objects.select_for_update(),
        "servicio",
        pk=servicio_id,
        negocio=negocio,
    )


def obtener_servicio_activo(consulta: QuerySet, servicio_id: int) -> Servicio:
    """Servicio que admite reservas nuevas (CU-05 2a).

    Args:
        consulta: QuerySet base de servicios; puede bloquear filas.
        servicio_id: servicio buscado.

    Returns:
        El servicio activo.

    Raises:
        EntidadNoEncontrada: el servicio no existe.
        ServicioInactivo: el servicio está desactivado.
    """
    servicio = obtener_o_no_existe(consulta, "servicio", pk=servicio_id)
    if not servicio.esta_activo:
        raise ServicioInactivo("El servicio no está disponible para nuevas reservas.")
    return servicio


@transaction.atomic
def guardar_servicio(
    *, negocio: Negocio, datos: dict, servicio_id: int | None = None
) -> Servicio:
    """Crea o edita un servicio del negocio (RF-11).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        negocio: negocio del usuario autenticado.
        datos: campos validados por `ServicioAdministracionForm`.
        servicio_id: servicio a editar; None crea uno nuevo.

    Returns:
        El servicio guardado.

    Raises:
        EntidadNoEncontrada: no existe o es de otro negocio.
        ValidationError: duración, precio o seña inválidos (RN-07).

    Postcondición:
        Los turnos existentes conservan su precio y seña (RN-16).
    """
    bloquear_negocio(negocio.pk)
    if servicio_id is None:
        servicio = Servicio(negocio=negocio)
    else:
        servicio = _obtener_servicio(negocio=negocio, servicio_id=servicio_id)
    return validar_y_guardar(aplicar_cambios(servicio, datos))


@transaction.atomic
def eliminar_servicio(*, negocio: Negocio, servicio_id: int) -> None:
    """Elimina un servicio sin turnos; con historial se desactiva (M-03).

    Args:
        negocio: negocio del usuario autenticado.
        servicio_id: servicio a eliminar.

    Raises:
        EntidadNoEncontrada: no existe o es de otro negocio.
        TransicionInvalida: tiene turnos asociados.
    """
    bloquear_negocio(negocio.pk)
    servicio = _obtener_servicio(negocio=negocio, servicio_id=servicio_id)
    if servicio.turnos.exists():
        raise TransicionInvalida(
            "No se puede eliminar un servicio con turnos asociados; desactivalo."
        )
    servicio.delete()
