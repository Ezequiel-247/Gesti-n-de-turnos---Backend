import re

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from reservas.core import reloj
from reservas.core.excepciones import (
    CancelacionPublicaFueraDePlazo,
    CancelacionPublicaNoConfigurada,
    EntidadNoEncontrada,
    LimiteFrecuenciaExcedido,
    TransicionInvalida,
)
from reservas.core.http import error_response, rate_limit_response
from reservas.routes.api import (
    RespuestaDeError,
    Traduccion,
    con_codigo,
    con_mensaje,
    exigir_formulario_valido,
    leer_payload,
    vista_api,
)
from reservas.routes.helpers import (
    TRADUCCION_DE_RESERVA_PUBLICA,
    crear_turno_desde_formulario,
    enviar_confirmacion,
    ip_del_cliente,
)
from reservas.models import Turno
from reservas.schemas.turno_schema import ReservaPublicaForm, serialize_turn
from reservas.selectors.turno_selector import obtener_turno_por_codigo
from reservas.services.limite_service import consumir_limites_configurados
from reservas.services.notificacion_service import (
    crear_enlace_whatsapp,
    generar_calendario_turno,
)
from reservas.services.turno_service import (
    adjuntar_comprobante_publico,
    cancelar_turno_publico,
)

turno_no_encontrado = con_mensaje(
    "not_found", "No se encontró el turno solicitado.", 404
)
CODIGOS_DE_CANCELACION_RECHAZADA = {
    CancelacionPublicaNoConfigurada: "cancellation_not_configured",
    CancelacionPublicaFueraDePlazo: "cancellation_expired",
}


def _cancelacion_rechazada(exc) -> JsonResponse:
    """RN-06: fuera de plazo o sin plazo configurado, se informa el contacto."""
    contacto = {"telefono": exc.negocio.telefono, "email": exc.negocio.email}
    return error_response(
        CODIGOS_DE_CANCELACION_RECHAZADA[type(exc)],
        str(exc),
        409,
        extra={"contacto": contacto},
    )


# Contrato de errores de las operaciones públicas sobre un turno (CU-02, CU-04).
TRADUCCION_DE_TURNO_PUBLICO: Traduccion = (
    ((LimiteFrecuenciaExcedido,), rate_limit_response),
    ((EntidadNoEncontrada,), turno_no_encontrado),
    (tuple(CODIGOS_DE_CANCELACION_RECHAZADA), _cancelacion_rechazada),
    ((TransicionInvalida,), con_codigo("conflict", 409)),
    ((ValidationError,), con_codigo("validation_error", 400)),
)


def _turno_por_codigo(codigo: str) -> "Turno":
    """R-03: el turno público se identifica solo por su código no secuencial."""
    turno = obtener_turno_por_codigo(codigo)
    if turno is None:
        raise RespuestaDeError(turno_no_encontrado(None))
    return turno


def _turno_publico(turno) -> dict:
    """Datos no sensibles: sin contacto del cliente ni código (ADR 0003)."""
    return serialize_turn(turno, include_client=False)


# ---------- lectura por código ----------


@never_cache
@require_GET
@vista_api(TRADUCCION_DE_TURNO_PUBLICO)
def calendario_turno_publico(request, codigo: str) -> HttpResponse:
    """`GET /api/publico/turnos/{codigo}/calendario/`: descarga el .ics (RF-08).

    Args:
        request: solicitud pública; no se usa.
        codigo: código público del turno (dato privado).

    Returns:
        200 con el archivo .ics; 404 si el código no existe.
    """
    del request
    turno = _turno_por_codigo(codigo)
    respuesta = HttpResponse(
        generar_calendario_turno(turno), content_type="text/calendar; charset=utf-8"
    )
    nombre = f"turno_{turno.fecha.isoformat()}.ics"
    respuesta["Content-Disposition"] = f'attachment; filename="{nombre}"'
    return respuesta


@never_cache
@require_GET
@vista_api(TRADUCCION_DE_TURNO_PUBLICO)
def detalle_turno_publico(request, codigo: str) -> JsonResponse:
    """`GET /api/publico/turnos/{codigo}/`: datos no sensibles del turno.

    Args:
        request: solicitud pública; no se usa.
        codigo: código público del turno.

    Returns:
        200 con `turno`, sin datos del cliente; 404 si no existe.
    """
    del request
    return JsonResponse({"turno": _turno_publico(_turno_por_codigo(codigo))})


# ---------- comprobante (CU-02) ----------


def _archivo_adjunto(request) -> "UploadedFile":
    """Archivo del campo `comprobante`, o corta con 400."""
    archivo = request.FILES.get("comprobante")
    if archivo is None:
        raise RespuestaDeError(
            error_response(
                "validation_error", "Adjuntá un archivo en el campo comprobante.", 400
            )
        )
    return archivo


@never_cache
@require_POST
@vista_api(TRADUCCION_DE_TURNO_PUBLICO)
def adjuntar_comprobante_publico_api(request, codigo: str) -> JsonResponse:
    """`POST /api/publico/turnos/{codigo}/comprobante/`: adjunta la seña (RF-05).

    Args:
        request: multipart con el campo `comprobante`.
        codigo: código público del turno.

    Returns:
        200 con el turno y el comprobante `recibido`; 400 o 413 con
        archivo inválido; 404; 409 si no admite comprobante; 429.
    """
    archivo = _archivo_adjunto(request)
    ahora = reloj.ahora()
    consumir_limites_configurados(
        ahora=ahora,
        restricciones=[
            ("comprobante_ip", "ip", ip_del_cliente(request)),
            ("comprobante_turno", "turno", codigo),
        ],
    )
    turno = adjuntar_comprobante_publico(codigo=codigo, archivo=archivo, ahora=ahora)
    return JsonResponse(
        {
            "detail": "El comprobante quedó pendiente de revisión.",
            "turno": _turno_publico(turno),
        }
    )


# ---------- reserva pública (CU-01) ----------


def _restricciones_de_reserva(request, datos: dict) -> list:
    """S-13: reservas por IP y por teléfono, y correos por destinatario."""
    return [
        ("reserva_ip", "ip", ip_del_cliente(request)),
        ("reserva_telefono", "telefono", re.sub(r"\D", "", datos["telefono"])),
        ("correo_email", "email", datos["email"].strip().casefold()),
    ]


def _reserva_creada(request, turno) -> JsonResponse:
    """CU-03: confirma por mail y entrega código, calendario y WhatsApp."""
    _, url_calendario = enviar_confirmacion(request, turno)
    turno.refresh_from_db()
    whatsapp = crear_enlace_whatsapp(negocio=turno.servicio.negocio, turno=turno)
    return JsonResponse(
        {
            "turno": _turno_publico(turno),
            "codigo_cancelacion": turno.codigo_cancelacion,
            "calendario_url": url_calendario,
            "whatsapp_url": whatsapp,
        },
        status=201,
    )


@require_POST
@vista_api(TRADUCCION_DE_RESERVA_PUBLICA)
def crear_reserva_publica(request) -> JsonResponse:
    """`POST /api/publico/reservas/`: reserva sin cuenta (RF-03, RF-04, CU-01).

    Args:
        request: JSON con servicio, fecha, hora y datos del cliente.

    Returns:
        201 con el turno, `codigo_cancelacion`, `calendario_url` y
        `whatsapp_url`; 400 con datos inválidos; 409
        `time_unavailable` si el horario se ocupó (CU-01 8a); 429.
    """
    datos = exigir_formulario_valido(
        ReservaPublicaForm(leer_payload(request)),
        "Los datos de la reserva no son válidos.",
    )
    consumir_limites_configurados(
        ahora=reloj.ahora(), restricciones=_restricciones_de_reserva(request, datos)
    )
    turno = crear_turno_desde_formulario(datos, origen="publico")
    return _reserva_creada(request, turno)


# ---------- cancelación por enlace (CU-04) ----------


@never_cache
@require_POST
@vista_api(TRADUCCION_DE_TURNO_PUBLICO)
def cancelar_turno_publico_api(request, codigo: str) -> JsonResponse:
    """`POST /api/publico/turnos/{codigo}/cancelacion/`: cancela (RF-09, CU-04).

    Args:
        request: JSON objeto, normalmente `{}`.
        codigo: código público del turno.

    Returns:
        200 con el turno Cancelado; 409 con `contacto` fuera de plazo
        o sin plazo configurado (RN-06); 404 si no existe.
    """
    leer_payload(request)
    turno = cancelar_turno_publico(codigo=codigo, ahora=reloj.ahora())
    return JsonResponse(
        {"detail": "El turno fue cancelado.", "turno": _turno_publico(turno)}
    )
