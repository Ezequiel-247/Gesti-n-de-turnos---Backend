from django.db import models


class Cliente(models.Model):
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)
    telefono = models.CharField(max_length=30)
    email = models.EmailField(blank=True)
    # ADR 0010: vacío = el contacto es de quien se atiende; con valor, el
    # teléfono y el email son de quien reservó para otra persona.
    reservado_por = models.CharField(max_length=200, blank=True)

    def __str__(self) -> str:
        """Representación legible en el admin y en los logs."""
        return f"{self.nombre} {self.apellido}"
