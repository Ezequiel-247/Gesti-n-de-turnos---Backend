from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from reservas.core.disponibilidad import (
    obtener_horarios_libres,
    validar_fecha_reservable,
)
from reservas.core.excepciones import (
    FechaReservaFueraDeHorizonte,
    IntervaloHorarioInvalido,
)
from reservas.core.intervalos import se_superponen, sumar_minutos

ZONA_HORARIA = ZoneInfo("America/Argentina/Buenos_Aires")
FECHA = date(2026, 10, 19)


class IntervalosTest(SimpleTestCase):
    def test_intervalos_contiguos_no_se_superponen(self):
        self.assertFalse(se_superponen(time(9), time(10), time(10), time(11)))

    def test_solapamiento_parcial_se_detecta(self):
        self.assertTrue(se_superponen(time(9), time(10, 30), time(10), time(11)))

    def test_intervalos_separados_no_se_superponen(self):
        self.assertFalse(se_superponen(time(9), time(10), time(11), time(12)))

    def test_sumar_minutos_calcula_hora_final(self):
        self.assertEqual(sumar_minutos(time(9, 15), 45), time(10))

    def test_sumar_minutos_rechaza_cruzar_medianoche(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            sumar_minutos(time(23, 45), 30)

    def test_sumar_minutos_rechaza_duracion_no_positiva(self):
        for minutos in (0, -15):
            with (
                self.subTest(minutos=minutos),
                self.assertRaises(IntervaloHorarioInvalido),
            ):
                sumar_minutos(time(9), minutos)


class DisponibilidadTest(SimpleTestCase):
    def calcular(self, **cambios):
        argumentos = {
            "fecha": FECHA,
            "franjas": [(time(9), time(12))],
            "descansos": [],
            "turnos_ocupados": [],
            "duracion_minutos": 30,
            "ahora": datetime(2026, 10, 19, 8, tzinfo=ZONA_HORARIA),
            "dia_bloqueado": False,
        }
        argumentos.update(cambios)
        return obtener_horarios_libres(**argumentos)

    def test_inicios_avanzan_en_intervalos_de_30_minutos(self):
        horarios = self.calcular(
            franjas=[
                (time(9), time(12)),
                (time(14), time(17)),
            ],
            duracion_minutos=45,
        )

        self.assertEqual(
            horarios,
            [
                time(9),
                time(9, 30),
                time(10),
                time(10, 30),
                time(11),
                time(14),
                time(14, 30),
                time(15),
                time(15, 30),
                time(16),
            ],
        )

    def test_servicio_largo_ofrece_inicios_cada_30_minutos_y_respeta_descanso(self):
        horarios = self.calcular(
            franjas=[(time(9), time(21))],
            descansos=[(time(14), time(15))],
            duracion_minutos=180,
        )

        self.assertEqual(
            horarios,
            [
                time(9),
                time(9, 30),
                time(10),
                time(10, 30),
                time(11),
                time(15),
                time(15, 30),
                time(16),
                time(16, 30),
                time(17),
                time(17, 30),
                time(18),
            ],
        )

    def test_turno_que_termina_justo_al_cierre_es_disponible(self):
        horarios = self.calcular(
            franjas=[(time(9), time(10))],
            duracion_minutos=60,
        )

        self.assertEqual(horarios, [time(9)])

    def test_turno_que_excede_el_cierre_no_es_disponible(self):
        horarios = self.calcular(
            franjas=[(time(9), time(10))],
            duracion_minutos=61,
        )

        self.assertEqual(horarios, [])

    def test_descanso_filtra_solapamientos_y_permite_extremos_contiguos(self):
        horarios = self.calcular(
            franjas=[(time(9), time(12))],
            descansos=[(time(10), time(10, 30))],
            duracion_minutos=30,
        )

        self.assertEqual(
            horarios,
            [time(9), time(9, 30), time(10, 30), time(11), time(11, 30)],
        )

    def test_turnos_activos_filtran_solapamientos_y_permiten_contiguidad(self):
        horarios = self.calcular(
            turnos_ocupados=[(time(10), time(10, 30))],
            duracion_minutos=30,
        )

        self.assertEqual(
            horarios,
            [time(9), time(9, 30), time(10, 30), time(11), time(11, 30)],
        )

    def test_no_ofrece_horarios_pasados_segun_reloj_inyectado(self):
        horarios = self.calcular(
            franjas=[(time(9), time(12))],
            duracion_minutos=30,
            ahora=datetime(2026, 10, 19, 10, 15, tzinfo=ZONA_HORARIA),
        )

        self.assertEqual(horarios, [time(10, 30), time(11), time(11, 30)])

    def test_aplica_anticipacion_minima_y_acepta_el_limite_exactamente(self):
        horarios = self.calcular(
            ahora=datetime(2026, 10, 19, 7, tzinfo=ZONA_HORARIA),
            anticipacion_minima=timedelta(hours=2),
        )
        self.assertEqual(horarios[0], time(9))

        horarios_tarde = self.calcular(
            ahora=datetime(2026, 10, 19, 7, 1, tzinfo=ZONA_HORARIA),
            anticipacion_minima=timedelta(hours=2),
        )
        self.assertEqual(horarios_tarde[0], time(9, 30))

    def test_fecha_reservable_rechaza_dias_fuera_del_horizonte(self):
        ahora = datetime(2026, 10, 19, 8, tzinfo=ZONA_HORARIA)

        with self.assertRaises(FechaReservaFueraDeHorizonte):
            validar_fecha_reservable(fecha=date(2026, 11, 9), ahora=ahora)

        validar_fecha_reservable(fecha=date(2026, 11, 8), ahora=ahora)

    def test_fecha_bloqueada_no_ofrece_horarios(self):
        horarios = self.calcular(dia_bloqueado=True)

        self.assertEqual(horarios, [])

    def test_fecha_sin_franjas_no_ofrece_horarios(self):
        horarios = self.calcular(franjas=[])

        self.assertEqual(horarios, [])

    def test_horarios_devuelve_ordenados_y_sin_duplicados(self):
        horarios = self.calcular(
            franjas=[
                (time(14), time(15)),
                (time(9), time(10)),
            ],
            duracion_minutos=30,
        )

        self.assertEqual(horarios, [time(9), time(9, 30), time(14), time(14, 30)])

    def test_intervalo_configurable_define_el_paso_entre_inicios(self):
        # RN-11 / ADR 0008: el paso no depende de la duración del servicio.
        horarios = self.calcular(
            franjas=[(time(9), time(10, 30))],
            duracion_minutos=45,
            intervalo_minutos=15,
        )

        self.assertEqual(
            horarios,
            [time(9), time(9, 15), time(9, 30), time(9, 45)],
        )

    def test_intervalo_debe_ser_entero_positivo(self):
        for intervalo in (0, -15, 15.0):
            with (
                self.subTest(intervalo=intervalo),
                self.assertRaises(IntervaloHorarioInvalido),
            ):
                self.calcular(intervalo_minutos=intervalo)

    def test_duracion_debe_ser_positiva(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            self.calcular(duracion_minutos=0)

    def test_rechaza_reloj_sin_zona_horaria(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            self.calcular(ahora=datetime(2026, 10, 19, 8))

    def test_rechaza_rango_de_atencion_invalido(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            self.calcular(franjas=[(time(12), time(9))])

    def test_rechaza_descanso_invalido(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            self.calcular(descansos=[(time(10), time(10))])

    def test_rechaza_turno_existente_invalido(self):
        with self.assertRaises(IntervaloHorarioInvalido):
            self.calcular(turnos_ocupados=[(time(11), time(10))])
