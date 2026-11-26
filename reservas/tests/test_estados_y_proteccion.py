"""EST-04, EST-07 y MOD-14: transiciones de estado, bloqueo de días con turnos
y protección del historial."""

import json
from datetime import time

from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from reservas.core.excepciones import TransicionInvalida
from reservas.models import EstadoComprobante, EstadoTurno, Turno
from reservas.services.turno_service import (
    cancelar_turno,
    marcar_atendido,
    rechazar_comprobante,
    reprogramar_turno,
    validar_sena,
)

from .fabricas import (
    AHORA,
    FECHA,
    crear_cliente,
    crear_horario,
    crear_negocio,
    crear_servicio_con_sena,
    crear_turno_directo,
    crear_usuario,
    profesional_principal,
)

P, C, A, X = (
    EstadoTurno.PENDIENTE,
    EstadoTurno.CONFIRMADO,
    EstadoTurno.ATENDIDO,
    EstadoTurno.CANCELADO,
)
INVALIDA = None

# Sección 5.1: estado resultante de cada acción; INVALIDA = TransicionInvalida.
# El Pendiente tiene un comprobante recibido sin revisar (CU-02).
TRANSICIONES = {
    "validar_sena": {P: C, C: INVALIDA, A: INVALIDA, X: INVALIDA},
    "rechazar_comprobante": {P: P, C: INVALIDA, A: INVALIDA, X: INVALIDA},
    "marcar_atendido": {P: INVALIDA, C: A, A: INVALIDA, X: INVALIDA},
    "cancelar": {P: X, C: X, A: INVALIDA, X: INVALIDA},
    "reprogramar": {P: P, C: C, A: INVALIDA, X: INVALIDA},
}

ACCIONES = {
    "validar_sena": lambda turno: validar_sena(turno.pk),
    "rechazar_comprobante": lambda turno: rechazar_comprobante(turno_id=turno.pk),
    "marcar_atendido": lambda turno: marcar_atendido(turno.pk),
    "cancelar": lambda turno: cancelar_turno(turno.pk),
    "reprogramar": lambda turno: reprogramar_turno(
        turno_id=turno.pk,
        fecha=FECHA,
        hora_inicio=time(11),
        ahora=AHORA,
        origen="panel",
    ),
}


class EscenarioConTurno(TestCase):
    def setUp(self):
        self.negocio = crear_negocio()
        self.servicio = crear_servicio_con_sena(self.negocio)
        crear_horario(self.negocio)

    def turno_en(self, estado, **campos):
        return crear_turno_directo(
            self.servicio,
            crear_cliente(),
            estado=estado,
            monto_sena=self.servicio.monto_sena,
            comprobante="comprobantes/archivo.pdf",
            estado_comprobante=EstadoComprobante.RECIBIDO,
            **campos,
        )


class TransicionesDeEstadoTest(EscenarioConTurno):
    """EST-04: todas las combinaciones de estado y acción."""

    def aplicar(self, accion, estado):
        turno = self.turno_en(estado)
        resultado = INVALIDA
        try:
            ACCIONES[accion](turno)
            turno.refresh_from_db()
            resultado = turno.estado
        except TransicionInvalida:
            turno.refresh_from_db()
            self.assertEqual(turno.estado, estado, "un rechazo no cambia el estado")
        Turno.objects.all().delete()
        return resultado

    def test_matriz_de_transiciones(self):
        for accion, por_estado in TRANSICIONES.items():
            for estado, esperado in por_estado.items():
                with self.subTest(accion=accion, estado=estado):
                    self.assertEqual(self.aplicar(accion, estado), esperado)


class BloquearDiaConTurnosTest(EscenarioConTurno):
    """EST-07 / RN-17: bloquear informa los turnos y no los cancela."""

    def test_informa_los_que_ocupan_agenda_y_los_conserva(self):
        activo = self.turno_en(C)
        self.turno_en(X, inicio=time(11), fin=time(11, 30))
        self.client.force_login(crear_usuario(self.negocio))

        respuesta = self.client.post(
            reverse("reservas:dias_bloqueados_panel"),
            data=json.dumps({"fecha": FECHA.isoformat(), "motivo": "Feriado"}),
            content_type="application/json",
        )

        activo.refresh_from_db()
        self.assertEqual(respuesta.status_code, 201)
        self.assertEqual(respuesta.json()["turnos_existentes"], 1)
        self.assertEqual(activo.estado, C)


class HistorialProtegidoTest(EscenarioConTurno):
    """MOD-14 / M-03: lo que tiene turnos no se borra en la base."""

    def test_no_se_borra_nada_referido_por_un_turno(self):
        turno = self.turno_en(C)
        protegidos = {
            "servicio": turno.servicio,
            "cliente": turno.cliente,
            "profesional": profesional_principal(self.negocio),
            "negocio": self.negocio,
        }

        for nombre, instancia in protegidos.items():
            with self.subTest(nombre):
                with self.assertRaises(ProtectedError):
                    instancia.delete()
        self.assertTrue(Turno.objects.filter(pk=turno.pk).exists())
