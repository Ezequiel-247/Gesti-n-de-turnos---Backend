"""Infraestructura común de las vistas JSON.

Cada vista se escribe en línea recta y termina en un solo `return`: lo que
falla corta la vista lanzando una excepción, y `vista_api` la traduce a la
respuesta HTTP en un único lugar, según una tabla de traducción.
"""

from collections.abc import Callable
from typing import Any
from contextlib import suppress
from datetime import date
from functools import wraps

from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.utils import timezone

from reservas.core.excepciones import (
    ClienteConTurnoSuperpuesto,
    EntidadNoEncontrada,
    ErrorDeDominio,
    FechaReservaFueraDeHorizonte,
    HorarioNoDisponible,
    IntervaloHorarioInvalido,
    LimiteFrecuenciaExcedido,
    ProfesionalNoDisponible,
    ServicioInactivo,
    TransicionInvalida,
)
from reservas.core.http import (
    InvalidJson,
    error_response,
    rate_limit_response,
    read_json_object,
)

FabricaDeRespuesta = Callable[[Exception], HttpResponse]
Traduccion = tuple[tuple[tuple[type, ...], FabricaDeRespuesta], ...]


class RespuestaDeError(Exception):
    """Corta la vista con una respuesta de error ya armada."""

    def __init__(self, respuesta: HttpResponse) -> None:
        """Guarda la respuesta que devolverá `vista_api`."""
        super().__init__(respuesta.status_code)
        self.respuesta = respuesta


def mensaje_de(exc: Exception) -> str:
    """Texto de una excepción para el campo `message` de la respuesta.

    Args:
        exc: error de dominio o de validación.

    Returns:
        Los mensajes de un `ValidationError` unidos por "; ", o el
        texto de la excepción.
    """
    return "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)


def con_codigo(codigo: str, status: int) -> FabricaDeRespuesta:
    """Fábrica de respuestas de error que usan el mensaje de la excepción.

    Args:
        codigo: código del contrato (`conflict`, `validation_error`...).
        status: código HTTP.

    Returns:
        Función que recibe la excepción y arma la respuesta.
    """
    return lambda exc: error_response(codigo, mensaje_de(exc), status)


def con_mensaje(codigo: str, mensaje: str, status: int) -> FabricaDeRespuesta:
    """Fábrica de respuestas de error con un mensaje fijo.

    Se usa cuando el detalle de la excepción no debe llegar al cliente.

    Args:
        codigo: código del contrato.
        mensaje: texto fijo para la persona.
        status: código HTTP.

    Returns:
        Función que ignora la excepción y arma la respuesta.
    """
    return lambda exc: error_response(codigo, mensaje, status)


# Contrato de errores del panel (sección 6 del contrato frontend-backend).
TRADUCCION_DEL_PANEL: Traduccion = (
    ((LimiteFrecuenciaExcedido,), rate_limit_response),
    ((EntidadNoEncontrada,), con_codigo("not_found", 404)),
    ((ClienteConTurnoSuperpuesto,), con_codigo("client_overlap", 409)),
    (
        (
            HorarioNoDisponible,
            ProfesionalNoDisponible,
            ServicioInactivo,
            TransicionInvalida,
        ),
        con_codigo("conflict", 409),
    ),
    (
        (FechaReservaFueraDeHorizonte, IntervaloHorarioInvalido, ValidationError),
        con_codigo("validation_error", 400),
    ),
)


def traducir(traduccion: Traduccion, exc: Exception) -> HttpResponse:
    """Convierte una excepción en respuesta según la tabla de traducción.

    Args:
        traduccion: filas (tipos de excepción, fábrica de respuesta);
            gana la primera que corresponde.
        exc: excepción lanzada por la vista.

    Returns:
        La respuesta de error armada.

    Raises:
        Exception: la misma `exc` si la tabla no la contempla, para que
            Django la registre como error del servidor.
    """
    fabrica = next((f for tipos, f in traduccion if isinstance(exc, tipos)), None)
    if fabrica is None:
        raise exc
    return fabrica(exc)


def vista_api(
    traduccion: Traduccion = TRADUCCION_DEL_PANEL,
) -> Callable[[Callable[..., HttpResponse]], Callable[..., HttpResponse]]:
    """Decorador de vistas JSON: un único lugar traduce los errores (Q-16).

    La vista se escribe en línea recta: lo que falla lanza
    `RespuestaDeError` o un error de dominio, y este decorador lo
    convierte en la respuesta del contrato.

    Args:
        traduccion: tabla de errores del grupo de rutas; por defecto,
            la del panel.

    Returns:
        Decorador que envuelve la vista.
    """

    def decorar(vista) -> Callable[..., HttpResponse]:
        """Envuelve la vista conservando su nombre y documentación."""

        @wraps(vista)
        def envoltura(request, *args, **kwargs) -> HttpResponse:
            """Ejecuta la vista y traduce sus cortes y errores."""
            try:
                respuesta = vista(request, *args, **kwargs)
            except RespuestaDeError as corte:
                respuesta = corte.respuesta
            except (ErrorDeDominio, ValidationError) as exc:
                respuesta = traducir(traduccion, exc)
            return respuesta

        return envoltura

    return decorar


def cortar_si_falta(valor, codigo: str, mensaje: str, status: int = 400) -> Any:
    """Devuelve `valor`, o corta la vista con un error si es None.

    Args:
        valor: resultado de una lectura o validación.
        codigo: código del contrato para el error.
        mensaje: texto para la persona.
        status: código HTTP del error.

    Returns:
        El mismo `valor`, garantizado distinto de None.

    Raises:
        RespuestaDeError: `valor` es None.
    """
    if valor is None:
        raise RespuestaDeError(error_response(codigo, mensaje, status))
    return valor


def leer_payload(request) -> dict:
    """Cuerpo JSON de la solicitud como objeto.

    Args:
        request: solicitud con `Content-Type: application/json`.

    Returns:
        El objeto decodificado.

    Raises:
        RespuestaDeError: 400 `invalid_json`.
    """
    try:
        payload = read_json_object(request)
    except InvalidJson as exc:
        raise RespuestaDeError(error_response("invalid_json", str(exc), 400)) from exc
    return payload


def exigir_formulario_valido(
    form, mensaje: str = "Los datos enviados no son válidos."
) -> dict:
    """Valida el formulario o corta la vista con los errores por campo.

    Args:
        form: formulario con los datos recibidos.
        mensaje: texto general del error.

    Returns:
        `cleaned_data` del formulario.

    Raises:
        RespuestaDeError: 400 `validation_error` con `fields`.
    """
    if not form.is_valid():
        raise RespuestaDeError(
            error_response(
                "validation_error", mensaje, 400, fields=form.errors.get_json_data()
            )
        )
    return form.cleaned_data


def _valores_actuales(instancia, form_class) -> dict:
    """Valores guardados de los campos del formulario."""
    return {campo: getattr(instancia, campo) for campo in form_class._meta.fields}


def datos_del_formulario(
    request, form_class, *, instance=None, **opciones_del_formulario
) -> dict:
    """Valida el JSON con un ModelForm; con `instance`, completa lo no enviado.

    Args:
        request: solicitud con el cuerpo JSON.
        form_class: ModelForm con `Meta.fields`.
        instance: registro a editar; habilita la edición parcial.
        **opciones_del_formulario: argumentos extra del formulario, como
            `negocio` en los que limitan profesionales.

    Returns:
        Datos validados del formulario.

    Raises:
        RespuestaDeError: JSON inválido o datos inválidos.
    """
    payload = leer_payload(request)
    if instance is not None:
        payload = _valores_actuales(instance, form_class) | payload
    form = form_class(payload, instance=instance, **opciones_del_formulario)
    return exigir_formulario_valido(form)


def obtener_o_404(consulta, nombre: str, **filtros) -> Any:
    """Registro del negocio o 404, sin distinguir inexistente de ajeno (R-04).

    Args:
        consulta: QuerySet o manager del modelo.
        nombre: nombre del recurso para el mensaje.
        **filtros: condiciones, incluido el negocio autenticado.

    Returns:
        El primer registro que cumple los filtros.

    Raises:
        RespuestaDeError: 404 `not_found`.
    """
    return cortar_si_falta(
        consulta.filter(**filtros).first(),
        "not_found",
        f"El {nombre} solicitado no existe.",
        404,
    )


def leer_entero(valor: str | None) -> int | None:
    """Entero de un parámetro de consulta, o None si falta o es inválido.

    Args:
        valor: texto recibido; puede faltar.

    Returns:
        El entero, o None.
    """
    entero = None
    with suppress(ValueError):
        entero = int(valor or "")
    return entero


def _es_invalido(texto: str | None, entero: int | None) -> bool:
    """Se envió un texto que no se pudo leer como entero."""
    return bool(texto) and entero is None


def leer_entero_opcional(request, nombre: str) -> int | None:
    """Parámetro entero opcional: None si falta; corta con 400 si es inválido.

    Args:
        request: solicitud con el parámetro en la URL.
        nombre: nombre del parámetro.

    Returns:
        El entero, o None si no se envió.

    Raises:
        RespuestaDeError: 400 `invalid_query` si no es un entero.
    """
    texto = request.GET.get(nombre)
    entero = leer_entero(texto)
    if _es_invalido(texto, entero):
        raise RespuestaDeError(
            error_response("invalid_query", f"Indicá un {nombre} válido.", 400)
        )
    return entero


def leer_fecha(valor: str | None) -> date | None:
    """Fecha `YYYY-MM-DD` de un parámetro de consulta.

    Args:
        valor: texto recibido; puede faltar.

    Returns:
        La fecha, o None si falta o es inválida.
    """
    fecha = None
    with suppress(ValueError):
        fecha = date.fromisoformat(valor or "")
    return fecha


def leer_fecha_o_hoy(valor: str | None) -> date | None:
    """Fecha del parámetro o, si no se envió, la de hoy (RNF-08).

    Args:
        valor: texto recibido; puede faltar.

    Returns:
        La fecha pedida, hoy si no se envió, o None si es inválida.
    """
    return leer_fecha(valor) if valor else timezone.localdate()
