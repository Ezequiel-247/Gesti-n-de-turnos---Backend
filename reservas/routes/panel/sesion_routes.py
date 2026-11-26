from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods

from reservas.core import reloj
from reservas.core.http import error_response
from reservas.routes.api import (
    RespuestaDeError,
    cortar_si_falta,
    leer_payload,
    vista_api,
)
from reservas.routes.helpers import ip_del_cliente
from reservas.services.limite_service import (
    consumir_limites_configurados,
    eliminar_limites_configurados,
)

CAMPO_OBLIGATORIO = [{"message": "Este campo es obligatorio.", "code": "required"}]


@ensure_csrf_cookie
@require_http_methods(["GET"])
def csrf_token(request) -> JsonResponse:
    """`GET /api/panel/csrf/`: entrega la cookie CSRF (S-03).

    Args:
        request: solicitud; no requiere sesión.

    Returns:
        200 y la cookie `csrftoken` para enviar en `X-CSRFToken`.
    """
    del request
    return JsonResponse({"detail": "Cookie CSRF configurada."})


def _datos_del_usuario(usuario) -> dict:
    """Datos públicos de la cuenta, sin credenciales."""
    return {
        "usuario": {"id": usuario.pk, "email": usuario.email, "nombre": usuario.nombre}
    }


def _exigir_sesion(request) -> None:
    """Corta con 401 si no hay sesión."""
    if not request.user.is_authenticated:
        raise RespuestaDeError(
            error_response(
                "authentication_required", "Se requiere iniciar sesión.", 401
            )
        )


def _consultar_sesion(request) -> JsonResponse:
    """Usuario de la sesión actual."""
    _exigir_sesion(request)
    return JsonResponse(_datos_del_usuario(request.user))


def _cerrar_sesion(request) -> JsonResponse:
    """Cierra la sesión actual."""
    _exigir_sesion(request)
    logout(request)
    return JsonResponse({"detail": "Sesión cerrada."})


def _son_credenciales_de_texto(email, password) -> bool:
    """Email y contraseña llegaron como texto."""
    return isinstance(email, str) and isinstance(password, str)


def _leer_credenciales(request) -> tuple[str, str]:
    """Email y contraseña del cuerpo, o corta con 400."""
    payload = leer_payload(request)
    email, password = payload.get("email"), payload.get("password")
    if not _son_credenciales_de_texto(email, password):
        raise RespuestaDeError(
            error_response(
                "validation_error",
                "Indicá email y contraseña.",
                400,
                fields={"email": CAMPO_OBLIGATORIO, "password": CAMPO_OBLIGATORIO},
            )
        )
    return email, password


def _restricciones_de_login(request, email: str) -> list:
    """S-05 y S-13: intentos limitados por IP y por email."""
    return [
        ("login", "ip", ip_del_cliente(request)),
        ("login", "email", email.strip().casefold()),
    ]


def _iniciar_sesion(request) -> JsonResponse:
    """RF-10: no indica qué dato falló; un acierto reinicia los contadores."""
    email, password = _leer_credenciales(request)
    restricciones = _restricciones_de_login(request, email)
    consumir_limites_configurados(ahora=reloj.ahora(), restricciones=restricciones)
    usuario = cortar_si_falta(
        authenticate(request, email=email, password=password),
        "invalid_credentials",
        "Email o contraseña incorrectos.",
        401,
    )
    eliminar_limites_configurados(restricciones=restricciones)
    login(request, usuario)
    return JsonResponse(_datos_del_usuario(usuario))


OPERACIONES_DE_SESION = {
    "GET": _consultar_sesion,
    "DELETE": _cerrar_sesion,
    "POST": _iniciar_sesion,
}


@require_http_methods(["GET", "POST", "DELETE"])
@vista_api()
def sesion(request) -> JsonResponse:
    """`GET|POST|DELETE /api/panel/sesion/`: consulta, inicia o cierra sesión.

    Args:
        request: solicitud; POST no requiere sesión previa.

    Returns:
        200 con `usuario` o el detalle; 401 sin sesión o con
        credenciales incorrectas; 429 si se superó el límite (S-05).
    """
    return OPERACIONES_DE_SESION[request.method](request)
