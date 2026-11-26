import hashlib
import logging
import re
from datetime import datetime
from smtplib import SMTPException
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.utils import timezone
from icalendar import Calendar, Event

from reservas.core import reloj
from reservas.core.disponibilidad import ZONA_HORARIA_NEGOCIO
from reservas.models import Negocio, Turno
from reservas.core.validadores import normalizar_telefono_internacional

logger = logging.getLogger(__name__)


def generar_calendario_turno(turno: Turno) -> bytes:
    """Evento de calendario del turno para el celular (RF-08).

    Args:
        turno: turno con servicio y negocio precargados.

    Returns:
        Contenido .ics; el UID deriva de un hash del código, no del
        código en claro.
    """
    calendario = Calendar()
    calendario.add("prodid", "-//Sistema de Gestion de Reservas//ES")
    calendario.add("version", "2.0")

    inicio = timezone.make_aware(
        datetime.combine(turno.fecha, turno.hora_inicio),
        ZONA_HORARIA_NEGOCIO,
    )
    fin = timezone.make_aware(
        datetime.combine(turno.fecha, turno.hora_fin),
        ZONA_HORARIA_NEGOCIO,
    )
    identificador = hashlib.sha256(turno.codigo_cancelacion.encode()).hexdigest()
    evento = Event()
    evento.add("uid", f"{identificador}@reservas")
    evento.add("dtstamp", reloj.ahora())
    evento.add("dtstart", inicio)
    evento.add("dtend", fin)
    evento.add("summary", f"{turno.servicio.nombre} - {turno.servicio.negocio.nombre}")
    evento.add(
        "description",
        f"Turno para {turno.fecha.isoformat()} a las {turno.hora_inicio:%H:%M}.",
    )
    calendario.add_component(evento)
    return calendario.to_ical()


def _digitos_para_whatsapp(negocio: Negocio) -> str:
    """Dígitos del teléfono internacional, o "" si falta o es inválido."""
    try:
        telefono = normalizar_telefono_internacional(negocio.telefono)
    except ValidationError:
        logger.warning(
            "No se generó el enlace de WhatsApp del negocio %s: teléfono internacional inválido.",
            negocio.pk,
        )
        telefono = ""
    return re.sub(r"\D", "", telefono)


def _enlace_wa_me(digitos: str, turno: Turno) -> str:
    """Link wa.me con el mensaje del turno ya armado."""
    mensaje = (
        f"Hola, tengo un turno para {turno.servicio.nombre} "
        f"el {turno.fecha:%d/%m/%Y} a las {turno.hora_inicio:%H:%M}."
    )
    return f"https://wa.me/{digitos}?{urlencode({'text': mensaje})}"


def crear_enlace_whatsapp(*, negocio: Negocio, turno: Turno) -> str | None:
    """Link de WhatsApp al negocio con el mensaje armado (RF-07).

    Args:
        negocio: negocio del turno.
        turno: turno a mencionar en el mensaje.

    Returns:
        URL `wa.me`, o None si el negocio no tiene un teléfono
        internacional válido.
    """
    digitos = _digitos_para_whatsapp(negocio)
    return _enlace_wa_me(digitos, turno) if digitos else None


def _armar_confirmacion(
    turno: Turno, *, url_cancelacion: str, url_calendario: str
) -> EmailMessage:
    """CU-03: resumen del turno con el .ics adjunto."""
    mensaje = EmailMessage(
        subject=f"Confirmación de turno - {turno.servicio.negocio.nombre}",
        body=(
            f"Hola {turno.cliente.nombre},\n\n"
            f"Tu turno para {turno.servicio.nombre} es el "
            f"{turno.fecha:%d/%m/%Y} a las {turno.hora_inicio:%H:%M}.\n"
            f"Estado: {turno.get_estado_display()}.\n\n"
            f"Calendario: {url_calendario}\n"
            f"Cancelación: {url_cancelacion}\n"
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[turno.cliente.email],
    )
    mensaje.attach(
        "turno.ics",
        generar_calendario_turno(turno),
        "text/calendar; charset=utf-8; method=PUBLISH",
    )
    return mensaje


def _intentar_envio(mensaje: EmailMessage, turno_id: int) -> bool:
    """Un fallo del correo no revierte la reserva (CU-03 1a); solo se registra."""
    try:
        enviado = mensaje.send(fail_silently=False) == 1
    except (OSError, SMTPException) as exc:
        logger.warning(
            "No se pudo enviar la confirmación del turno %s (%s).",
            turno_id,
            type(exc).__name__,
        )
        enviado = False
    return enviado


def enviar_confirmacion_turno(
    *,
    turno_id: int,
    url_cancelacion: str,
    url_calendario: str,
) -> bool:
    """Envía el mail de confirmación con el .ics adjunto (RF-06, CU-03).

    Precondiciones:
        El turno ya está persistido; un fallo no debe revertirlo.

    Args:
        turno_id: turno a notificar.
        url_cancelacion: enlace público para cancelar.
        url_calendario: enlace público al .ics.

    Returns:
        True si el mail se envió; False sin email o ante un fallo.

    Postcondición:
        Con email, `turno.notificado` refleja el resultado.
    """
    turno = Turno.objects.select_related("cliente", "servicio__negocio").get(
        pk=turno_id
    )
    urls = {"url_cancelacion": url_cancelacion, "url_calendario": url_calendario}
    return _enviar_y_registrar(turno, **urls) if turno.cliente.email else False


def _enviar_y_registrar(turno: Turno, **urls) -> bool:
    """Envía y deja registrado en el turno si se pudo notificar (CU-03)."""
    enviado = _intentar_envio(_armar_confirmacion(turno, **urls), turno.pk)
    turno.notificado = enviado
    turno.save(update_fields=["notificado"])
    if enviado:
        logger.info("Se envió la confirmación del turno %s.", turno.pk)
    return enviado
