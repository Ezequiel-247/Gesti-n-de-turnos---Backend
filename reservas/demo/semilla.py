"""Semilla de la demo pública: un negocio con varias semanas de actividad.

Todo se arma relativo al día en que se ejecuta, así la demo siempre muestra
turnos de hoy, de las semanas pasadas (para los reportes) y de los próximos
días (para la agenda y las señas por validar). Es determinista: la misma
fecha produce los mismos datos.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from random import Random

from django.contrib.sessions.models import Session
from django.core.files.base import ContentFile

from reservas.models import (
    Cliente,
    ContadorLimite,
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
EMAIL_CUENTA_DEMO = "demo@peluqueria-demo.example.test"
DATOS_NEGOCIO = {
    "rubro": "Peluquería",
    "telefono": "+5491112345678",
    "direccion": "Av. de Mayo 1234, Buenos Aires",
    "email": "hola@peluqueria-demo.example.test",
    "alias": "PELU.DEMO",
    "plazo_cancelacion_horas": 24,
}

DIAS_ATRAS = 21
DIAS_ADELANTE = 10
# Parte de los horarios queda libre para que se pueda reservar en la demo.
PROBABILIDAD_DE_OCUPAR = 0.55


@dataclass(frozen=True)
class ServicioDemo:
    nombre: str
    duracion: int
    precio: str
    modalidad: str = ModalidadSena.SIN_SENA
    sena: str = "0.00"
    visible: bool = True


SERVICIOS = (
    ServicioDemo("Corte clásico", 30, "12000.00"),
    ServicioDemo("Barba", 30, "8000.00"),
    ServicioDemo("Corte y barba", 60, "18000.00"),
    ServicioDemo(
        "Coloración y brushing", 120, "42000.00", ModalidadSena.OPCIONAL, "10000.00"
    ),
    ServicioDemo("Alisado", 180, "60000.00", ModalidadSena.OBLIGATORIA, "15000.00"),
    # Oculto: muestra cómo se ve un servicio que no se ofrece por ahora.
    ServicioDemo(
        "Peinado para eventos",
        60,
        "25000.00",
        ModalidadSena.OPCIONAL,
        "8000.00",
        visible=False,
    ),
)


@dataclass(frozen=True)
class ProfesionalDemo:
    nombre: str
    servicios: tuple[str, ...]
    dias: tuple[int, ...]  # 1 = lunes … 7 = domingo
    inicio: time
    fin: time
    descanso: tuple[time, time] | None


PROFESIONALES = (
    ProfesionalDemo(
        "Lucía",
        ("Corte clásico", "Barba", "Corte y barba", "Coloración y brushing"),
        (1, 2, 3, 4, 5, 6),
        time(9),
        time(19),
        (time(13), time(14)),
    ),
    ProfesionalDemo(
        "Martín",
        ("Corte clásico", "Corte y barba", "Alisado"),
        (1, 2, 3, 4, 5, 6),
        time(10),
        time(20),
        (time(14), time(15)),
    ),
    ProfesionalDemo(
        "Marcelo",
        ("Corte clásico", "Barba", "Corte y barba"),
        (2, 3, 4, 5, 6),
        time(14),
        time(21),
        None,
    ),
)

CLIENTES = (
    ("Sofía", "López"),
    ("Martina", "Fernández"),
    ("Juan", "Pérez"),
    ("Valentina", "Gómez"),
    ("Tomás", "Díaz"),
    ("Camila", "Romero"),
    ("Lucas", "Sosa"),
    ("Julieta", "Álvarez"),
    ("Mateo", "Torres"),
    ("Florencia", "Ruiz"),
    ("Agustín", "Benítez"),
    ("Paula", "Medina"),
    ("Nicolás", "Herrera"),
    ("Carla", "Molina"),
)
# Un turno lo pide otra persona (RN-28): se ve en el panel y en el Excel.
RESERVADO_POR = {"Tomás": "Laura Díaz (mamá)"}

INTERVALO_MINUTOS = 30


def _minutos(hora: time) -> int:
    return hora.hour * 60 + hora.minute


def _hora(minutos: int) -> time:
    return time(minutos // 60, minutos % 60)


def _choca_con_descanso(inicio: int, fin: int, descanso) -> bool:
    """El rango [inicio, fin) se superpone con el descanso, si hay."""
    return (
        descanso is not None
        and inicio < _minutos(descanso[1])
        and fin > _minutos(descanso[0])
    )


def _entra_en_la_jornada(inicio: int, duracion: int, profesional) -> bool:
    """El turno termina dentro de la franja y no pisa el descanso."""
    fin = inicio + duracion
    return fin <= _minutos(profesional.fin) and not _choca_con_descanso(
        inicio, fin, profesional.descanso
    )


# ---------------------------------------------------------------------------
# Limpieza


def borrar_todo() -> None:
    """Deja la base sin datos del negocio, sesiones ni contadores.

    Borra también los archivos de comprobantes: el almacenamiento es privado
    y no debe acumular archivos huérfanos entre reinicios.
    """
    for turno in Turno.objects.exclude(comprobante=""):
        turno.comprobante.delete(save=False)
    Turno.objects.all().delete()
    Cliente.objects.all().delete()
    DiaBloqueado.objects.all().delete()
    HorarioAtencion.objects.all().delete()
    Profesional.objects.all().delete()
    Servicio.objects.all().delete()
    Usuario.objects.all().delete()
    Negocio.objects.all().delete()
    ContadorLimite.objects.all().delete()
    Session.objects.all().delete()


# ---------------------------------------------------------------------------
# Catálogo, equipo y agenda


def _crear_servicios(negocio: Negocio) -> dict[str, Servicio]:
    return {
        datos.nombre: Servicio.objects.create(
            negocio=negocio,
            nombre=datos.nombre,
            duracion_servicio=datos.duracion,
            precio=Decimal(datos.precio),
            modalidad_sena=datos.modalidad,
            monto_sena=Decimal(datos.sena),
            esta_activo=datos.visible,
        )
        for datos in SERVICIOS
    }


def _crear_profesional(negocio, datos: ProfesionalDemo, servicios) -> Profesional:
    profesional = Profesional.objects.create(
        negocio=negocio, nombre=datos.nombre, esta_activo=True
    )
    profesional.servicios.set(servicios[nombre] for nombre in datos.servicios)
    for dia in datos.dias:
        _crear_franja(profesional, datos, dia)
    return profesional


def _crear_franja(profesional: Profesional, datos: ProfesionalDemo, dia: int) -> None:
    """Franja del día con su descanso, si el profesional tiene."""
    horario = HorarioAtencion.objects.create(
        negocio=profesional.negocio,
        profesional=profesional,
        dia_semana=dia,
        hora_inicio=datos.inicio,
        hora_fin=datos.fin,
    )
    descansos = [datos.descanso] if datos.descanso else []
    for inicio, fin in descansos:
        Descanso.objects.create(horario=horario, hora_inicio=inicio, hora_fin=fin)


def _crear_clientes() -> list[Cliente]:
    return [
        Cliente.objects.create(
            nombre=nombre,
            apellido=apellido,
            telefono=f"+54911000000{indice:02d}",
            email=f"{nombre}.{apellido}@example.test".lower(),
            reservado_por=RESERVADO_POR.get(nombre, ""),
        )
        for indice, (nombre, apellido) in enumerate(CLIENTES, start=1)
    ]


# ---------------------------------------------------------------------------
# Turnos


def comprobante_pdf(monto: Decimal) -> bytes:
    """PDF mínimo y válido que simula un comprobante de transferencia."""
    texto = f"Comprobante de transferencia - DEMO - Monto: $ {monto:,.2f}"
    contenido = f"BT /F1 14 Tf 40 120 Td ({texto}) Tj ET".encode("latin-1")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 260] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(contenido), contenido),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    salida = bytearray(b"%PDF-1.4\n")
    posiciones = []
    for numero, cuerpo in enumerate(objetos, start=1):
        posiciones.append(len(salida))
        salida += b"%d 0 obj\n%s\nendobj\n" % (numero, cuerpo)
    inicio_xref = len(salida)
    salida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
    for posicion in posiciones:
        salida += b"%010d 00000 n \n" % posicion
    salida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objetos) + 1,
        inicio_xref,
    )
    return bytes(salida)


@dataclass
class Contexto:
    """Lo que necesita cada turno para decidir su estado."""

    hoy: date
    ahora_min: int
    alisados_futuros: int = 0


def _estado_y_sena(servicio: Servicio, fecha: date, fin: int, ctx: Contexto, rng):
    """Estado del turno y su seña, según si ya pasó, es hoy o viene.

    Devuelve (estado, sena_recibida, monto_sena, estado_comprobante,
    con_comprobante).
    """
    ya_paso = fecha < ctx.hoy or (fecha == ctx.hoy and fin <= ctx.ahora_min)
    sena = servicio.monto_sena
    casos = (
        (
            not _pide_sena(servicio, rng),
            lambda: (_estado_sin_sena(ya_paso, rng), False, Decimal("0.00"), "", False),
        ),
        (
            ya_paso,
            lambda: (
                EstadoTurno.ATENDIDO,
                True,
                sena,
                EstadoComprobante.VALIDADO,
                True,
            ),
        ),
    )
    armar = next(
        (armar for aplica, armar in casos if aplica),
        lambda: _sena_de_un_turno_futuro(servicio, sena, ctx),
    )
    return armar()


def _pide_sena(servicio: Servicio, rng: Random) -> bool:
    """Obligatoria siempre; opcional, la mitad de las veces."""
    opcional_elegida = (
        servicio.modalidad_sena == ModalidadSena.OPCIONAL and rng.random() < 0.5
    )
    return servicio.modalidad_sena == ModalidadSena.OBLIGATORIA or opcional_elegida


def _estado_sin_sena(ya_paso: bool, rng: Random) -> str:
    """Los que vienen, confirmados; de los pasados, uno de cada diez se canceló."""
    estados = (
        (not ya_paso, EstadoTurno.CONFIRMADO),
        (rng.random() < 0.1, EstadoTurno.CANCELADO),
    )
    return next((estado for aplica, estado in estados if aplica), EstadoTurno.ATENDIDO)


# Los alisados que vienen recorren los casos de la sección Señas, en orden.
CASOS_DE_SENA_PENDIENTE = (
    (EstadoTurno.PENDIENTE, False, EstadoComprobante.RECIBIDO, True),  # por validar
    (EstadoTurno.PENDIENTE, False, "", False),  # sin comprobante
    (EstadoTurno.PENDIENTE, False, EstadoComprobante.RECIBIDO, True),
    (EstadoTurno.PENDIENTE, False, EstadoComprobante.RECHAZADO, True),
    (EstadoTurno.CONFIRMADO, True, EstadoComprobante.VALIDADO, True),
)
CASO_SENA_OPCIONAL = (EstadoTurno.CONFIRMADO, True, EstadoComprobante.VALIDADO, True)


def _sena_de_un_turno_futuro(servicio, sena, ctx: Contexto):
    """Opcional elegida: ya pagada. Obligatoria: el siguiente caso de Señas."""
    caso = CASO_SENA_OPCIONAL
    if servicio.modalidad_sena == ModalidadSena.OBLIGATORIA:
        caso = CASOS_DE_SENA_PENDIENTE[
            ctx.alisados_futuros % len(CASOS_DE_SENA_PENDIENTE)
        ]
        ctx.alisados_futuros += 1
    estado, recibida, estado_comprobante, con_archivo = caso
    return estado, recibida, sena, estado_comprobante, con_archivo


def _turnos_del_dia(profesional_demo: ProfesionalDemo, servicios, rng: Random):
    """Inicios y servicios de un profesional en un día, sin superponerse."""
    candidatos = [servicios[nombre] for nombre in profesional_demo.servicios]
    inicio = _minutos(profesional_demo.inicio)
    while inicio < _minutos(profesional_demo.fin):
        servicio = rng.choice(candidatos)
        duracion = servicio.duracion_servicio
        if rng.random() < PROBABILIDAD_DE_OCUPAR and _entra_en_la_jornada(
            inicio, duracion, profesional_demo
        ):
            yield inicio, servicio
            inicio += duracion
        else:
            inicio += INTERVALO_MINUTOS


def _crear_turno(profesional, servicio, cliente, fecha, inicio, ctx, rng) -> None:
    fin = inicio + servicio.duracion_servicio
    estado, recibida, monto, estado_comprobante, con_archivo = _estado_y_sena(
        servicio, fecha, fin, ctx, rng
    )
    turno = Turno(
        cliente=cliente,
        servicio=servicio,
        profesional=profesional,
        fecha=fecha,
        hora_inicio=_hora(inicio),
        hora_fin=_hora(fin),
        estado=estado,
        sena_recibida=recibida,
        monto_sena=monto,
        precio_cobrado=servicio.precio,
        estado_comprobante=estado_comprobante,
        notificado=True,
    )
    if con_archivo:
        turno.comprobante.save(
            "comprobante.pdf", ContentFile(comprobante_pdf(monto)), save=False
        )
    turno.save()


def _crear_turnos(equipo, servicios, clientes, hoy: date, ahora_min: int) -> None:
    ctx = Contexto(hoy=hoy, ahora_min=ahora_min)
    for desplazamiento in range(-DIAS_ATRAS, DIAS_ADELANTE + 1):
        _crear_turnos_del_dia(
            equipo, servicios, clientes, hoy + timedelta(days=desplazamiento), ctx
        )


def _crear_turnos_del_dia(equipo, servicios, clientes, fecha: date, ctx) -> None:
    """Turnos de todo el equipo en una fecha.

    Cada cliente aparece una sola vez por día: nadie ocupa dos turnos a la vez
    (RN-27). Si se acaban los clientes, el resto del día queda libre.
    """
    rng = Random(fecha.toordinal())
    disponibles = rng.sample(clientes, len(clientes))
    agenda = [
        (profesional, inicio, servicio)
        for profesional_demo, profesional in equipo
        if fecha.isoweekday() in profesional_demo.dias
        for inicio, servicio in _turnos_del_dia(profesional_demo, servicios, rng)
    ]
    for (profesional, inicio, servicio), cliente in zip(agenda, disponibles):
        _crear_turno(profesional, servicio, cliente, fecha, inicio, ctx, rng)


# ---------------------------------------------------------------------------
# Entrada


def sembrar(*, ahora: datetime, password: str) -> Negocio:
    """Borra todo y carga la demo completa relativa a `ahora`.

    Args:
        ahora: momento de referencia, en la zona horaria del negocio.
        password: contraseña de la cuenta del panel de la demo.

    Returns:
        El negocio de la demo.
    """
    borrar_todo()
    negocio = Negocio.objects.create(nombre=NOMBRE_NEGOCIO, **DATOS_NEGOCIO)
    Usuario.objects.create_user(
        email=EMAIL_CUENTA_DEMO,
        password=password,
        nombre="Cuenta demo",
        negocio=negocio,
    )
    servicios = _crear_servicios(negocio)
    equipo = [
        (datos, _crear_profesional(negocio, datos, servicios))
        for datos in PROFESIONALES
    ]
    clientes = _crear_clientes()
    hoy = ahora.date()
    _crear_turnos(equipo, servicios, clientes, hoy, _minutos(ahora.time()))
    DiaBloqueado.objects.create(
        negocio=negocio,
        fecha=hoy + timedelta(days=DIAS_ADELANTE + 4),
        motivo="Feriado",
    )
    return negocio
