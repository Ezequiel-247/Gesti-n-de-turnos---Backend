"""ADR 0009, etapa 2: franjas y bloqueos por profesional (RN-21)."""

import json
from datetime import time

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from reservas.models import DiaBloqueado, HorarioAtencion, Profesional
from reservas.services.disponibilidad_service import obtener_horarios_disponibles

from .fabricas import (
    AHORA,
    FECHA,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_usuario,
)

URL_HORARIOS = "reservas:horarios_panel"
URL_BLOQUEOS = "reservas:dias_bloqueados_panel"


class AgendaPorProfesionalTest(TestCase):
    def setUp(self):
        self.negocio = crear_negocio()
        self.lucia = Profesional.objects.create(negocio=self.negocio, nombre="Lucía")
        self.client.force_login(crear_usuario(self.negocio))

    def post(self, nombre_url, datos):
        return self.client.post(
            reverse(nombre_url), data=json.dumps(datos), content_type="application/json"
        )

    def franja(self, **cambios):
        datos = {"dia_semana": 1, "hora_inicio": "09:00", "hora_fin": "12:00"}
        return self.post(URL_HORARIOS, datos | cambios)

    def segundo_profesional(self):
        return Profesional.objects.create(negocio=self.negocio, nombre="Martín")

    def test_sin_profesional_la_franja_es_del_unico_del_negocio(self):
        respuesta = self.franja()

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["horario"]["profesional_id"], self.lucia.pk)

    def test_con_varios_profesionales_hay_que_indicar_cual(self):
        self.segundo_profesional()

        respuesta = self.franja()

        self.assertEqual(respuesta.status_code, 400)
        self.assertFalse(HorarioAtencion.objects.exists())

    def test_profesionales_distintos_pueden_atender_a_la_misma_hora(self):
        martin = self.segundo_profesional()

        primera = self.franja(profesional=self.lucia.pk)
        de_otro = self.franja(profesional=martin.pk)
        superpuesta = self.franja(
            profesional=self.lucia.pk, hora_inicio="11:00", hora_fin="13:00"
        )

        self.assertEqual(primera.status_code, 201)
        self.assertEqual(de_otro.status_code, 201)
        self.assertEqual(superpuesta.status_code, 400)

    def test_rechaza_profesional_de_otro_negocio(self):
        ajeno = Profesional.objects.create(negocio=crear_negocio("Otro"), nombre="X")

        respuesta = self.franja(profesional=ajeno.pk)

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("profesional", respuesta.json()["error"]["fields"])

    def test_lista_las_franjas_filtradas_por_profesional(self):
        martin = self.segundo_profesional()
        crear_horario(self.negocio, profesional=self.lucia)
        crear_horario(self.negocio, profesional=martin, inicio=time(14), fin=time(18))

        respuesta = self.client.get(reverse(URL_HORARIOS), {"profesional": martin.pk})

        horarios = respuesta.json()["horarios"]
        self.assertEqual([h["profesional_id"] for h in horarios], [martin.pk])

    def test_bloqueos_del_local_y_del_profesional_conviven_sin_repetirse(self):
        fecha = FECHA.isoformat()

        del_local = self.post(URL_BLOQUEOS, {"fecha": fecha})
        del_profesional = self.post(
            URL_BLOQUEOS, {"fecha": fecha, "profesional": self.lucia.pk}
        )
        local_repetido = self.post(URL_BLOQUEOS, {"fecha": fecha})
        profesional_repetido = self.post(
            URL_BLOQUEOS, {"fecha": fecha, "profesional": self.lucia.pk}
        )

        self.assertEqual(del_local.status_code, 201)
        self.assertIsNone(del_local.json()["dia_bloqueado"]["profesional_id"])
        self.assertEqual(del_profesional.status_code, 201)
        self.assertEqual(
            del_profesional.json()["dia_bloqueado"]["profesional_id"], self.lucia.pk
        )
        self.assertEqual(local_repetido.status_code, 400)
        self.assertEqual(profesional_repetido.status_code, 400)

    def test_el_bloqueo_de_un_profesional_solo_quita_sus_horarios(self):
        # PROF-03 (etapa 3): antes el bloqueo de un profesional no tenía efecto.
        servicio = crear_servicio(self.negocio)
        martin = self.segundo_profesional()
        for profesional in (self.lucia, martin):
            profesional.servicios.add(servicio)
            crear_horario(self.negocio, profesional=profesional)
        DiaBloqueado.objects.create(
            negocio=self.negocio, profesional=self.lucia, fecha=FECHA
        )

        def horarios(profesional):
            return obtener_horarios_disponibles(
                servicio_id=servicio.pk,
                fecha=FECHA,
                ahora=AHORA,
                profesional_id=profesional.pk,
            )

        self.assertEqual(horarios(self.lucia), [])
        self.assertTrue(horarios(martin))

    def test_el_bloqueo_del_local_quita_los_horarios_de_todos(self):
        servicio = crear_servicio(self.negocio)
        crear_horario(self.negocio, profesional=self.lucia)
        DiaBloqueado.objects.create(negocio=self.negocio, fecha=FECHA)

        horarios = obtener_horarios_disponibles(
            servicio_id=servicio.pk, fecha=FECHA, ahora=AHORA
        )

        self.assertEqual(horarios, [])


class MigracionAgendaPorProfesionalTest(TransactionTestCase):
    """PROF-01: la migración 0010 asigna las franjas existentes."""

    ANTES = [("reservas", "0009_profesional_principal")]
    DESPUES = [("reservas", "0010_agenda_por_profesional")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_las_franjas_existentes_pasan_al_profesional_principal(self):
        apps = self.migrar(self.ANTES)
        Negocio = apps.get_model("reservas", "Negocio")
        Horario = apps.get_model("reservas", "HorarioAtencion")
        negocio = Negocio.objects.create(nombre="Peluquería")
        Horario.objects.create(
            negocio=negocio, dia_semana=1, hora_inicio=time(9), hora_fin=time(12)
        )

        apps = self.migrar(self.DESPUES)

        Horario = apps.get_model("reservas", "HorarioAtencion")
        horario = Horario.objects.get(negocio_id=negocio.pk)
        self.assertEqual(horario.profesional.nombre, "Profesional principal")
        self.assertEqual(horario.profesional.negocio_id, negocio.pk)
