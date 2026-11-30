# Gestión de turnos — Backend

API JSON en Django para que peluquerías y locales pequeños reciban reservas
online, cobren señas y administren su agenda desde un panel. El frontend
(React + TypeScript) vive en otro repositorio y consume esta API.

## Funcionalidades

- **Reserva pública** sin cuenta: el cliente elige servicio, profesional, día y
  horario, y recibe un correo con un archivo `.ics`, un enlace de WhatsApp y un
  código para cancelar.
- **Señas:** cada servicio puede no tener seña, tenerla opcional u
  obligatoria. El monto configurado es un mínimo: el cliente puede señar más,
  hasta el precio total. Adjunta el comprobante y el negocio lo valida o lo
  rechaza. Los turnos sin comprobante se liberan a las 24 horas.
- **Varios profesionales,** cada uno con sus servicios, franjas, descansos,
  francos y vacaciones. Dos profesionales pueden atender a la misma hora; el
  negocio puede cerrar un día para todos. Con un solo profesional activo, el
  cliente no necesita elegirlo.
- **Una persona, un turno a la vez:** la misma persona no puede ocupar dos
  turnos superpuestos, pero se puede reservar para otra persona (un hijo, la
  pareja) indicando quién reserva.
- **Panel del negocio:** agenda diaria filtrable por profesional, reservas
  manuales, reprogramación (también a otro profesional), cancelaciones,
  validación de comprobantes, reporte del día y exportación a Excel.
- **Seguridad:** sesión y CSRF en el panel, aislamiento entre negocios,
  comprobantes fuera de rutas públicas, límites de frecuencia con
  identificadores guardados como HMAC, Excel protegido contra inyección de
  fórmulas y logs sin datos personales.

## Stack

Python 3.12 o superior · Django 6.1 · PostgreSQL en producción (SQLite en
desarrollo) · `icalendar` · `openpyxl` · `ruff`.

## Arquitectura

```text
config/                  settings de desarrollo y producción
reservas/
├── routes/              vistas HTTP: publico/ y panel/
├── schemas/             validación de entrada y serialización JSON
├── services/            casos de uso que escriben (transacciones y bloqueos)
├── selectors/           consultas de solo lectura
├── core/                lógica pura sin base de datos: disponibilidad,
│                        intervalos, personas, reloj, errores de dominio
├── models/              modelos y restricciones de la base
├── management/commands/ demo, vencimientos y limpieza de contadores
└── tests/               pruebas automatizadas
docs/                    especificación, ADR, contrato de la API y plan de pruebas
```

Las dependencias van en un solo sentido: `routes` → `schemas`, `services` y
`selectors` → `core`. Los `selectors` no usan `services`. Las reservas y los
cambios de agenda se serializan con un bloqueo de fila sobre el negocio, para
que dos solicitudes simultáneas no tomen el mismo horario.

El código sigue reglas de estilo explícitas: condiciones compuestas con nombre
propio, sin anidamiento, un solo `return` por función, funciones de hasta 30
líneas y contratos (propósito, precondiciones, argumentos, retorno y errores)
en las funciones públicas.

## Instalación local

Desde la raíz del repositorio, con Python 3.12 o superior:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # en Linux o macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
```

Para empezar rápido, cargá la demo (siguiente sección). Para crear un negocio
propio desde cero, creá el negocio y al menos un profesional; sin un
profesional no se pueden cargar franjas ni recibir reservas:

```powershell
python manage.py shell -c "from reservas.models import Negocio, Profesional; n = Negocio.objects.create(nombre='Mi negocio'); Profesional.objects.create(negocio=n, nombre='Profesional principal'); print(n.pk)"
python manage.py createsuperuser
python manage.py runserver
```

Al crear el superusuario, ingresá el ID del negocio que imprimió el primer
comando. El usuario inicia sesión con su email. Mientras haya un solo
profesional activo, atiende todos los servicios; con más, asignale servicios a
cada uno desde el panel.

Sin `DATABASE_URL` se usa SQLite. Para PostgreSQL, definí `DATABASE_URL` con el
formato `postgresql://usuario:clave@localhost:5432/reservas` (los parámetros de
la URL se conservan; por ejemplo, `?sslmode=require`).

El servidor local acepta CSRF desde los orígenes de Vite
`http://localhost:5173` y `http://127.0.0.1:5173`. Para otro host o puerto,
configurá `DJANGO_CSRF_TRUSTED_ORIGINS` como lista separada por comas. Los
comprobantes se guardan en `var/private-media/`, fuera de cualquier ruta
pública y fuera de git.

## Datos de demostración

En una base vacía, después de migrar:

```powershell
python manage.py cargar_demo_peluqueria
python manage.py runserver
```

Crea "Peluquería Demo" con servicios sin seña, con seña opcional y
obligatoria; dos profesionales (Lucía y Martín) con servicios propios que
atienden de lunes a sábado de 9 a 21, con almuerzos escalonados (13 a 14 y
14 a 15); turnos de ejemplo y un día bloqueado. Usa solo
nombres y contactos ficticios `.example.test`. Es idempotente y, si la base ya
tiene otro negocio, se detiene sin modificarla (la API pública atiende al
primer negocio).

Para crear además una cuenta del panel, activá el modo debug solo en tu
máquina y volvé a ejecutarlo:

```powershell
$env:DJANGO_DEBUG = "true"
python manage.py cargar_demo_peluqueria
```

La cuenta es `admin@peluqueria-demo.example.test`, no es superusuario y su
contraseña se genera al azar y se muestra una sola vez. Si ya existe, se
conserva sin cambiar la contraseña. No uses estas credenciales en producción.

### Demo pública (portfolio)

`reiniciar_demo` **borra toda la base** y carga una demo con actividad real:
6 servicios (uno oculto), 3 profesionales con horarios distintos, 14 clientes
ficticios y unos 370 turnos desde 3 semanas atrás hasta 10 días adelante,
relativos al día en que se ejecuta. Incluye turnos atendidos y cancelados para
los reportes, turnos de hoy, señas por validar (con un PDF de comprobante),
sin comprobante, rechazadas y validadas, y un día bloqueado. Es determinista:
el mismo día produce los mismos datos.

```powershell
$env:DJANGO_DEMO_MODE = "true"
$env:DJANGO_DEMO_PANEL_PASSWORD = "una-clave-para-mostrar"
python manage.py reiniciar_demo --borrar-todo
```

- Solo corre con `--borrar-todo` y con `DJANGO_DEBUG=true` o
  `DJANGO_DEMO_MODE=true`. Si la base tiene otro negocio que no sea
  "Peluquería Demo", se niega: no borra una instalación real.
- La cuenta del panel es `demo@peluqueria-demo.example.test`, no es
  superusuario, y su contraseña es `DJANGO_DEMO_PANEL_PASSWORD` (sin esa
  variable se genera una al azar y se muestra en la salida).
- También borra sesiones, contadores de límites y los archivos de
  comprobantes de la demo anterior.
- En la demo publicada se ejecuta en cada arranque, antes del servidor:
  `python manage.py migrate && python manage.py reiniciar_demo --borrar-todo`.
  Así, cuando Render despierta el servicio, la demo vuelve a la semilla.

La demo publicada usa `config.settings_demo`: la configuración de producción
(HTTPS, cookies seguras, PostgreSQL) sin disco persistente (los comprobantes
van a una carpeta temporal), sin correo real (los mails van al log) y con
límites de frecuencia altos (detrás del proxy todas las visitas comparten IP).
El despliegue está descrito en `render.yaml`, en la raíz del proyecto: API en
Render con la base en Neon y el frontend como sitio estático que reenvía
`/api/*` a la API. No uses `settings_demo` para un negocio real.

## Pruebas y verificaciones

```powershell
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
python -m ruff check reservas
```

La suite tiene 228 pruebas: reglas de dominio, servicios, rutas públicas y del
panel, migraciones de datos, seguridad, privacidad y casos de borde de
concurrencia ejecutados en secuencia. SQLite no certifica concurrencia real:
las pruebas con solicitudes simultáneas sobre PostgreSQL están pendientes
(ver el [plan de pruebas](docs/plan_de_pruebas_backend.md)).

## Límites de frecuencia

| Operación | Límite |
| --- | --- |
| Inicio de sesión | 5 intentos por 15 minutos |
| Crear reservas, por IP | 5 por hora |
| Crear reservas, por teléfono | 3 por día |
| Envío asociado al correo | 3 por hora |
| Carga de comprobantes, por IP | 5 por hora |
| Carga de comprobantes, por turno | 3 por hora |

Al superar un límite, la API responde HTTP 429 y puede incluir `Retry-After`.
Los límites se configuran en `LIMITES_FRECUENCIA` (`config/settings.py`); los
contadores persisten en la base y guardan los identificadores como HMAC, nunca
la IP, el teléfono, el correo o el código de turno en claro. En desarrollo,
esperá el vencimiento en lugar de desactivarlos.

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
`DJANGO_DEFAULT_FROM_EMAIL` y, si el proveedor SMTP las pide,
`DJANGO_EMAIL_HOST_USER` y `DJANGO_EMAIL_HOST_PASSWORD`. El puerto
predeterminado es 587 con TLS y el envío tiene un límite de 10 segundos. El
teléfono del negocio debe guardarse en formato internacional con `+` y código
de país (por ejemplo, `+549...`) para generar enlaces válidos de WhatsApp.

El backend limita a 11 MiB el cuerpo declarado para la carga de comprobantes;
configurá también ese máximo en el proxy o servidor web. Los límites por IP usan
`REMOTE_ADDR`: el proxy debe establecer ese valor con la IP real del cliente.
El backend no confía en `X-Forwarded-For`. Configurá además los logs de acceso
del proxy para no conservar el código de cancelación incluido en la ruta
`/api/publico/turnos/<codigo>/...`. Si HTTPS termina en un proxy de confianza
que sobrescribe el protocolo, podés definir `DJANGO_TRUST_PROXY_SSL_HEADER=true`.

Programá estas tareas:

| Comando | Frecuencia | Para qué |
| --- | --- | --- |
| `python manage.py liberar_turnos_vencidos` | Periódica (por ejemplo, cada hora) | Marca Cancelados los pendientes sin comprobante pasadas 24 horas; la disponibilidad ya los ignora desde ese momento |
| `python manage.py limpiar_contadores_limite` | Diaria | Borra contadores de límites vencidos |

Para simular localmente el chequeo de producción, definí esas variables con una
clave y base de datos de prueba y un directorio temporal escribible; no uses
esta configuración para exponer un servidor:

```powershell
$env:DJANGO_SETTINGS_MODULE = "config.settings_prod"
$env:DJANGO_SECRET_KEY = "clave-de-prueba-larga-y-unica-no-usar-en-produccion"
$env:DJANGO_ALLOWED_HOSTS = "localhost"
$env:DATABASE_URL = "postgresql://usuario:clave@localhost:5432/reservas?sslmode=require"
$env:PRIVATE_MEDIA_ROOT = "$PWD\var\private-media"
New-Item -ItemType Directory -Force -Path $env:PRIVATE_MEDIA_ROOT
python manage.py check --deploy --settings=config.settings_prod
```

Antes de habilitar reservas reales falta: probar el envío SMTP, verificar el
volumen persistente y correr la suite y las pruebas de concurrencia sobre
PostgreSQL.

## Documentación

En [`docs/`](docs/README.md):

- [Especificación](docs/especificacion.md): alcance, reglas de negocio,
  estados y casos de uso.
- [Contrato de la API](docs/contrato-api.md): rutas, payloads y errores.
- [Decisiones (ADR 0001 a 0010)](docs/decisiones/): por qué se eligió cada
  diseño.
- [Modelos](docs/modelos_backend.md),
  [instrucciones técnicas](docs/instrucciones_backend.md),
  [plan de pruebas](docs/plan_de_pruebas_backend.md) y
  [reglas de cambios](docs/reglas_de_cambios.md).
