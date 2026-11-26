from django.db import models
from django.db.models import Q

from .negocio_model import Negocio


class ModalidadSena(models.TextChoices):
    SIN_SENA = "sin_sena", "Sin seña"
    OPCIONAL = "opcional", "Seña opcional"
    OBLIGATORIA = "obligatoria", "Seña obligatoria"


class Servicio(models.Model):
    negocio = models.ForeignKey(
        Negocio,
        on_delete=models.PROTECT,
        related_name="servicios",
    )
    nombre = models.CharField(max_length=120)
    duracion_servicio = models.PositiveSmallIntegerField(
        help_text="Duración en minutos"
    )
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    modalidad_sena = models.CharField(
        max_length=12,
        choices=ModalidadSena.choices,
        default=ModalidadSena.SIN_SENA,
    )
    monto_sena = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text="Monto mínimo de seña; cero cuando el servicio no lleva seña.",
    )
    esta_activo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(duracion_servicio__gt=0),
                name="servicio_duracion_positiva",
            ),
            models.CheckConstraint(
                condition=Q(precio__gte=0),
                name="servicio_precio_no_negativo",
            ),
            models.CheckConstraint(
                condition=(
                    Q(modalidad_sena=ModalidadSena.SIN_SENA, monto_sena=0)
                    | Q(
                        modalidad_sena__in=[
                            ModalidadSena.OPCIONAL,
                            ModalidadSena.OBLIGATORIA,
                        ],
                        monto_sena__gt=0,
                        monto_sena__lte=models.F("precio"),
                    )
                ),
                name="servicio_modalidad_sena_monto_valido",
            ),
        ]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return self.nombre

    def requiere_sena(self, abonar_sena: bool) -> bool:
        """Indica si la reserva de este servicio lleva seña (RN-07).

        Args:
            abonar_sena: elección del cliente; solo cuenta en la opcional.

        Returns:
            True para la modalidad obligatoria, o para la opcional cuando
            el cliente la elige.
        """
        es_obligatoria = self.modalidad_sena == ModalidadSena.OBLIGATORIA
        es_opcional_elegida = (
            self.modalidad_sena == ModalidadSena.OPCIONAL and abonar_sena
        )
        return es_obligatoria or es_opcional_elegida

    def rechaza_sena_elegida(self, abonar_sena: bool) -> bool:
        """Indica si el cliente eligió pagar una seña que el servicio no admite.

        Args:
            abonar_sena: elección del cliente.

        Returns:
            True si eligió señar un servicio `sin_sena` (RN-07).
        """
        return abonar_sena and self.modalidad_sena == ModalidadSena.SIN_SENA
