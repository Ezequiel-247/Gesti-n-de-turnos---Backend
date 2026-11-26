import json
from contextlib import contextmanager
from datetime import time, timedelta
from decimal import Decimal
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from reservas.models import (
    Cliente,
    DiaBloqueado,
    EstadoComprobante,
    EstadoTurno,
    HorarioAtencion,
    ModalidadSena,
    Turno,
)

from .fabricas import (
    AHORA,
    FECHA,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_usuario,
    fijar_reloj,
    nuevo_cliente,
    profesional_principal,
    reservar,
)

PDF_VALIDO = b"%PDF-1.7\ncontenido"
LIMITES_DE_RESERVA = {
    "reserva_ip": {"max_intentos": 5, "ventana_segundos": 3600},
    "reserva_telefono": {"max_intentos": 5, "ventana_segundos": 86400},
    "correo_email": {"max_intentos": 5, "ventana_segundos": 3600},
}


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class VistasPublicasTest(TestCase):
    def setUp(self):
        self.negocio = crear_negocio(telefono="+5491112345678")
        self.usuario = crear_usuario(self.negocio)
        self.servicio = crear_servicio(self.negocio)
        crear_horario(self.negocio)
        self.url_reservar = reverse("reservas:reservar")

    def datos_reserva(self, *, hora_inicio="09:00", **cambios):
        datos = {
            "servicio": str(self.servicio.pk),
            "fecha": FECHA.isoformat(),
            "hora_inicio": hora_inicio,
            "nombre": "Ana",
            "apellido": "Pérez",
            "telefono": "1112345678",
            "email": "ana@example.com",
        }
        return datos | cambios

    def post_reserva(self, datos=None):
        return self.client.post(
            self.url_reservar,
            data=json.dumps(datos if datos is not None else self.datos_reserva()),
            content_type="application/json",
        )

    def configurar_sena(self, modalidad=ModalidadSena.OBLIGATORIA, monto="250.00"):
        self.servicio.modalidad_sena = modalidad
        self.servicio.monto_sena = Decimal(monto)
        self.servicio.save(update_fields=["modalidad_sena", "monto_sena"])

    def subir_comprobante(self, codigo, nombre="comprobante.pdf", contenido=PDF_VALIDO):
        return self.client.post(
            reverse("reservas:turno_comprobante_publico", kwargs={"codigo": codigo}),
            data={"comprobante": SimpleUploadedFile(nombre, contenido)},
        )

    def cancelar(self, codigo):
        return self.client.post(
            reverse("reservas:cancelar_turno_publico", kwargs={"codigo": codigo}),
            data="{}",
            content_type="application/json",
        )

    @contextmanager
    def comprobantes_temporales(self):
        """Comprobantes en un directorio temporal y reloj fijo."""
        campo_archivo = Turno._meta.get_field("comprobante")
        with TemporaryDirectory() as directorio:
            almacenamiento = FileSystemStorage(location=directorio)
            with (
                patch.object(campo_archivo, "storage", almacenamiento),
                fijar_reloj(),
            ):
                yield

    def consultar_horarios(self, servicio_id, fecha):
        return self.client.get(
            reverse("reservas:horarios_disponibles"),
            {"servicio_id": servicio_id, "fecha": fecha},
        )

    def test_servicios_publicos_solo_devuelve_servicios_activos(self):
        self.configurar_sena(ModalidadSena.OPCIONAL)
        crear_servicio(self.negocio, nombre="Inactivo", esta_activo=False)

        respuesta = self.client.get(reverse("reservas:servicios_publicos"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["negocio"]["nombre"], "Estudio")
        self.assertEqual(
            [item["nombre"] for item in respuesta.json()["servicios"]],
            ["Consulta"],
        )
        self.assertEqual(
            respuesta.json()["servicios"][0]["modalidad_sena"],
            ModalidadSena.OPCIONAL,
        )
        self.assertEqual(respuesta.json()["servicios"][0]["monto_sena"], "250.00")

    @override_settings(CSRF_TRUSTED_ORIGINS=["http://localhost:5173"])
    def test_reserva_publica_acepta_origen_de_vite_con_token_csrf(self):
        cliente_http = Client(enforce_csrf_checks=True)
        csrf = cliente_http.get(reverse("reservas:csrf_token"))
        token = csrf.cookies["csrftoken"].value

        respuesta = cliente_http.post(
            self.url_reservar,
            data=json.dumps({}),
            content_type="application/json",
            HTTP_HOST="127.0.0.1:8000",
            HTTP_ORIGIN="http://localhost:5173",
            HTTP_X_CSRFTOKEN=token,
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "validation_error")

        cliente_http.get(reverse("reservas:csrf_token"))
        respuesta_no_confiable = cliente_http.post(
            self.url_reservar,
            data=json.dumps({}),
            content_type="application/json",
            HTTP_HOST="127.0.0.1:8000",
            HTTP_ORIGIN="http://origen-no-confiable.example",
            HTTP_X_CSRFTOKEN=cliente_http.cookies["csrftoken"].value,
        )

        self.assertEqual(respuesta_no_confiable.status_code, 403)
        self.assertEqual(respuesta_no_confiable.json()["error"]["code"], "csrf_failed")

    def test_consultar_horarios_devuelve_opciones_calculadas(self):
        with fijar_reloj():
            respuesta = self.consultar_horarios(self.servicio.pk, FECHA.isoformat())

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.json()["horarios"],
            ["09:00", "09:30", "10:00", "10:30", "11:00", "11:30"],
        )

    def test_consultar_horarios_aplica_intervalos_y_descansos_todos_los_dias(self):
        self.servicio.duracion_servicio = 180
        self.servicio.save(update_fields=["duracion_servicio"])
        for day in range(1, 8):
            schedule, _ = HorarioAtencion.objects.get_or_create(
                negocio=self.negocio,
                dia_semana=day,
                defaults={
                    "hora_inicio": time(9),
                    "hora_fin": time(21),
                    "profesional": profesional_principal(self.negocio),
                },
            )
            schedule.hora_inicio = time(9)
            schedule.hora_fin = time(21)
            schedule.save(update_fields=["hora_inicio", "hora_fin"])
            schedule.descansos.create(hora_inicio=time(14), hora_fin=time(15))

        manana = ["09:00", "09:30", "10:00", "10:30", "11:00"]
        tarde = ["15:00", "15:30", "16:00", "16:30", "17:00", "17:30", "18:00"]
        with fijar_reloj():
            for offset in range(7):
                fecha = FECHA + timedelta(days=offset)
                with self.subTest(dia=fecha.isoweekday()):
                    respuesta = self.consultar_horarios(
                        self.servicio.pk, fecha.isoformat()
                    )
                    self.assertEqual(respuesta.status_code, 200)
                    self.assertEqual(respuesta.json()["horarios"], manana + tarde)

    def test_consultar_horarios_aplica_anticipacion_minima(self):
        with fijar_reloj(AHORA.replace(hour=7, minute=1)):
            respuesta = self.consultar_horarios(self.servicio.pk, FECHA.isoformat())

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["horarios"][0], "09:30")

    def test_calendario_indica_dias_completos_y_usa_servicio_activo_mas_corto(self):
        servicio_corto = crear_servicio(
            self.negocio, nombre="Express", duracion=15, precio="500.00"
        )
        with fijar_reloj():
            respuesta = self.client.get(reverse("reservas:calendario_disponibilidad"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["servicio_id"], servicio_corto.pk)
        self.assertEqual(len(respuesta.json()["dias"]), 21)
        self.assertFalse(respuesta.json()["dias"][0]["completo"])

    def test_calendario_marca_fecha_bloqueada_como_completa(self):
        DiaBloqueado.objects.create(negocio=self.negocio, fecha=FECHA)
        with fijar_reloj():
            respuesta = self.client.get(reverse("reservas:calendario_disponibilidad"))

        self.assertTrue(respuesta.json()["dias"][0]["completo"])

    def test_consultar_horarios_rechaza_parametros_invalidos(self):
        respuesta = self.consultar_horarios("invalido", "ayer")

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "invalid_query")

    def test_consultar_servicio_inexistente_devuelve_404(self):
        with fijar_reloj():
            respuesta = self.consultar_horarios(999, FECHA.isoformat())

        self.assertEqual(respuesta.status_code, 404)

    def test_reserva_publica_crea_turno_y_retorna_codigo_solo_al_creador(self):
        with fijar_reloj():
            respuesta = self.post_reserva()

        turno = self.servicio.turnos.get()
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turno"]["estado"], EstadoTurno.CONFIRMADO)
        self.assertEqual(
            respuesta.json()["codigo_cancelacion"], turno.codigo_cancelacion
        )
        self.assertNotIn("cliente", respuesta.json()["turno"])
        self.assertEqual(turno.cliente.email, "ana@example.com")
        self.assertTrue(turno.notificado)
        self.assertIn("https://wa.me/5491112345678?", respuesta.json()["whatsapp_url"])
        self.assertIn("/calendario/", respuesta.json()["calendario_url"])

    def test_reserva_publica_con_sena_opcional_respeta_eleccion_del_cliente(self):
        self.configurar_sena(ModalidadSena.OPCIONAL)

        with fijar_reloj():
            respuesta_sin_sena = self.post_reserva()
            respuesta_con_sena = self.post_reserva(
                self.datos_reserva(hora_inicio="09:30", abonar_sena=True)
            )

        self.assertEqual(respuesta_sin_sena.status_code, 201)
        self.assertEqual(
            respuesta_sin_sena.json()["turno"]["estado"], EstadoTurno.CONFIRMADO
        )
        self.assertEqual(respuesta_sin_sena.json()["turno"]["monto_sena"], "0.00")
        self.assertEqual(respuesta_con_sena.status_code, 201)
        self.assertEqual(
            respuesta_con_sena.json()["turno"]["estado"], EstadoTurno.PENDIENTE
        )
        self.assertEqual(respuesta_con_sena.json()["turno"]["monto_sena"], "250.00")

    def test_reserva_publica_acepta_monto_de_sena_superior_al_minimo(self):
        self.configurar_sena()

        with fijar_reloj():
            respuesta = self.post_reserva(self.datos_reserva(monto_sena="750.00"))

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turno"]["monto_sena"], "750.00")

    def test_reserva_publica_rechaza_monto_de_sena_fuera_del_rango(self):
        self.configurar_sena()

        for monto_sena in ("249.99", "1000.01"):
            with self.subTest(monto_sena=monto_sena):
                respuesta = self.post_reserva(self.datos_reserva(monto_sena=monto_sena))
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn("monto_sena", respuesta.json()["error"]["fields"])

    def test_reserva_publica_rechaza_sena_en_servicio_sin_sena(self):
        respuesta = self.post_reserva(self.datos_reserva(abonar_sena=True))

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("abonar_sena", respuesta.json()["error"]["fields"])

    def test_falla_de_correo_no_revierte_la_reserva(self):
        with (
            fijar_reloj(),
            patch(
                "reservas.services.notificacion_service.EmailMessage.send",
                side_effect=OSError("SMTP"),
            ),
        ):
            respuesta = self.post_reserva()

        turno = self.servicio.turnos.get()
        self.assertEqual(respuesta.status_code, 201)
        self.assertFalse(turno.notificado)

    def test_enlace_publico_entrega_archivo_ical_valido(self):
        with fijar_reloj():
            reserva = self.post_reserva()

        respuesta = self.client.get(reserva.json()["calendario_url"])

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(b"BEGIN:VCALENDAR", respuesta.content)
        self.assertIn(b"BEGIN:VEVENT", respuesta.content)

    def test_cliente_puede_subir_comprobante_privado_y_el_panel_lo_descarga(self):
        self.configurar_sena()
        self.client.force_login(self.usuario)
        with self.comprobantes_temporales():
            codigo = self.post_reserva().json()["codigo_cancelacion"]
            self.servicio.modalidad_sena = ModalidadSena.OPCIONAL
            self.servicio.save(update_fields=["modalidad_sena"])
            respuesta = self.subir_comprobante(codigo)
            turno = self.servicio.turnos.get()
            descarga = self.client.get(
                reverse(
                    "reservas:comprobante_turno_panel", kwargs={"turno_id": turno.pk}
                )
            )
            contenido = b"".join(descarga.streaming_content)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.json()["turno"]["estado_comprobante"],
            EstadoComprobante.RECIBIDO,
        )
        self.assertEqual(descarga.status_code, 200)
        self.assertEqual(contenido, PDF_VALIDO)

    def test_descarga_de_comprobante_exige_sesion_del_negocio(self):
        self.configurar_sena()
        turno = reservar(self.servicio, cliente=nuevo_cliente(email="ana@example.com"))
        turno.comprobante.name = "comprobantes/privado.pdf"
        turno.estado_comprobante = EstadoComprobante.RECIBIDO
        turno.save(update_fields=["comprobante", "estado_comprobante"])

        respuesta = self.client.get(
            reverse("reservas:comprobante_turno_panel", kwargs={"turno_id": turno.pk})
        )

        self.assertEqual(respuesta.status_code, 401)

    def test_comprobante_rechazado_sigue_pendiente_y_acepta_reemplazo(self):
        self.configurar_sena()
        self.client.force_login(self.usuario)
        with self.comprobantes_temporales():
            codigo = self.post_reserva().json()["codigo_cancelacion"]
            self.subir_comprobante(codigo, "uno.pdf", b"%PDF-1.7 uno")
            turno = self.servicio.turnos.get()
            rechazo = self.client.post(
                reverse("reservas:turno_panel", kwargs={"turno_id": turno.pk}),
                data=json.dumps({"accion": "rechazar_comprobante"}),
                content_type="application/json",
            )
            reemplazo = self.subir_comprobante(
                codigo, "dos.png", b"\x89PNG\r\n\x1a\ndos"
            )

        self.assertEqual(rechazo.status_code, 200)
        self.assertEqual(
            rechazo.json()["turno"]["estado_comprobante"],
            EstadoComprobante.RECHAZADO,
        )
        self.assertEqual(reemplazo.status_code, 200)
        self.assertEqual(
            reemplazo.json()["turno"]["estado_comprobante"],
            EstadoComprobante.RECIBIDO,
        )

    def test_upload_publico_rechaza_firma_falsa(self):
        self.configurar_sena()
        with fijar_reloj():
            reserva = self.post_reserva()
            respuesta = self.subir_comprobante(
                reserva.json()["codigo_cancelacion"], "falso.pdf", b"esto no es pdf"
            )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "validation_error")
        self.assertFalse(self.servicio.turnos.get().comprobante)

    def test_upload_publico_rechaza_reserva_vencida(self):
        self.configurar_sena()
        with fijar_reloj():
            reserva = self.post_reserva()
            turno = self.servicio.turnos.get()
            Turno.objects.filter(pk=turno.pk).update(
                creado_en=AHORA - timedelta(hours=24),
            )
            respuesta = self.subir_comprobante(reserva.json()["codigo_cancelacion"])

        turno.refresh_from_db()
        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()["error"]["code"], "conflict")
        self.assertFalse(turno.comprobante)
        self.assertEqual(turno.estado, EstadoTurno.PENDIENTE)

    @override_settings(
        LIMITES_FRECUENCIA=LIMITES_DE_RESERVA
        | {
            "comprobante_ip": {"max_intentos": 5, "ventana_segundos": 3600},
            "comprobante_turno": {"max_intentos": 1, "ventana_segundos": 3600},
        }
    )
    def test_upload_publico_limita_cargas_por_turno(self):
        self.configurar_sena()
        with self.comprobantes_temporales():
            codigo = self.post_reserva().json()["codigo_cancelacion"]
            primera = self.subir_comprobante(codigo, "uno.pdf", b"%PDF-1.7 primero")
            segunda = self.subir_comprobante(codigo, "dos.pdf", b"%PDF-1.7 segundo")

        self.assertEqual(primera.status_code, 200)
        self.assertEqual(segunda.status_code, 429)
        self.assertEqual(segunda.json()["error"]["code"], "rate_limited")

    def test_reserva_publica_rechaza_json_invalido(self):
        respuesta = self.client.post(
            self.url_reservar,
            data="{",
            content_type="application/json",
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "invalid_json")
        self.assertEqual(Cliente.objects.count(), 0)

    def test_reserva_publica_rechaza_datos_incompletos(self):
        datos = self.datos_reserva()
        del datos["email"]

        respuesta = self.post_reserva(datos)

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "validation_error")
        self.assertEqual(Cliente.objects.count(), 0)

    def test_reserva_publica_devuelve_conflicto_si_horario_ya_se_ocupo(self):
        reservar(
            self.servicio,
            cliente=nuevo_cliente(
                nombre="Otra", apellido="Persona", telefono="1199999999"
            ),
        )

        with fijar_reloj():
            respuesta = self.post_reserva()

        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()["error"]["code"], "time_unavailable")
        self.assertEqual(self.servicio.turnos.count(), 1)
        self.assertEqual(Cliente.objects.count(), 1)

    @override_settings(
        LIMITES_FRECUENCIA=LIMITES_DE_RESERVA
        | {"correo_email": {"max_intentos": 1, "ventana_segundos": 3600}}
    )
    def test_reserva_publica_limita_correos_al_mismo_destinatario(self):
        with fijar_reloj():
            primera = self.post_reserva()
            segunda = self.post_reserva()

        self.assertEqual(primera.status_code, 201)
        self.assertEqual(segunda.status_code, 429)
        self.assertEqual(segunda.json()["error"]["code"], "rate_limited")
        self.assertEqual(self.servicio.turnos.count(), 1)

    def test_detalle_publico_no_expone_contacto_del_cliente(self):
        with fijar_reloj():
            codigo = self.post_reserva().json()["codigo_cancelacion"]

        respuesta = self.client.get(
            reverse("reservas:turno_detalle", kwargs={"codigo": codigo})
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("no-store", respuesta["Cache-Control"])
        contenido = json.dumps(respuesta.json())
        self.assertIn("Consulta", contenido)
        self.assertNotIn("ana@example.com", contenido)
        self.assertNotIn("1112345678", contenido)
        self.assertNotIn("codigo_cancelacion", contenido)
        self.assertNotIn("notificado", contenido)

    def test_detalle_publico_inexistente_devuelve_404_json(self):
        respuesta = self.client.get(
            reverse("reservas:turno_detalle", kwargs={"codigo": "codigo-invalido"})
        )

        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()["error"]["code"], "not_found")

    def test_cancelacion_publica_no_se_habilita_hasta_configurar_el_plazo(self):
        self.negocio.telefono = "+5491122334455"
        self.negocio.email = "contacto@example.com"
        self.negocio.save(update_fields=["telefono", "email"])
        with fijar_reloj():
            codigo = self.post_reserva().json()["codigo_cancelacion"]

        respuesta = self.cancelar(codigo)

        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(
            respuesta.json()["error"]["code"],
            "cancellation_not_configured",
        )
        self.assertEqual(
            respuesta.json()["contacto"],
            {"telefono": "+5491122334455", "email": "contacto@example.com"},
        )
        self.assertEqual(self.servicio.turnos.get().estado, EstadoTurno.CONFIRMADO)

    def test_cancelacion_publica_respeta_el_limite_y_libera_el_turno(self):
        self.negocio.plazo_cancelacion_horas = 1
        self.negocio.save(update_fields=["plazo_cancelacion_horas"])
        with fijar_reloj():
            codigo = self.post_reserva().json()["codigo_cancelacion"]
            respuesta = self.cancelar(codigo)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["turno"]["estado"], EstadoTurno.CANCELADO)
        self.assertNotIn("codigo_cancelacion", json.dumps(respuesta.json()))

    def test_cancelacion_publica_fuera_de_plazo_muestra_contacto_sin_cancelar(self):
        self.negocio.plazo_cancelacion_horas = 1
        self.negocio.telefono = "+5491122334455"
        self.negocio.save(update_fields=["plazo_cancelacion_horas", "telefono"])
        with fijar_reloj():
            codigo = self.post_reserva().json()["codigo_cancelacion"]

        with fijar_reloj(AHORA.replace(hour=8, minute=1)):
            respuesta = self.cancelar(codigo)

        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()["error"]["code"], "cancellation_expired")
        self.assertEqual(
            respuesta.json()["contacto"]["telefono"],
            "+5491122334455",
        )
        self.assertEqual(self.servicio.turnos.get().estado, EstadoTurno.CONFIRMADO)
