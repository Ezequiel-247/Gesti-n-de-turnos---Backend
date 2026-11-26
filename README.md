# Sistema de Gestión de Reservas

Backend inicial en Django para el sistema descrito en
[`sistema_de_gesti_n_de_reservas.md`](../sistema_de_gesti_n_de_reservas.md).

## Preparación local

El entorno virtual se guarda en la raíz del proyecto. Desde allí, preparalo y
activálo; después entrá a la carpeta del backend:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
Set-Location backend
```

Si ya estás en `backend/`, activá el entorno con:

```powershell
..\.venv\Scripts\Activate.ps1
```

Con el directorio actual en `backend/` y el entorno activo, ejecutá:

```powershell
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py shell -c "from reservas.models import Negocio; Negocio.objects.create(nombre='Mi negocio')"
python manage.py createsuperuser
python manage.py runserver
```

El servidor local confía para CSRF en los orígenes de Vite
`http://localhost:5173` y `http://127.0.0.1:5173`. Si usás otro host o puerto,
configurá `DJANGO_CSRF_TRUSTED_ORIGINS` como una lista separada por comas.

Sin `DATABASE_URL`, el proyecto usa SQLite para desarrollo local. Para PostgreSQL,
definí `DATABASE_URL` con el formato
`postgresql://usuario:clave@localhost:5432/reservas`. Los parámetros de la URL se
conservan; por ejemplo, agregá `?sslmode=require` si lo exige el proveedor.

Al crear el superusuario, ingresá el ID del negocio creado cuando se solicite ese
campo. El usuario administrador inicia sesión con email. Los comprobantes se
guardan bajo `backend/var/private-media`, fuera de una ruta pública. En los
comandos de configuración ejecutados desde `backend/`, `$PWD\var\private-media`
resuelve a esa ubicación.

## Datos de demostración para el frontend

En una base local vacía, después de las migraciones, cargá el escenario de
peluquería con:

```powershell
python manage.py migrate
python manage.py cargar_demo_peluqueria
python manage.py runserver
```

El comando es idempotente y crea servicios sin seña, con seña opcional y con
seña obligatoria, horarios de martes a sábado, turnos de ejemplo y un día
bloqueado. Usa únicamente nombres y contactos ficticios `.example.test`; por
defecto no crea usuarios ni credenciales. La creación opcional de una cuenta
de panel se explica a continuación. Si la base ya contiene otro negocio, se
detiene sin modificarla: la API pública actualmente selecciona el primer
negocio.

Para crear también una cuenta de panel asociada a **Peluquería Demo**, habilitá
el modo debug solo en desarrollo local y volvé a ejecutar el comando. La
contraseña se genera aleatoriamente y se muestra una sola vez en la terminal:

```powershell
$env:DJANGO_DEBUG = "true"
python manage.py cargar_demo_peluqueria
```

La cuenta usa `admin@peluqueria-demo.example.test`, no es superusuario y solo
se crea con `DEBUG` activo. Si el negocio ya tiene una cuenta, el comando la
conserva sin modificar su contraseña. Estas credenciales son para el panel
local; no se muestran en la reserva pública ni deben usarse en producción.

## Funcionalidad y reglas implementadas

Las reglas de negocio (señas, comprobantes, horarios, cancelaciones) están en
la [especificación](../sistema_de_gesti_n_de_reservas.md), sección 5, y las
rutas en [el contrato frontend-backend](../frontend/contrato-api-backend.md).
Este README cubre solo instalación y operación.

La API protege los endpoints sensibles con límites por ventanas fijas:

| Operación | Límite |
|---|---:|
| Inicio de sesión | 5 intentos por 15 minutos |
| Crear reservas, por IP | 5 por hora |
| Crear reservas, por teléfono | 3 por día |
| Envío asociado al correo | 3 por hora |
| Carga de comprobantes, por IP | 5 por hora |
| Carga de comprobantes, por turno | 3 por hora |

Al exceder un límite, la API responde HTTP 429 y puede incluir `Retry-After`.
Los contadores persisten en la base y almacenan identificadores como HMAC, no
como IP, teléfono, correo o código de turno en claro. Para probar en desarrollo,
esperá el vencimiento indicado en la respuesta; no desactives los límites para
probar el flujo. El comando `limpiar_contadores_limite` elimina contadores
vencidos y debe programarse diariamente en producción.

El comando `cargar_demo_peluqueria` permite probar servicios sin seña, con seña
opcional y obligatoria, horarios, un día bloqueado y turnos de ejemplo. Puede
crear una cuenta del panel solo con `DEBUG` activo; genera una contraseña
aleatoria y la informa una sola vez. No crea una cuenta para el cliente público.

## Configuración de producción

Usá `config.settings_prod` y definí `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`,
`DATABASE_URL`, `PRIVATE_MEDIA_ROOT`, `DJANGO_EMAIL_HOST` y
`DJANGO_DEFAULT_FROM_EMAIL` en el entorno del hosting. `PRIVATE_MEDIA_ROOT`
debe ser un directorio privado, absoluto, existente y escribible, montado en un
volumen persistente. El backend no arranca con producción incompleta. No uses el
disco efímero del contenedor para comprobantes.

Si el frontend se sirve desde otro origen, configurá también
`DJANGO_CSRF_TRUSTED_ORIGINS` con sus orígenes HTTPS exactos, separados por
comas. La configuración de producción no confía en los orígenes locales de Vite.

Para el correo saliente configurá `DJANGO_EMAIL_HOST`,
`DJANGO_DEFAULT_FROM_EMAIL`, y las credenciales correspondientes mediante
`DJANGO_EMAIL_HOST_USER` y `DJANGO_EMAIL_HOST_PASSWORD` cuando el proveedor SMTP
las requiera. El puerto predeterminado es 587 con TLS y el envío tiene un límite
de 10 segundos. El teléfono del negocio debe guardarse en formato internacional
con `+` y código de país (por ejemplo, `+549...`) para generar enlaces válidos
de WhatsApp.

Los límites de frecuencia se configuran en `LIMITES_FRECUENCIA` dentro de
`config/settings.py`; los contadores guardan solo HMAC de los identificadores.
Programá diariamente `python manage.py limpiar_contadores_limite`. El backend
limita a 11 MiB el cuerpo declarado para la carga de comprobantes; configurá
también ese máximo en el proxy o servidor web. Los límites por IP usan
`REMOTE_ADDR`: el proxy debe establecer ese valor con la IP real del cliente.
El backend no confía en `X-Forwarded-For`. Configurá además los logs de acceso
del proxy para no conservar el código de cancelación incluido en la ruta
`/api/publico/turnos/<codigo>/...`.

Para simular localmente el chequeo de producción, definí esas variables con una
clave y base de datos de prueba y un directorio temporal escribible; no uses esta
configuración para exponer un servidor. Si HTTPS termina en un proxy de confianza
que sobrescribe el protocolo, también podés definir
`DJANGO_TRUST_PROXY_SSL_HEADER=true`.

Ejemplo PowerShell para ejecutar localmente el chequeo (no sustituye la
configuración de volúmenes del hosting):

```powershell
$env:DJANGO_SETTINGS_MODULE = "config.settings_prod"
$env:DJANGO_SECRET_KEY = "clave-de-prueba-larga-y-unica-no-usar-en-produccion"
$env:DJANGO_ALLOWED_HOSTS = "localhost"
$env:DATABASE_URL = "postgresql://usuario:clave@localhost:5432/reservas?sslmode=require"
$env:PRIVATE_MEDIA_ROOT = "$PWD\var\private-media"
New-Item -ItemType Directory -Force -Path $env:PRIVATE_MEDIA_ROOT
python manage.py check --deploy --settings=config.settings_prod
```

## Verificaciones

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

El backend ofrece API pública y de panel para disponibilidad, reservas,
cancelaciones, comprobantes privados, calendario `.ics`, notificaciones,
configuración, reportes y exportación. Antes de producción todavía hay que probar SMTP, programar
`python manage.py liberar_turnos_vencidos`, verificar el volumen persistente y
correr CI/concurrencia sobre PostgreSQL real. Las pruebas locales con SQLite no
certifican concurrencia.
