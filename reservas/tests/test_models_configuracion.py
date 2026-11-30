import json
import os
import subprocess
import sys
import tempfile
from datetime import date, time
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from reservas.models import (
    Descanso,
    DiaBloqueado,
    EstadoTurno,
    HorarioAtencion,
    ModalidadSena,
    Negocio,
    Turno,
    generar_codigo_cancelacion,
    ruta_comprobante,
)

from .fabricas import (
    CLAVE,
    crear_cliente,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_usuario,
    profesional_principal,
)

LEER_DEBUG = "from django.conf import settings; settings.DEBUG"
ENTORNO_DE_PRODUCCION = {
    "DJANGO_SETTINGS_MODULE": "config.settings_prod",
    "DJANGO_SECRET_KEY": "test-only-secret-key-for-production-settings-1234567890",
    "DJANGO_ALLOWED_HOSTS": "reservas.example.com",
}
POSTGRES_CON_SSL = "postgresql://usuario:clave@localhost:5432/reservas?sslmode=require"


class ModelosBaseTest(TestCase):
    def setUp(self):
        self.negocio = crear_negocio()

    def datos_de_turno(self, **cambios):
        """Campos de un turno válido del 1/12/2026, para probar la base."""
        datos = {
            "cliente": crear_cliente(),
            "servicio": crear_servicio(self.negocio, precio="100.00"),
            "profesional": profesional_principal(self.negocio),
            "fecha": date(2026, 12, 1),
            "hora_inicio": time(10),
            "hora_fin": time(10, 30),
            "estado": EstadoTurno.CONFIRMADO,
            "precio_cobrado": Decimal("100.00"),
        }
        return datos | cambios

    def test_usuario_inicia_sesion_con_email_y_guarda_hash(self):
        usuario = crear_usuario(self.negocio, email="admin@example.com", nombre="Admin")

        self.assertEqual(get_user_model().USERNAME_FIELD, "email")
        self.assertTrue(usuario.check_password(CLAVE))
        self.assertNotEqual(usuario.password, CLAVE)

    def test_manager_crea_superusuario_con_permisos_de_administracion(self):
        usuario = get_user_model().objects.create_superuser(
            email="root@example.com",
            password="OtraClaveSegura-456",
            nombre="Admin",
            negocio=self.negocio.pk,
        )

        self.assertTrue(usuario.is_staff)
        self.assertTrue(usuario.is_superuser)
        self.assertTrue(usuario.is_active)
        self.assertEqual(usuario.negocio, self.negocio)

    def test_usuario_se_asocia_al_negocio(self):
        usuario = crear_usuario(self.negocio, email="admin@example.com", nombre="Admin")
        self.assertEqual(usuario.negocio, self.negocio)

    def test_plazo_cero_y_segundo_usuario_se_rechazan(self):
        self.assertIsNone(self.negocio.plazo_cancelacion_horas)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Negocio.objects.create(nombre="Inválido", plazo_cancelacion_horas=0)

        crear_usuario(self.negocio, email="admin@example.com", nombre="Admin")

        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_usuario(self.negocio, email="otro@example.com", nombre="Otro")

    def test_servicio_rechaza_duracion_no_positiva_en_base(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_servicio(self.negocio, duracion=0, precio="100.00")

    def test_servicio_rechaza_precio_negativo_en_base(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_servicio(self.negocio, precio="-1.00")

    def test_servicio_rechaza_montos_de_sena_incoherentes_en_base(self):
        for modalidad, monto in (
            (ModalidadSena.SIN_SENA, Decimal("1.00")),
            (ModalidadSena.OPCIONAL, Decimal("0.00")),
            (ModalidadSena.OBLIGATORIA, Decimal("100.01")),
            (ModalidadSena.OBLIGATORIA, Decimal("-1.00")),
        ):
            with self.subTest(modalidad=modalidad, monto=monto):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    crear_servicio(
                        self.negocio,
                        precio="100.00",
                        modalidad_sena=modalidad,
                        monto_sena=monto,
                    )

    def test_servicio_admite_sena_igual_al_precio(self):
        servicio = crear_servicio(
            self.negocio,
            nombre="Coloración",
            duracion=90,
            precio="100.00",
            modalidad_sena=ModalidadSena.OPCIONAL,
            monto_sena=Decimal("100.00"),
        )

        self.assertEqual(servicio.monto_sena, servicio.precio)

    def test_admite_varias_franjas_de_atencion_en_un_mismo_dia(self):
        primera = crear_horario(self.negocio, dia=1)
        segunda = crear_horario(self.negocio, dia=1, inicio=time(14), fin=time(18))

        self.assertEqual(
            list(HorarioAtencion.objects.filter(dia_semana=1)),
            [primera, segunda],
        )

    def test_horario_rechaza_dia_de_semana_fuera_de_rango(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_horario(self.negocio, dia=8)

    def test_horario_rechaza_fin_anterior_o_igual_al_inicio(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            crear_horario(self.negocio, dia=1, inicio=time(12), fin=time(12))

    def test_descanso_rechaza_rango_invalido(self):
        horario = crear_horario(self.negocio, dia=1, fin=time(17))

        with self.assertRaises(IntegrityError), transaction.atomic():
            Descanso.objects.create(
                horario=horario, hora_inicio=time(13), hora_fin=time(12)
            )

    def test_dia_bloqueado_es_unico_por_negocio_y_fecha(self):
        fecha_bloqueada = date(2026, 12, 25)
        DiaBloqueado.objects.create(negocio=self.negocio, fecha=fecha_bloqueada)

        with self.assertRaises(IntegrityError), transaction.atomic():
            DiaBloqueado.objects.create(negocio=self.negocio, fecha=fecha_bloqueada)

    def test_turno_conserva_el_precio_y_intervalo_almacenados(self):
        servicio = crear_servicio(self.negocio, duracion=45, precio="1250.00")
        turno = Turno.objects.create(
            **self.datos_de_turno(
                servicio=servicio,
                hora_fin=time(10, 45),
                precio_cobrado=Decimal("1250.00"),
            )
        )

        self.assertEqual(turno.hora_fin, time(10, 45))
        self.assertEqual(turno.precio_cobrado, Decimal("1250.00"))
        self.assertEqual(len(turno.codigo_cancelacion), 43)
        self.assertFalse(turno.notificado)

        servicio.precio = Decimal("1500.00")
        servicio.duracion_servicio = 60
        servicio.save()
        turno.refresh_from_db()

        self.assertEqual(turno.hora_fin, time(10, 45))
        self.assertEqual(turno.precio_cobrado, Decimal("1250.00"))

    def test_turno_rechaza_estado_invalido_en_base(self):
        datos = self.datos_de_turno(estado="estado-invalido")

        with self.assertRaises(IntegrityError), transaction.atomic():
            Turno.objects.create(**datos)

    def test_turno_rechaza_fin_anterior_o_igual_al_inicio_en_base(self):
        datos = self.datos_de_turno(hora_fin=time(10))

        with self.assertRaises(IntegrityError), transaction.atomic():
            Turno.objects.create(**datos)

    def test_codigo_cancelacion_genera_tokens_de_longitud_esperada(self):
        codigo_a = generar_codigo_cancelacion()
        codigo_b = generar_codigo_cancelacion()

        self.assertEqual(len(codigo_a), 43)
        self.assertNotEqual(codigo_a, codigo_b)

    def test_codigo_cancelacion_rechaza_duplicados_en_base(self):
        datos = self.datos_de_turno(codigo_cancelacion="codigo-compartido-no-valido")
        Turno.objects.create(**datos)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Turno.objects.create(**datos)

    def test_comprobante_usa_nombre_generado_y_conserva_extension(self):
        ruta = ruta_comprobante(self.negocio, "../../comprobante.PDF")

        self.assertRegex(ruta, r"^comprobantes/[0-9a-f]{32}\.pdf$")


def _entorno(variables: dict | None = None, *, quitar=()) -> dict:
    """Variables del proceso actual, con cambios y quitando las indicadas."""
    entorno = os.environ.copy() | (variables or {})
    for nombre in quitar:
        entorno.pop(nombre, None)
    return entorno


def _ejecutar_django(codigo: str, entorno: dict, *, check: bool = False):
    """Ejecuta `codigo` en otro proceso para cargar la configuración desde cero."""
    return subprocess.run(
        [sys.executable, "-c", codigo],
        capture_output=True,
        check=check,
        env=entorno,
        text=True,
        timeout=15,
    )


class ConfiguracionBackendTest(TestCase):
    def test_configuracion_base_no_activa_debug_por_defecto(self):
        result = _ejecutar_django(
            "import os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings'; "
            "from django.conf import settings; print(settings.DEBUG)",
            _entorno(quitar=("DJANGO_DEBUG", "DJANGO_SETTINGS_MODULE")),
            check=True,
        )

        self.assertEqual(result.stdout.strip(), "False")

    def test_database_url_conserva_parametros_ssl(self):
        result = _ejecutar_django(
            "import json; from django.conf import settings; "
            "print(json.dumps(settings.DATABASES['default']))",
            _entorno(
                {
                    "DJANGO_SETTINGS_MODULE": "config.settings",
                    "DATABASE_URL": POSTGRES_CON_SSL,
                }
            ),
            check=True,
        )

        self.assertEqual(json.loads(result.stdout)["OPTIONS"]["sslmode"], "require")

    def test_demo_arranca_sin_volumen_ni_smtp_y_no_envia_correo(self):
        # Render gratis + Neon: sin disco persistente ni servidor de correo.
        entorno = _entorno(
            ENTORNO_DE_PRODUCCION
            | {
                "DJANGO_SETTINGS_MODULE": "config.settings_demo",
                "DATABASE_URL": POSTGRES_CON_SSL,
            },
            quitar=("PRIVATE_MEDIA_ROOT", "DJANGO_EMAIL_HOST"),
        )

        result = _ejecutar_django(
            "import json; from django.conf import settings as s; print(json.dumps(["
            "s.DEBUG, s.DEMO_MODE, s.EMAIL_BACKEND, s.SESSION_COOKIE_SECURE, "
            "s.LIMITES_FRECUENCIA['reserva_telefono']['max_intentos']]))",
            entorno,
            check=True,
        )

        debug, demo, correo, cookie_segura, limite = json.loads(result.stdout)
        self.assertFalse(debug)
        self.assertTrue(demo)
        self.assertEqual(correo, "django.core.mail.backends.console.EmailBackend")
        self.assertTrue(cookie_segura)
        self.assertGreater(limite, 3)

    def test_produccion_rechaza_secret_key_ausente(self):
        entorno = _entorno(
            {"DJANGO_SETTINGS_MODULE": "config.settings_prod"},
            quitar=(
                "DJANGO_SECRET_KEY",
                "DATABASE_URL",
                "DJANGO_ALLOWED_HOSTS",
                "PRIVATE_MEDIA_ROOT",
            ),
        )

        result = _ejecutar_django(LEER_DEBUG, entorno)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY es obligatoria", result.stderr)

    def test_produccion_rechaza_sqlite(self):
        entorno = _entorno(
            ENTORNO_DE_PRODUCCION | {"DATABASE_URL": "sqlite:///reservas.sqlite3"}
        )

        result = _ejecutar_django(LEER_DEBUG, entorno)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("debe ser PostgreSQL", result.stderr)

    def test_produccion_requiere_un_directorio_privado_configurado(self):
        entorno = _entorno(
            ENTORNO_DE_PRODUCCION
            | {"DATABASE_URL": "postgresql://usuario:clave@localhost:5432/reservas"},
            quitar=("PRIVATE_MEDIA_ROOT",),
        )

        result = _ejecutar_django(LEER_DEBUG, entorno)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PRIVATE_MEDIA_ROOT debe apuntar", result.stderr)

    def test_produccion_usa_postgres_ssl_y_volumen_privado_configurado(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            entorno = _entorno(
                ENTORNO_DE_PRODUCCION
                | {
                    "DATABASE_URL": POSTGRES_CON_SSL,
                    "DJANGO_EMAIL_HOST": "smtp.example.com",
                    "DJANGO_DEFAULT_FROM_EMAIL": "reservas@example.com",
                    "PRIVATE_MEDIA_ROOT": temporary_directory,
                }
            )
            result = _ejecutar_django(
                "import json; from django.conf import settings; "
                "print(json.dumps({"
                "'debug': settings.DEBUG, "
                "'hosts': settings.ALLOWED_HOSTS, "
                "'database': settings.DATABASES['default'], "
                "'private_media_root': str(settings.PRIVATE_MEDIA_ROOT), "
                "'session_cookie_secure': settings.SESSION_COOKIE_SECURE, "
                "'csrf_cookie_secure': settings.CSRF_COOKIE_SECURE, "
                "'email_host': settings.EMAIL_HOST, "
                "'default_from_email': settings.DEFAULT_FROM_EMAIL"
                "}))",
                entorno,
                check=True,
            )

        production_settings = json.loads(result.stdout)
        self.assertFalse(production_settings["debug"])
        self.assertEqual(production_settings["hosts"], ["reservas.example.com"])
        self.assertEqual(
            production_settings["database"]["OPTIONS"]["sslmode"], "require"
        )
        self.assertEqual(production_settings["private_media_root"], temporary_directory)
        self.assertTrue(production_settings["session_cookie_secure"])
        self.assertTrue(production_settings["csrf_cookie_secure"])
        self.assertEqual(production_settings["email_host"], "smtp.example.com")
        self.assertEqual(
            production_settings["default_from_email"],
            "reservas@example.com",
        )
