"""Pasos de las vistas de turnos que comparten la reserva pública y el panel."""

from django.core.exceptions import ValidationError
from django.urls import reverse

from reservas.core import reloj
from reservas.core.excepciones import (
    ClienteConTurnoSuperpuesto,
    EntidadNoEncontrada,
    FechaReservaFueraDeHorizonte,
    HorarioNoDisponible,
    IntervaloHorarioInvalido,
    LimiteFrecuenciaExcedido,
    ProfesionalNoDisponible,
    ServicioInactivo,
)
from reservas.core.http import rate_limit_response
from reservas.models import Cliente, Turno
from reservas.routes.api import Traduccion, con_codigo, con_mensaje
from reservas.services.limite_service import consumir_limites_configurados
from reservas.services.notificacion_service import enviar_confirmacion_turno
from reservas.services.turno_service import crear_turno

# Contrato de errores de la consulta y la reserva pública (CU-01).
TRADUCCION_DE_RESERVA_PUBLICA: Traduccion = (
    ((LimiteFrecuenciaExcedido,), rate_limit_response),
    (
        (EntidadNoEncontrada,),
        con_mensaje("not_found", "No se encontró el servicio solicitado.", 404),
    ),
    ((HorarioNoDisponible,), con_codigo("time_unavailable", 409)),
    ((ServicioInactivo,), con_codigo("service_inactive", 409)),
    ((ProfesionalNoDisponible,), con_codigo("professional_unavailable", 409)),
    ((ClienteConTurnoSuperpuesto,), con_codigo("client_overlap", 409)),
    ((FechaReservaFueraDeHorizonte,), con_codigo("date_out_of_range", 400)),
    ((IntervaloHorarioInvalido,), con_codigo("invalid_interval", 400)),
    ((ValidationError,), con_codigo("validation_error", 400)),
)


def enviar_confirmacion(request, turno) -> tuple[bool, str]:
    """Envía el mail de confirmación con los enlaces públicos del turno (CU-03).

    Args:
        request: solicitud actual; se usa para armar URLs absolutas.
        turno: turno recién creado o a reenviar.

    Returns:
        (si se envió el mail, URL absoluta del .ics).
    """

    def url_publica(nombre_ruta: str) -> str:
        """URL absoluta de una ruta pública del turno."""
        return request.build_absolute_uri(
            reverse(nombre_ruta, kwargs={"codigo": turno.codigo_cancelacion})
        )

    url_calendario = url_publica("reservas:turno_calendario")
    enviado = enviar_confirmacion_turno(
        turno_id=turno.pk,
        url_cancelacion=url_publica("reservas:cancelar_turno_publico"),
        url_calendario=url_calendario,
    )
    return enviado, url_calendario


def ip_del_cliente(request) -> str:
    """IP del cliente para los límites de frecuencia (S-13).

    Precondiciones:
        El proxy de confianza fija `REMOTE_ADDR`; no se usa
        `X-Forwarded-For`.

    Args:
        request: solicitud actual.

    Returns:
        La IP, o "unknown" si no está disponible.
    """
    return request.META.get("REMOTE_ADDR") or "unknown"


def crear_turno_desde_formulario(datos: dict, *, origen: str) -> "Turno":
    """Reserva pública o manual a partir de los datos ya validados.

    Args:
        datos: `cleaned_data` de `ReservaPublicaForm` o
            `ReservaManualForm`.
        origen: "publico" o "panel" (RN-15).

    Returns:
        El turno creado.

    Raises:
        ErrorDeDominio: los mismos errores que `crear_turno`.
        ValidationError: seña incompatible con el servicio.
    """
    return crear_turno(
        servicio_id=datos["servicio"].pk,
        cliente=Cliente(
            nombre=datos["nombre"],
            apellido=datos["apellido"],
            telefono=datos["telefono"],
            email=datos["email"],
            reservado_por=datos["reservado_por"],
        ),
        fecha=datos["fecha"],
        hora_inicio=datos["hora_inicio"],
        ahora=reloj.ahora(),
        origen=origen,
        abonar_sena=datos["abonar_sena"],
        monto_sena=datos["monto_sena"],
        profesional_id=datos["profesional"],
    )


def consumir_limite_de_correo(email: str) -> None:
    """Cuenta un correo al destinatario; sin email no hace nada (S-13).

    Args:
        email: destinatario; vacío en reservas manuales sin email.

    Raises:
        LimiteFrecuenciaExcedido: el destinatario superó su límite.
    """
    if email:
        consumir_limites_configurados(
            ahora=reloj.ahora(),
            restricciones=[("correo_email", "email", email.strip().casefold())],
        )
