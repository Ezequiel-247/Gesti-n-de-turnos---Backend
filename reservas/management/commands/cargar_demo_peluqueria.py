from datetime import date, datetime, time, timedelta
from decimal import Decimal
from functools import reduce
from itertools import product
from operator import or_
from secrets import token_urlsafe

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from reservas.core import reloj
from reservas.core.disponibilidad import ZONA_HORARIA_NEGOCIO
from reservas.models import (
    Cliente,
    Descanso,
    DiaBloqueado,
    EstadoComprobante,
    EstadoTurno,
    HorarioAtencion,
    ModalidadSena,
    Negocio,
    Profesional,
    Servicio,
    Turno,
    Usuario,
)

NOMBRE_NEGOCIO = "Peluquería Demo"
EMAIL_CUENTA_DEMO = "admin@peluqueria-demo.example.test"
DIAS_ATENCION = (1, 2, 3, 4, 5, 6)  # lunes a sábado

DATOS_NEGOCIO = {
    "rubro": "Peluquería",
    "telefono": "+5491112345678",
    "direccion": "Av. de Mayo 1234, Buenos Aires",
    "email": "hola@peluqueria-demo.example.test",
    "alias": "PELU.DEMO",
    "plazo_cancelacion_horas": 24,
}


def _servicio(nombre, duracion, precio, modalidad, sena="0.00") -> dict:
    """Definición de un servicio de la demo."""
    return {
        "nombre": nombre,
        "duracion_servicio": duracion,
        "precio": Decimal(precio),
        "modalidad_sena": modalidad,
        "monto_sena": Decimal(sena),
    }


SERVICIOS_DEMO = (
    _servicio("Corte clásico", 30, "12000.00", ModalidadSena.SIN_SENA),
    _servicio("Barba", 30, "8000.00", ModalidadSena.SIN_SENA),
    _servicio(
        "Coloración y brushing", 120, "42000.00", ModalidadSena.OPCIONAL, "10000.00"
    ),
    _servicio("Alisado", 180, "60000.00", ModalidadSena.OBLIGATORIA, "15000.00"),
)

# (inicio, fin, descanso o None) de cada franja de los días de atención.
# El local abre de 9 a 21; los almuerzos se escalonan para que siempre haya
# alguien atendiendo.
JORNADA_LUCIA = (time(9), time(21), (time(13), time(14)))
JORNADA_MARTIN = (time(9), time(21), (time(14), time(15)))

# RN-18, RN-19 y RN-21: cada profesional con sus servicios y su agenda.
PROFESIONALES_DEMO = (
    {
        "nombre": "Lucía",
        "servicios": ("Corte clásico", "Barba", "Coloración y brushing"),
        "franjas": (JORNADA_LUCIA,),
    },
    {
        "nombre": "Martín",
        "servicios": ("Corte clásico", "Barba", "Alisado"),
        "franjas": (JORNADA_MARTIN,),
    },
)


def _turno(
    email, nombre, apellido, telefono, servicio, profesional, hora, sena="0.00"
) -> dict:
    """Definición de un turno de ejemplo con su cliente y su profesional."""
    validada = Decimal(sena) > 0
    return {
        "cliente": {
            "email": email,
            "nombre": nombre,
            "apellido": apellido,
            "telefono": telefono,
        },
        "servicio": servicio,
        "profesional": profesional,
        "hora_inicio": hora,
        "sena_recibida": validada,
        "monto_sena": Decimal(sena),
        "estado_comprobante": EstadoComprobante.VALIDADO if validada else "",
    }


TURNOS_DEMO = (
    _turno(
        "lucia.demo@example.test",
        "Lucía",
        "Pérez",
        "+5491100000001",
        "Corte clásico",
        "Lucía",
        time(12, 30),
    ),
    _turno(
        "martin.demo@example.test",
        "Martín",
        "Gómez",
        "+5491100000002",
        "Coloración y brushing",
        "Lucía",
        time(9),
        "10000.00",
    ),
    _turno(
        "sofia.demo@example.test",
        "Sofía",
        "López",
        "+5491100000003",
        "Corte clásico",
        "Martín",
        time(19),
    ),
)


def _es_fecha_elegible(fecha: date, despues_de: date | None) -> bool:
    """Día de atención y posterior a `despues_de`."""
    es_posterior = despues_de is None or fecha > despues_de
    return fecha.isoweekday() in DIAS_ATENCION and es_posterior


def _proxima_fecha_de_atencion(
    desde: date,
    *,
    despues_de: date | None = None,
) -> date:
    """Primer día de atención desde `desde`."""
    fecha = desde
    while not _es_fecha_elegible(fecha, despues_de):
        fecha += timedelta(days=1)
    return fecha


def _cargar_servicios(negocio: Negocio) -> dict[str, Servicio]:
    """Crea o actualiza los servicios de la demo."""
    return {
        datos["nombre"]: Servicio.objects.update_or_create(
            negocio=negocio,
            nombre=datos["nombre"],
            defaults={**datos, "esta_activo": True},
        )[0]
        for datos in SERVICIOS_DEMO
    }


def _cargar_descanso(horario: HorarioAtencion, descanso) -> None:
    """Deja la franja solo con su descanso de la demo, si tiene."""
    horario.descansos.all().delete()
    if descanso is not None:
        inicio, fin = descanso
        Descanso.objects.create(horario=horario, hora_inicio=inicio, hora_fin=fin)


def _cargar_franja(profesional: Profesional, dia_semana: int, franja) -> None:
    """Crea o actualiza una franja del profesional y su descanso."""
    inicio, fin, descanso = franja
    horario, _ = HorarioAtencion.objects.update_or_create(
        negocio=profesional.negocio,
        profesional=profesional,
        dia_semana=dia_semana,
        hora_inicio=inicio,
        defaults={"hora_fin": fin},
    )
    _cargar_descanso(horario, descanso)


def _franjas_de_la_demo(franjas) -> Q:
    """Condición que reconoce las franjas que la demo define, por día e inicio."""
    inicios = (franja[0] for franja in franjas)
    return reduce(
        or_,
        (
            Q(dia_semana=dia, hora_inicio=inicio)
            for dia, inicio in product(DIAS_ATENCION, inicios)
        ),
    )


def _cargar_horarios(profesional: Profesional, franjas) -> None:
    """Reemplaza la agenda del profesional por la de la demo.

    Borra las franjas que la demo ya no define (por ejemplo, las de una
    versión anterior) para que no queden superpuestas.
    """
    profesional.horarios.exclude(_franjas_de_la_demo(franjas)).delete()
    for dia_semana, franja in product(DIAS_ATENCION, franjas):
        _cargar_franja(profesional, dia_semana, franja)


def _cargar_profesional(negocio: Negocio, datos: dict, servicios: dict) -> None:
    """Crea o actualiza un profesional con sus servicios y su agenda."""
    profesional, _ = Profesional.objects.update_or_create(
        negocio=negocio, nombre=datos["nombre"], defaults={"esta_activo": True}
    )
    profesional.servicios.set(servicios[nombre] for nombre in datos["servicios"])
    _cargar_horarios(profesional, datos["franjas"])


def _bloquear_dia_siguiente(negocio: Negocio, fecha_turnos: date) -> date:
    """Bloquea el próximo día de atención."""
    fecha = _proxima_fecha_de_atencion(
        fecha_turnos + timedelta(days=1), despues_de=fecha_turnos
    )
    DiaBloqueado.objects.get_or_create(
        negocio=negocio,
        fecha=fecha,
        defaults={"motivo": "Día de demostración sin atención"},
    )
    return fecha


def _hora_fin(hora_inicio: time, servicio: Servicio) -> time:
    """Fin del turno según la duración del servicio."""
    inicio = datetime.combine(date.min, hora_inicio)
    return (inicio + timedelta(minutes=servicio.duracion_servicio)).time()


def _cargar_turno(datos: dict, servicio: Servicio, fecha: date) -> None:
    """Crea o actualiza un turno de ejemplo y su cliente."""
    datos_cliente = datos["cliente"]
    cliente, _ = Cliente.objects.update_or_create(
        email=datos_cliente["email"],
        defaults={k: v for k, v in datos_cliente.items() if k != "email"},
    )
    profesional = Profesional.objects.get(
        negocio=servicio.negocio, nombre=datos["profesional"]
    )
    Turno.objects.update_or_create(
        cliente=cliente,
        servicio=servicio,
        fecha=fecha,
        defaults={
            "profesional": profesional,
            "hora_inicio": datos["hora_inicio"],
            "hora_fin": _hora_fin(datos["hora_inicio"], servicio),
            "estado": EstadoTurno.CONFIRMADO,
            "sena_recibida": datos["sena_recibida"],
            "monto_sena": datos["monto_sena"],
            "precio_cobrado": servicio.precio,
            "estado_comprobante": datos["estado_comprobante"],
        },
    )


class Command(BaseCommand):
    help = "Carga datos locales de demostración para una peluquería."

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        """Carga los datos de la demo de peluquería; es idempotente.

        Precondiciones:
            La base no tiene otro negocio: la API pública usa el primero.

        Args:
            *args: argumentos posicionales de Django; no se usan.
            **options: opciones de línea de comandos; no se usan.

        Raises:
            CommandError: ya existe otro negocio.
        """
        if Negocio.objects.exclude(nombre=NOMBRE_NEGOCIO).exists():
            raise CommandError(
                "La base ya contiene otro negocio. La API pública utiliza el primer "
                "negocio, por lo que no se cargaron datos de demostración."
            )
        negocio, _ = Negocio.objects.update_or_create(
            nombre=NOMBRE_NEGOCIO, defaults=DATOS_NEGOCIO
        )
        self._crear_usuario_demo(negocio)
        servicios = _cargar_servicios(negocio)
        for datos in PROFESIONALES_DEMO:
            _cargar_profesional(negocio, datos, servicios)
        hoy = reloj.ahora().astimezone(ZONA_HORARIA_NEGOCIO).date()
        fecha_turnos = _proxima_fecha_de_atencion(hoy + timedelta(days=1))
        fecha_bloqueada = _bloquear_dia_siguiente(negocio, fecha_turnos)
        for datos in TURNOS_DEMO:
            _cargar_turno(datos, servicios[datos["servicio"]], fecha_turnos)
        self.stdout.write(
            self.style.SUCCESS(
                f"Datos de demostración listos: {negocio.nombre}, "
                f"{len(servicios)} servicios, turnos para {fecha_turnos} "
                f"y día bloqueado {fecha_bloqueada}."
            )
        )

    def _crear_usuario_demo(self, negocio: Negocio) -> None:
        """Solo con DEBUG: una cuenta de panel que no es superusuario."""
        usuario = Usuario.objects.filter(negocio=negocio).first()
        if not settings.DEBUG:
            self.stdout.write(
                self.style.WARNING(
                    "No se creó el usuario demo: habilitá DJANGO_DEBUG=true "
                    "solo en desarrollo local y volvé a ejecutar el comando."
                )
            )
        elif usuario:
            self.stdout.write(
                f"El negocio ya tiene una cuenta de panel ({usuario.email}); "
                "no se modificó."
            )
        else:
            self._registrar_cuenta_demo(negocio)

    def _registrar_cuenta_demo(self, negocio: Negocio) -> None:
        """Crea la cuenta demo con contraseña aleatoria."""
        if Usuario.objects.filter(email=EMAIL_CUENTA_DEMO).exists():
            raise CommandError(
                f"El correo {EMAIL_CUENTA_DEMO} ya está asociado a otra cuenta."
            )
        password = token_urlsafe(24)
        Usuario.objects.create_user(
            email=EMAIL_CUENTA_DEMO,
            password=password,
            nombre="Administración demo",
            negocio=negocio,
        )
        self.stdout.write(
            self.style.SUCCESS(
                "Cuenta de panel demo creada (no es superusuario):\n"
                f"  Email: {EMAIL_CUENTA_DEMO}\n"
                f"  Contraseña temporal: {password}\n"
                "Guardá la contraseña; no se volverá a mostrar."
            )
        )
