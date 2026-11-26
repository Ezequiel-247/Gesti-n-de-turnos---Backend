from django.db import models

from .negocio_model import Negocio


class Profesional(models.Model):
    """Persona del local que atiende turnos (RN-18, ADR 0009)."""

    negocio = models.ForeignKey(
        Negocio,
        on_delete=models.PROTECT,
        related_name="profesionales",
    )
    nombre = models.CharField(max_length=120)
    esta_activo = models.BooleanField(default=True)
    # RN-19: servicios que realiza; precio y duración siguen siendo del servicio.
    servicios = models.ManyToManyField(
        "Servicio",
        related_name="profesionales",
        blank=True,
    )

    class Meta:
        constraints = [
            # El cliente elige por nombre (RN-20): dos iguales serían ambiguos.
            models.UniqueConstraint(
                fields=["negocio", "nombre"],
                name="profesional_nombre_unico_por_negocio",
            ),
        ]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return self.nombre
