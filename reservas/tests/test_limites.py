from datetime import datetime, timedelta, timezone
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from reservas.core.excepciones import IntervaloHorarioInvalido, LimiteFrecuenciaExcedido
from reservas.models import ContadorLimite
from reservas.services.limite_service import (
    consumir_limites_configurados,
    eliminar_limites_configurados,
)

AHORA = datetime(2026, 10, 20, 12, tzinfo=timezone.utc)


@override_settings(
    LIMITES_FRECUENCIA={
        "login": {"max_intentos": 2, "ventana_segundos": 900},
    }
)
class LimitesFrecuenciaTest(TestCase):
    def test_limite_bloquea_tras_el_maximo_y_no_guarda_el_identificador(self):
        restricciones = [("login", "email", "persona@example.com")]
        for _ in range(2):
            consumir_limites_configurados(
                ahora=AHORA,
                restricciones=restricciones,
            )

        with self.assertRaises(LimiteFrecuenciaExcedido) as contexto:
            consumir_limites_configurados(
                ahora=AHORA,
                restricciones=restricciones,
            )

        self.assertGreater(contexto.exception.segundos_para_reintentar, 0)
        self.assertEqual(ContadorLimite.objects.count(), 1)
        self.assertNotIn(
            "persona@example.com",
            ContadorLimite.objects.get().clave,
        )

    def test_identificadores_distintos_tienen_contadores_independientes(self):
        for identificador in ("primera@example.com", "segunda@example.com"):
            consumir_limites_configurados(
                ahora=AHORA,
                restricciones=[("login", "email", identificador)],
            )
        self.assertEqual(ContadorLimite.objects.count(), 2)

    def test_eliminar_limite_reinicia_todas_sus_ventanas(self):
        restricciones = [("login", "email", "persona@example.com")]
        consumir_limites_configurados(
            ahora=AHORA,
            restricciones=restricciones,
        )

        cantidad = eliminar_limites_configurados(restricciones=restricciones)

        self.assertEqual(cantidad, 1)
        self.assertFalse(ContadorLimite.objects.exists())

    def test_rechaza_reloj_sin_zona_horaria(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            consumir_limites_configurados(
                ahora=datetime(2026, 10, 20, 12),
                restricciones=[("login", "email", "persona@example.com")],
            )

    def test_comando_elimina_contadores_de_mas_de_48_horas(self):
        ContadorLimite.objects.create(
            clave="a" * 64,
            inicio_ventana=AHORA - timedelta(hours=49),
        )
        ContadorLimite.objects.create(
            clave="b" * 64,
            inicio_ventana=AHORA - timedelta(hours=47),
        )

        with (
            patch("reservas.core.reloj.ahora", return_value=AHORA),
            StringIO() as salida,
        ):
            call_command("limpiar_contadores_limite", stdout=salida)

        self.assertEqual(ContadorLimite.objects.count(), 1)
        self.assertEqual(ContadorLimite.objects.get().clave, "b" * 64)
