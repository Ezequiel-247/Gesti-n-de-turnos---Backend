"""RN-23: reservas y cambios de agenda se serializan sobre la fila del negocio.

Las pruebas de concurrencia real (PROF-05, DISP-09) requieren PostgreSQL;
aquí se fija el invariante que las sostiene y se cubren en secuencia los casos
de borde del ADR 0009 que ese bloqueo resuelve.
"""

from datetime import time
from unittest.mock import patch

from django.core.exceptions import ValidationError

from reservas.core.excepciones import HorarioNoDisponible, ProfesionalNoDisponible
from reservas.models import EstadoTurno, Turno
from reservas.services import comun
from reservas.services.dia_bloqueado_service import guardar_dia_bloqueado
from reservas.services.horario_service import guardar_horario
from reservas.services.negocio_service import actualizar_negocio
from reservas.services.profesional_service import guardar_profesional
from reservas.services.servicio_service import guardar_servicio
from reservas.services.turno_service import reprogramar_turno

from .fabricas import AHORA, FECHA, nuevo_cliente, reservar
from .test_reservas_por_profesional import EscenarioConDosProfesionales


class EscenarioConPanel(EscenarioConDosProfesionales):
    """Agrega la edición de profesionales como la hace el panel."""

    def guardar(self, profesional, **cambios):
        datos = {
            "nombre": profesional.nombre,
            "esta_activo": profesional.esta_activo,
            "servicios": list(profesional.servicios.all()),
        }
        return guardar_profesional(
            negocio=self.negocio, datos=datos | cambios, profesional_id=profesional.pk
        )


class InvarianteDelBloqueoTest(EscenarioConPanel):
    """Toda escritura que cambia la disponibilidad toma el bloqueo del negocio."""

    def assertBloqueaElNegocio(self, modulo, operacion):
        espia = patch(
            f"reservas.services.{modulo}.bloquear_negocio",
            wraps=comun.bloquear_negocio,
        )
        with espia as bloquear:
            operacion()
        bloquear.assert_called_with(self.negocio.pk)

    def test_reservar_y_reprogramar(self):
        turno = self.reservar_con(self.lucia)

        self.assertBloqueaElNegocio(
            "turno_service",
            lambda: self.reservar_con(self.martin, cliente=nuevo_cliente(nombre="Bea")),
        )
        self.assertBloqueaElNegocio(
            "turno_service",
            lambda: reprogramar_turno(
                turno_id=turno.pk, fecha=FECHA, hora_inicio=time(10), ahora=AHORA
            ),
        )

    def test_cambios_de_agenda_y_configuracion(self):
        operaciones = {
            "horario_service": lambda: guardar_horario(
                negocio=self.negocio,
                datos={
                    "profesional": self.lucia,
                    "dia_semana": 2,
                    "hora_inicio": time(9),
                    "hora_fin": time(12),
                },
            ),
            "dia_bloqueado_service": lambda: guardar_dia_bloqueado(
                negocio=self.negocio,
                datos={"profesional": None, "fecha": FECHA, "motivo": ""},
            ),
            "servicio_service": lambda: guardar_servicio(
                negocio=self.negocio,
                datos={"nombre": "Corte clásico"},
                servicio_id=self.corte.pk,
            ),
            "profesional_service": lambda: self.guardar(self.martin, esta_activo=False),
            "negocio_service": lambda: actualizar_negocio(
                negocio=self.negocio, datos={"intervalo_inicios_minutos": 15}
            ),
        }
        for modulo, operacion in operaciones.items():
            with self.subTest(modulo=modulo):
                self.assertBloqueaElNegocio(modulo, operacion)


class CasosDeBordeDelBloqueoTest(EscenarioConPanel):
    """Casos del ADR 0009 que un bloqueo por profesional dejaría abiertos."""

    def test_cierre_del_local_y_reserva_del_mismo_dia(self):
        # Caso 3: el turno previo se conserva (RN-17); los nuevos se rechazan.
        previo = self.reservar_con(self.lucia)

        guardar_dia_bloqueado(
            negocio=self.negocio,
            datos={"profesional": None, "fecha": FECHA, "motivo": "Feriado"},
        )

        previo.refresh_from_db()
        self.assertNotEqual(previo.estado, EstadoTurno.CANCELADO)
        with self.assertRaises(HorarioNoDisponible):
            self.reservar_con(self.martin, cliente=nuevo_cliente(nombre="Bea"))

    def test_profesional_desactivado(self):
        # Caso 4. Se agrega una tercera para no caer en la agenda única.
        self.crear_profesional("Inés")
        self.guardar(self.martin, esta_activo=False)

        with self.assertRaises(ProfesionalNoDisponible):
            self.reservar_con(self.martin)
        self.assertFalse(Turno.objects.exists())

    def test_profesional_sin_el_servicio(self):
        # Caso 4
        self.guardar(self.lucia, servicios=[])

        with self.assertRaises(ProfesionalNoDisponible):
            self.reservar_con(self.lucia)
        self.assertFalse(Turno.objects.exists())

    def test_fin_de_la_agenda_unica_exige_elegir(self):
        # Caso 5: al activarse un segundo profesional, ya no se asigna solo.
        self.guardar(self.martin, esta_activo=False)
        asignado = reservar(self.corte)

        self.guardar(self.martin, esta_activo=True)

        self.assertEqual(asignado.profesional, self.lucia)
        with self.assertRaises(ValidationError):
            reservar(
                self.corte, hora_inicio=time(10), cliente=nuevo_cliente(nombre="Bea")
            )

    def test_reprogramaciones_cruzadas_entre_profesionales(self):
        # Caso 6: A pasa de Lucía a Martín y B de Martín a Lucía.
        turno_a = self.reservar_con(self.lucia)
        turno_b = self.reservar_con(self.martin, cliente=nuevo_cliente(nombre="Bea"))

        def mover(turno, profesional, hora):
            return reprogramar_turno(
                turno_id=turno.pk,
                fecha=FECHA,
                hora_inicio=hora,
                ahora=AHORA,
                origen="panel",
                profesional_id=profesional.pk,
            )

        a = mover(turno_a, self.martin, time(10))
        b = mover(turno_b, self.lucia, time(9))

        self.assertEqual((a.profesional, a.hora_inicio), (self.martin, time(10)))
        self.assertEqual((b.profesional, b.hora_inicio), (self.lucia, time(9)))
