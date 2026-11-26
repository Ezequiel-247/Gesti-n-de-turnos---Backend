from django.db import models
from django.db.models import F, Q

from .archivos import (
    almacenamiento_privado,
    generar_codigo_cancelacion,
    ruta_comprobante,
)
from .cliente_model import Cliente
from .profesional_model import Profesional
from .servicio_model import Servicio


class EstadoTurno(models.TextChoices):
    PENDIENTE = "pendiente", "Pendiente"
    CONFIRMADO = "confirmado", "Confirmado"
    ATENDIDO = "atendido", "Atendido"
    CANCELADO = "cancelado", "Cancelado"


class EstadoComprobante(models.TextChoices):
    RECIBIDO = "recibido", "Recibido"
    RECHAZADO = "rechazado", "Rechazado"
    VALIDADO = "validado", "Validado"


ESTADOS_QUE_OCUPAN_AGENDA = (
    EstadoTurno.PENDIENTE,
    EstadoTurno.CONFIRMADO,
    EstadoTurno.ATENDIDO,
)


class Turno(models.Model):
    cliente = models.ForeignKey(
        Cliente,
        on_delete=models.PROTECT,
        related_name="turnos",
    )
    servicio = models.ForeignKey(
        Servicio,
        on_delete=models.PROTECT,
        related_name="turnos",
    )
    # RN-20 y RN-22: el turno ocupa solo la agenda de su profesional.
    profesional = models.ForeignKey(
        Profesional,
        on_delete=models.PROTECT,
        related_name="turnos",
    )
    fecha = models.DateField()
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()
    estado = models.CharField(max_length=12, choices=EstadoTurno.choices)
    sena_recibida = models.BooleanField(default=False)
    monto_sena = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    precio_cobrado = models.DecimalField(max_digits=10, decimal_places=2)
    comprobante = models.FileField(
        upload_to=ruta_comprobante,
        storage=almacenamiento_privado,
        blank=True,
    )
    estado_comprobante = models.CharField(
        max_length=10,
        choices=EstadoComprobante.choices,
        blank=True,
        default="",
    )
    codigo_cancelacion = models.CharField(
        max_length=64,
        unique=True,
        editable=False,
        default=generar_codigo_cancelacion,
    )
    notificado = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(estado__in=EstadoTurno.values),
                name="turno_estado_valido",
            ),
            models.CheckConstraint(
                condition=Q(estado_comprobante__in=["", *EstadoComprobante.values]),
                name="turno_estado_comprobante_valido",
            ),
            models.CheckConstraint(
                condition=Q(hora_fin__gt=F("hora_inicio")),
                name="turno_fin_posterior_inicio",
            ),
            models.CheckConstraint(
                condition=Q(monto_sena__gte=0),
                name="turno_sena_no_negativa",
            ),
            models.CheckConstraint(
                condition=Q(monto_sena__lte=F("precio_cobrado")),
                name="turno_sena_no_supera_precio",
            ),
            models.CheckConstraint(
                condition=Q(precio_cobrado__gte=0),
                name="turno_precio_no_negativo",
            ),
        ]
        indexes = [
            models.Index(fields=["fecha", "estado"], name="turno_fecha_estado_idx")
        ]
        ordering = ["fecha", "hora_inicio"]

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return f"{self.fecha} {self.hora_inicio} - {self.cliente}"
