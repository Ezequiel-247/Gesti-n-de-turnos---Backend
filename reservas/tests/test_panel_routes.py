import json
from datetime import date, time
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse
from openpyxl import load_workbook

from reservas.models import EstadoTurno, HorarioAtencion, ModalidadSena, Turno

from .fabricas import (
    AHORA,
    CLAVE,
    FECHA,
    crear_cliente,
    crear_horario,
    crear_negocio,
    crear_servicio,
    crear_turno_directo,
    crear_usuario,
    nuevo_cliente,
    reservar,
)

URL_DISPONIBILIDAD = "reservas:disponibilidad_turno_panel"


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class VistasPanelTest(TestCase):
    def setUp(self):
        self.negocio = crear_negocio()
        self.usuario = crear_usuario(self.negocio)
        self.servicio = crear_servicio(self.negocio)
        crear_horario(self.negocio)
        self.client.force_login(self.usuario)

    def json_post(self, name, data, *, url_kwargs=None):
        return self.client.post(
            reverse(name, kwargs=url_kwargs),
            data=json.dumps(data),
            content_type="application/json",
        )

    def json_patch(self, url, data):
        return self.client.patch(
            url, data=json.dumps(data), content_type="application/json"
        )

    def reserva_manual(self, **cambios):
        """Reserva manual de "Manuel Cliente" a las 9 en el panel."""
        datos = {
            "servicio": self.servicio.pk,
            "fecha": FECHA.isoformat(),
            "hora_inicio": "09:00",
            "nombre": "Manuel",
            "apellido": "Cliente",
            "telefono": "1112345678",
        }
        return self.json_post("reservas:turnos_panel", datos | cambios)

    def consultar_disponibilidad(self, turno, fecha):
        return self.client.get(
            reverse(URL_DISPONIBILIDAD, kwargs={"turno_id": turno.pk}),
            {"fecha": fecha},
        )

    def test_panel_exige_sesion_y_responde_json(self):
        self.client.logout()

        respuesta = self.client.get(reverse("reservas:panel_agenda"))
        escritura = self.client.post(
            reverse("reservas:turnos_panel"),
            data="{}",
            content_type="application/json",
        )
        disponibilidad = self.client.get(
            reverse(URL_DISPONIBILIDAD, kwargs={"turno_id": 1}),
            {"fecha": FECHA.isoformat()},
        )

        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(escritura.status_code, 401)
        self.assertEqual(disponibilidad.status_code, 401)
        self.assertEqual(
            respuesta.json()["error"]["code"],
            "authentication_required",
        )

    def test_panel_rechaza_solicitud_sin_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.usuario)

        respuesta = client.patch(
            reverse("reservas:servicios_panel"),
            data=json.dumps({"nombre": "Nuevo"}),
            content_type="application/json",
        )

        self.assertEqual(respuesta.status_code, 403)
        self.assertEqual(respuesta.json()["error"]["code"], "csrf_failed")

    def test_endpoint_csrf_entrega_cookie_para_solicitudes(self):
        client = Client(enforce_csrf_checks=True)
        respuesta = client.get(reverse("reservas:csrf_token"))

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("csrftoken", respuesta.cookies)

    def test_sesion_api_autentica_y_cierra_sesion(self):
        client = Client(enforce_csrf_checks=True)
        csrf = client.get(reverse("reservas:csrf_token")).cookies["csrftoken"].value
        respuesta = client.post(
            reverse("reservas:sesion"),
            data=json.dumps({"email": "duena@example.com", "password": CLAVE}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["usuario"]["email"], "duena@example.com")
        logout_csrf = respuesta.cookies["csrftoken"].value
        salida = client.delete(
            reverse("reservas:sesion"),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=logout_csrf,
        )
        self.assertEqual(salida.status_code, 200)
        self.assertFalse("_auth_user_id" in client.session)

    @override_settings(
        LIMITES_FRECUENCIA={"login": {"max_intentos": 1, "ventana_segundos": 900}}
    )
    def test_inicio_de_sesion_limita_intentos_y_devuelve_retry_after(self):
        datos = json.dumps({"email": "duena@example.com", "password": "incorrecta"})
        url = reverse("reservas:sesion")

        primer_intento = self.client.post(
            url, data=datos, content_type="application/json"
        )
        segundo_intento = self.client.post(
            url, data=datos, content_type="application/json"
        )

        self.assertEqual(primer_intento.status_code, 401)
        self.assertEqual(segundo_intento.status_code, 429)
        self.assertEqual(segundo_intento.json()["error"]["code"], "rate_limited")
        self.assertGreater(int(segundo_intento["Retry-After"]), 0)

    def test_agenda_panel_incluye_contacto_del_cliente(self):
        with self.settings(USE_TZ=True):
            turno = reservar(
                self.servicio, cliente=nuevo_cliente(email="ana@example.com")
            )

        respuesta = self.client.get(
            reverse("reservas:panel_agenda"),
            {"fecha": FECHA.isoformat()},
        )

        self.assertEqual(respuesta.status_code, 200)
        turno_json = respuesta.json()["turnos"][0]
        self.assertEqual(turno_json["id"], turno.pk)
        self.assertEqual(turno_json["cliente"]["email"], "ana@example.com")

    @patch("reservas.routes.panel.turno_routes.reloj.ahora", return_value=AHORA)
    def test_panel_consulta_horarios_para_reprogramar_excluyendo_el_turno(self, _):
        with self.settings(USE_TZ=True):
            turno = reservar(self.servicio)

        respuesta = self.consultar_disponibilidad(turno, FECHA.isoformat())

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["turno_id"], turno.pk)
        self.assertEqual(respuesta.json()["fecha"], FECHA.isoformat())
        self.assertIn("09:00", respuesta.json()["horarios"])

    @patch("reservas.routes.panel.turno_routes.reloj.ahora", return_value=AHORA)
    def test_panel_disponibilidad_no_usa_el_horizonte_publico(self, _):
        with self.settings(USE_TZ=True):
            turno = reservar(self.servicio)

        fecha_futura = date(2026, 11, 23)
        respuesta = self.consultar_disponibilidad(turno, fecha_futura.isoformat())

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["fecha"], fecha_futura.isoformat())
        self.assertTrue(respuesta.json()["horarios"])

    @patch("reservas.routes.panel.turno_routes.reloj.ahora", return_value=AHORA)
    def test_panel_disponibilidad_rechaza_fecha_invalida(self, _):
        with self.settings(USE_TZ=True):
            turno = reservar(self.servicio)

        respuesta = self.consultar_disponibilidad(turno, "no-es-fecha")

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "invalid_query")

    def test_panel_crea_servicio_y_actualiza_parcialmente(self):
        nuevo = self.json_post(
            "reservas:servicios_panel",
            {
                "nombre": "Corte",
                "duracion_servicio": 45,
                "precio": "2500.00",
                "modalidad_sena": "opcional",
                "monto_sena": "500.00",
                "esta_activo": True,
            },
        )

        self.assertEqual(nuevo.status_code, 201)
        self.assertEqual(nuevo.json()["servicio"]["modalidad_sena"], "opcional")
        self.assertEqual(nuevo.json()["servicio"]["monto_sena"], "500.00")
        servicio_id = nuevo.json()["servicio"]["id"]
        actualizado = self.json_patch(
            reverse("reservas:servicio_panel", kwargs={"servicio_id": servicio_id}),
            {"nombre": "Corte premium"},
        )

        self.assertEqual(actualizado.status_code, 200)
        self.assertEqual(actualizado.json()["servicio"]["nombre"], "Corte premium")
        self.assertEqual(actualizado.json()["servicio"]["duracion_minutos"], 45)

    def test_panel_guarda_importes_ingresados_sin_agregar_ceros(self):
        respuesta = self.json_post(
            "reservas:servicios_panel",
            {
                "nombre": "Servicio de prueba",
                "duracion_servicio": 30,
                "precio": "2000",
                "modalidad_sena": "opcional",
                "monto_sena": "500",
                "esta_activo": True,
            },
        )

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(
            Decimal(respuesta.json()["servicio"]["precio"]),
            Decimal("2000"),
        )
        self.assertEqual(
            Decimal(respuesta.json()["servicio"]["monto_sena"]),
            Decimal("500"),
        )

    def test_emprendedor_configura_plazo_de_cancelacion_con_valores_sugeridos(self):
        url = reverse("reservas:negocio_panel")
        lectura = self.client.get(url)
        actualizacion = self.json_patch(url, {"plazo_cancelacion_horas": 36})
        invalido = self.json_patch(url, {"plazo_cancelacion_horas": 0})

        self.assertEqual(
            lectura.json()["opciones_plazo_cancelacion_horas"],
            [12, 24, 48, 72],
        )
        self.assertTrue(lectura.json()["permite_plazo_personalizado"])
        self.assertIsNone(lectura.json()["negocio"]["plazo_cancelacion_horas"])
        self.assertEqual(invalido.status_code, 400)
        self.assertEqual(
            actualizacion.json()["negocio"]["plazo_cancelacion_horas"],
            36,
        )

    def test_emprendedor_configura_intervalo_entre_inicios(self):
        # RN-11 / ADR 0008
        url = reverse("reservas:negocio_panel")
        lectura = self.client.get(url)
        actualizacion = self.json_patch(url, {"intervalo_inicios_minutos": 15})
        invalidos = [
            self.json_patch(url, {"intervalo_inicios_minutos": valor})
            for valor in (0, 4, 241)
        ]

        self.assertEqual(lectura.json()["negocio"]["intervalo_inicios_minutos"], 30)
        self.assertEqual(
            lectura.json()["opciones_intervalo_inicios_minutos"],
            [15, 20, 30, 45, 60],
        )
        self.assertEqual(
            actualizacion.json()["negocio"]["intervalo_inicios_minutos"], 15
        )
        for respuesta in invalidos:
            self.assertEqual(respuesta.status_code, 400)
        self.negocio.refresh_from_db()
        self.assertEqual(self.negocio.intervalo_inicios_minutos, 15)

    def test_negocio_exige_telefono_internacional_y_lo_normaliza(self):
        url = reverse("reservas:negocio_panel")
        invalido = self.json_patch(url, {"telefono": "1122334455"})
        valido = self.json_patch(url, {"telefono": "+54 9 (11) 2233-4455"})

        self.assertEqual(invalido.status_code, 400)
        self.assertIn("telefono", invalido.json()["error"]["fields"])
        self.assertEqual(valido.status_code, 200)
        self.assertEqual(
            valido.json()["negocio"]["telefono"],
            "+5491122334455",
        )
        self.assertEqual(invalido.status_code, 400)

    def test_servicio_con_historial_se_desactiva_en_lugar_de_borrarse(self):
        reservar(self.servicio)
        url = reverse(
            "reservas:servicio_panel", kwargs={"servicio_id": self.servicio.pk}
        )

        borrado = self.client.delete(url)
        desactivado = self.json_patch(url, {"esta_activo": False})

        self.assertEqual(borrado.status_code, 409)
        self.assertEqual(desactivado.status_code, 200)
        self.servicio.refresh_from_db()
        self.assertFalse(self.servicio.esta_activo)

    def test_panel_no_permite_ver_servicio_de_otro_negocio(self):
        servicio_ajeno = crear_servicio(crear_negocio("Otro estudio"), nombre="Privado")

        respuesta = self.json_patch(
            reverse(
                "reservas:servicio_panel", kwargs={"servicio_id": servicio_ajeno.pk}
            ),
            {"nombre": "Revelado"},
        )

        self.assertEqual(respuesta.status_code, 404)

    def test_panel_rechaza_franjas_superpuestas(self):
        crear_horario(self.negocio, inicio=time(13), fin=time(15))

        respuesta = self.json_post(
            "reservas:horarios_panel",
            {
                "dia_semana": FECHA.isoweekday(),
                "hora_inicio": "14:00",
                "hora_fin": "16:00",
            },
        )

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.json()["error"]["code"], "validation_error")
        self.assertEqual(
            HorarioAtencion.objects.filter(negocio=self.negocio).count(), 2
        )

    def test_panel_valida_descansos_dentro_del_horario_y_sin_solaparse(self):
        horario = self.negocio.horarios.get()
        fuera_de_horario = self.json_post(
            "reservas:descansos_panel",
            {"hora_inicio": "08:30", "hora_fin": "09:30"},
            url_kwargs={"horario_id": horario.pk},
        )
        correcto = self.json_post(
            "reservas:descansos_panel",
            {"hora_inicio": "10:00", "hora_fin": "10:30"},
            url_kwargs={"horario_id": horario.pk},
        )
        superpuesto = self.json_post(
            "reservas:descansos_panel",
            {"hora_inicio": "10:15", "hora_fin": "10:45"},
            url_kwargs={"horario_id": horario.pk},
        )

        self.assertEqual(fuera_de_horario.status_code, 400)
        self.assertEqual(correcto.status_code, 201)
        self.assertEqual(superpuesto.status_code, 400)
        self.assertEqual(horario.descansos.count(), 1)

    def test_editar_franja_no_deja_descansos_fuera_del_nuevo_rango(self):
        horario = self.negocio.horarios.get()
        self.json_post(
            "reservas:descansos_panel",
            {"hora_inicio": "09:30", "hora_fin": "10:00"},
            url_kwargs={"horario_id": horario.pk},
        )

        respuesta = self.json_patch(
            reverse("reservas:horario_panel", kwargs={"horario_id": horario.pk}),
            {"hora_inicio": "10:15"},
        )

        self.assertEqual(respuesta.status_code, 400)
        horario.refresh_from_db()
        self.assertEqual(horario.hora_inicio, time(9))

    def test_panel_cancela_turno_y_no_atiende_turnos_de_otro_negocio(self):
        turno = reservar(self.servicio)
        cancelado = self.json_post(
            "reservas:turno_panel",
            {"accion": "cancelar"},
            url_kwargs={"turno_id": turno.pk},
        )

        self.assertEqual(cancelado.status_code, 200)
        self.assertEqual(cancelado.json()["turno"]["estado"], EstadoTurno.CANCELADO)

        otro_servicio = crear_servicio(crear_negocio("Otro estudio"), nombre="Otro")
        turno_ajeno = crear_turno_directo(
            otro_servicio,
            crear_cliente(nombre="Otra", apellido="Persona", telefono="1199999999"),
            inicio=time(9),
            fin=time(9, 30),
            estado=EstadoTurno.CONFIRMADO,
        )
        oculto = self.client.get(
            reverse("reservas:turno_panel", kwargs={"turno_id": turno_ajeno.pk})
        )

        self.assertEqual(oculto.status_code, 404)

    def test_panel_filtra_turnos_por_estado_y_rechaza_estado_invalido(self):
        turno_confirmado = reservar(
            self.servicio,
            cliente=nuevo_cliente(apellido="Uno", telefono="1111111111"),
        )
        turno_confirmado.estado = EstadoTurno.CANCELADO
        turno_confirmado.save(update_fields=["estado"])
        reservar(
            self.servicio,
            hora_inicio=time(10),
            cliente=nuevo_cliente(nombre="Bea", apellido="Dos", telefono="2222222222"),
        )

        filtrados = self.client.get(
            reverse("reservas:turnos_panel"),
            {"fecha": FECHA.isoformat(), "estado": EstadoTurno.CONFIRMADO},
        )
        invalido = self.client.get(
            reverse("reservas:turnos_panel"),
            {
                "desde": FECHA.isoformat(),
                "hasta": FECHA.isoformat(),
                "estado": "fantasma",
            },
        )

        self.assertEqual(filtrados.status_code, 200)
        self.assertEqual(len(filtrados.json()["turnos"]), 1)
        self.assertEqual(
            filtrados.json()["turnos"][0]["estado"], EstadoTurno.CONFIRMADO
        )
        self.assertEqual(invalido.status_code, 400)

    def test_turnos_panel_permite_reserva_manual_sin_email(self):
        self.negocio.telefono = "+5491112345678"
        self.negocio.save(update_fields=["telefono"])
        with patch("reservas.core.reloj.ahora", return_value=AHORA):
            respuesta = self.reserva_manual(email="")

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turno"]["cliente"]["email"], "")
        self.assertIn("https://wa.me/5491112345678?", respuesta.json()["whatsapp_url"])
        self.assertFalse(respuesta.json()["turno"]["notificado"])

    def test_turnos_panel_acepta_importe_de_sena_superior_al_minimo(self):
        self.servicio.modalidad_sena = ModalidadSena.OBLIGATORIA
        self.servicio.monto_sena = Decimal("250.00")
        self.servicio.save(update_fields=["modalidad_sena", "monto_sena"])
        with patch("reservas.core.reloj.ahora", return_value=AHORA):
            respuesta = self.reserva_manual(monto_sena="500.00")

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turno"]["monto_sena"], "500.00")

    def test_turnos_panel_permite_reservar_con_menos_de_dos_horas(self):
        ahora = AHORA.replace(hour=9, minute=15)
        with patch("reservas.core.reloj.ahora", return_value=ahora):
            respuesta = self.reserva_manual(hora_inicio="10:00", email="")

        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turno"]["hora_inicio"], "10:00")

    def test_panel_permite_reintentar_notificacion_fallida(self):
        envio = "reservas.services.notificacion_service.EmailMessage.send"
        with (
            patch("reservas.core.reloj.ahora", return_value=AHORA),
            patch(envio, return_value=0),
        ):
            reserva = self.reserva_manual(nombre="Ana", email="ana@example.com")
        turno_id = reserva.json()["turno"]["id"]

        with patch(envio, return_value=1):
            reintento = self.json_post(
                "reservas:turno_panel",
                {"accion": "reenviar_confirmacion"},
                url_kwargs={"turno_id": turno_id},
            )

        self.assertEqual(reserva.status_code, 201)
        self.assertFalse(reserva.json()["turno"]["notificado"])
        self.assertEqual(reintento.status_code, 200)
        self.assertTrue(reintento.json()["correo_enviado"])
        self.assertTrue(reintento.json()["turno"]["notificado"])

    def test_reporte_diario_resume_estados_senas_y_total(self):
        turno = reservar(self.servicio)
        turno.estado = EstadoTurno.ATENDIDO
        turno.sena_recibida = True
        turno.monto_sena = Decimal("250.00")
        turno.save(update_fields=["estado", "sena_recibida", "monto_sena"])

        respuesta = self.client.get(
            reverse("reservas:reporte_diario_panel"),
            {"fecha": FECHA.isoformat()},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            respuesta.json()["reporte"],
            {
                "fecha": FECHA.isoformat(),
                "cantidad_turnos": 1,
                "atendidos": 1,
                "cancelados": 0,
                "senas_cobradas": "250.00",
                "total_dia": "1000.00",
            },
        )

    def test_exportacion_excel_escapa_formulas_y_no_incluye_codigo(self):
        reservar(
            self.servicio,
            cliente=nuevo_cliente(
                nombre="=HYPERLINK('https://example.com')",
                apellido="Cliente",
                telefono="+123456",
            ),
        )

        respuesta = self.client.get(
            reverse("reservas:exportar_turnos_panel"),
            {"desde": FECHA.isoformat(), "hasta": FECHA.isoformat()},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            respuesta["Content-Type"],
        )
        hoja = load_workbook(BytesIO(respuesta.content), read_only=True).active
        self.assertEqual(hoja["C2"].value, "'=HYPERLINK('https://example.com') Cliente")
        self.assertEqual(hoja["C2"].data_type, "s")
        self.assertNotIn("codigo_cancelacion", [cell.value for cell in hoja[1]])

    def test_exportacion_no_incluye_datos_de_contacto_y_da_formato(self):
        # X-02: el Excel no lleva teléfono ni email del cliente.
        reservar(
            self.servicio,
            cliente=nuevo_cliente(telefono="1155556666", email="ana@example.com"),
        )

        respuesta = self.client.get(
            reverse("reservas:exportar_turnos_panel"),
            {"desde": FECHA.isoformat(), "hasta": FECHA.isoformat()},
        )

        hoja = load_workbook(BytesIO(respuesta.content)).active
        valores = [str(celda) for fila in hoja.values for celda in fila]
        encabezados = [celda.value for celda in hoja[1]]
        self.assertNotIn("Teléfono", encabezados)
        self.assertNotIn("1155556666", valores)
        self.assertNotIn("ana@example.com", valores)
        self.assertEqual(hoja["A2"].number_format, "DD/MM/YYYY")
        self.assertEqual(hoja["B2"].number_format, "HH:MM")
        self.assertTrue(hoja["A1"].font.bold)
        self.assertGreater(hoja.column_dimensions["A"].width, 10)

    def test_exportacion_incluye_precio_y_total_de_atendidos(self):
        # Contabilidad: el precio de cada turno y el total de los Atendidos,
        # con el mismo criterio que el reporte diario.
        reservar(self.servicio)

        respuesta = self.client.get(
            reverse("reservas:exportar_turnos_panel"),
            {"desde": FECHA.isoformat(), "hasta": FECHA.isoformat()},
        )

        hoja = load_workbook(BytesIO(respuesta.content)).active
        encabezados = [celda.value for celda in hoja[1]]
        precio = encabezados.index("Precio") + 1
        self.assertEqual(hoja.cell(2, precio).value, self.servicio.precio)
        self.assertEqual(hoja.cell(4, precio - 1).value, "Total atendido")
        self.assertEqual(hoja.cell(4, precio).value, '=SUMIFS(G2:G2,H2:H2,"Atendido")')
        self.assertEqual(hoja.auto_filter.ref, "A1:J2")

    def test_exportacion_sin_turnos_devuelve_error_json(self):
        respuesta = self.client.get(
            reverse("reservas:exportar_turnos_panel"),
            {"desde": FECHA.isoformat(), "hasta": FECHA.isoformat()},
        )

        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()["error"]["code"], "no_turnos")

    def test_comprobante_ausente_devuelve_404_y_registra_el_turno(self):
        turno = reservar(self.servicio)
        turno.comprobante.name = "comprobantes/ausente.pdf"
        turno.save(update_fields=["comprobante"])
        almacenamiento = Turno._meta.get_field("comprobante").storage

        with (
            patch.object(almacenamiento, "open", side_effect=FileNotFoundError),
            self.assertLogs(
                "reservas.routes.panel.turno_routes", level="WARNING"
            ) as registros,
        ):
            respuesta = self.client.get(
                reverse(
                    "reservas:comprobante_turno_panel",
                    kwargs={"turno_id": turno.pk},
                )
            )

        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta.json()["error"]["code"], "not_found")
        self.assertIn(str(turno.pk), registros.output[0])
        self.assertNotIn("Ana", registros.output[0])
