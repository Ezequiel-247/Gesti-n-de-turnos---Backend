from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction

from reservas.core.reloj import validar_reloj_con_zona
from reservas.core.disponibilidad import (
    OrigenReserva,
    ZONA_HORARIA_NEGOCIO,
    fecha_limite_vencimiento_sena,
)
from reservas.core.excepciones import (
    CancelacionPublicaFueraDePlazo,
    CancelacionPublicaNoConfigurada,
    ClienteConTurnoSuperpuesto,
    HorarioNoDisponible,
    TransicionInvalida,
)
from reservas.core.intervalos import sumar_minutos
from reservas.core.personas import es_la_misma_persona
from reservas.core.validadores import validar_comprobante
from reservas.models import (
    ESTADOS_QUE_OCUPAN_AGENDA,
    Cliente,
    EstadoComprobante,
    EstadoTurno,
    Negocio,
    Profesional,
    Servicio,
    Turno,
)
from reservas.selectors.agenda_selector import condicion_pendiente_vencido

from .comun import bloquear_negocio, obtener_o_no_existe
from .disponibilidad_service import obtener_horarios_disponibles
from .profesional_service import resolver_profesional
from .servicio_service import obtener_servicio_activo


def calcular_monto_sena(
    *, servicio: Servicio, abonar_sena: bool, monto_sena: Decimal | None
) -> Decimal:
    """Monto de seña del turno; cero si no corresponde (RN-07, ADR 0007).

    El schema ya valida estos datos; se repite aquí porque el servicio
    no confía en quien lo llama (D-03).

    Args:
        servicio: servicio reservado.
        abonar_sena: elección del cliente para la seña opcional.
        monto_sena: importe elegido; None aplica el mínimo.

    Returns:
        El importe de la seña, o cero si el turno no lleva seña.

    Raises:
        ValidationError: se eligió señar un servicio sin seña, se
            indicó un monto sin seña, o el monto está fuera del rango
            entre el mínimo y el precio.
    """
    if servicio.rechaza_sena_elegida(abonar_sena):
        raise ValidationError("Este servicio no admite el pago de una seña.")
    requiere_sena = servicio.requiere_sena(abonar_sena)
    return (
        _importe_de_sena(servicio, monto_sena)
        if requiere_sena
        else _sin_sena(monto_sena)
    )


def _importe_de_sena(servicio: Servicio, monto_sena: Decimal | None) -> Decimal:
    """ADR 0007: el elegido por el cliente o, si no lo indicó, el mínimo."""
    monto = servicio.monto_sena if monto_sena is None else monto_sena
    _validar_importe_de_sena(monto, servicio)
    return monto


def _sin_sena(monto_sena: Decimal | None) -> Decimal:
    """Cero, rechazando un monto enviado sin seña."""
    if monto_sena is not None:
        raise ValidationError("No se puede indicar un monto si no se va a abonar seña.")
    return Decimal("0.00")


def _es_importe_decimal(valor) -> bool:
    """Decimal finito."""
    return isinstance(valor, Decimal) and valor.is_finite()


def _validar_importe_de_sena(monto: Decimal, servicio: Servicio) -> None:
    """ADR 0007: entre la seña mínima del servicio y su precio, inclusive."""
    if not _es_importe_decimal(monto):
        raise ValidationError("El monto de seña debe ser un importe decimal válido.")
    if monto < servicio.monto_sena:
        raise ValidationError(
            "El monto de seña no puede ser menor al mínimo configurado."
        )
    if monto > servicio.precio:
        raise ValidationError("El monto de seña no puede superar el precio.")


def _bloquear_servicio_activo(servicio_id: int) -> Servicio:
    """RNF-06: bloquea el negocio del servicio antes de leerlo bloqueado."""
    sin_bloquear = obtener_o_no_existe(
        Servicio.objects.only("negocio_id"), "servicio", pk=servicio_id
    )
    bloquear_negocio(sin_bloquear.negocio_id)
    return obtener_servicio_activo(
        Servicio.objects.select_for_update().select_related("negocio"), servicio_id
    )


def _exigir_horario_disponible(*, hora_inicio: time, **consulta) -> None:
    """RN-02: la reserva usa el mismo cálculo que la consulta de horarios."""
    if hora_inicio not in obtener_horarios_disponibles(**consulta):
        raise HorarioNoDisponible("Ese horario ya no está disponible.")


def _cancelar_vencidos_superpuestos(
    profesional: Profesional,
    fecha: date,
    intervalo: tuple[time, time],
    ahora: datetime,
) -> None:
    """RN-08: un pendiente vencido del profesional que ocupa el intervalo se
    cancela aquí mismo."""
    inicio, fin = intervalo
    Turno.objects.filter(
        condicion_pendiente_vencido(ahora=ahora),
        profesional=profesional,
        fecha=fecha,
        hora_inicio__lt=fin,
        hora_fin__gt=inicio,
    ).update(estado=EstadoTurno.CANCELADO)


def _turnos_superpuestos_del_negocio(
    negocio_id: int, fecha: date, intervalo: tuple[time, time], ahora: datetime
) -> "list[Turno]":
    """Turnos activos de cualquier profesional que se cruzan con el intervalo."""
    inicio, fin = intervalo
    return list(
        Turno.objects.filter(
            servicio__negocio_id=negocio_id,
            estado__in=ESTADOS_QUE_OCUPAN_AGENDA,
            fecha=fecha,
            hora_inicio__lt=fin,
            hora_fin__gt=inicio,
        )
        .exclude(condicion_pendiente_vencido(ahora=ahora))
        .select_related("cliente")
    )


def _exigir_persona_sin_superposicion(
    cliente: Cliente,
    negocio_id: int,
    fecha: date,
    intervalo: tuple[time, time],
    ahora: datetime,
) -> None:
    """ADR 0010: una persona no ocupa dos sillas a la vez."""
    superpuestos = _turnos_superpuestos_del_negocio(negocio_id, fecha, intervalo, ahora)
    if any(es_la_misma_persona(cliente, turno.cliente) for turno in superpuestos):
        raise ClienteConTurnoSuperpuesto(
            "Ya tenés un turno a esa hora. Si es para otra persona, poné su nombre."
        )


def _ocupar_intervalo(
    cliente: Cliente,
    servicio: Servicio,
    profesional: Profesional,
    momento: tuple[date, time],
    ahora: datetime,
) -> tuple[time, time]:
    """Intervalo del turno, libre de vencidos (RN-08) y sin que la persona
    ocupe otra silla (ADR 0010)."""
    fecha, hora_inicio = momento
    intervalo = (hora_inicio, sumar_minutos(hora_inicio, servicio.duracion_servicio))
    _cancelar_vencidos_superpuestos(profesional, fecha, intervalo, ahora)
    _exigir_persona_sin_superposicion(
        cliente, servicio.negocio_id, fecha, intervalo, ahora
    )
    return intervalo


def _estado_inicial(monto_sena: Decimal) -> str:
    """RN-07: con seña nace Pendiente; sin seña, Confirmado."""
    return EstadoTurno.PENDIENTE if monto_sena > 0 else EstadoTurno.CONFIRMADO


def _registrar_turno(
    cliente: Cliente,
    servicio: Servicio,
    profesional: Profesional,
    fecha: date,
    intervalo: tuple[time, time],
    monto_sena: Decimal,
) -> Turno:
    """Guarda el turno copiando el precio vigente (RN-16)."""
    if cliente.pk is None:
        cliente.save(force_insert=True)
    hora_inicio, hora_fin = intervalo
    return Turno.objects.create(
        cliente=cliente,
        servicio=servicio,
        profesional=profesional,
        fecha=fecha,
        hora_inicio=hora_inicio,
        hora_fin=hora_fin,
        estado=_estado_inicial(monto_sena),
        monto_sena=monto_sena,
        precio_cobrado=servicio.precio,
    )


@transaction.atomic
def crear_turno(
    *,
    servicio_id: int,
    cliente: Cliente,
    fecha: date,
    hora_inicio: time,
    ahora: datetime,
    origen: OrigenReserva = "publico",
    abonar_sena: bool = False,
    monto_sena: Decimal | None = None,
    profesional_id: int | None = None,
) -> Turno:
    """Reserva un turno sin doble reserva (RN-02, RNF-06, RN-22).

    Precondiciones:
        Se ejecuta en una transacción propia. `ahora` tiene zona
        horaria.

    Args:
        servicio_id: servicio a reservar; debe estar activo.
        cliente: datos del cliente; se guarda si es nuevo.
        fecha: día del turno, local.
        hora_inicio: inicio local; debe ser un horario libre.
        ahora: reloj de referencia.
        origen: "publico" aplica anticipación y horizonte; "panel" no
            (RN-15).
        abonar_sena: elección del cliente para la seña opcional.
        monto_sena: importe elegido; None aplica el mínimo (ADR 0007).
        profesional_id: profesional elegido; opcional en agenda única
            (RN-20).

    Returns:
        El turno creado: Pendiente si lleva seña, Confirmado si no
        (RN-07), con el precio vigente copiado (RN-16) y su profesional.

    Raises:
        EntidadNoEncontrada: el servicio no existe.
        ServicioInactivo: el servicio está desactivado.
        HorarioNoDisponible: el horario ya no está libre.
        FechaReservaFueraDeHorizonte: reserva pública fuera de plazo.
        IntervaloHorarioInvalido: datos de fecha u hora inválidos.
        ValidationError: seña incompatible con el servicio, o falta elegir
            profesional entre varios.
        ProfesionalNoDisponible: el profesional no atiende el servicio.
        ClienteConTurnoSuperpuesto: la misma persona (mismo nombre y
            contacto) ya tiene un turno activo que se superpone (ADR 0010).

    Postcondición:
        Los pendientes vencidos del profesional que ocupaban el intervalo
        quedan Cancelados (RN-08).
    """
    servicio = _bloquear_servicio_activo(servicio_id)
    profesional = resolver_profesional(servicio, profesional_id)
    _exigir_horario_disponible(
        servicio_id=servicio.pk,
        profesional_id=profesional.pk,
        fecha=fecha,
        hora_inicio=hora_inicio,
        ahora=ahora,
        origen=origen,
    )
    intervalo = _ocupar_intervalo(
        cliente, servicio, profesional, (fecha, hora_inicio), ahora
    )
    sena = calcular_monto_sena(
        servicio=servicio, abonar_sena=abonar_sena, monto_sena=monto_sena
    )
    return _registrar_turno(cliente, servicio, profesional, fecha, intervalo, sena)


ESTADOS_MODIFICABLES = (EstadoTurno.PENDIENTE, EstadoTurno.CONFIRMADO)


def _bloquear_turno(**filtros) -> tuple[Turno, Negocio]:
    """RNF-06: bloquea primero el negocio y después relee el turno bloqueado."""
    turno = obtener_o_no_existe(
        Turno.objects.select_related("servicio"), "turno", **filtros
    )
    negocio = bloquear_negocio(turno.servicio.negocio_id)
    turno = obtener_o_no_existe(
        Turno.objects.select_for_update().select_related("servicio"),
        "turno",
        **filtros,
    )
    return turno, negocio


def _obtener_turno_bloqueado(turno_id: int) -> Turno:
    """Turno por id, con el negocio bloqueado."""
    turno, _ = _bloquear_turno(pk=turno_id)
    return turno


def exigir_modificable(turno: Turno, accion: str) -> None:
    """Exige que el turno se pueda cancelar o reprogramar (sección 5.1).

    Args:
        turno: turno a modificar.
        accion: verbo para el mensaje ("cancelar", "reprogramar").

    Raises:
        TransicionInvalida: el turno está Atendido o Cancelado.
    """
    if turno.estado not in ESTADOS_MODIFICABLES:
        raise TransicionInvalida(
            f"Solo se pueden {accion} turnos pendientes o confirmados."
        )


def _cancelar(turno: Turno) -> Turno:
    """Marca el turno como Cancelado y lo guarda."""
    turno.estado = EstadoTurno.CANCELADO
    turno.save(update_fields=["estado"])
    return turno


def _tiene_comprobante_en_revision(turno: Turno) -> bool:
    """CU-02: pendiente con seña y un comprobante recibido sin revisar."""
    return (
        turno.estado == EstadoTurno.PENDIENTE
        and turno.monto_sena > 0
        and bool(turno.comprobante)
        and turno.estado_comprobante == EstadoComprobante.RECIBIDO
    )


@transaction.atomic
def validar_sena(turno_id: int) -> Turno:
    """El emprendedor valida el comprobante y confirma el turno (RF-21, CU-02).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        turno_id: turno Pendiente con comprobante recibido.

    Returns:
        El turno Confirmado, con la seña recibida y el comprobante
        validado.

    Raises:
        EntidadNoEncontrada: el turno no existe.
        TransicionInvalida: no tiene un comprobante en revisión.
        HorarioNoDisponible: otro turno ocupa el intervalo (RNF-06).
    """
    turno = _obtener_turno_bloqueado(turno_id)
    if not _tiene_comprobante_en_revision(turno):
        raise TransicionInvalida("El turno no está listo para validar la seña.")

    conflicto = Turno.objects.filter(
        profesional_id=turno.profesional_id,
        fecha=turno.fecha,
        estado__in=ESTADOS_QUE_OCUPAN_AGENDA,
        hora_inicio__lt=turno.hora_fin,
        hora_fin__gt=turno.hora_inicio,
    ).exclude(pk=turno.pk)
    if conflicto.exists():
        raise HorarioNoDisponible(
            "El horario ya no está disponible y no se puede confirmar la seña."
        )

    turno.estado = EstadoTurno.CONFIRMADO
    turno.sena_recibida = True
    turno.estado_comprobante = EstadoComprobante.VALIDADO
    turno.save(update_fields=["estado", "sena_recibida", "estado_comprobante"])
    return turno


def _espera_sena(turno: Turno) -> bool:
    """Pendiente con un monto de seña a pagar."""
    return turno.estado == EstadoTurno.PENDIENTE and turno.monto_sena > 0


def _vencio_sin_comprobante(turno: Turno, fecha_limite: datetime) -> bool:
    """RN-08: pasadas 24 horas sin comprobante, la reserva ya no lo acepta."""
    return not turno.comprobante and turno.creado_en <= fecha_limite


@transaction.atomic
def adjuntar_comprobante_publico(*, codigo: str, archivo, ahora: datetime) -> Turno:
    """El cliente adjunta o reemplaza el comprobante de su seña (RF-05).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        codigo: código público del turno.
        archivo: archivo subido por el cliente.
        ahora: reloj de referencia, con zona horaria.

    Returns:
        El turno con el comprobante en estado `recibido`; el pago no
        queda confirmado.

    Raises:
        EntidadNoEncontrada: el código no corresponde a un turno.
        TransicionInvalida: el turno no espera seña, o venció sin
            comprobante (RN-08).
        ValidationError: el archivo no es un comprobante válido.

    Postcondición:
        El archivo anterior se borra después de confirmar la
        transacción.
    """
    fecha_limite = fecha_limite_vencimiento_sena(ahora=ahora)
    turno, _ = _bloquear_turno(codigo_cancelacion=codigo)
    if not _espera_sena(turno):
        raise TransicionInvalida("El turno no admite comprobantes de seña.")
    if _vencio_sin_comprobante(turno, fecha_limite):
        raise TransicionInvalida(
            "La reserva venció. Realizá una nueva reserva para elegir otro horario."
        )

    nombre = validar_comprobante(archivo)
    comprobante_anterior = turno.comprobante.name
    turno.comprobante.save(nombre, archivo, save=False)
    turno.estado_comprobante = EstadoComprobante.RECIBIDO
    turno.save(update_fields=["comprobante", "estado_comprobante"])
    if comprobante_anterior:
        storage = turno.comprobante.storage
        transaction.on_commit(lambda: storage.delete(comprobante_anterior))
    return turno


@transaction.atomic
def rechazar_comprobante(*, turno_id: int) -> Turno:
    """El emprendedor rechaza el comprobante; el turno sigue Pendiente (CU-02 5a).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        turno_id: turno con comprobante en revisión.

    Returns:
        El turno con el comprobante en estado `rechazado`.

    Raises:
        EntidadNoEncontrada: el turno no existe.
        TransicionInvalida: no tiene un comprobante en revisión.
    """
    turno = _obtener_turno_bloqueado(turno_id)
    if not _tiene_comprobante_en_revision(turno):
        raise TransicionInvalida(
            "El turno no tiene un comprobante pendiente de revisión."
        )

    turno.estado_comprobante = EstadoComprobante.RECHAZADO
    turno.save(update_fields=["estado_comprobante"])
    return turno


@transaction.atomic
def marcar_atendido(turno_id: int) -> Turno:
    """Registra que el cliente fue atendido (sección 5.1).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        turno_id: turno Confirmado.

    Returns:
        El turno Atendido, que ya no cambia de estado.

    Raises:
        EntidadNoEncontrada: el turno no existe.
        TransicionInvalida: el turno no está Confirmado.
    """
    turno = _obtener_turno_bloqueado(turno_id)
    if turno.estado != EstadoTurno.CONFIRMADO:
        raise TransicionInvalida(
            "Solo se puede marcar como atendido un turno confirmado."
        )

    turno.estado = EstadoTurno.ATENDIDO
    turno.save(update_fields=["estado"])
    return turno


@transaction.atomic
def cancelar_turno(turno_id: int) -> Turno:
    """El emprendedor cancela un turno y libera el horario (RF-19, CU-06).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        turno_id: turno Pendiente o Confirmado.

    Returns:
        El turno Cancelado; el registro se conserva para el historial.

    Raises:
        EntidadNoEncontrada: el turno no existe.
        TransicionInvalida: el turno ya está Atendido o Cancelado.
    """
    turno = _obtener_turno_bloqueado(turno_id)
    exigir_modificable(turno, "cancelar")

    return _cancelar(turno)


def _paso_el_plazo_de_cancelacion(
    turno: Turno, negocio: Negocio, ahora: datetime
) -> bool:
    """RN-06: se puede cancelar hasta el plazo configurado, inclusive."""
    inicio = datetime.combine(
        turno.fecha, turno.hora_inicio, tzinfo=ZONA_HORARIA_NEGOCIO
    )
    limite = inicio - timedelta(hours=negocio.plazo_cancelacion_horas)
    return ahora.astimezone(ZONA_HORARIA_NEGOCIO) > limite


@transaction.atomic
def cancelar_turno_publico(*, codigo: str, ahora: datetime) -> Turno:
    """El cliente cancela con su código dentro del plazo (RF-09, RN-06).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        codigo: código público del turno.
        ahora: reloj de referencia, con zona horaria.

    Returns:
        El turno Cancelado.

    Raises:
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
        EntidadNoEncontrada: el código no corresponde a un turno.
        CancelacionPublicaNoConfigurada: el negocio no fijó plazo.
        CancelacionPublicaFueraDePlazo: ya pasó el plazo.
        TransicionInvalida: el turno ya está Atendido o Cancelado.
    """
    validar_reloj_con_zona(ahora)
    turno, negocio = _bloquear_turno(codigo_cancelacion=codigo)
    if negocio.plazo_cancelacion_horas is None:
        raise CancelacionPublicaNoConfigurada(negocio)
    exigir_modificable(turno, "cancelar")

    if _paso_el_plazo_de_cancelacion(turno, negocio, ahora):
        raise CancelacionPublicaFueraDePlazo(negocio)

    return _cancelar(turno)


def _cancelar_si_sigue_vencido(turno_id: int, negocio_id: int, vencido) -> bool:
    """Vuelve a comprobar bajo bloqueo: pudo recibir un comprobante mientras tanto."""
    bloquear_negocio(negocio_id)
    turno = Turno.objects.select_for_update().filter(vencido, pk=turno_id).first()
    if turno is not None:
        _cancelar(turno)
    return turno is not None


@transaction.atomic
def liberar_turnos_vencidos(*, ahora: datetime) -> int:
    """Cancela los pendientes sin comprobante de más de 24 horas (RN-08).

    Lo ejecuta el comando programado `liberar_turnos_vencidos`.

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        ahora: reloj de referencia, con zona horaria.

    Returns:
        Cantidad de turnos cancelados.

    Raises:
        IntervaloHorarioInvalido: `ahora` no tiene zona horaria.
    """
    validar_reloj_con_zona(ahora)

    vencido = condicion_pendiente_vencido(ahora=ahora)
    turnos_candidatos = list(
        Turno.objects.filter(vencido)
        .order_by("pk")
        .values_list("pk", "servicio__negocio_id")
    )
    return sum(
        _cancelar_si_sigue_vencido(turno_id, negocio_id, vencido)
        for turno_id, negocio_id in turnos_candidatos
    )


@transaction.atomic
def reprogramar_turno(
    *,
    turno_id: int,
    fecha: date,
    hora_inicio: time,
    ahora: datetime,
    origen: OrigenReserva = "publico",
    profesional_id: int | None = None,
) -> Turno:
    """Mueve un turno a otra fecha, hora o profesional libre (RF-18, RN-25).

    Precondiciones:
        Se ejecuta en una transacción propia.

    Args:
        turno_id: turno Pendiente o Confirmado.
        fecha: nueva fecha, local.
        hora_inicio: nuevo inicio; debe estar libre sin contar el
            propio turno.
        ahora: reloj de referencia, con zona horaria.
        origen: "panel" no aplica anticipación ni horizonte (RN-15).
        profesional_id: nuevo profesional; None conserva el actual.

    Returns:
        El turno con el nuevo intervalo y profesional; conserva precio y
        seña.

    Raises:
        EntidadNoEncontrada: el turno no existe.
        TransicionInvalida: el turno está Atendido o Cancelado.
        HorarioNoDisponible: el horario nuevo no está libre.
        FechaReservaFueraDeHorizonte: reprogramación pública fuera de
            plazo.
        IntervaloHorarioInvalido: datos de fecha u hora inválidos.
        ProfesionalNoDisponible: el profesional no atiende el servicio o
            está inactivo.
    """
    turno = _obtener_turno_bloqueado(turno_id)
    exigir_modificable(turno, "reprogramar")
    turno.profesional_id = profesional_id or turno.profesional_id
    _exigir_horario_disponible(
        servicio_id=turno.servicio_id,
        profesional_id=turno.profesional_id,
        fecha=fecha,
        hora_inicio=hora_inicio,
        ahora=ahora,
        excluir_turno_id=turno.pk,
        origen=origen,
    )
    turno.fecha = fecha
    turno.hora_inicio = hora_inicio
    turno.hora_fin = sumar_minutos(hora_inicio, turno.servicio.duracion_servicio)
    turno.save(update_fields=["profesional", "fecha", "hora_inicio", "hora_fin"])
    return turno
