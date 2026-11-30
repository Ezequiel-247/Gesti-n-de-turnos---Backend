"""Demo pública (portfolio) en un hosting gratuito: Render + Neon.

Parte de la configuración de producción (HTTPS, cookies seguras, PostgreSQL,
`DEBUG=False`) y relaja solo lo que la demo no tiene o no necesita:

- Sin disco persistente: los comprobantes van a una carpeta temporal. Se
  pierden al reiniciar, que es justo cuando la demo vuelve a la semilla
  (`reiniciar_demo`).
- Sin correo real: los mails se escriben en el log; nadie recibe nada.
- Límites de frecuencia altos: detrás del proxy de Render todas las visitas
  comparten IP, y quien prueba la demo reserva varias veces seguidas.

No usar para un negocio real: para eso está `settings_prod`.
"""

import os
import tempfile
from pathlib import Path

_media_demo = Path(tempfile.gettempdir()) / "demo-comprobantes"
_media_demo.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("PRIVATE_MEDIA_ROOT", str(_media_demo))
# Producción exige SMTP; la demo no envía correo (ver EMAIL_BACKEND abajo).
os.environ.setdefault("DJANGO_EMAIL_HOST", "localhost")
os.environ.setdefault("DJANGO_DEFAULT_FROM_EMAIL", "demo@peluqueria-demo.example.test")

from .settings_prod import *  # noqa: E402, F403

DEMO_MODE = True
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

_LIMITE_DEMO = {"max_intentos": 200, "ventana_segundos": 3600}
LIMITES_FRECUENCIA = {
    categoria: dict(_LIMITE_DEMO)
    for categoria in LIMITES_FRECUENCIA  # noqa: F405
}
