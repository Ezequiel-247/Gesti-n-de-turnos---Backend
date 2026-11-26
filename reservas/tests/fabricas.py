"""Datos de prueba compartidos (T-10): un solo lugar para crear el escenario.

Los valores por defecto describen el escenario base de las pruebas: un
negocio "Estudio" que atiende el lunes 19/10/2026 de 9 a 12, con un servicio
"Consulta" de 30 minutos y $1000, y el reloj fijado a las 6:00 de ese día.
"""

from datetime import date, datetime, time
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model

from reservas.models import (
    Cliente,
    HorarioAtencion,
    ModalidadSena,
    Negocio,
    Profesional,
    Servicio,
    Turno,
    Usuario,
)
from reservas.services.turno_service import crear_turno

ZONA_HORARIA = ZoneInfo("America/Argentina/Buenos_Aires")
FECHA = date(2026, 10, 19)
AHORA = datetime(2026, 10, 19, 6, tzinfo=ZONA_HORARIA)
CLAVE = "UnaClaveSegura-123"


def fijar_reloj(ahora: datetime = AHORA):
    """Fija el reloj único del sistema (B-11) mientras dure el `with`."""
    return patch("reservas.core.reloj.ahora", return_value=ahora)


def crear_negocio(nombre: str = "Estudio", **campos) -> Negocio:
    """Negocio con los campos indicados; el resto, por defecto del modelo."""
    return Negocio.objects.create(nombre=nombre, **campos)


def crear_usuario(
    negocio: Negocio, *, email: str = "duena@example.com", nombre: str = "Dueña"
) -> Usuario:
    """Cuenta del panel del negocio, con la contraseña `CLAVE`."""
    return get_user_model().objects.create_user(
        email=email, password=CLAVE, nombre=nombre, negocio=negocio
    )


def crear_servicio(
    negocio: Negocio,
    *,
    nombre: str = "Consulta",
    duracion: int = 30,
    precio: str = "1000.00",
    **campos,
) -> Servicio:
    """Servicio sin seña, salvo que `campos` indique otra modalidad."""
    return Servicio.objects.create(
        negocio=negocio,
        nombre=nombre,
        duracion_servicio=duracion,
        precio=Decimal(precio),
        **campos,
    )


def crear_servicio_con_sena(
    negocio: Negocio, *, sena: str = "100.00", **campos
) -> Servicio:
    """Servicio con seña obligatoria (RN-07) de `sena` pesos."""
    datos = {"nombre": "Servicio con seña"} | campos
    return crear_servicio(
        negocio,
        modalidad_sena=ModalidadSena.OBLIGATORIA,
        monto_sena=Decimal(sena),
        **datos,
    )


def profesional_principal(negocio: Negocio) -> Profesional:
    """Profesional "principal" del negocio, creado la primera vez (RN-18)."""
    profesional, _ = Profesional.objects.get_or_create(
        negocio=negocio, nombre="Profesional principal"
    )
    return profesional


def crear_horario(
    negocio: Negocio,
    *,
    profesional: Profesional | None = None,
    dia: int = FECHA.isoweekday(),
    inicio: time = time(9),
    fin: time = time(12),
) -> HorarioAtencion:
    """Franja de atención; por defecto, del profesional principal el día de
    `FECHA` de 9 a 12."""
    return HorarioAtencion.objects.create(
        negocio=negocio,
        profesional=profesional or profesional_principal(negocio),
        dia_semana=dia,
        hora_inicio=inicio,
        hora_fin=fin,
    )


def nuevo_cliente(**campos) -> Cliente:
    """Cliente "Ana Pérez" sin guardar, como lo recibe `crear_turno`."""
    datos = {"nombre": "Ana", "apellido": "Pérez", "telefono": "1112345678"}
    return Cliente(**(datos | campos))


def crear_cliente(**campos) -> Cliente:
    """Cliente "Ana Pérez" guardado."""
    cliente = nuevo_cliente(**campos)
    cliente.save()
    return cliente


def reservar(
    servicio: Servicio,
    *,
    hora_inicio: time = time(9),
    fecha: date = FECHA,
    ahora: datetime = AHORA,
    cliente: Cliente | None = None,
    **opciones,
) -> Turno:
    """Reserva por el servicio de dominio, como lo haría la API (RN-02)."""
    return crear_turno(
        servicio_id=servicio.pk,
        cliente=cliente or nuevo_cliente(),
        fecha=fecha,
        hora_inicio=hora_inicio,
        ahora=ahora,
        **opciones,
    )


def crear_turno_directo(
    servicio: Servicio,
    cliente: Cliente,
    *,
    inicio: time = time(10),
    fin: time = time(10, 30),
    fecha: date = FECHA,
    **campos,
) -> Turno:
    """Turno insertado sin pasar por el dominio, para probar la base de datos.

    Sin `profesional` en `campos`, el turno es del profesional principal."""
    datos = {
        "precio_cobrado": servicio.precio,
        "profesional": profesional_principal(servicio.negocio),
    } | campos
    return Turno.objects.create(
        cliente=cliente,
        servicio=servicio,
        fecha=fecha,
        hora_inicio=inicio,
        hora_fin=fin,
        **datos,
    )
