import re
from io import StringIO
from datetime import time

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings

from reservas.core import reloj
from reservas.models import (
    Descanso,
    DiaBloqueado,
    HorarioAtencion,
    Negocio,
    Profesional,
    Servicio,
    Turno,
    Usuario,
)
from reservas.services.disponibilidad_service import obtener_horarios_disponibles


class CargarDemoPeluqueriaTest(TestCase):
    def assert_escenario_de_la_demo(self):
        """Negocio con 4 servicios y 2 profesionales (ADR 0009, etapa 2):
        Lucía y Martín atienden de lunes a sábado de 9 a 21, con un descanso
        cada uno: 12 franjas y 12 descansos."""
        self.assertEqual(Negocio.objects.count(), 1)
        self.assertEqual(Servicio.objects.count(), 4)
        self.assertEqual(Profesional.objects.count(), 2)
        self.assertEqual(HorarioAtencion.objects.count(), 12)
        self.assertEqual(
            HorarioAtencion.objects.filter(profesional__nombre="Martín").count(), 6
        )
        self.assertEqual(Descanso.objects.count(), 12)
        self.assertEqual(Turno.objects.count(), 3)
        self.assertEqual(DiaBloqueado.objects.count(), 1)
        self.assertEqual(Usuario.objects.count(), 0)

    def test_crea_escenario_y_se_puede_ejecutar_mas_de_una_vez(self):
        call_command("cargar_demo_peluqueria", stdout=StringIO())

        self.assert_escenario_de_la_demo()
        self.assertSetEqual(
            set(Servicio.objects.values_list("modalidad_sena", flat=True).distinct()),
            {"sin_sena", "opcional", "obligatoria"},
        )
        fecha_turnos = Turno.objects.first().fecha
        servicio_alisado = Servicio.objects.get(nombre="Alisado")
        self.assertIn(
            time(15),
            obtener_horarios_disponibles(
                servicio_id=servicio_alisado.pk,
                fecha=fecha_turnos,
                ahora=reloj.ahora(),
            ),
        )

        call_command("cargar_demo_peluqueria", stdout=StringIO())

        self.assert_escenario_de_la_demo()

    def test_reemplaza_la_agenda_de_una_demo_anterior_sin_superponer(self):
        call_command("cargar_demo_peluqueria", stdout=StringIO())
        lucia = Profesional.objects.get(nombre="Lucía")
        vieja = HorarioAtencion.objects.create(
            negocio=lucia.negocio,
            profesional=lucia,
            dia_semana=2,
            hora_inicio=time(15),
            hora_fin=time(20),
        )
        Descanso.objects.create(
            horario=lucia.horarios.get(dia_semana=2, hora_inicio=time(9)),
            hora_inicio=time(11),
            hora_fin=time(11, 30),
        )

        call_command("cargar_demo_peluqueria", stdout=StringIO())

        self.assert_escenario_de_la_demo()
        self.assertFalse(HorarioAtencion.objects.filter(pk=vieja.pk).exists())
        martes = lucia.horarios.get(dia_semana=2)
        self.assertEqual((martes.hora_inicio, martes.hora_fin), (time(9), time(21)))
        self.assertEqual(
            list(martes.descansos.values_list("hora_inicio", "hora_fin")),
            [(time(13), time(14))],
        )

    @override_settings(DEBUG=True)
    def test_crea_usuario_de_panel_demo_y_muestra_clave_solo_al_crearlo(self):
        first_output = StringIO()
        call_command("cargar_demo_peluqueria", stdout=first_output)

        usuario = Usuario.objects.get()
        self.assertEqual(usuario.email, "admin@peluqueria-demo.example.test")
        self.assertEqual(usuario.nombre, "Administración demo")
        self.assertFalse(usuario.is_staff)
        self.assertFalse(usuario.is_superuser)
        password_match = re.search(
            r"Contraseña temporal: (\S+)",
            first_output.getvalue(),
        )
        self.assertIsNotNone(password_match)
        self.assertTrue(usuario.check_password(password_match.group(1)))

        second_output = StringIO()
        call_command("cargar_demo_peluqueria", stdout=second_output)

        self.assertEqual(Usuario.objects.count(), 1)
        self.assertNotIn("Contraseña temporal:", second_output.getvalue())
        self.assertIn("no se modificó", second_output.getvalue())

    @override_settings(DEBUG=False)
    def test_no_crea_usuario_de_panel_demo_fuera_de_debug(self):
        output = StringIO()
        call_command("cargar_demo_peluqueria", stdout=output)

        self.assertEqual(Usuario.objects.count(), 0)
        self.assertIn("No se creó el usuario demo", output.getvalue())

    def test_no_modifica_una_base_que_ya_tiene_otro_negocio(self):
        Negocio.objects.create(nombre="Mi negocio")

        with self.assertRaises(CommandError):
            call_command("cargar_demo_peluqueria", stdout=StringIO())

        self.assertEqual(Negocio.objects.count(), 1)
        self.assertEqual(Servicio.objects.count(), 0)
