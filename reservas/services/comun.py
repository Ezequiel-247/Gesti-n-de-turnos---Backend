"""Pasos que repiten todos los servicios del dominio."""

from django.db.models import Model, QuerySet

from reservas.core.excepciones import EntidadNoEncontrada
from reservas.models import Negocio


def obtener_o_no_existe(consulta: QuerySet, nombre: str, **filtros) -> Model:
    """Devuelve el registro o lanza `EntidadNoEncontrada` (R-04).

    Args:
        consulta: QuerySet base; puede incluir `select_for_update`.
        nombre: nombre del recurso para el mensaje ("servicio", ...).
        **filtros: condiciones de búsqueda, incluido el negocio.

    Returns:
        El único registro que cumple los filtros.

    Raises:
        EntidadNoEncontrada: no existe o pertenece a otro negocio; el
            mensaje no distingue un caso del otro.
    """
    try:
        return consulta.get(**filtros)
    except consulta.model.DoesNotExist as exc:
        raise EntidadNoEncontrada(f"El {nombre} solicitado no existe.") from exc


def bloquear_negocio(negocio_id: int) -> Negocio:
    """Serializa las escrituras del negocio bloqueando su fila (RNF-06).

    Precondiciones:
        Hay una transacción abierta; el bloqueo dura hasta que termine.

    Args:
        negocio_id: negocio a bloquear.

    Returns:
        El negocio leído bajo bloqueo.
    """
    return Negocio.objects.select_for_update().get(pk=negocio_id)


def aplicar_cambios(instancia: Model, datos: dict) -> Model:
    """Copia los datos validados sobre la instancia, sin guardar.

    Args:
        instancia: modelo a modificar.
        datos: campos y valores ya validados por el formulario.

    Returns:
        La misma instancia, para encadenar con `validar_y_guardar`.
    """
    for campo, valor in datos.items():
        setattr(instancia, campo, valor)
    return instancia


def validar_y_guardar(instancia: Model) -> Model:
    """Valida campos y restricciones del modelo antes de guardar (M-04).

    Args:
        instancia: modelo con los cambios aplicados.

    Returns:
        La instancia guardada.

    Raises:
        ValidationError: un campo o una restricción del modelo falla.
    """
    instancia.full_clean()
    instancia.save()
    return instancia
