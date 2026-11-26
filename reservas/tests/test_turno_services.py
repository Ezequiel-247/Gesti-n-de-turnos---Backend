from datetime import time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from reservas.core.excepciones import (
    EntidadNoEncontrada,
    HorarioNoDisponible,
    ServicioInactivo,
    TransicionInvalida,
)
from reservas.models import (
    Cliente,
    EstadoComprobante,
    EstadoTurno,
    ModalidadSena,
    Turno,
)
from reservas.schemas.turno_schema import serialize_turn
from reservas.services.disponibilidad_service import (
    obtener_calendario_disponibilidad,
    obtener_horarios_disponibles,
)
from reservas.services.turno_service import (
    adjuntar_comprobante_publico,
    cancelar_turno,
    crear_turno,
    liberar_turnos_vencidos,
    marcar_atendido,
    reprogramar_turno,
    validar_sena,
)

from . import fabricas
from .fabricas import (
    AHORA,
    FECHA,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_servicio_con_sena,
    crear_turno_directo,
    nuevo_cliente,
)


class DisponibilidadPersistidaTest(TestCase):
    def setUp(self):
        self.negocio = crear_negocio()
        self.servicio = crear_servicio(self.negocio)
        self.horario = crear_horario(self.negocio)

    def crear_cliente(self, *, email="cliente@example.com"):
        return fabricas.crear_cliente(email=email)

    def configurar_sena(self, modalidad=ModalidadSena.OBLIGATORIA, monto="250.00"):
        self.servicio.modalidad_sena = modalidad
        self.servicio.monto_sena = Decimal(monto)
        self.servicio.save(update_fields=["modalidad_sena", "monto_sena"])

    def horarios(self, servicio_id=None):
        return obtener_horarios_disponibles(
            servicio_id=servicio_id or self.servicio.pk, fecha=FECHA, ahora=AHORA
        )

    def marcar_comprobante_recibido(self, turno):
        turno.comprobante.name = "comprobantes/archivo.pdf"
        turno.estado_comprobante = EstadoComprobante.RECIBIDO
        turno.save(update_fields=["comprobante", "estado_comprobante"])

    def reprogramar(self, turno, hora_inicio, **opciones):
        return reprogramar_turno(
            turno_id=turno.pk,
            fecha=FECHA,
            hora_inicio=hora_inicio,
            ahora=opciones.pop("ahora", AHORA),
            **opciones,
        )

    def reservar(
        self,
        hora_inicio,
        *,
        servicio_id=None,
        cliente=None,
        ahora=AHORA,
        origen="publico",
        abonar_sena=False,
        monto_sena=None,
    ):
        return crear_turno(
            servicio_id=servicio_id or self.servicio.pk,
            cliente=cliente or self.crear_cliente(),
            fecha=FECHA,
            hora_inicio=hora_inicio,
            ahora=ahora,
            origen=origen,
            abonar_sena=abonar_sena,
            monto_sena=monto_sena,
        )

    def test_selector_calcula_horarios_con_varias_franjas_y_descansos(self):
        crear_horario(self.negocio, inicio=time(14), fin=time(15))
        self.horario.descansos.create(hora_inicio=time(10), hora_fin=time(10, 30))

        horarios = self.horarios()

        self.assertEqual(
            horarios,
            [
                time(9),
                time(9, 30),
                time(10, 30),
                time(11),
                time(11, 30),
                time(14),
                time(14, 30),
            ],
        )

    def test_selector_ignora_turnos_cancelados(self):
        cliente = self.crear_cliente()
        crear_turno_directo(
            self.servicio,
            cliente,
            inicio=time(9),
            fin=time(9, 30),
            estado=EstadoTurno.CANCELADO,
        )

        horarios = self.horarios()

        self.assertEqual(horarios[0], time(9))

    def test_selector_filtra_turnos_activos(self):
        cliente = self.crear_cliente()
        crear_turno_directo(
            self.servicio,
            cliente,
            inicio=time(9),
            fin=time(9, 30),
            estado=EstadoTurno.PENDIENTE,
        )

        horarios = self.horarios()

        self.assertNotIn(time(9), horarios)
        self.assertIn(time(9, 30), horarios)

    def test_selector_deja_de_ocupar_pendiente_sin_comprobante_vencido(self):
        servicio = crear_servicio_con_sena(self.negocio)
        turno = self.reservar(time(9), servicio_id=servicio.pk)
        Turno.objects.filter(pk=turno.pk).update(
            creado_en=AHORA - timedelta(hours=25),
        )

        horarios = self.horarios(servicio.pk)

        self.assertIn(time(9), horarios)

    def test_selector_no_libera_pendiente_vencido_que_tiene_comprobante(self):
        servicio = crear_servicio_con_sena(self.negocio)
        turno = self.reservar(time(9), servicio_id=servicio.pk)
        Turno.objects.filter(pk=turno.pk).update(
            creado_en=AHORA - timedelta(hours=25),
            comprobante="comprobantes/proof.pdf",
            estado_comprobante=EstadoComprobante.RECIBIDO,
        )

        horarios = self.horarios(servicio.pk)

        self.assertNotIn(time(9), horarios)

    def test_selector_no_ofrece_servicio_inactivo(self):
        self.servicio.esta_activo = False
        self.servicio.save(update_fields=["esta_activo"])

        with self.assertRaises(ServicioInactivo):
            self.horarios()

    def test_calendario_calcula_disponibilidad_con_hasta_seis_consultas(self):
        with CaptureQueriesContext(connection) as consultas:
            calendario = obtener_calendario_disponibilidad(ahora=AHORA)

        self.assertLessEqual(len(consultas), 6)
        self.assertEqual(calendario["servicio_id"], self.servicio.pk)
        self.assertEqual(len(calendario["dias"]), 21)
        self.assertFalse(calendario["dias"][0]["completo"])

    def test_selector_informa_servicio_inexistente(self):
        with self.assertRaises(EntidadNoEncontrada):
            obtener_horarios_disponibles(
                servicio_id=999,
                fecha=FECHA,
                ahora=AHORA,
            )

    def test_crear_turno_guarda_precio_intervalo_estado_y_cliente(self):
        cliente = nuevo_cliente(email="")

        turno = self.reservar(time(9), cliente=cliente)

        self.assertIsNotNone(cliente.pk)
        self.assertEqual(turno.cliente, cliente)
        self.assertEqual(turno.hora_fin, time(9, 30))
        self.assertEqual(turno.precio_cobrado, Decimal("1000.00"))
        self.assertEqual(turno.estado, EstadoTurno.CONFIRMADO)
        self.assertFalse(turno.notificado)

    def test_crear_turno_con_seña_nace_pendiente_y_copia_el_monto(self):
        self.configurar_sena()

        turno = self.reservar(time(9))

        self.assertEqual(turno.estado, EstadoTurno.PENDIENTE)
        self.assertEqual(turno.monto_sena, Decimal("250.00"))

    def test_sena_opcional_se_toma_solo_si_el_cliente_la_acepta(self):
        self.configurar_sena(ModalidadSena.OPCIONAL)

        turno_sin_sena = self.reservar(time(9))
        turno_con_sena = self.reservar(time(9, 30), abonar_sena=True)

        self.assertEqual(turno_sin_sena.estado, EstadoTurno.CONFIRMADO)
        self.assertEqual(turno_sin_sena.monto_sena, Decimal("0.00"))
        self.assertEqual(turno_con_sena.estado, EstadoTurno.PENDIENTE)
        self.assertEqual(turno_con_sena.monto_sena, Decimal("250.00"))

    def test_reserva_guarda_importe_de_sena_superior_al_minimo(self):
        self.configurar_sena()

        turno = self.reservar(time(9), monto_sena=Decimal("400.00"))

        self.assertEqual(turno.monto_sena, Decimal("400.00"))

    def test_reserva_rechaza_importe_de_sena_fuera_del_rango(self):
        self.configurar_sena()

        for monto_sena in (Decimal("249.99"), Decimal("1000.01")):
            with self.subTest(monto_sena=monto_sena):
                with self.assertRaises(ValidationError):
                    self.reservar(time(9), monto_sena=monto_sena)

        self.assertEqual(Turno.objects.count(), 0)

    def test_crear_turno_cancela_pendiente_vencido_que_solapa(self):
        servicio_con_sena = crear_servicio_con_sena(self.negocio)
        turno_vencido = self.reservar(time(9), servicio_id=servicio_con_sena.pk)
        Turno.objects.filter(pk=turno_vencido.pk).update(
            creado_en=AHORA - timedelta(hours=25),
        )

        nuevo_turno = self.reservar(time(9))

        turno_vencido.refresh_from_db()
        self.assertEqual(turno_vencido.estado, EstadoTurno.CANCELADO)
        self.assertEqual(nuevo_turno.estado, EstadoTurno.CONFIRMADO)

    def test_crear_turno_copia_precio_y_duracion_vigentes(self):
        turno = self.reservar(time(9))
        self.servicio.precio = Decimal("1500.00")
        self.servicio.duracion_servicio = 60
        self.servicio.save()

        turno.refresh_from_db()

        self.assertEqual(turno.precio_cobrado, Decimal("1000.00"))
        self.assertEqual(turno.hora_fin, time(9, 30))

    def test_crear_turno_rechaza_horario_ocupado(self):
        self.reservar(time(9))

        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(9))

    def test_crear_turno_rechaza_solapamiento_parcial(self):
        self.servicio.duracion_servicio = 60
        self.servicio.save(update_fields=["duracion_servicio"])
        cliente = self.crear_cliente()
        crear_turno_directo(
            self.servicio,
            cliente,
            inicio=time(9, 30),
            fin=time(10),
            estado=EstadoTurno.CONFIRMADO,
        )

        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(9))

    def test_crear_turno_rechaza_inicio_fuera_de_la_grilla_de_30_minutos(self):
        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(9, 15))

    def test_reserva_publica_rechaza_horario_con_menos_de_dos_horas(self):
        ahora = AHORA.replace(hour=9, minute=15)

        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(10), ahora=ahora)

    def test_reserva_panel_permite_horario_dentro_de_las_dos_horas(self):
        ahora = AHORA.replace(hour=9, minute=15)

        turno = self.reservar(time(10), ahora=ahora, origen="panel")

        self.assertEqual(turno.hora_inicio, time(10))

    def test_reserva_panel_permite_fecha_mas_alla_del_horizonte_publico(self):
        fecha = FECHA + timedelta(days=28)

        turno = crear_turno(
            servicio_id=self.servicio.pk,
            cliente=self.crear_cliente(),
            fecha=fecha,
            hora_inicio=time(9),
            ahora=AHORA,
            origen="panel",
        )

        self.assertEqual(turno.fecha, fecha)

    def test_crear_turno_rechaza_dia_bloqueado(self):
        self.negocio.dias_bloqueados.create(fecha=FECHA)

        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(9))

    def test_crear_turno_rechaza_horario_fuera_de_atencion(self):
        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(12))

    def test_reserva_fallida_no_guarda_cliente_nuevo(self):
        cliente = nuevo_cliente()

        with self.assertRaises(HorarioNoDisponible):
            self.reservar(time(12), cliente=cliente)

        self.assertIsNone(cliente.pk)
        self.assertEqual(Cliente.objects.count(), 0)

    def test_validar_sena_confirma_turno_pendiente_con_comprobante(self):
        self.configurar_sena()
        turno = self.reservar(time(9))
        self.marcar_comprobante_recibido(turno)
        self.servicio.modalidad_sena = ModalidadSena.OPCIONAL
        self.servicio.save(update_fields=["modalidad_sena"])

        resultado = validar_sena(turno.pk)

        self.assertEqual(resultado.estado, EstadoTurno.CONFIRMADO)
        self.assertTrue(resultado.sena_recibida)
        self.assertEqual(resultado.estado_comprobante, EstadoComprobante.VALIDADO)

    def test_sena_igual_al_precio_marca_el_servicio_como_pagado(self):
        self.configurar_sena(ModalidadSena.OPCIONAL)
        turno = self.reservar(
            time(9),
            abonar_sena=True,
            monto_sena=self.servicio.precio,
        )
        self.marcar_comprobante_recibido(turno)

        turno = validar_sena(turno.pk)

        self.assertTrue(serialize_turn(turno, include_client=False)["servicio_pagado"])

    def test_saldo_pendiente_descuenta_solo_la_sena_validada(self):
        # ADR 0007: seña mayor al mínimo; el saldo baja recién al validarla.

        self.configurar_sena(ModalidadSena.OPCIONAL)
        turno = self.reservar(time(9), abonar_sena=True, monto_sena=Decimal("600.00"))

        saldo = serialize_turn(turno, include_client=False)["saldo_pendiente"]
        self.assertEqual(saldo, "1000.00")

        self.marcar_comprobante_recibido(turno)
        turno = validar_sena(turno.pk)

        saldo = serialize_turn(turno, include_client=False)["saldo_pendiente"]
        self.assertEqual(saldo, "400.00")

    def test_saldo_pendiente_es_cero_para_atendido_y_cancelado(self):
        atendido = self.reservar(time(9))
        atendido = marcar_atendido(atendido.pk)
        cancelado = cancelar_turno(self.reservar(time(11)).pk)

        for turno in (atendido, cancelado):
            serializado = serialize_turn(turno, include_client=False)
            self.assertEqual(serializado["saldo_pendiente"], "0.00")

    def test_saldo_pendiente_sin_sena_es_el_precio_completo(self):
        turno = self.reservar(time(9))

        serializado = serialize_turn(turno, include_client=False)
        self.assertEqual(serializado["saldo_pendiente"], "1000.00")

    def test_validar_sena_rechaza_turno_sin_comprobante(self):
        self.configurar_sena()
        turno = self.reservar(time(9))

        with self.assertRaises(TransicionInvalida):
            validar_sena(turno.pk)

        turno.refresh_from_db()
        self.assertEqual(turno.estado, EstadoTurno.PENDIENTE)
        self.assertFalse(turno.sena_recibida)

    def test_validar_sena_rechaza_turno_con_horario_ya_ocupado(self):
        self.configurar_sena()
        pendiente = self.reservar(time(9))
        Turno.objects.filter(pk=pendiente.pk).update(
            creado_en=AHORA - timedelta(hours=25),
            comprobante="comprobantes/archivo.pdf",
            estado_comprobante=EstadoComprobante.RECIBIDO,
        )
        otro_servicio = crear_servicio(self.negocio, nombre="Otro servicio")
        crear_turno_directo(
            otro_servicio,
            self.crear_cliente(),
            inicio=time(9),
            fin=time(9, 30),
            estado=EstadoTurno.CONFIRMADO,
        )

        with self.assertRaises(HorarioNoDisponible):
            validar_sena(pendiente.pk)

        pendiente.refresh_from_db()
        self.assertEqual(pendiente.estado, EstadoTurno.PENDIENTE)
        self.assertFalse(pendiente.sena_recibida)

    def test_adjuntar_comprobante_rechaza_pendiente_vencido(self):
        self.configurar_sena()
        turno = self.reservar(time(9))
        Turno.objects.filter(pk=turno.pk).update(
            creado_en=AHORA - timedelta(hours=24),
        )

        with self.assertRaisesRegex(TransicionInvalida, "reserva venció"):
            adjuntar_comprobante_publico(
                codigo=turno.codigo_cancelacion,
                archivo=SimpleUploadedFile("a.pdf", b"%PDF-1.7 x"),
                ahora=AHORA,
            )

    def test_marcar_atendido_transiciona_desde_confirmado(self):
        turno = self.reservar(time(9))

        resultado = marcar_atendido(turno.pk)

        self.assertEqual(resultado.estado, EstadoTurno.ATENDIDO)

    def test_no_permite_marcar_pendiente_como_atendido(self):
        self.configurar_sena()
        turno = self.reservar(time(9))

        with self.assertRaises(TransicionInvalida):
            marcar_atendido(turno.pk)

    def test_cancelar_turno_libera_el_horario_y_conserva_el_registro(self):
        turno = self.reservar(time(9))

        resultado = cancelar_turno(turno.pk)

        self.assertEqual(resultado.estado, EstadoTurno.CANCELADO)
        self.assertTrue(Turno.objects.filter(pk=turno.pk).exists())
        self.assertIn(
            time(9),
            self.horarios(),
        )

    def test_no_permite_cancelar_turno_atendido(self):
        turno = self.reservar(time(9))
        marcar_atendido(turno.pk)

        with self.assertRaises(TransicionInvalida):
            cancelar_turno(turno.pk)

    def test_reprogramar_turno_valida_disponibilidad_y_recalcula_fin(self):
        turno = self.reservar(time(9))

        resultado = self.reprogramar(turno, time(10))

        self.assertEqual(resultado.hora_inicio, time(10))
        self.assertEqual(resultado.hora_fin, time(10, 30))
        self.assertEqual(resultado.estado, EstadoTurno.CONFIRMADO)
        self.assertEqual(resultado.precio_cobrado, Decimal("1000.00"))

    def test_reprogramar_turno_excluye_su_propio_intervalo_al_revalidar(self):
        turno = self.reservar(time(9))

        resultado = self.reprogramar(turno, time(9))

        self.assertEqual(resultado.hora_inicio, time(9))

    def test_reprogramar_turno_rechaza_un_intervalo_ocupado(self):
        self.reservar(time(9))
        turno = self.reservar(time(10))

        with self.assertRaises(HorarioNoDisponible):
            self.reprogramar(turno, time(9))

    def test_reprogramar_panel_permite_horario_dentro_de_las_dos_horas(self):
        turno = self.reservar(time(9))

        resultado = self.reprogramar(
            turno, time(10), ahora=AHORA.replace(hour=9, minute=15), origen="panel"
        )

        self.assertEqual(resultado.hora_inicio, time(10))

    def test_no_permite_reprogramar_un_turno_cancelado(self):
        turno = self.reservar(time(9))
        cancelar_turno(turno.pk)

        with self.assertRaises(TransicionInvalida):
            self.reprogramar(turno, time(10))

    def test_libera_turno_pendiente_sin_comprobante_tras_24_horas(self):
        servicio = crear_servicio_con_sena(self.negocio)
        turno = crear_turno_directo(
            servicio,
            self.crear_cliente(),
            inicio=time(9),
            fin=time(9, 30),
            estado=EstadoTurno.PENDIENTE,
            monto_sena=servicio.monto_sena,
        )
        Turno.objects.filter(pk=turno.pk).update(
            creado_en=AHORA - timedelta(hours=25),
        )

        cantidad = liberar_turnos_vencidos(ahora=AHORA)

        turno.refresh_from_db()
        self.assertEqual(cantidad, 1)
        self.assertEqual(turno.estado, EstadoTurno.CANCELADO)
