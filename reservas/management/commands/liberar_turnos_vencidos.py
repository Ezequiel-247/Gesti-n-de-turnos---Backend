from django.core.management.base import BaseCommand

from reservas.core import reloj
from reservas.services.turno_service import liberar_turnos_vencidos


class Command(BaseCommand):
    help = "Cancela reservas pendientes sin comprobante con 24 horas o más."

    def handle(self, *args, **options) -> None:
        """Ejecuta el comando; Django lo invoca con `manage.py`.

        Args:
            *args: argumentos posicionales de Django; no se usan.
            **options: opciones de línea de comandos; no se usan.
        """
        cantidad = liberar_turnos_vencidos(ahora=reloj.ahora())
        self.stdout.write(
            self.style.SUCCESS(f"Se liberaron {cantidad} turnos pendientes vencidos.")
        )
