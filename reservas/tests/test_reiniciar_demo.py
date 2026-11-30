from datetime import datetime
from io import StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from reservas.core.validadores import validar_comprobante
from reservas.demo.semilla import EMAIL_CUENTA_DEMO, comprobante_pdf
from reservas.models import (
    Cliente,
    EstadoComprobante,
    EstadoTurno,
    Negocio,
    Servicio,
    Turno,
    Usuario,
)
from reservas.tests.fabricas import ZONA_HORARIA, crear_negocio, fijar_reloj

# Miércoles al mediodía: hay turnos pasados, de hoy y de los próximos días.
AHORA = datetime(2026, 10, 21, 12, tzinfo=ZONA_HORARIA)
CLAVE_DEMO = "ClaveDeLaDemo-2026"


def reiniciar(*argumentos: str) -> str:
    salida = StringIO()
    with fijar_reloj(AHORA):
        call_command("reiniciar_demo", *argumentos, stdout=salida)
    return salida.getvalue()


@override_settings(DEMO_MODE=True, DEBUG=False, DEMO_PANEL_PASSWORD=CLAVE_DEMO)
class ReiniciarDemoTest(TestCase):
    def tearDown(self):
        # Los comprobantes se guardan en el almacenamiento privado real.
        for turno in Turno.objects.exclude(comprobante=""):
            turno.comprobante.delete(save=False)

    def test_carga_semanas_de_actividad_con_todos_los_casos(self):
        reiniciar("--borrar-todo")

        hoy = AHORA.date()
        turnos = Turno.objects.all()
        self.assertEqual(Negocio.objects.count(), 1)
        self.assertTrue(Servicio.objects.filter(esta_activo=False).exists())
        self.assertTrue(turnos.filter(fecha__lt=hoy, estado=EstadoTurno.ATENDIDO))
        self.assertTrue(turnos.filter(fecha__lt=hoy, estado=EstadoTurno.CANCELADO))
        self.assertTrue(turnos.filter(fecha=hoy))
        self.assertTrue(turnos.filter(fecha__gt=hoy, estado=EstadoTurno.CONFIRMADO))
        por_validar = turnos.filter(
            estado=EstadoTurno.PENDIENTE, estado_comprobante=EstadoComprobante.RECIBIDO
        )
        self.assertTrue(por_validar.exclude(comprobante=""))
        self.assertTrue(turnos.filter(estado=EstadoTurno.PENDIENTE, comprobante=""))
        self.assertTrue(Cliente.objects.exclude(reservado_por=""))

    def test_un_profesional_no_tiene_turnos_superpuestos(self):
        reiniciar("--borrar-todo")

        activos = Turno.objects.exclude(estado=EstadoTurno.CANCELADO)
        for turno in activos:
            with self.subTest(turno=turno.pk):
                superpuestos = activos.filter(
                    profesional=turno.profesional,
                    fecha=turno.fecha,
                    hora_inicio__lt=turno.hora_fin,
                    hora_fin__gt=turno.hora_inicio,
                ).exclude(pk=turno.pk)
                self.assertFalse(superpuestos.exists())

    def test_se_puede_repetir_y_vuelve_al_mismo_estado(self):
        reiniciar("--borrar-todo")
        primera = list(Turno.objects.values_list("fecha", "hora_inicio", "estado"))
        Servicio.objects.filter(nombre="Barba").update(
            nombre="Cambiado por un visitante"
        )

        reiniciar("--borrar-todo")

        segunda = list(Turno.objects.values_list("fecha", "hora_inicio", "estado"))
        self.assertEqual(sorted(primera), sorted(segunda))
        self.assertTrue(Servicio.objects.filter(nombre="Barba").exists())
        self.assertEqual(Negocio.objects.count(), 1)

    def test_la_cuenta_demo_entra_con_la_clave_configurada(self):
        reiniciar("--borrar-todo")

        usuario = Usuario.objects.get(email=EMAIL_CUENTA_DEMO)
        self.assertTrue(usuario.check_password(CLAVE_DEMO))
        self.assertFalse(usuario.is_superuser)

    def test_exige_confirmacion(self):
        with self.assertRaisesMessage(CommandError, "--borrar-todo"):
            reiniciar()

    @override_settings(DEMO_MODE=False, DEBUG=False)
    def test_fuera_de_modo_demo_no_borra_nada(self):
        crear_negocio(nombre="Peluquería Demo")

        with self.assertRaisesMessage(CommandError, "DJANGO_DEMO_MODE"):
            reiniciar("--borrar-todo")
        self.assertEqual(Negocio.objects.count(), 1)

    def test_no_borra_una_instalacion_real(self):
        crear_negocio(nombre="Barbería de un cliente")

        with self.assertRaisesMessage(CommandError, "otro negocio"):
            reiniciar("--borrar-todo")
        self.assertTrue(Negocio.objects.filter(nombre="Barbería de un cliente"))


class ComprobanteDemoTest(TestCase):
    def test_es_un_pdf_que_pasa_la_validacion_de_comprobantes(self):
        archivo = SimpleUploadedFile("comprobante.pdf", comprobante_pdf(15000))

        self.assertEqual(validar_comprobante(archivo), "comprobante.pdf")
