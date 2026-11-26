"""Middlewares de la API: límite de carga de comprobantes y panel con sesión."""

from collections.abc import Callable
from contextlib import suppress

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from .http import error_response

ObtenerRespuesta = Callable[[HttpRequest], HttpResponse]


def _leer_tamano(content_length: str) -> int | None:
    """Content-Length como entero no negativo, o None si es inválido."""
    tamano = -1
    with suppress(ValueError):
        tamano = int(content_length)
    return tamano if tamano >= 0 else None


def _es_error_no_json_de_api(
    request: HttpRequest, response: HttpResponse, status_code: int
) -> bool:
    """Errores de Django en HTML bajo /api/ que deben responderse en JSON."""
    return (
        request.path_info.startswith("/api/")
        and response.status_code == status_code
        and not response.get("Content-Type", "").startswith("application/json")
    )


def _es_carga_de_comprobante(request: HttpRequest) -> bool:
    """POST a la ruta pública de comprobantes."""
    ruta = request.path_info
    return (
        request.method == "POST"
        and ruta.startswith("/api/publico/turnos/")
        and ruta.endswith("/comprobante/")
    )


RESPUESTAS_POR_TAMANO = {
    "permitido": lambda: None,
    "invalido": lambda: error_response(
        "invalid_content_length", "El tamaño de la solicitud no es válido.", 400
    ),
    "excesivo": lambda: error_response(
        "file_too_large", "El comprobante supera el tamaño permitido.", 413
    ),
}


def _clasificar_tamano(content_length: str) -> str:
    """Clave de `RESPUESTAS_POR_TAMANO` según el tamaño declarado."""
    clase = "permitido"
    tamano = _leer_tamano(content_length)
    if tamano is None:
        clase = "invalido"
    elif tamano > settings.MAX_COMPROBANTE_REQUEST_BYTES:
        clase = "excesivo"
    return clase


def _rechazo_por_tamano(request: HttpRequest) -> HttpResponse | None:
    """API-12: respuesta de error si el cuerpo declarado es inválido o excesivo."""
    es_carga = _es_carga_de_comprobante(request)
    declarado = request.META.get("CONTENT_LENGTH", "") if es_carga else ""
    clase = _clasificar_tamano(declarado) if declarado else "permitido"
    return RESPUESTAS_POR_TAMANO[clase]()


RUTAS_PUBLICAS_DEL_PANEL = {"/api/panel/csrf/", "/api/panel/sesion/"}


def _falta_sesion_en_el_panel(request: HttpRequest) -> bool:
    """S-04: el panel se deniega por defecto, salvo sesión y CSRF."""
    ruta = request.path_info
    return (
        ruta.startswith("/api/panel/")
        and ruta not in RUTAS_PUBLICAS_DEL_PANEL
        and not request.user.is_authenticated
    )


def _metodo_no_permitido_en_json(response: HttpResponse) -> HttpResponse:
    """Convierte un 405 de Django en JSON y conserva el encabezado Allow."""
    json_response = error_response(
        "method_not_allowed",
        "El método HTTP no está permitido para este recurso.",
        405,
    )
    if response.has_header("Allow"):
        json_response["Allow"] = response["Allow"]
    return json_response


def _errores_de_api_en_json(
    request: HttpRequest, response: HttpResponse
) -> HttpResponse:
    """Los 404 y 405 que Django arma en HTML se devuelven en JSON bajo /api/."""
    respuesta = response
    if _es_error_no_json_de_api(request, response, 404):
        respuesta = error_response(
            "not_found", "No se encontró el recurso solicitado.", 404
        )
    elif _es_error_no_json_de_api(request, response, 405):
        respuesta = _metodo_no_permitido_en_json(response)
    return respuesta


class LimiteTamanoComprobanteMiddleware:
    """Rechaza comprobantes de más de 11 MiB antes de leer el cuerpo (API-12)."""

    def __init__(self, get_response: ObtenerRespuesta) -> None:
        """Guarda la siguiente capa de la cadena de middlewares."""
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Corta con 400/413 o continúa con la siguiente capa."""
        return _rechazo_por_tamano(request) or self.get_response(request)


class PanelLoginRequiredMiddleware:
    """Exige sesión en todo `/api/panel/` y responde errores de API en JSON."""

    def __init__(self, get_response: ObtenerRespuesta) -> None:
        """Guarda la siguiente capa de la cadena de middlewares."""
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Corta con 401 sin sesión; si no, convierte 404/405 HTML a JSON."""
        if _falta_sesion_en_el_panel(request):
            respuesta = error_response(
                "authentication_required", "Se requiere iniciar sesión.", 401
            )
        else:
            respuesta = _errores_de_api_en_json(request, self.get_response(request))
        return respuesta
