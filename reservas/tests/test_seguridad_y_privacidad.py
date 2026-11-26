"""WEB-01, WEB-02, EXP-01, NOT-02 y PRIV-01: acceso al panel, aislamiento
entre negocios, Excel seguro y datos personales fuera de los logs."""

import json
from datetime import time
from io import BytesIO
from smtplib import SMTPException
from unittest.mock import patch

from django.apps import apps
from django.db import models
from django.test import TestCase, override_settings
from django.urls import URLPattern, reverse
from openpyxl import load_workbook

from reservas.models import DiaBloqueado, EstadoTurno, HorarioAtencion, Profesional
from reservas.models import Descanso, Servicio
from reservas.routes import urlpatterns
from reservas.services.exportacion_service import (
    PREFIJOS_DE_FORMULA,
    generar_excel_turnos,
    neutralizar_formula,
)
from reservas.services.notificacion_service import (
    crear_enlace_whatsapp,
    enviar_confirmacion_turno,
)

from .fabricas import (
    FECHA,
    crear_cliente,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_turno_directo,
    crear_usuario,
)

RUTAS_PUBLICAS_DEL_PANEL = {"csrf_token", "sesion"}
INEXISTENTE = 999_999


def _rutas_privadas_del_panel() -> list[URLPattern]:
    """Rutas `api/panel/` que exigen sesión."""
    return [
        ruta
        for ruta in urlpatterns
        if str(ruta.pattern).startswith("api/panel/")
        and ruta.name not in RUTAS_PUBLICAS_DEL_PANEL
    ]


class PanelSinSesionTest(TestCase):
    """WEB-01 / S-04: el panel se deniega por defecto."""

    def test_toda_ruta_y_metodo_del_panel_exige_sesion(self):
        for ruta in _rutas_privadas_del_panel():
            url = reverse(
                f"reservas:{ruta.name}",
                kwargs=dict.fromkeys(ruta.pattern.converters, 1),
            )
            for metodo in ("get", "post", "patch", "delete"):
                with self.subTest(url=url, metodo=metodo):
                    respuesta = getattr(self.client, metodo)(url)
                    self.assertEqual(respuesta.status_code, 401)
                    self.assertEqual(
                        respuesta.json()["error"]["code"], "authentication_required"
                    )

    def test_una_ruta_desconocida_del_panel_tambien(self):
        respuesta = self.client.get("/api/panel/no-existe/")

        self.assertEqual(respuesta.status_code, 401)


class AislamientoEntreNegociosTest(TestCase):
    """WEB-02 / R-04: un recurso ajeno responde igual que uno inexistente."""

    def setUp(self):
        propio = crear_negocio()
        self.client.force_login(crear_usuario(propio))
        ajeno = crear_negocio("Ajeno")
        servicio = crear_servicio(ajeno)
        horario = crear_horario(ajeno)
        self.ajenos = {
            "servicio": servicio,
            "profesional": horario.profesional,
            "horario": horario,
            "descanso": Descanso.objects.create(
                horario=horario, hora_inicio=time(10), hora_fin=time(10, 30)
            ),
            "dia_bloqueado": DiaBloqueado.objects.create(negocio=ajeno, fecha=FECHA),
            "turno": crear_turno_directo(
                servicio,
                crear_cliente(),
                estado=EstadoTurno.CONFIRMADO,
                comprobante="comprobantes/ajeno.pdf",
            ),
        }

    def casos(self):
        """(ruta, recurso, método, cuerpo) de cada operación sobre un id."""
        cambio = {"nombre": "Tomado"}
        descanso = {"hora_inicio": "11:00", "hora_fin": "11:30"}
        return [
            ("servicio_panel", "servicio", "patch", cambio),
            ("servicio_panel", "servicio", "delete", None),
            ("profesional_panel", "profesional", "patch", cambio),
            ("profesional_panel", "profesional", "delete", None),
            ("horario_panel", "horario", "delete", None),
            ("descansos_panel", "horario", "post", descanso),
            ("descanso_panel", "descanso", "delete", None),
            ("dia_bloqueado_panel", "dia_bloqueado", "delete", None),
            ("turno_panel", "turno", "get", None),
            ("turno_panel", "turno", "post", {"accion": "cancelar"}),
            ("disponibilidad_turno_panel", "turno", "get", None),
            ("comprobante_turno_panel", "turno", "get", None),
        ]

    def pedir(self, ruta, recurso, metodo, cuerpo, pk):
        url = reverse(f"reservas:{ruta}", kwargs={f"{recurso}_id": pk})
        if metodo == "get":
            return self.client.get(url, {"fecha": FECHA.isoformat()})
        return getattr(self.client, metodo)(
            url, data=json.dumps(cuerpo or {}), content_type="application/json"
        )

    def test_ajeno_e_inexistente_son_indistinguibles(self):
        for ruta, recurso, metodo, cuerpo in self.casos():
            with self.subTest(ruta=ruta, metodo=metodo):
                ajeno = self.ajenos[recurso].pk
                respuesta = self.pedir(ruta, recurso, metodo, cuerpo, ajeno)
                control = self.pedir(ruta, recurso, metodo, cuerpo, INEXISTENTE)

                self.assertEqual(respuesta.status_code, 404)
                self.assertEqual(respuesta.json(), control.json())

    def test_los_recursos_ajenos_quedan_intactos(self):
        for ruta, recurso, metodo, cuerpo in self.casos():
            self.pedir(ruta, recurso, metodo, cuerpo, self.ajenos[recurso].pk)

        modelos = (Servicio, Profesional, HorarioAtencion, Descanso, DiaBloqueado)
        for modelo in modelos:
            with self.subTest(modelo.__name__):
                self.assertEqual(modelo.objects.count(), 1)
        self.assertEqual(self.ajenos["servicio"].nombre, "Consulta")
        self.ajenos["turno"].refresh_from_db()
        self.assertEqual(self.ajenos["turno"].estado, EstadoTurno.CONFIRMADO)


class ExcelSinFormulasTest(TestCase):
    """EXP-01 / X-01: ningún texto ingresado se interpreta como fórmula."""

    def test_neutraliza_cada_prefijo_y_respeta_otros_valores(self):
        for prefijo in PREFIJOS_DE_FORMULA:
            with self.subTest(prefijo=repr(prefijo)):
                self.assertEqual(neutralizar_formula(f"{prefijo}1"), f"'{prefijo}1")
        for valor in ("Ana", "", 1500, None):
            with self.subTest(valor=valor):
                self.assertEqual(neutralizar_formula(valor), valor)

    def test_todas_las_columnas_de_texto_pasan_por_el_filtro(self):
        negocio = crear_negocio()
        servicio = crear_servicio(negocio, nombre="=Corte")
        profesional = Profesional.objects.create(negocio=negocio, nombre="@Lucía")
        cliente = crear_cliente(
            nombre="+Ana", apellido="X", telefono="-11", reservado_por="\tMamá"
        )
        crear_turno_directo(
            servicio, cliente, profesional=profesional, estado=EstadoTurno.CONFIRMADO
        )

        contenido = generar_excel_turnos(negocio=negocio, desde=FECHA, hasta=FECHA)

        filas = list(load_workbook(BytesIO(contenido)).active.values)
        textos = dict(zip(filas[0], filas[1], strict=True))
        for columna in (
            "Cliente",
            "Teléfono",
            "Reservado por",
            "Servicio",
            "Profesional",
        ):
            with self.subTest(columna=columna):
                self.assertTrue(textos[columna].startswith("'"))


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class LogsSinDatosPersonalesTest(TestCase):
    """NOT-02 / RNF-04: los logs identifican turnos por id, nunca por persona."""

    def setUp(self):
        self.negocio = crear_negocio(telefono="123", email="local@example.com")
        self.cliente = crear_cliente(
            nombre="Zulema", telefono="1144445555", email="zulema@example.com"
        )
        self.turno = crear_turno_directo(
            crear_servicio(self.negocio), self.cliente, estado=EstadoTurno.CONFIRMADO
        )

    def registrar(self):
        enviar = "django.core.mail.EmailMessage.send"
        with (
            self.assertLogs("reservas", level="INFO") as registros,
            patch(enviar, side_effect=SMTPException("zulema@example.com rechazado")),
        ):
            crear_enlace_whatsapp(negocio=self.negocio, turno=self.turno)
            enviar_confirmacion_turno(
                turno_id=self.turno.pk,
                url_cancelacion=f"https://x/{self.turno.codigo_cancelacion}",
                url_calendario="https://x/ics",
            )
        return "\n".join(registros.output)

    def test_no_registra_contacto_nombre_ni_codigo(self):
        salida = self.registrar()

        sensibles = (
            "Zulema",
            "1144445555",
            "zulema@example.com",
            self.turno.codigo_cancelacion,
            "local@example.com",
        )
        self.assertIn(str(self.turno.pk), salida)
        for dato in sensibles:
            with self.subTest(dato=dato):
                self.assertNotIn(dato, salida)


class SinInformacionClinicaTest(TestCase):
    """PRIV-01 / RNF-04: lista cerrada de campos de texto libre.

    Un campo de texto nuevo hace fallar esta prueba a propósito: antes de
    agregarlo a la lista hay que decidir que no guardará información clínica.
    """

    PERMITIDOS = {
        "Cliente": {"nombre", "apellido", "telefono", "email", "reservado_por"},
        "ContadorLimite": {"clave"},
        "Negocio": {"nombre", "rubro", "telefono", "direccion", "email", "alias"},
        "Usuario": {"password", "email", "nombre"},
        "Profesional": {"nombre"},
        "DiaBloqueado": {"motivo"},
        "Servicio": {"nombre", "modalidad_sena"},
        "Turno": {"estado", "estado_comprobante", "codigo_cancelacion"},
    }

    def test_campos_de_texto_libre_conocidos(self):
        texto = (models.CharField, models.TextField)
        encontrados = {
            modelo.__name__: {
                campo.name
                for campo in modelo._meta.concrete_fields
                if isinstance(campo, texto)
            }
            for modelo in apps.get_app_config("reservas").get_models()
        }

        self.assertEqual(
            {nombre: campos for nombre, campos in encontrados.items() if campos},
            self.PERMITIDOS,
        )
