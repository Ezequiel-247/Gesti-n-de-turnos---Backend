import logging
from collections.abc import Callable
from mimetypes import guess_type
from typing import NoReturn

from django.core.files import File
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_http_methods

from reservas.core import reloj
from reservas.core.http import error_response
from reservas.models import EstadoTurno, Turno
from reservas.routes.api import (
    RespuestaDeError,
    cortar_si_falta,
    exigir_formulario_valido,
    leer_fecha,
    leer_entero_opcional,
    leer_fecha_o_hoy,
    leer_payload,
    vista_api,
)
from reservas.routes.helpers import (
    consumir_limite_de_correo,
    crear_turno_desde_formulario,
    enviar_confirmacion,
)
from reservas.schemas.turno_schema import (
    ReservaManualForm,
    ReprogramarTurnoForm,
    serialize_turn,
)
from reservas.selectors.turno_selector import (
    obtener_turno_del_negocio,
    obtener_turnos_del_negocio,
)
from reservas.services.disponibilidad_service import obtener_horarios_disponibles
from reservas.services.notificacion_service import crear_enlace_whatsapp
from reservas.services.turno_service import (
    cancelar_turno,
    exigir_modificable,
    marcar_atendido,
    reprogramar_turno,
    rechazar_comprobante,
    validar_sena,
)

logger = logging.getLogger(__name__)
FECHA_INVALIDA = "Indicá una fecha válida en formato YYYY-MM-DD."


def _cortar(codigo: str, mensaje: str, status: int = 400) -> NoReturn:
    """Corta la vista con una respuesta de error."""
    raise RespuestaDeError(error_response(codigo, mensaje, status))


# ---------- lecturas y respuestas comunes ----------


def _turno_o_404(request, turno_id: int) -> "Turno":
    """El turno del negocio o 404, sin distinguir inexistente de ajeno (R-04)."""
    return cortar_si_falta(
        obtener_turno_del_negocio(negocio=request.user.negocio, turno_id=turno_id),
        "not_found",
        "El turno solicitado no existe.",
        404,
    )


def _respuesta_turno(request, turno, *, status: int = 200, **extra) -> JsonResponse:
    """Relee el turno para devolver su estado actual, con datos del cliente."""
    actual = _turno_o_404(request, turno.pk)
    cuerpo = {"turno": serialize_turn(actual, include_client=True)} | extra
    return JsonResponse(cuerpo, status=status)


# ---------- agenda y listado (RF-16) ----------


@require_http_methods(["GET"])
@vista_api()
def agenda_panel(request) -> JsonResponse:
    """`GET /api/panel/agenda/`: turnos de un día (RF-16, CU-06).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel. Parámetro opcional `fecha`; sin ella, hoy.

    Returns:
        200 con `fecha` y `turnos` con datos del cliente; 400 si la
        fecha es inválida.
    """
    fecha = cortar_si_falta(
        leer_fecha_o_hoy(request.GET.get("fecha")), "invalid_query", FECHA_INVALIDA
    )
    turnos = obtener_turnos_del_negocio(
        negocio=request.user.negocio,
        fecha=fecha,
        profesional_id=leer_entero_opcional(request, "profesional"),
    )
    return JsonResponse(
        {
            "fecha": fecha.isoformat(),
            "turnos": [serialize_turn(turno, include_client=True) for turno in turnos],
        }
    )


def _filtro_por_dia(valor: str) -> dict:
    """Filtro de una fecha puntual, o corta con 400."""
    fecha = cortar_si_falta(
        leer_fecha(valor), "invalid_query", "Indicá una fecha válida."
    )
    return {"fecha": fecha}


def _mensaje_de_rango_invalido(textos: tuple, fechas: tuple) -> str | None:
    """Motivo por el que el rango no sirve, o None si es válido."""
    mensaje = None
    if not all(textos):
        mensaje = "Indicá fecha o ambos límites desde y hasta."
    elif None in fechas:
        mensaje = "Indicá fechas válidas."
    elif fechas[1] < fechas[0]:
        mensaje = "hasta no puede ser anterior a desde."
    return mensaje


def _filtro_por_rango(desde: str | None, hasta: str | None) -> dict:
    """Filtro desde/hasta válido, o corta con 400."""
    fechas = (leer_fecha(desde), leer_fecha(hasta))
    mensaje = _mensaje_de_rango_invalido((desde, hasta), fechas)
    if mensaje:
        _cortar("invalid_query", mensaje)
    return {"desde": fechas[0], "hasta": fechas[1]}


def _leer_filtro_de_fechas(query) -> dict:
    """Filtro por fecha puntual o por rango desde/hasta."""
    valor = query.get("fecha")
    return (
        _filtro_por_dia(valor)
        if valor
        else _filtro_por_rango(query.get("desde"), query.get("hasta"))
    )


def _es_estado_invalido(estado: str | None) -> bool:
    """Se pidió un estado que no existe."""
    return estado is not None and estado not in EstadoTurno.values


def _listar_turnos(request) -> JsonResponse:
    """Turnos por fecha o rango, filtrables por estado."""
    estado = request.GET.get("estado")
    if _es_estado_invalido(estado):
        _cortar("invalid_query", "Indicá un estado válido.")
    filtros = _leer_filtro_de_fechas(request.GET)
    turnos = obtener_turnos_del_negocio(
        negocio=request.user.negocio,
        estado=estado,
        profesional_id=leer_entero_opcional(request, "profesional"),
        **filtros,
    )
    return JsonResponse(
        {"turnos": [serialize_turn(item, include_client=True) for item in turnos]}
    )


# ---------- reserva manual (CU-06 paso 5, RN-10, RN-15) ----------


def _crear_reserva_manual(request) -> JsonResponse:
    """Reserva manual del panel (RN-10, RN-15)."""
    form = ReservaManualForm(leer_payload(request), negocio=request.user.negocio)
    datos = exigir_formulario_valido(form)
    consumir_limite_de_correo(datos["email"])
    turno = crear_turno_desde_formulario(datos, origen="panel")
    _, url_calendario = enviar_confirmacion(request, turno)
    whatsapp = crear_enlace_whatsapp(negocio=request.user.negocio, turno=turno)
    return _respuesta_turno(
        request,
        turno,
        status=201,
        calendario_url=url_calendario,
        whatsapp_url=whatsapp,
    )


@require_http_methods(["GET", "POST"])
@vista_api()
def turnos_panel(request) -> JsonResponse:
    """`GET|POST /api/panel/turnos/`: lista turnos o crea una reserva manual.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.

    Returns:
        GET: 200 con `turnos`; 400 con filtros inválidos. POST: 201
        con el turno, `calendario_url` y `whatsapp_url`; 409 si el
        horario no está libre; 400 con datos inválidos.
    """
    return {"GET": _listar_turnos, "POST": _crear_reserva_manual}[request.method](
        request
    )


# ---------- reprogramación (RF-18) ----------


@require_http_methods(["GET"])
@vista_api()
def disponibilidad_turno_panel(request, turno_id) -> JsonResponse:
    """`GET /api/panel/turnos/{id}/disponibilidad/`: horarios para reprogramar.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel. Parámetro `fecha`.
        turno_id: turno del negocio.

    Returns:
        200 con `horarios`, sin contar el propio turno ni aplicar el
        horizonte público (RN-15); 404, 409 si no es modificable,
        400 si la fecha es inválida.
    """
    turno = _turno_o_404(request, turno_id)
    exigir_modificable(turno, "reprogramar")
    fecha = cortar_si_falta(
        leer_fecha(request.GET.get("fecha")), "invalid_query", FECHA_INVALIDA
    )
    profesional_id = leer_entero_opcional(request, "profesional")
    horarios = obtener_horarios_disponibles(
        servicio_id=turno.servicio_id,
        fecha=fecha,
        ahora=reloj.ahora(),
        excluir_turno_id=turno.pk,
        origen="panel",
        profesional_id=profesional_id or turno.profesional_id,
    )
    horas = [hora.isoformat(timespec="minutes") for hora in horarios]
    return JsonResponse(
        {"turno_id": turno.pk, "fecha": fecha.isoformat(), "horarios": horas}
    )


# ---------- acciones sobre un turno (CU-06) ----------


def _accion_de_estado(cambiar_estado) -> Callable[..., JsonResponse]:
    """Acción que solo cambia el estado del turno y lo devuelve actualizado."""

    def ejecutar(request, turno, payload) -> JsonResponse:
        """Aplica el cambio de estado y devuelve el turno."""
        del payload
        return _respuesta_turno(request, cambiar_estado(turno.pk))

    return ejecutar


def _reenviar_confirmacion(request, turno, payload) -> JsonResponse:
    """Reenvía el mail de confirmación (CU-03 1a)."""
    del payload
    consumir_limite_de_correo(turno.cliente.email)
    enviado, _ = enviar_confirmacion(request, turno)
    return _respuesta_turno(request, turno, correo_enviado=enviado)


def _reprogramar(request, turno, payload) -> JsonResponse:
    """Mueve el turno a la fecha, hora y profesional pedidos (RF-18, RN-25)."""
    datos = exigir_formulario_valido(ReprogramarTurnoForm(payload))
    reprogramado = reprogramar_turno(
        turno_id=turno.pk,
        fecha=datos["fecha"],
        hora_inicio=datos["hora_inicio"],
        ahora=reloj.ahora(),
        origen="panel",
        profesional_id=datos["profesional"],
    )
    return _respuesta_turno(request, reprogramado)


ACCIONES = {
    "cancelar": _accion_de_estado(lambda turno_id: cancelar_turno(turno_id)),
    "validar_sena": _accion_de_estado(lambda turno_id: validar_sena(turno_id)),
    "rechazar_comprobante": _accion_de_estado(
        lambda turno_id: rechazar_comprobante(turno_id=turno_id)
    ),
    "marcar_atendido": _accion_de_estado(lambda turno_id: marcar_atendido(turno_id)),
    "reenviar_confirmacion": _reenviar_confirmacion,
    "reprogramar": _reprogramar,
}


def _ejecutar_accion(request, turno) -> JsonResponse:
    """Ejecuta la acción pedida en el cuerpo."""
    payload = leer_payload(request)
    accion = cortar_si_falta(
        ACCIONES.get(payload.get("accion")),
        "invalid_action",
        "La acción solicitada no es válida.",
    )
    return accion(request, turno, payload)


def _detalle(request, turno) -> JsonResponse:
    """Detalle del turno con datos del cliente."""
    return JsonResponse({"turno": serialize_turn(turno, include_client=True)})


@require_http_methods(["GET", "POST"])
@vista_api()
def turno_panel(request, turno_id) -> JsonResponse:
    """`GET|POST /api/panel/turnos/{id}/`: detalle o acción sobre un turno.

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel. POST con `accion` (ver `ACCIONES`).
        turno_id: turno del negocio.

    Returns:
        200 con el turno actualizado (y `correo_enviado` al
        reenviar); 400 con acción inválida; 404; 409 si el estado
        no admite la acción.
    """
    turno = _turno_o_404(request, turno_id)
    return {"GET": _detalle, "POST": _ejecutar_accion}[request.method](request, turno)


# ---------- comprobante (RF-21) ----------


def _abrir_comprobante(turno) -> File:
    """Abre el archivo privado; si ya no está en el almacenamiento, corta con 404."""
    if not turno.comprobante:
        _cortar("not_found", "El comprobante solicitado no existe.", 404)
    try:
        archivo = turno.comprobante.open("rb")
    except FileNotFoundError as exc:
        logger.warning("No se encuentra el comprobante del turno %s.", turno.pk)
        raise RespuestaDeError(
            error_response("not_found", "El comprobante ya no está disponible.", 404)
        ) from exc
    return archivo


@require_http_methods(["GET"])
@vista_api()
def comprobante_turno_panel(request, turno_id) -> FileResponse:
    """`GET /api/panel/turnos/{id}/comprobante/`: descarga privada (A-01).

    Precondiciones:
        Sesión del panel (S-04); las escrituras requieren CSRF.

    Args:
        request: solicitud del panel.
        turno_id: turno del negocio.

    Returns:
        200 con el archivo; 404 si el turno, el comprobante o el
        archivo no existen.
    """
    turno = _turno_o_404(request, turno_id)
    nombre = turno.comprobante.name
    return FileResponse(
        _abrir_comprobante(turno),
        content_type=guess_type(nombre)[0] or "application/octet-stream",
        as_attachment=True,
        filename=nombre.rsplit("/", 1)[-1],
    )
