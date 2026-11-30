from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef

from reservas.core.excepciones import ProfesionalNoDisponible, TransicionInvalida
from reservas.models import HorarioAtencion, Negocio, Profesional, Servicio

from .comun import bloquear_negocio, obtener_o_no_existe, validar_y_guardar


def profesionales_del_servicio(servicio: Servicio) -> list[Profesional]:
    """Profesionales activos que pueden atender el servicio (RN-19, RN-20).

    Agenda única: si el negocio tiene un solo profesional activo, ese
    profesional atiende todos los servicios, tenga o no la asignación.

    Args:
        servicio: servicio elegido.

    Returns:
        Profesionales activos ordenados por nombre; puede estar vacía.
    """
    asignado = Profesional.servicios.through.objects.filter(
        profesional_id=OuterRef("pk"), servicio_id=servicio.pk
    )
    activos = list(
        Profesional.objects.filter(negocio_id=servicio.negocio_id, esta_activo=True)
        .annotate(realiza=Exists(asignado))
        .order_by("nombre", "pk")
    )
    return activos if _es_agenda_unica(activos) else [p for p in activos if p.realiza]


def _es_agenda_unica(activos: list[Profesional]) -> bool:
    """Un solo profesional activo: atiende todos los servicios (ADR 0009)."""
    return len(activos) == 1


def profesionales_con_servicios(
    negocio: Negocio, servicios_ids: list[int]
) -> list[tuple[Profesional, list[int]]]:
    """Profesionales activos y los servicios que atiende cada uno (RF-27).

    Args:
        negocio: negocio público.
        servicios_ids: servicios activos que se ofrecen, en orden.

    Returns:
        Pares (profesional, ids de servicios que atiende), por nombre; en
        agenda única, el profesional atiende todos. Quien no tiene ninguna
        franja de atención no se ofrece: no tendría días para reservar. La
        agenda única se decide con todos los activos, así cargar o borrar
        horarios no cambia quién hace qué servicio.
    """
    activos = list(
        Profesional.objects.filter(negocio=negocio, esta_activo=True)
        .annotate(
            atiende=Exists(HorarioAtencion.objects.filter(profesional=OuterRef("pk")))
        )
        .prefetch_related("servicios")
        .order_by("nombre", "pk")
    )
    agenda_unica = _es_agenda_unica(activos)
    return [
        (p, _servicios_que_atiende(p, servicios_ids, agenda_unica))
        for p in activos
        if p.atiende
    ]


def _servicios_que_atiende(
    profesional: Profesional, servicios_ids: list[int], agenda_unica: bool
) -> list[int]:
    """Todos en agenda única; si no, los asignados que se ofrecen."""
    asignados = {servicio.pk for servicio in profesional.servicios.all()}
    elegidos = (
        servicios_ids if agenda_unica else [i for i in servicios_ids if i in asignados]
    )
    return list(elegidos)


def _falta_elegir(profesional_id: int | None, candidatos: dict) -> bool:
    """Se omitió el profesional habiendo más de uno posible (RN-20)."""
    return profesional_id is None and len(candidatos) > 1


def resolver_profesional(
    servicio: Servicio, profesional_id: int | None = None
) -> Profesional:
    """Profesional con el que se reserva el servicio (RN-20).

    Args:
        servicio: servicio elegido.
        profesional_id: profesional elegido; se puede omitir si hay uno
            solo posible (agenda única).

    Returns:
        El profesional activo que atiende el servicio.

    Raises:
        ValidationError: se omitió y hay más de un profesional posible.
        ProfesionalNoDisponible: no existe, es de otro negocio, está
            inactivo o no hace el servicio; o no hay ninguno posible.
    """
    candidatos = {p.pk: p for p in profesionales_del_servicio(servicio)}
    if _falta_elegir(profesional_id, candidatos):
        raise ValidationError("Indicá con qué profesional querés el turno.")
    clave = next(iter(candidatos), None) if profesional_id is None else profesional_id
    if clave not in candidatos:
        raise ProfesionalNoDisponible(
            "El profesional elegido no está disponible para este servicio."
        )
    return candidatos[clave]


def _obtener_profesional(*, negocio: Negocio, profesional_id: int) -> Profesional:
    """Profesional del negocio, bloqueado para escribir."""
    return obtener_o_no_existe(
        Profesional.objects.select_for_update(),
        "profesional",
        pk=profesional_id,
        negocio=negocio,
    )


@transaction.atomic
def guardar_profesional(
    *, negocio: Negocio, datos: dict, profesional_id: int | None = None
) -> Profesional:
    """Crea o actualiza un profesional y sus servicios (RN-18, RN-19).

    Precondiciones:
        Se ejecuta en una transacción propia. Los servicios ya fueron
        validados como del mismo negocio.

    Args:
        negocio: negocio del usuario autenticado.
        datos: `nombre`, `esta_activo` y `servicios` validados.
        profesional_id: profesional a editar; None crea uno nuevo.

    Returns:
        El profesional guardado.

    Raises:
        EntidadNoEncontrada: no existe o es de otro negocio.
        ValidationError: nombre repetido en el negocio.

    Postcondición:
        `servicios` reemplaza la asignación anterior completa.
    """
    bloquear_negocio(negocio.pk)
    if profesional_id is None:
        profesional = Profesional(negocio=negocio)
    else:
        profesional = _obtener_profesional(
            negocio=negocio, profesional_id=profesional_id
        )
    profesional.nombre = datos["nombre"]
    profesional.esta_activo = datos["esta_activo"]
    validar_y_guardar(profesional)
    profesional.servicios.set(datos["servicios"])
    return profesional


@transaction.atomic
def eliminar_profesional(*, negocio: Negocio, profesional_id: int) -> None:
    """Elimina un profesional del negocio.

    Args:
        negocio: negocio del usuario autenticado.
        profesional_id: profesional a eliminar.

    Raises:
        EntidadNoEncontrada: no existe o es de otro negocio.
        TransicionInvalida: tiene turnos; se desactiva en su lugar (RN-18).
    """
    bloquear_negocio(negocio.pk)
    profesional = _obtener_profesional(negocio=negocio, profesional_id=profesional_id)
    if profesional.turnos.exists():
        raise TransicionInvalida(
            "No se puede eliminar un profesional con turnos; desactivalo."
        )
    profesional.delete()
