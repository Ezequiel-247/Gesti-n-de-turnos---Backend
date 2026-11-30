"""ADR 0009, etapa 3: reservas, disponibilidad y reprogramación por profesional."""

import json
from datetime import time
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from reservas.core.excepciones import HorarioNoDisponible, ProfesionalNoDisponible
from reservas.models import DiaBloqueado, Profesional
from reservas.services.disponibilidad_service import obtener_calendario_disponibilidad
from reservas.services.turno_service import reprogramar_turno

from .fabricas import (
    AHORA,
    FECHA,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_usuario,
    fijar_reloj,
    nuevo_cliente,
    reservar,
)


class EscenarioConDosProfesionales(TestCase):
    """Lucía y Martín hacen cortes y atienden el día de `FECHA` de 9 a 12."""

    def setUp(self):
        self.negocio = crear_negocio(telefono="+5491112345678")
        self.corte = crear_servicio(self.negocio, nombre="Corte")
        self.lucia = self.crear_profesional("Lucía")
        self.martin = self.crear_profesional("Martín")

    def crear_profesional(self, nombre, **campos):
        profesional = Profesional.objects.create(
            negocio=self.negocio, nombre=nombre, **campos
        )
        profesional.servicios.add(self.corte)
        crear_horario(self.negocio, profesional=profesional)
        return profesional

    def reservar_con(self, profesional, hora=time(9), **opciones):
        return reservar(
            self.corte, hora_inicio=hora, profesional_id=profesional.pk, **opciones
        )


class ReservaPorProfesionalTest(EscenarioConDosProfesionales):
    def test_dos_profesionales_atienden_a_la_misma_hora(self):
        # PROF-04 / RN-22
        del_martin = self.reservar_con(self.martin)
        de_lucia = self.reservar_con(self.lucia, cliente=nuevo_cliente(nombre="Bea"))

        self.assertEqual(del_martin.profesional, self.martin)
        self.assertEqual(de_lucia.profesional, self.lucia)
        with self.assertRaises(HorarioNoDisponible):
            self.reservar_con(self.lucia, cliente=nuevo_cliente(nombre="Caro"))

    def test_con_varios_profesionales_hay_que_elegir_uno(self):
        # RN-20: no existe "cualquiera disponible".
        with self.assertRaises(ValidationError):
            reservar(self.corte)

    def test_rechaza_profesional_inactivo_ajeno_o_que_no_hace_el_servicio(self):
        # PROF-02 (con dos activos, para no caer en la agenda única)
        inactiva = self.crear_profesional("Inés", esta_activo=False)
        coloracion = crear_servicio(self.negocio, nombre="Coloración")
        ajeno = Profesional.objects.create(negocio=crear_negocio("Otro"), nombre="X")

        casos = (
            (self.corte, inactiva.pk),
            (coloracion, self.lucia.pk),
            (self.corte, ajeno.pk),
        )
        for servicio, profesional_id in casos:
            with self.subTest(servicio=servicio.nombre, profesional=profesional_id):
                with self.assertRaises(ProfesionalNoDisponible):
                    reservar(servicio, profesional_id=profesional_id)

    def test_agenda_unica_atiende_todos_los_servicios(self):
        # ADR 0009: con un solo profesional activo no hace falta asignarle servicios.
        self.martin.esta_activo = False
        self.martin.save(update_fields=["esta_activo"])
        nuevo = crear_servicio(self.negocio, nombre="Nuevo")

        turno = reservar(nuevo)

        self.assertEqual(turno.profesional, self.lucia)

    def test_el_bloqueo_de_un_profesional_no_afecta_al_otro(self):
        # PROF-03 / RN-21
        DiaBloqueado.objects.create(
            negocio=self.negocio, profesional=self.lucia, fecha=FECHA
        )

        turno = self.reservar_con(self.martin)

        self.assertEqual(turno.profesional, self.martin)
        with self.assertRaises(HorarioNoDisponible):
            self.reservar_con(self.lucia, cliente=nuevo_cliente(nombre="Bea"))

    def test_reprograma_con_otro_profesional(self):
        # RN-25
        turno = self.reservar_con(self.lucia)
        self.reservar_con(
            self.martin, hora=time(10), cliente=nuevo_cliente(nombre="Bea")
        )

        reprogramado = reprogramar_turno(
            turno_id=turno.pk,
            fecha=FECHA,
            hora_inicio=time(9),
            ahora=AHORA,
            origen="panel",
            profesional_id=self.martin.pk,
        )

        self.assertEqual(reprogramado.profesional, self.martin)
        with self.assertRaises(HorarioNoDisponible):
            reprogramar_turno(
                turno_id=turno.pk,
                fecha=FECHA,
                hora_inicio=time(10),
                ahora=AHORA,
                origen="panel",
            )

    def test_calendario_por_profesional(self):
        # RN-24: completo para Lucía; con lugar para Martín y sin elegir.
        DiaBloqueado.objects.create(
            negocio=self.negocio, profesional=self.lucia, fecha=FECHA
        )

        def primer_dia(**elegidos):
            calendario = obtener_calendario_disponibilidad(
                ahora=AHORA, servicio_id=self.corte.pk, **elegidos
            )
            return calendario["dias"][0]["completo"]

        self.assertTrue(primer_dia(profesional_id=self.lucia.pk))
        self.assertFalse(primer_dia(profesional_id=self.martin.pk))
        self.assertFalse(primer_dia())


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class EscenarioDeApi(EscenarioConDosProfesionales):
    """Agrega la cuenta del panel y la reserva pública por HTTP."""

    def setUp(self):
        super().setUp()
        self.usuario = crear_usuario(self.negocio)

    def reservar_por_api(self, **cambios):
        datos = {
            "servicio": self.corte.pk,
            "fecha": FECHA.isoformat(),
            "hora_inicio": "09:00",
            "nombre": "Ana",
            "apellido": "Pérez",
            "telefono": "1112345678",
            "email": "ana@example.com",
        }
        with fijar_reloj():
            return self.client.post(
                reverse("reservas:reservar"),
                data=json.dumps(datos | cambios),
                content_type="application/json",
            )


class ApiPorProfesionalTest(EscenarioDeApi):
    def test_reserva_publica_con_profesional(self):
        respuesta = self.reservar_por_api(profesional=self.martin.pk)
        sin_elegir = self.reservar_por_api(hora_inicio="10:00")

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turno"]["profesional"]["nombre"], "Martín")
        self.assertEqual(sin_elegir.status_code, 400)

    def test_profesional_que_no_atiende_responde_409(self):
        coloracion = crear_servicio(self.negocio, nombre="Coloración")

        respuesta = self.reservar_por_api(
            servicio=coloracion.pk, profesional=self.lucia.pk
        )

        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()["error"]["code"], "professional_unavailable")

    def test_horarios_publicos_por_profesional(self):
        self.reservar_con(self.lucia)

        with fijar_reloj():
            respuesta = self.client.get(
                reverse("reservas:horarios_disponibles"),
                {
                    "servicio_id": self.corte.pk,
                    "fecha": FECHA.isoformat(),
                    "profesional_id": self.lucia.pk,
                },
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn("09:00", respuesta.json()["horarios"])

    def test_servicios_publicos_incluyen_profesionales(self):
        # RF-27
        respuesta = self.client.get(reverse("reservas:servicios_publicos"))

        profesionales = respuesta.json()["profesionales"]
        self.assertEqual([p["nombre"] for p in profesionales], ["Lucía", "Martín"])
        self.assertEqual(profesionales[0]["servicios"], [self.corte.pk])

    def test_servicios_publicos_no_ofrecen_profesionales_sin_horarios(self):
        # Sin franjas no tendría días para reservar.
        sin_horarios = Profesional.objects.create(negocio=self.negocio, nombre="León")
        sin_horarios.servicios.add(self.corte)

        respuesta = self.client.get(reverse("reservas:servicios_publicos"))

        nombres = [p["nombre"] for p in respuesta.json()["profesionales"]]
        self.assertEqual(nombres, ["Lucía", "Martín"])

    def test_panel_filtra_agenda_por_profesional_y_exporta_la_columna(self):
        # RF-28 y RN-26
        self.reservar_con(self.lucia)
        self.reservar_con(self.martin, cliente=nuevo_cliente(nombre="Bea"))
        self.client.force_login(self.usuario)

        agenda = self.client.get(
            reverse("reservas:panel_agenda"),
            {"fecha": FECHA.isoformat(), "profesional": self.martin.pk},
        )
        excel = self.client.get(
            reverse("reservas:exportar_turnos_panel"),
            {"desde": FECHA.isoformat(), "hasta": FECHA.isoformat()},
        )

        turnos = agenda.json()["turnos"]
        self.assertEqual([t["profesional"]["nombre"] for t in turnos], ["Martín"])
        hoja = load_workbook(BytesIO(excel.content), read_only=True).active
        encabezados = [celda.value for celda in hoja[1]]
        self.assertIn("Profesional", encabezados)

    def test_no_se_elimina_un_profesional_con_turnos(self):
        # RN-18: se desactiva en lugar de borrarse.
        self.reservar_con(self.lucia)
        self.client.force_login(self.usuario)

        respuesta = self.client.delete(
            reverse(
                "reservas:profesional_panel", kwargs={"profesional_id": self.lucia.pk}
            )
        )

        self.assertEqual(respuesta.status_code, 409)
        self.assertTrue(Profesional.objects.filter(pk=self.lucia.pk).exists())


class MigracionTurnoProfesionalTest(TransactionTestCase):
    """PROF-01: la migración 0011 asigna los turnos existentes."""

    ANTES = [("reservas", "0010_agenda_por_profesional")]
    DESPUES = [("reservas", "0011_turno_profesional")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_los_turnos_existentes_pasan_al_profesional_principal(self):
        apps = self.migrar(self.ANTES)
        negocio = apps.get_model("reservas", "Negocio").objects.create(nombre="N")
        servicio = apps.get_model("reservas", "Servicio").objects.create(
            negocio=negocio, nombre="Corte", duracion_servicio=30, precio=1000
        )
        cliente = apps.get_model("reservas", "Cliente").objects.create(
            nombre="Ana", apellido="Pérez", telefono="1112345678"
        )
        apps.get_model("reservas", "Turno").objects.create(
            cliente=cliente,
            servicio=servicio,
            fecha=FECHA,
            hora_inicio=time(9),
            hora_fin=time(9, 30),
            estado="confirmado",
            precio_cobrado=1000,
        )

        apps = self.migrar(self.DESPUES)

        turno = apps.get_model("reservas", "Turno").objects.get()
        self.assertEqual(turno.profesional.nombre, "Profesional principal")
        self.assertEqual(turno.profesional.negocio_id, negocio.pk)
