from django.db import models
from django.db.models import Q

from .negocio_model import Negocio
from .profesional_model import Profesional


class DiaBloqueado(models.Model):
    negocio = models.ForeignKey(
        Negocio,
        on_delete=models.CASCADE,
        related_name="dias_bloqueados",
    )
    # RN-21: vacío bloquea todo el local; con valor, solo a ese profesional.
    profesional = models.ForeignKey(
        Profesional,
        on_delete=models.CASCADE,
        related_name="dias_bloqueados",
        null=True,
        blank=True,
    )
    fecha = models.DateField()
    motivo = models.CharField(max_length=255, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["negocio", "fecha"],
                condition=Q(profesional__isnull=True),
                name="dia_bloqueado_unico_del_local",
            ),
            models.UniqueConstraint(
                fields=["profesional", "fecha"],
                condition=Q(profesional__isnull=False),
                name="dia_bloqueado_unico_por_profesional",
            ),
        ]
        ordering = ["fecha"]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return str(self.fecha)
