from datetime import timedelta

from django.core.management.base import BaseCommand

from reservas.core import reloj
from reservas.models import ContadorLimite


class Command(BaseCommand):
    help = "Elimina contadores de frecuencia con más de 48 horas."

    def handle(self, *args, **options) -> None:
        """Ejecuta el comando; Django lo invoca con `manage.py`.

        Args:
            *args: argumentos posicionales de Django; no se usan.
            **options: opciones de línea de comandos; no se usan.
        """
        limite = reloj.ahora() - timedelta(hours=48)
        cantidad, _ = ContadorLimite.objects.filter(
            inicio_ventana__lt=limite,
        ).delete()
        self.stdout.write(
            self.style.SUCCESS(f"Se eliminaron {cantidad} contadores vencidos.")
        )
