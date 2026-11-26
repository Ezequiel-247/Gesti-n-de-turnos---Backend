"""Formato común de las respuestas JSON de la API (ADR 0003)."""

import json

from django.core.exceptions import ValidationError
from django.http import HttpRequest, JsonResponse

from .excepciones import LimiteFrecuenciaExcedido


class InvalidJson(ValidationError):
    """El cuerpo de la solicitud no es un objeto JSON válido."""


def error_response(
    code: str,
    message: str,
    status: int,
    *,
    fields: dict | None = None,
    extra: dict | None = None,
) -> JsonResponse:
    """Arma la respuesta de error `{"error": {"code", "message", "fields"}}`.

    Args:
        code: código estable que interpreta el frontend (p. ej. `not_found`).
        message: texto para la persona, sin datos internos (V-04).
        status: código HTTP.
        fields: errores por campo; se omite si está vacío.
        extra: claves adicionales en la raíz, como `contacto`.

    Returns:
        La respuesta JSON con el estado indicado.
    """
    error = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    response = {"error": error}
    if extra:
        response.update(extra)
    return JsonResponse(response, status=status)


def rate_limit_response(exc: LimiteFrecuenciaExcedido) -> JsonResponse:
    """Respuesta 429 con `Retry-After` para un límite superado (S-13).

    Args:
        exc: el límite superado, con los segundos de espera.

    Returns:
        Respuesta `rate_limited` con el encabezado `Retry-After`.
    """
    respuesta = error_response("rate_limited", str(exc), 429)
    respuesta["Retry-After"] = str(exc.segundos_para_reintentar)
    return respuesta


def read_json_object(request: HttpRequest) -> dict:
    """Lee el cuerpo de la solicitud como objeto JSON.

    Args:
        request: solicitud con `Content-Type: application/json`.

    Returns:
        El objeto JSON decodificado.

    Raises:
        InvalidJson: otro Content-Type, JSON mal formado o un valor que no
            es un objeto.
    """
    if request.content_type != "application/json":
        raise InvalidJson("El Content-Type debe ser application/json.")
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InvalidJson("El cuerpo de la solicitud no contiene JSON válido.") from exc
    if not isinstance(payload, dict):
        raise InvalidJson("El cuerpo JSON debe ser un objeto.")
    return payload


def csrf_failure(request: HttpRequest, reason: str = "") -> JsonResponse:
    """Vista de Django para fallas de CSRF, en el formato de la API (S-03).

    Args:
        request: solicitud rechazada; no se usa.
        reason: motivo interno de Django; no se expone.

    Returns:
        Respuesta 403 `csrf_failed`.
    """
    del request, reason
    return error_response(
        "csrf_failed", "La solicitud no pasó la validación CSRF.", 403
    )
