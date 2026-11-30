from secrets import token_urlsafe

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reservas.core import reloj
from reservas.core.disponibilidad import ZONA_HORARIA_NEGOCIO
from reservas.demo.semilla import EMAIL_CUENTA_DEMO, NOMBRE_NEGOCIO, sembrar
from reservas.models import Negocio, Turno


class Command(BaseCommand):
    help = (
        "BORRA TODOS LOS DATOS y carga la demo pública (varias semanas de turnos, "
        "relativos a hoy). Pensado para el arranque de la demo en Render."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--borrar-todo",
            action="store_true",
            help="Confirma que se borran todos los datos de la base.",
        )

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        """Reinicia la base con la semilla de la demo.

        Precondiciones:
            `--borrar-todo`; `DEBUG` o `DJANGO_DEMO_MODE=true`; y la base no
            tiene otro negocio que el de la demo (protege una instalación real).

        Args:
            *args: argumentos posicionales de Django; no se usan.
            **options: `borrar_todo`.

        Raises:
            CommandError: falta alguna de las precondiciones.
        """
        _exigir_permiso(options["borrar_todo"])
        password = settings.DEMO_PANEL_PASSWORD or token_urlsafe(12)
        ahora = reloj.ahora().astimezone(ZONA_HORARIA_NEGOCIO)
        negocio = sembrar(ahora=ahora, password=password)
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo lista: {negocio.nombre}, {Turno.objects.count()} turnos.\n"
                f"  Panel: {EMAIL_CUENTA_DEMO}"
            )
        )
        if not settings.DEMO_PANEL_PASSWORD:
            self.stdout.write(f"  Contraseña generada: {password}")


def _exigir_permiso(confirmado: bool) -> None:
    """Corta si falta la confirmación, el modo demo o hay un negocio real."""
    otro_negocio = Negocio.objects.exclude(nombre=NOMBRE_NEGOCIO).exists()
    motivos = (
        (not confirmado, "Agregá --borrar-todo: el comando borra toda la base."),
        (
            not (settings.DEBUG or settings.DEMO_MODE),
            "Solo corre con DJANGO_DEBUG=true o DJANGO_DEMO_MODE=true.",
        ),
        (otro_negocio, "La base tiene otro negocio: no se borra una instalación real."),
    )
    motivo = next((texto for aplica, texto in motivos if aplica), None)
    if motivo:
        raise CommandError(motivo)
