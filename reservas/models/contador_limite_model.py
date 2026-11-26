from django.db import models


class ContadorLimite(models.Model):
    clave = models.CharField(max_length=64)
    inicio_ventana = models.DateTimeField()
    cantidad = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["clave", "inicio_ventana"],
                name="limite_clave_ventana_unica",
            ),
        ]
        indexes = [
            models.Index(fields=["inicio_ventana"], name="limite_inicio_idx"),
        ]
