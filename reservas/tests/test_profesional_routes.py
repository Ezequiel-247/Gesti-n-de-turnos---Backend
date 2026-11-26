import json
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from reservas.models import Profesional

from .fabricas import crear_negocio, crear_servicio, crear_usuario


class ProfesionalesPanelTest(TestCase):
    """RF-24, RF-25, RN-18, RN-19 (ADR 0009, etapa 1)."""

    def setUp(self):
        self.negocio = crear_negocio("Peluquería")
        self.usuario = crear_usuario(self.negocio)
        self.corte = crear_servicio(self.negocio, nombre="Corte")
        self.color = crear_servicio(self.negocio, nombre="Coloración")
        self.otro_negocio = crear_negocio("Otro local")
        self.servicio_ajeno = crear_servicio(self.otro_negocio, nombre="Ajeno")
        self.client.force_login(self.usuario)

    def enviar(self, metodo, url, datos):
        return getattr(self.client, metodo)(
            url, data=json.dumps(datos), content_type="application/json"
        )

    def url_detalle(self, profesional_id):
        return reverse(
            "reservas:profesional_panel",
            kwargs={"profesional_id": profesional_id},
        )

    def test_crea_profesional_activo_con_sus_servicios(self):
        respuesta = self.enviar(
            "post",
            reverse("reservas:profesionales_panel"),
            {"nombre": "Lucía", "servicios": [self.corte.pk, self.color.pk]},
        )

        self.assertEqual(respuesta.status_code, 201)
        profesional = respuesta.json()["profesional"]
        self.assertEqual(profesional["nombre"], "Lucía")
        self.assertTrue(profesional["activo"])
        self.assertEqual(
            profesional["servicios"], sorted([self.corte.pk, self.color.pk])
        )

    def test_lista_solo_profesionales_del_negocio(self):
        Profesional.objects.create(negocio=self.negocio, nombre="Lucía")
        Profesional.objects.create(negocio=self.otro_negocio, nombre="Ajena")

        respuesta = self.client.get(reverse("reservas:profesionales_panel"))

        nombres = [p["nombre"] for p in respuesta.json()["profesionales"]]
        self.assertEqual(nombres, ["Lucía"])

    def test_actualizacion_parcial_conserva_los_campos_no_enviados(self):
        profesional = Profesional.objects.create(negocio=self.negocio, nombre="Lucía")
        profesional.servicios.set([self.corte])

        respuesta = self.enviar(
            "patch", self.url_detalle(profesional.pk), {"esta_activo": False}
        )
        reasignacion = self.enviar(
            "patch", self.url_detalle(profesional.pk), {"servicios": [self.color.pk]}
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.json()["profesional"]["activo"])
        self.assertEqual(respuesta.json()["profesional"]["servicios"], [self.corte.pk])
        self.assertEqual(
            reasignacion.json()["profesional"]["servicios"], [self.color.pk]
        )
        self.assertEqual(reasignacion.json()["profesional"]["nombre"], "Lucía")

    def test_rechaza_servicio_de_otro_negocio(self):
        respuesta = self.enviar(
            "post",
            reverse("reservas:profesionales_panel"),
            {"nombre": "Lucía", "servicios": [self.servicio_ajeno.pk]},
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("servicios", respuesta.json()["error"]["fields"])
        self.assertFalse(Profesional.objects.exists())

    def test_rechaza_nombre_repetido_en_el_mismo_negocio(self):
        Profesional.objects.create(negocio=self.negocio, nombre="Lucía")
        Profesional.objects.create(negocio=self.otro_negocio, nombre="Martín")

        repetido = self.enviar(
            "post", reverse("reservas:profesionales_panel"), {"nombre": "Lucía"}
        )
        en_otro_negocio = self.enviar(
            "post", reverse("reservas:profesionales_panel"), {"nombre": "Martín"}
        )

        self.assertEqual(repetido.status_code, 400)
        self.assertEqual(en_otro_negocio.status_code, 201)

    def test_profesional_de_otro_negocio_responde_404(self):
        ajeno = Profesional.objects.create(negocio=self.otro_negocio, nombre="Ajena")

        edicion = self.enviar("patch", self.url_detalle(ajeno.pk), {"nombre": "X"})
        borrado = self.client.delete(self.url_detalle(ajeno.pk))

        self.assertEqual(edicion.status_code, 404)
        self.assertEqual(borrado.status_code, 404)
        ajeno.refresh_from_db()
        self.assertEqual(ajeno.nombre, "Ajena")

    def test_elimina_profesional(self):
        profesional = Profesional.objects.create(negocio=self.negocio, nombre="Lucía")

        respuesta = self.client.delete(self.url_detalle(profesional.pk))

        self.assertEqual(respuesta.status_code, 204)
        self.assertFalse(Profesional.objects.filter(pk=profesional.pk).exists())

    def test_rutas_de_profesionales_exigen_sesion(self):
        self.client.logout()

        lectura = self.client.get(reverse("reservas:profesionales_panel"))
        escritura = self.enviar(
            "post", reverse("reservas:profesionales_panel"), {"nombre": "Lucía"}
        )

        self.assertEqual(lectura.status_code, 401)
        self.assertIn(escritura.status_code, (401, 403))
        self.assertFalse(Profesional.objects.exists())


class MigracionProfesionalPrincipalTest(TransactionTestCase):
    """PROF-01: la migración 0009 conserva la agenda existente."""

    ANTES = [("reservas", "0008_profesional")]
    DESPUES = [("reservas", "0009_profesional_principal")]

    def migrar(self, destino):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(destino)
        return executor.loader.project_state(destino).apps

    def tearDown(self):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_crea_un_profesional_por_negocio_con_todos_sus_servicios(self):
        apps = self.migrar(self.ANTES)
        Negocio = apps.get_model("reservas", "Negocio")
        Servicio = apps.get_model("reservas", "Servicio")
        negocio = Negocio.objects.create(nombre="Peluquería")
        for nombre in ("Corte", "Coloración"):
            Servicio.objects.create(
                negocio=negocio,
                nombre=nombre,
                duracion_servicio=30,
                precio=Decimal("1000.00"),
            )

        apps = self.migrar(self.DESPUES)

        Profesional = apps.get_model("reservas", "Profesional")
        profesionales = Profesional.objects.filter(negocio_id=negocio.pk)
        self.assertEqual(profesionales.count(), 1)
        self.assertEqual(profesionales.get().nombre, "Profesional principal")
        self.assertEqual(profesionales.get().servicios.count(), 2)
