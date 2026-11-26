"""Errores de dominio (V-03). Las vistas los traducen a HTTP en `routes/api.py`."""


class ErrorDeDominio(Exception):
    """Base de toda regla de negocio incumplida."""


class IntervaloHorarioInvalido(ErrorDeDominio):
    """Datos de fecha, hora o reloj mal formados para el cálculo de agenda."""


class EntidadNoEncontrada(ErrorDeDominio):
    """El recurso no existe o pertenece a otro negocio (R-04)."""


class ServicioInactivo(ErrorDeDominio):
    """El servicio no admite reservas nuevas (CU-05 2a)."""


class FechaReservaFueraDeHorizonte(ErrorDeDominio):
    """La fecha está antes de hoy o después del horizonte público (RN-12)."""


class HorarioNoDisponible(ErrorDeDominio):
    """El horario ya no está libre (RN-02, RNF-06)."""


class ProfesionalNoDisponible(ErrorDeDominio):
    """El profesional no existe, está inactivo o no hace el servicio (RN-20)."""


class ClienteConTurnoSuperpuesto(ErrorDeDominio):
    """La misma persona ya tiene un turno activo a esa hora (ADR 0010)."""


class TransicionInvalida(ErrorDeDominio):
    """El estado actual del turno no admite la operación (sección 5.1)."""


class LimiteFrecuenciaExcedido(ErrorDeDominio):
    """Se superó un límite de intentos (S-13)."""

    def __init__(self, segundos_para_reintentar: int) -> None:
        """Guarda la espera para el encabezado `Retry-After`."""
        self.segundos_para_reintentar = segundos_para_reintentar
        super().__init__("Se alcanzó el límite de solicitudes. Intentá más tarde.")


class CancelacionPublicaNoConfigurada(ErrorDeDominio):
    """El negocio no configuró el plazo de cancelación pública (RN-06)."""

    def __init__(self, negocio) -> None:
        """Guarda el negocio para informar su contacto al cliente."""
        self.negocio = negocio
        super().__init__("El negocio todavía no habilitó la cancelación pública.")


class CancelacionPublicaFueraDePlazo(ErrorDeDominio):
    """Ya pasó el plazo de cancelación pública (RN-06, CU-04 2a)."""

    def __init__(self, negocio) -> None:
        """Guarda el negocio para informar su contacto al cliente."""
        self.negocio = negocio
        super().__init__("El plazo para cancelar este turno ya pasó.")
