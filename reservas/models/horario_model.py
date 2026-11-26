from django.db import models
from django.db.models import F, Q

from .negocio_model import Negocio
from .profesional_model import Profesional


class DiaSemana(models.IntegerChoices):
    LUNES = 1, "Lunes"
    MARTES = 2, "Martes"
    MIERCOLES = 3, "Miércoles"
    JUEVES = 4, "Jueves"
    VIERNES = 5, "Viernes"
    SABADO = 6, "Sábado"
    DOMINGO = 7, "Domingo"


class HorarioAtencion(models.Model):
    # Se conserva junto a `profesional` hasta la etapa 3 del ADR 0009 (CAM-43);
    # el servicio garantiza que coincida con `profesional.negocio`.
    negocio = models.ForeignKey(
        Negocio,
        on_delete=models.CASCADE,
        related_name="horarios",
    )
    # RN-21: cada franja es de un profesional.
    profesional = models.ForeignKey(
        Profesional,
        on_delete=models.CASCADE,
        related_name="horarios",
    )
    dia_semana = models.PositiveSmallIntegerField(
        choices=DiaSemana.choices,
        help_text="1 = lunes ... 7 = domingo (ISO)",
    )
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(dia_semana__gte=1, dia_semana__lte=7),
                name="horario_dia_valido",
            ),
            models.CheckConstraint(
                condition=Q(hora_fin__gt=F("hora_inicio")),
                name="horario_fin_posterior_inicio",
            ),
        ]
        ordering = ["dia_semana", "hora_inicio"]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return f"{self.get_dia_semana_display()} {self.hora_inicio}-{self.hora_fin}"


class Descanso(models.Model):
    horario = models.ForeignKey(
        HorarioAtencion,
        on_delete=models.CASCADE,
        related_name="descansos",
    )
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(hora_fin__gt=F("hora_inicio")),
                name="descanso_fin_posterior_inicio",
            ),
        ]
        ordering = ["hora_inicio"]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return f"{self.hora_inicio}-{self.hora_fin}"
