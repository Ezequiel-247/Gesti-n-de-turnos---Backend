from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from reservas.models import Descanso, HorarioAtencion, Negocio, Profesional

from .comun import (
    aplicar_cambios,
    bloquear_negocio,
    obtener_o_no_existe,
    validar_y_guardar,
)


def _esta_dentro_de_la_franja(descanso, horario) -> bool:
    """CU-05 3a: un descanso no puede salir de su franja de atención."""
    return (
        horario.hora_inicio <= descanso.hora_inicio
        and descanso.hora_fin <= horario.hora_fin
    )


def _obtener_horario(
    *, negocio: Negocio, horario_id: int, bloquear: bool = True
) -> "HorarioAtencion":
    """Franja del negocio, opcionalmente bloqueada."""
    consulta = HorarioAtencion.objects
    if bloquear:
        consulta = consulta.select_for_update()
    return obtener_o_no_existe(consulta, "horario", pk=horario_id, negocio=negocio)


def _hay_superposicion(consulta, instancia) -> bool:
    """RN-14: otro registro de la consulta se superpone con `instancia`."""
    conflicto = consulta.filter(
        hora_inicio__lt=instancia.hora_fin,
        hora_fin__gt=instancia.hora_inicio,
    )
    if instancia.pk:
        conflicto = conflicto.exclude(pk=instancia.pk)
    return conflicto.exists()


def _tiene_descansos_fuera_de_la_franja(horario: HorarioAtencion) -> bool:
    """Al achicar la franja quedarían descansos afuera."""
    return bool(horario.pk) and (
        horario.descansos.filter(
            Q(hora_inicio__lt=horario.hora_inicio) | Q(hora_fin__gt=horario.hora_fin)
        ).exists()
    )


def profesional_o_el_unico(
    negocio: Negocio, profesional: Profesional | None
) -> Profesional:
    """Profesional indicado o, si se omitió, el único del negocio (RN-21).

    Permite que un local con una sola agenda siga sin indicar profesional.

    Args:
        negocio: negocio del usuario autenticado.
        profesional: profesional elegido; ya validado como del negocio.

    Returns:
        El profesional indicado, o el único que tiene el negocio.

    Raises:
        ValidationError: se omitió y el negocio no tiene exactamente uno.
    """
    candidatos = [profesional] if profesional else _profesionales(negocio)
    if len(candidatos) != 1:
        raise ValidationError("Indicá el profesional al que corresponde.")
    return candidatos[0]


def _profesionales(negocio: Negocio) -> list[Profesional]:
    """Hasta dos profesionales del negocio: alcanza para saber si hay uno solo."""
    return list(Profesional.objects.filter(negocio=negocio).order_by("pk")[:2])


@transaction.atomic
def guardar_horario(
    *,
    negocio: Negocio,
    datos: dict,
    horario_id: int | None = None,
) -> HorarioAtencion:
    """Crea o edita una franja de atención del negocio (RF-12, CU-05).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        negocio: negocio del usuario autenticado.
        datos: `profesional` (opcional), `dia_semana`, `hora_inicio` y
            `hora_fin` validados.
        horario_id: franja a editar; None crea una nueva.

    Returns:
        La franja guardada, del profesional indicado o del único (RN-21).

    Raises:
        EntidadNoEncontrada: la franja no existe o es de otro negocio.
        ValidationError: falta el profesional habiendo varios, se superpone
            con otra franja del mismo profesional y día, dejaría descansos
            afuera o el fin no es posterior al inicio.
    """
    bloquear_negocio(negocio.pk)
    if horario_id is None:
        horario = HorarioAtencion(negocio=negocio)
    else:
        horario = _obtener_horario(negocio=negocio, horario_id=horario_id)
    datos = datos | {
        "profesional": profesional_o_el_unico(negocio, datos.get("profesional"))
    }
    aplicar_cambios(horario, datos)
    mismo_dia = HorarioAtencion.objects.filter(
        profesional=horario.profesional, dia_semana=horario.dia_semana
    )
    if _hay_superposicion(mismo_dia, horario):
        raise ValidationError(
            "Las franjas del mismo profesional y día no pueden superponerse."
        )
    if _tiene_descansos_fuera_de_la_franja(horario):
        raise ValidationError(
            "No se puede reducir la franja fuera de la que están sus descansos."
        )
    return validar_y_guardar(horario)


@transaction.atomic
def guardar_descanso(
    *,
    negocio: Negocio,
    horario_id: int,
    datos: dict,
    descanso_id: int | None = None,
) -> Descanso:
    """Crea o edita un descanso dentro de una franja (RF-13).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        negocio: negocio del usuario autenticado.
        horario_id: franja que contiene el descanso.
        datos: `hora_inicio` y `hora_fin` validados.
        descanso_id: descanso a editar; None crea uno nuevo.

    Returns:
        El descanso guardado.

    Raises:
        EntidadNoEncontrada: la franja o el descanso no existen o son
            de otro negocio.
        ValidationError: sale de la franja o se superpone con otro
            descanso (CU-05 3a).
    """
    bloquear_negocio(negocio.pk)
    horario = _obtener_horario(negocio=negocio, horario_id=horario_id, bloquear=False)
    if descanso_id is None:
        descanso = Descanso(horario=horario)
    else:
        descanso = obtener_o_no_existe(
            Descanso.objects.select_for_update(),
            "descanso",
            pk=descanso_id,
            horario=horario,
        )
    aplicar_cambios(descanso, datos)
    if not _esta_dentro_de_la_franja(descanso, horario):
        raise ValidationError("El descanso debe estar dentro de la franja de atención.")
    if _hay_superposicion(Descanso.objects.filter(horario=horario), descanso):
        raise ValidationError("Los descansos del mismo horario no pueden superponerse.")
    return validar_y_guardar(descanso)


@transaction.atomic
def eliminar_horario(*, negocio: Negocio, horario_id: int) -> None:
    """Elimina una franja y sus descansos.

    Args:
        negocio: negocio del usuario autenticado.
        horario_id: franja a eliminar.

    Raises:
        EntidadNoEncontrada: no existe o es de otro negocio.
    """
    bloquear_negocio(negocio.pk)
    _obtener_horario(negocio=negocio, horario_id=horario_id).delete()


@transaction.atomic
def eliminar_descanso(*, negocio: Negocio, descanso_id: int) -> None:
    """Elimina un descanso del negocio.

    Args:
        negocio: negocio del usuario autenticado.
        descanso_id: descanso a eliminar.

    Raises:
        EntidadNoEncontrada: no existe o es de otro negocio.
    """
    bloquear_negocio(negocio.pk)
    obtener_o_no_existe(
        Descanso.objects.select_for_update(),
        "descanso",
        pk=descanso_id,
        horario__negocio=negocio,
    ).delete()
