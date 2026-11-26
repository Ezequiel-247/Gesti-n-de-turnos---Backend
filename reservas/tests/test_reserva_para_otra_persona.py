"""ADR 0010: una persona no ocupa dos sillas a la vez; se puede reservar para otra."""

from datetime import time
from io import BytesIO

from django.test import SimpleTestCase
from django.urls import reverse
from openpyxl import load_workbook

from reservas.core.excepciones import ClienteConTurnoSuperpuesto
from reservas.core.personas import (
    es_la_misma_persona,
    mismo_telefono,
    normalizar_nombre,
)
from reservas.models import EstadoTurno

from .fabricas import FECHA, fijar_reloj, nuevo_cliente
from .test_reservas_por_profesional import EscenarioDeApi


class PersonasTest(SimpleTestCase):
    def test_normaliza_acentos_mayusculas_y_espacios(self):
        self.assertEqual(normalizar_nombre("  Ána   PÉREZ "), "ana perez")

    def test_mismo_telefono_tolera_formato_y_prefijos(self):
        casos = (
            ("+54 9 11 2233-4455", "1122334455", True),
            ("11 2233-4455", "(11) 2233 4455", True),
            ("1122334455", "1122334466", False),
            ("1234567", "91234567", False),  # menos de 8 dígitos
            ("", "", False),
        )
        for uno, otro, esperado in casos:
            with self.subTest(uno=uno, otro=otro):
                self.assertEqual(mismo_telefono(uno, otro), esperado)

    def test_misma_persona_exige_mismo_nombre_y_contacto(self):
        ana = nuevo_cliente(email="ana@example.com")
        casos = (
            (nuevo_cliente(nombre="ana", apellido="perez"), True),
            (nuevo_cliente(telefono="999", email="ANA@example.com"), True),
            (nuevo_cliente(nombre="Tomás"), False),  # el hijo, mismo contacto
            (nuevo_cliente(telefono="1199998888"), False),  # homónima
        )
        for otro, esperado in casos:
            with self.subTest(nombre=otro.nombre, telefono=otro.telefono):
                self.assertEqual(es_la_misma_persona(ana, otro), esperado)


class SuperposicionDeLaMismaPersonaTest(EscenarioDeApi):
    """Reutiliza a Lucía y Martín (de 9 a 12) y la reserva por API."""

    def test_la_misma_persona_no_reserva_dos_sillas_a_la_vez(self):
        self.reservar_con(self.lucia)

        with self.assertRaises(ClienteConTurnoSuperpuesto):
            self.reservar_con(self.martin, cliente=nuevo_cliente(nombre=" ANA "))

    def test_puede_reservar_para_otra_persona_o_en_otro_horario(self):
        self.reservar_con(self.lucia)

        para_el_hijo = self.reservar_con(
            self.martin, cliente=nuevo_cliente(nombre="Tomás", reservado_por="Ana")
        )
        mas_tarde = self.reservar_con(self.martin, hora=time(10))

        self.assertEqual(para_el_hijo.cliente.reservado_por, "Ana")
        self.assertEqual(mas_tarde.hora_inicio, time(10))

    def test_un_turno_cancelado_no_cuenta(self):
        anterior = self.reservar_con(self.lucia)
        anterior.estado = EstadoTurno.CANCELADO
        anterior.save(update_fields=["estado"])

        turno = self.reservar_con(self.martin)

        self.assertEqual(turno.profesional, self.martin)

    def test_la_api_publica_responde_client_overlap(self):
        self.reservar_por_api(profesional=self.lucia.pk)

        respuesta = self.reservar_por_api(profesional=self.martin.pk)

        self.assertEqual(respuesta.status_code, 409)
        self.assertEqual(respuesta.json()["error"]["code"], "client_overlap")

    def test_el_panel_aplica_la_regla_y_muestra_quien_reservo(self):
        self.client.force_login(self.usuario)
        datos = {
            "servicio": self.corte.pk,
            "fecha": FECHA.isoformat(),
            "hora_inicio": "09:00",
            "nombre": "Tomás",
            "apellido": "Pérez",
            "telefono": "1112345678",
            "reservado_por": "Ana Pérez",
        }

        def manual(**cambios):
            with fijar_reloj():
                return self.client.post(
                    reverse("reservas:turnos_panel"),
                    data=datos | cambios,
                    content_type="application/json",
                )

        creado = manual(profesional=self.lucia.pk)
        repetido = manual(profesional=self.martin.pk)
        excel = self.client.get(
            reverse("reservas:exportar_turnos_panel"),
            {"desde": FECHA.isoformat(), "hasta": FECHA.isoformat()},
        )

        self.assertEqual(creado.status_code, 201)
        self.assertEqual(
            creado.json()["turno"]["cliente"]["reservado_por"], "Ana Pérez"
        )
        self.assertEqual(repetido.json()["error"]["code"], "client_overlap")
        filas = list(load_workbook(BytesIO(excel.content)).active.values)
        columna = filas[0].index("Reservado por")
        self.assertEqual(filas[1][columna], "Ana Pérez")
