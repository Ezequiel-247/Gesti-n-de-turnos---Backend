# Instrucciones para implementar el backend

Guía de implementación del backend del Sistema de Gestión de Reservas (v1). La especificación (`sistema_de_gesti_n_de_reservas.md`) dice **qué** debe hacer el sistema y `modelos_backend.md` describe los datos; este documento dice **cómo** construirlo con calidad, seguridad y una arquitectura mantenible. Las reglas de negocio se citan por su ID (RN-xx) y no se repiten aquí.

Los cambios sobre el código se rigen por `reglas_de_cambios.md`.

## 0. Cómo usar este documento

**Precedencia de fuentes** (si dos documentos se contradicen, gana el de arriba):

1. Especificación funcional (`sistema_de_gesti_n_de_reservas.md`).
2. Modelos del backend (`modelos_backend.md`) y contrato HTTP ([`contrato-api.md`](contrato-api.md)).
3. Este documento.

**Etiquetas** (las mismas de los documentos de backend):

- **Definido**: viene de la especificación o de un ADR aceptado. Se implementa tal cual.
- **Propuesto**: decisión técnica razonable, pendiente de aprobación. Se puede implementar si se deja configurable o aislada.
- **Pendiente**: la especificación no decide. **No se implementa** hasta que se apruebe; se registra en la especificación y recién ahí se codifica.

Los valores del apéndice A están todos **Propuestos**: son el punto de partida para cerrar los pendientes, no decisiones tomadas.

**Regla de oro:** cada línea de código de negocio debe poder rastrearse a un identificador (RF-xx, RN-xx, RNF-xx, CU-xx). Si no se puede, o falta un requisito, o sobra código.

## 1. Stack y versiones

| Pieza | Elección | Etiqueta |
| :--- | :--- | :--- |
| Lenguaje / framework | Python + Django (versión estable vigente, fijada en `requirements`) | Definido |
| Base de datos | PostgreSQL (SQLite solo para desarrollo rápido; las pruebas de concurrencia corren sobre PostgreSQL) | Definido |
| URL de base de datos | `dj-database-url`, para conservar opciones del proveedor como `sslmode=require` | Definido |
| Interfaz actual | API JSON consumida por la aplicación React + TypeScript de `frontend/` | Decisión de implementación |
| Excel | openpyxl (Pandas solo si hace falta transformar datos) | Definido |
| Calendario | `icalendar` para el `.ics` | Definido |
| Pruebas | pytest, pytest-django, pytest-cov | Propuesto |
| Calidad | ruff (lint y formato), pre-commit | Propuesto |

Reglas:

- **B-01.** Fijar versiones exactas en `requirements.txt` (o `uv.lock` / `poetry.lock`). Nada de versiones flotantes.
- **B-02.** Separar dependencias de producción y de desarrollo.
- **B-03.** Un entorno virtual por proyecto; nunca instalar paquetes globales.

## 2. Arquitectura

### 2.1 Capas

```text
routes  ->  schemas, services, selectors
services  ->  selectors, models, core
selectors  ->  models, core
schemas  ->  models, core
models  ->  core
core  ->  nada del proyecto
```

| Capa | Responsabilidad | Prohibido |
| :--- | :--- | :--- |
| **Rutas** (`reservas/routes/`) | Recibir la petición, chequear permisos, llamar a schemas/servicios/selectores y devolver respuesta. | Reglas de negocio, consultas complejas, cálculos de horarios. |
| **Schemas** (`reservas/schemas/`) | Validar forma de los datos (tipo, largo, formato) y serializar recursos por dominio. | Reglas que dependen de otros turnos o de la agenda. |
| **Servicios** (`reservas/services/`) | Reglas de negocio y operaciones transaccionales por recurso; `disponibilidad_service.py` calcula los horarios libres que usan la consulta y la reserva; `comun.py` reúne los pasos que repiten todos (buscar o lanzar `EntidadNoEncontrada`, bloquear el negocio, aplicar cambios y guardar validando). | Conocer `request`, sesiones o HTTP. |
| **Selectores** (`reservas/selectors/`) | Lecturas de calendario, agenda, listados y reportes. `agenda_selector.py` es la única lectura de franjas, bloqueos y turnos que ocupan agenda (RN-03, RN-08); la usan la consulta, el calendario y la reserva. | Modificar datos. |
| **Lógica pura** (`reservas/core/`) | Cálculo de horarios libres, intervalos, validadores y contratos HTTP compartidos. | Importar modelos o hacer consultas. |
| **Modelos** (`reservas/models/`) | Estructura, restricciones de integridad, métodos triviales. | Efectos secundarios (mails, archivos) en `save()` o señales. |

**B-10.** Una vista nunca modifica un `Turno` directamente: siempre pasa por un servicio.
**B-11.** El tiempo entra como parámetro (`ahora`) en las funciones que lo necesitan (anticipación, vencimientos). Las rutas, comandos y notificaciones obtienen el reloj mediante `reservas.core.reloj.ahora()`; las pruebas reemplazan ese único punto. Nunca llamar a `timezone.now()` dentro de la lógica pura: así las pruebas no dependen del reloj.
**B-12.** Evitar señales (`post_save`) para lógica de negocio: esconden el flujo. Usar llamadas explícitas desde el servicio.

### 2.2 Estructura de carpetas (Implementada)

```text
proyecto/
├── backend/
│   ├── config/              # configuración Django
│   ├── reservas/            # app de dominio (core, models, routes, etc.)
│   ├── manage.py
│   ├── requirements.txt
│   └── README.md
├── frontend/                # aplicación cliente y contrato de integración
├── docs/decisiones/         # ADRs (ver reglas_de_cambios.md)
├── documentacion/backend/   # requisitos técnicos y plan de pruebas
├── sistema_de_gesti_n_de_reservas.md
├── README.md
└── .venv/                   # entorno local, fuera del backend y no versionado
```

Los comandos de Django se ejecutan con el directorio de trabajo en `backend/`;
las rutas `config/...`, `reservas/...` y `manage.py` de los ejemplos siguientes
son relativas a ese directorio. La base SQLite y el almacenamiento privado de
desarrollo también quedan bajo `backend/`.

Los imports entre carpetas son absolutos; los relativos se reservan para módulos
de la misma carpeta. `models/__init__.py` reexporta los modelos y las funciones
de almacenamiento usadas por migraciones históricas. Las rutas y nombres
registrados en `routes/__init__.py` mantienen el contrato público de Django.

Una sola app de dominio alcanza para la v1. Dividir en apps (`agenda`, `notificaciones`, `reportes`) solo si una carpeta supera lo manejable.

### 2.3 Zona horaria y fechas (RNF-08, Definido)

- `TIME_ZONE = "America/Argentina/Buenos_Aires"` y `USE_TZ = True`.
- `fecha` y `hora_*` del turno son `DateField` / `TimeField` **locales al negocio** (no hay conversión: un turno a las 10:00 es a las 10:00 en Buenos Aires).
- `creado_en` es `DateTimeField` (con zona).
- **Un turno no cruza la medianoche** en la v1; `sumar_minutos` falla si ocurre.

## 3. Modelos

Mapeo del DER a Django:

- La PK se llama `id` (implícita). Las FK se nombran por la entidad: `negocio`, `cliente`, `servicio`. Los nombres `id_Negocio` etc. del DER son conceptuales (los docs de backend lo aclaran).
- Nombres de campos sin ñ ni tildes (`sena`, no `seña`).
- Nombres de dominio en español; nombres técnicos (`models`, `views`) en inglés por convención del framework.

### 3.1 Reglas

- **M-01.** Dinero: `DecimalField(max_digits=10, decimal_places=2)`. Nunca `FloatField`.
- **M-02.** Estados con `TextChoices`, nunca strings sueltos.
- **M-03.** `on_delete=PROTECT` en `Turno -> Cliente/Servicio` y `Servicio -> Negocio`: borrar un servicio con turnos debe fallar (se desactiva). `CASCADE` solo para datos de configuración sin historial (`HorarioAtencion`, `Descanso`).
- **M-04.** Cada invariante del modelo se declara **también** como restricción de base de datos (`CheckConstraint`, `UniqueConstraint`). La validación en Python se puede saltear (shell, script, bug); la de la base no.
- **M-05.** Índices solo donde hay consultas: `Turno(fecha, estado)` para agenda y disponibilidad.
- **M-06.** `codigo_cancelacion`: `secrets.token_urlsafe(32)`, `unique=True`, `editable=False`. Nunca derivado del `id` ni de datos del cliente.
- **M-07.** `comprobante`: `FileField` con almacenamiento **privado** y nombre generado (UUID). El nombre original del cliente nunca se usa como ruta.
- **M-08.** Usuario: usar el modelo de usuario de Django **personalizado desde el primer commit** (`AbstractUser` o `AbstractBaseUser`, con `email` como identificador si así se decide). Cambiarlo después de la primera migración es doloroso.
- **M-09.** Contraseñas: solo con los hashers de Django (`set_password` / `create_user`). Nunca guardar ni loguear una contraseña en claro.
- **M-10.** No agregar campos para información clínica (RNF-04, Definido).

### 3.2 Código de referencia (verificado)

Los fragmentos de esta guía se probaron en un proyecto de prueba con Django 6.1 (`CheckConstraint` usa `condition=`, no `check=`).

```python
# reservas/models.py (extracto)
import secrets
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.db.models import F, Q
from django.utils.deconstruct import deconstructible


class EstadoTurno(models.TextChoices):
    PENDIENTE = "pendiente", "Pendiente"
    CONFIRMADO = "confirmado", "Confirmado"
    ATENDIDO = "atendido", "Atendido"
    CANCELADO = "cancelado", "Cancelado"

class ModalidadSena(models.TextChoices):
    SIN_SENA = "sin_sena", "Sin seña"
    OPCIONAL = "opcional", "Seña opcional"
    OBLIGATORIA = "obligatoria", "Seña obligatoria"


# RN-03: estos estados ocupan la agenda; Cancelado la libera.
ESTADOS_QUE_OCUPAN_AGENDA = (
    EstadoTurno.PENDIENTE,
    EstadoTurno.CONFIRMADO,
    EstadoTurno.ATENDIDO,
)


@deconstructible
class AlmacenamientoPrivado(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.PRIVATE_MEDIA_ROOT)


almacenamiento_privado = AlmacenamientoPrivado()


def generar_codigo_cancelacion() -> str:
    return secrets.token_urlsafe(32)


def ruta_comprobante(instancia, nombre_original: str) -> str:
    extension = Path(nombre_original).suffix.lower()
    return f"comprobantes/{uuid.uuid4().hex}{extension}"


class Servicio(models.Model):
    negocio = models.ForeignKey("Negocio", on_delete=models.PROTECT, related_name="servicios")
    nombre = models.CharField(max_length=120)
    duracion_servicio = models.PositiveSmallIntegerField(help_text="Minutos")
    precio = models.DecimalField(max_digits=10, decimal_places=2)
    modalidad_sena = models.CharField(
        max_length=12,
        choices=ModalidadSena.choices,
        default=ModalidadSena.SIN_SENA,
    )
    monto_sena = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    esta_activo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(duracion_servicio__gt=0), name="servicio_duracion_positiva"
            ),
            models.CheckConstraint(condition=Q(precio__gte=0), name="servicio_precio_no_negativo"),
            models.CheckConstraint(
                condition=(
                    Q(modalidad_sena=ModalidadSena.SIN_SENA, monto_sena=0)
                    | Q(
                        modalidad_sena__in=[
                            ModalidadSena.OPCIONAL,
                            ModalidadSena.OBLIGATORIA,
                        ],
                        monto_sena__gt=0,
                        monto_sena__lte=F("precio"),
                    )
                ),
                name="servicio_modalidad_sena_monto_valido",
            ),
        ]


class HorarioAtencion(models.Model):
    negocio = models.ForeignKey("Negocio", on_delete=models.CASCADE, related_name="horarios")
    dia_semana = models.PositiveSmallIntegerField(help_text="1 = lunes ... 7 = domingo (ISO)")
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(dia_semana__gte=1, dia_semana__lte=7), name="horario_dia_valido"
            ),
            models.CheckConstraint(
                condition=Q(hora_fin__gt=F("hora_inicio")), name="horario_fin_posterior_inicio"
            ),
        ]


class Turno(models.Model):
    cliente = models.ForeignKey("Cliente", on_delete=models.PROTECT, related_name="turnos")
    servicio = models.ForeignKey("Servicio", on_delete=models.PROTECT, related_name="turnos")
    fecha = models.DateField()
    hora_inicio = models.TimeField()
    hora_fin = models.TimeField()
    estado = models.CharField(
        max_length=12, choices=EstadoTurno.choices, default=EstadoTurno.PENDIENTE
    )
    sena_recibida = models.BooleanField(default=False)
    monto_sena = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    precio_cobrado = models.DecimalField(max_digits=10, decimal_places=2)
    comprobante = models.FileField(
        upload_to=ruta_comprobante, storage=almacenamiento_privado, blank=True
    )
    codigo_cancelacion = models.CharField(
        max_length=64, unique=True, editable=False, default=generar_codigo_cancelacion
    )
    notificado = models.BooleanField(default=False)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(hora_fin__gt=F("hora_inicio")), name="turno_fin_posterior_inicio"
            ),
        ]
        indexes = [models.Index(fields=["fecha", "estado"], name="turno_fecha_estado_idx")]
```

Se permiten varias franjas por día (ADR 0001); que no se solapen se valida en el servicio de dominio, no con una restricción única.

`Negocio`, `Cliente`, `Descanso` y `DiaBloqueado` siguen el mismo patrón (campos del DER, `CheckConstraint` para rangos, `UniqueConstraint(negocio, fecha)` en `DiaBloqueado`). `Cliente` **no** lleva unicidad hasta resolver la identidad (apéndice A).

### 3.3 Migraciones

- **M-20.** Toda migración se genera con `makemigrations` y se **revisa a mano** antes de commitear.
- **M-21.** Las migraciones se commitean; nunca se editan después de aplicarse en un entorno compartido. Para corregir, se crea otra.
- **M-22.** `makemigrations --check --dry-run` debe pasar en CI: detecta modelos cambiados sin migración.
- **M-23.** Cambios destructivos (borrar columna, cambiar tipo) en dos pasos: primero dejar de usarla, después eliminarla.
- **M-24.** Antes de migrar producción: backup. Ver `reglas_de_cambios.md`, sección de releases.

## 4. Disponibilidad y reservas (el núcleo)

### 4.1 Superposición (Propuesto: intervalos semiabiertos)

Dos intervalos se superponen si `inicio_nuevo < fin_existente` **y** `fin_nuevo > inicio_existente`. Compartir un extremo (uno termina 11:00, otro empieza 11:00) **no** es superponerse.

```python
# reservas/intervalos.py
from datetime import date, datetime, time, timedelta

from reservas.excepciones import IntervaloHorarioInvalido


def se_superponen(inicio_a: time, fin_a: time, inicio_b: time, fin_b: time) -> bool:
    return inicio_a < fin_b and fin_a > inicio_b


def sumar_minutos(hora: time, minutos: int) -> time:
    if minutos <= 0:
        raise IntervaloHorarioInvalido("La duración debe ser positiva")
    base = datetime.combine(date(2000, 1, 1), hora)
    fin = base + timedelta(minutes=minutos)
    if fin.date() != base.date():
        raise IntervaloHorarioInvalido("El turno no puede cruzar la medianoche")
    return fin.time()
```

La implementación valida que la duración sea un entero positivo, que las franjas
tengan rangos válidos y que `ahora` incluya zona horaria. El cálculo usa
`America/Argentina/Buenos_Aires` y avanza los inicios de cada franja según el
intervalo configurado por el negocio (RN-11, ADR 0008). Filtra horarios anteriores a la
anticipación mínima de 2 horas y rechaza fechas pasadas o más de 20 días adelante.

### 4.2 Cálculo de horarios libres (función pura)

`obtener_horarios_libres` **no consulta la base**: recibe los datos ya cargados. Así se prueba con cientos de casos en milisegundos.

Entrada: franjas del día, descansos, turnos que ocupan agenda ese día, duración del servicio y `ahora`.
Salida: lista de `time` de inicio válidos.

Un inicio `t` es válido si se cumplen **todas**:

1. `t >= franja.inicio` y `t + duración <= franja.fin` (RN-02).
2. No se superpone con ningún descanso (RN-02).
3. No se superpone con ningún turno que ocupa agenda (RN-02, RN-03).
4. `fecha + t >= ahora`; no se ofrecen horarios pasados.
5. La fecha no está bloqueada y el negocio atiende ese día (RN-02): el selector obtiene las franjas y el bloqueo antes de llamar a la función.
6. El inicio debe quedar al menos 2 horas después del reloj inyectado (RN-05) y la fecha no puede superar 20 días desde hoy, inclusive (RN-12).

Un día se muestra como completo si no queda ningún horario para el **servicio activo más corto** (RN-04, Definido).

El avance entre inicios es `Negocio.intervalo_inicios_minutos` (RN-11, ADR 0008),
que la función pura recibe como parámetro `intervalo_minutos`.

### 4.3 Crear la reserva sin doble reserva (RNF-06, Definido)

Verificar y crear en pasos separados no alcanza: dos solicitudes simultáneas pasan la verificación y ambas crean. Hay que serializarlas.

**Estrategia A (recomendada en v1): bloquear la fila del negocio.** Como hay un solo profesional, una fila `Negocio` sirve de cerrojo. Funciona en PostgreSQL; `select_for_update()` no ofrece esta garantía de concurrencia en SQLite.

```python
# reservas/services/turno_service.py (extracto)
from functools import partial

from django.db import transaction

from reservas.core.intervalos import sumar_minutos
from reservas.models import (
    ESTADOS_QUE_OCUPAN_AGENDA,
    EstadoTurno,
    ModalidadSena,
    Negocio,
    Turno,
)


@transaction.atomic
def crear_turno(
    *, cliente, servicio, fecha, hora_inicio, abonar_sena=False, monto_sena=0
) -> Turno:
    if not servicio.esta_activo:
        raise ServicioInactivo("El servicio no está disponible.")

    # Serializa las reservas concurrentes (RNF-06)
    Negocio.objects.select_for_update().get(pk=servicio.negocio_id)

    hora_fin = sumar_minutos(hora_inicio, servicio.duracion_servicio)  # RN-01
    hay_conflicto = Turno.objects.filter(
        fecha=fecha,
        estado__in=ESTADOS_QUE_OCUPAN_AGENDA,
        hora_inicio__lt=hora_fin,
        hora_fin__gt=hora_inicio,
    ).exists()
    if hay_conflicto:
        raise HorarioNoDisponible("Ese horario ya no está disponible.")

    requiere_sena = servicio.modalidad_sena == ModalidadSena.OBLIGATORIA or (
        servicio.modalidad_sena == ModalidadSena.OPCIONAL and abonar_sena
    )
    turno = Turno.objects.create(
        cliente=cliente,
        servicio=servicio,
        fecha=fecha,
        hora_inicio=hora_inicio,
        hora_fin=hora_fin,
        estado=(
            EstadoTurno.PENDIENTE if requiere_sena else EstadoTurno.CONFIRMADO
        ),
        precio_cobrado=servicio.precio,  # copia histórica
        # ADR 0007: importe ya validado entre el mínimo y el precio
        monto_sena=monto_sena if requiere_sena else 0,
    )
    # El mail sale DESPUÉS de confirmar la transacción; si falla, el turno queda (CU-03)
    transaction.on_commit(partial(enviar_confirmacion, turno.pk))
    return turno
```

Antes de crear hay que validar también (en el servicio o en una función que este llame): día atendido, fecha no bloqueada, dentro de la franja, sin descanso, anticipación y horizonte. Reutilizar la misma función pura de 4.2 para que consulta y reserva **nunca discrepen**.

**Estrategia B (defensa en profundidad, solo PostgreSQL):** una `ExclusionConstraint` sobre rango de tiempo que impida a nivel base dos turnos activos solapados. Requiere la extensión `btree_gist` y un campo/expresión de rango. Es opcional en v1; si se adopta, la estrategia A sigue siendo la que produce el mensaje amable.

**Reglas:**

- **D-01.** Verificación y creación van en la **misma** transacción (`transaction.atomic`).
- **D-02.** Nunca mandar mails, escribir archivos ni llamar APIs externas dentro de la transacción: usar `transaction.on_commit`.
- **D-03.** El servidor **recalcula** el intervalo y el precio. Del cliente recibe solo si acepta la seña opcional y, opcionalmente, el importe de seña, que **valida** entre el mínimo del servicio y el precio ([ADR 0007](decisiones/0007-sena-minima-con-monto-elegible.md)). Nunca acepta `hora_fin`, `precio`, `estado` ni `sena_recibida` enviados por el navegador.
- **D-04.** Reprogramar vuelve a validar el intervalo nuevo con el mismo cerrojo.
- **D-05.** Test obligatorio de concurrencia con PostgreSQL real (dos hilos, mismo horario, solo uno gana). Ver sección 9.

### 4.4 Estados y transiciones (Definido)

```python
TRANSICIONES_PERMITIDAS = {
    EstadoTurno.PENDIENTE: {EstadoTurno.CONFIRMADO, EstadoTurno.CANCELADO},
    EstadoTurno.CONFIRMADO: {EstadoTurno.ATENDIDO, EstadoTurno.CANCELADO},
    EstadoTurno.ATENDIDO: set(),      # terminal
    EstadoTurno.CANCELADO: set(),     # restaurar = Pendiente, no implementar
}


def cambiar_estado(turno: Turno, nuevo_estado: str) -> Turno:
    if nuevo_estado not in TRANSICIONES_PERMITIDAS[turno.estado]:
        raise TransicionInvalida(f"No se puede pasar de {turno.estado} a {nuevo_estado}.")
    turno.estado = nuevo_estado
    turno.save(update_fields=["estado"])
    return turno
```

- **E-01.** Todo cambio de estado pasa por `cambiar_estado` (o un servicio que lo use). Prohibido `turno.estado = ...; turno.save()` fuera de ahí.
- **E-02.** El cliente público nunca puede llevar un turno a Confirmado o Atendido.
- **E-03.** Rechazar un comprobante deja el turno en Pendiente y permite adjuntar otro (Definido).

## 5. Validaciones (tres capas)

Cada regla se valida donde corresponde, y las críticas en más de una capa.

| Capa | Qué valida | Ejemplos |
| :--- | :--- | :--- |
| **Formulario** | Forma: tipo, largo, formato, obligatoriedad. | Email válido, teléfono con formato, campos obligatorios (RN-09, RN-10). |
| **Servicio** | Reglas de negocio con contexto. | Disponibilidad, anticipación, plazo de cancelación, transiciones. |
| **Base de datos** | Invariantes que nunca deben romperse. | `CheckConstraint`, `UniqueConstraint`, FK, `unique` del código. |

**Reglas:**

- **V-01.** Lista blanca, no lista negra: aceptar solo lo esperado.
- **V-02.** Todo `max_length` se declara; todo texto libre se limita.
- **V-03.** Los errores de negocio son **excepciones de dominio** (`ErrorDeNegocio` y subclases), no `ValueError` genéricos ni `return None`. La vista las atrapa y las traduce a un mensaje para la persona.
- **V-04.** Los mensajes de error no revelan datos de terceros ni detalles internos (no mostrar trazas ni SQL).
- **V-05.** Teléfono: normalizar (quitar espacios, guiones, paréntesis) antes de guardar y comparar. Formato exacto: Pendiente.
- **V-06.** Texto libre se guarda tal cual. El frontend debe insertar los valores JSON como texto, nunca como HTML sin escapar.

### 5.1 Validación y almacenamiento de comprobantes (RF-05, RF-21)

Solo se aceptan PDF, JPG/JPEG y PNG de hasta 10 MB; además de la extensión, se
comprueba la firma del contenido. Los archivos se conservan sin borrado
automático y se eliminan manualmente.

```python
# reservas/validadores.py
from django.core.exceptions import ValidationError

TAMANO_MAXIMO_BYTES = 10 * 1024 * 1024
EXTENSIONES_PERMITIDAS = {".jpg", ".jpeg", ".png", ".pdf"}
FIRMAS_DE_ARCHIVO = (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"%PDF-")  # JPEG, PNG, PDF


def validar_comprobante(archivo) -> None:
    nombre = archivo.name.lower()
    if not any(nombre.endswith(ext) for ext in EXTENSIONES_PERMITIDAS):
        raise ValidationError("Formato no permitido. Subí una imagen JPG o PNG, o un PDF.")
    if archivo.size > TAMANO_MAXIMO_BYTES:
        raise ValidationError("El archivo supera el tamaño máximo permitido.")
    cabecera = archivo.read(8)
    archivo.seek(0)
    if not cabecera.startswith(FIRMAS_DE_ARCHIVO):
        raise ValidationError("El contenido del archivo no coincide con un JPG, PNG o PDF.")
```

- **A-01.** Los comprobantes **no** se sirven desde una URL pública ni desde `MEDIA_URL`. Se entregan por una vista que verifica permisos (el emprendedor, o el cliente con su código) y devuelve el archivo.
- **A-02.** La carpeta local de comprobantes queda fuera de la raíz pública. En producción, `PRIVATE_MEDIA_ROOT` debe apuntar a un directorio privado, absoluto, escribible y montado sobre un **volumen persistente** del hosting. El backend rechaza una configuración productiva sin esa variable o sin un directorio existente y escribible.
- **A-03.** El sistema de archivos efímero del contenedor no es almacenamiento persistente: si el volumen no está montado, los comprobantes pueden perderse al reiniciar o desplegar. La persistencia y los respaldos del volumen deben verificarse en el hosting antes de producción.
- **A-04.** Los comprobantes se conservan hasta su eliminación manual. La retención y anonimización de datos personales del cliente sigue pendiente.

## 6. CRUD: receta y mapa de rutas

### 6.1 Receta para cada recurso

Para cada recurso de la matriz de permisos de la especificación (sección 2):

1. Modelo con restricciones (sección 3).
2. Formulario con validación de forma (sección 5).
3. Servicio (escrituras) y selector (lecturas), con excepciones de dominio.
4. Vista delgada que: chequea permiso -> llama al servicio -> traduce excepciones.
5. Respuesta JSON con un contrato documentado y estable.
6. Pruebas: feliz, inválido, sin permiso, recurso ajeno (ver sección 9).
7. Actualizar la matriz de trazabilidad.

Reglas de escritura (Definido): permisos primero, dominio en el servidor, creación/reprogramación atómica, copiar precio vigente, anular = cancelar (no borrar), comprobantes privados, nunca devolver hashes ni códigos de otros.

### 6.2 Contrato HTTP

Las rutas, cuerpos, respuestas y códigos de error están **solo** en
[`contrato-api.md`](contrato-api.md).
Toda ruta nueva o modificada se documenta ahí en el mismo cambio. Las reglas
técnicas que toda ruta debe cumplir son:

- **R-01.** Todo cambio de datos es `POST` (o `PUT/DELETE` si hay API); nunca `GET`.
- **R-02.** Toda ruta `/api/panel/` exige login, salvo sesión y CSRF, **por defecto** (ver 7.2).
- **R-03.** Las rutas públicas de un turno identifican por `codigo_cancelacion`, nunca por `id` secuencial.
- **R-04.** Recurso inexistente o ajeno responde igual (404), para no revelar qué existe.

### 6.3 Servicios de dominio (lista)

| Servicio | Qué hace | Requisito |
| :--- | :--- | :--- |
| `obtener_horarios_libres` | Horarios válidos de una fecha y servicio (pura) | RF, RN-01..05 |
| `obtener_calendario_disponibilidad` | Días completos/libres usando el servicio activo más corto | RN-04, RN-12 |
| `crear_turno` / `crear_reserva` | Reserva atómica | RN-02, RNF-06 |
| `reprogramar_turno` | Cambiar fecha/hora revalidando | RN-02 |
| `cambiar_estado` | Transiciones válidas | tabla de estados |
| `adjuntar_comprobante_publico` | Guarda/reemplaza archivo privado validado | RF-05, CU-02 |
| `validar_sena` / `rechazar_comprobante` | Decisión del emprendedor | RF-21, CU-02 |
| `cancelar_turno` | Cliente (con plazo) o emprendedor | CU-04, CU-06 |
| `liberar_turnos_vencidos` | Cancela pendientes sin comprobante al cumplir 24 horas | RN-08 |
| `enviar_confirmacion_turno` | Envía resumen y `.ics`, registra éxito/fallo | RF-06, CU-03 |
| `reporte_del_dia` | Cantidad, atendidos, ingresos de atendidos | CU-07 |
| `exportar_turnos_excel` | Archivo por rango | RF export |

**Vencimiento de pendientes (RN-08):** la disponibilidad ignora el turno al
cumplir 24 horas sin comprobante y `python manage.py liberar_turnos_vencidos`
lo marca Cancelado. Programar este comando periódicamente con el scheduler del
hosting.

### 6.4 Exportación a Excel: neutralizar fórmulas

Si un cliente escribe `=HYPERLINK(...)` o `=cmd|...` como nombre, al abrir el Excel se ejecutaría como fórmula (inyección de fórmulas). Toda celda de texto que venga de un usuario se neutraliza:

```python
def neutralizar_formula(valor):
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valor
    return valor
```

- **X-01.** Aplicar `neutralizar_formula` a **cada** celda de texto de usuario al exportar.
- **X-02.** El Excel solo incluye las columnas necesarias; nunca `codigo_cancelacion`, datos internos ni datos de contacto del cliente (teléfono y email): el panel ya los muestra por turno y una planilla circula sin control.

## 7. Seguridad

### 7.1 Configuración de producción (verificada con `check --deploy`)

`config/settings.py` usa `DEBUG=False` por defecto y permite SQLite sin `DATABASE_URL` para desarrollo local. Las URLs configuradas se parsean con `dj-database-url`, que conserva parámetros de conexión como `sslmode=require`.

`config/settings_prod.py` fija `DEBUG=False` y falla explícitamente si falta alguno de estos valores de entorno:

- `DJANGO_SECRET_KEY`: secreto de producción fuerte y privado.
- `DJANGO_ALLOWED_HOSTS`: lista separada por comas de los hosts válidos.
- `DATABASE_URL`: URL de PostgreSQL, incluidos los parámetros TLS requeridos por el proveedor.
- `PRIVATE_MEDIA_ROOT`: directorio absoluto, existente y escribible dentro de un volumen persistente privado.
- `DJANGO_EMAIL_HOST`: servidor SMTP de salida.
- `DJANGO_DEFAULT_FROM_EMAIL`: dirección remitente verificada.

La configuración productiva también activa redirección HTTPS, cookies seguras, HSTS, `X-Content-Type-Options` y `X-Frame-Options`. No montar el almacenamiento de comprobantes en un directorio efímero del contenedor. Si HTTPS termina en un proxy de confianza que sobrescribe el encabezado de protocolo recibido, definir `DJANGO_TRUST_PROXY_SSL_HEADER=true` para activar `SECURE_PROXY_SSL_HEADER`; no confiar en encabezados reenviados directamente por clientes.

SMTP productivo requiere host y remitente. `DJANGO_EMAIL_PORT` (587 por defecto),
`DJANGO_EMAIL_USE_TLS`, `DJANGO_EMAIL_HOST_USER` y
`DJANGO_EMAIL_HOST_PASSWORD` completan la configuración. En desarrollo se usa
el backend de consola.

`python manage.py check --deploy --settings=config.settings_prod` debe dar **0 issues** y es obligatorio en CI.

### 7.2 Lista de verificación

| # | Regla |
| :--- | :--- |
| S-01 | `DEBUG=False` y `SECRET_KEY` por variable de entorno en producción. **Nunca** commitear secretos. |
| S-02 | HTTPS obligatorio, cookies `Secure`, HSTS (ver 7.1). |
| S-03 | CSRF activo en toda escritura de sesión; el frontend obtiene cookie con `GET /api/panel/csrf/` y envía el token en `X-CSRFToken`. |
| S-04 | **Panel denegado por defecto:** un middleware exige login en todo `/api/panel/`, salvo sesión y CSRF. Una vista nueva no debe quedar abierta. |
| S-05 | Login con el sistema de autenticación de Django; limitar intentos fallidos (p. ej. `django-axes` o bloqueo por IP/usuario). |
| S-06 | Sesión: `SESSION_COOKIE_HTTPONLY=True` (por defecto), expiración razonable. |
| S-07 | Validadores de contraseña de Django activos (`AUTH_PASSWORD_VALIDATORS`). |
| S-08 | Sin SQL crudo con strings concatenados. Usar el ORM; si hace falta SQL, parámetros (`%s`). |
| S-09 | Las respuestas JSON escapan los valores al serializarlos; el frontend debe tratar texto devuelto como texto, no HTML. |
| S-10 | Códigos públicos (`codigo_cancelacion`) con `secrets`; nunca `random`, nunca derivados del `id`. |
| S-11 | **Sin IDs secuenciales** en rutas públicas (R-03). |
| S-12 | Archivos: validar por contenido, nombre generado, almacenamiento privado, servir por vista con permisos (sección 5.1). |
| S-13 | Limitar intentos con contadores en base de datos: login (5 por IP y email cada 15 min), reservas (5 por IP/hora, 3 por teléfono/día), correos (3 por destinatario/hora) y comprobantes (5 por IP/hora, 3 por turno/hora). Los valores se ajustan en `LIMITES_FRECUENCIA`. Programar diariamente `python manage.py limpiar_contadores_limite`. |
| S-14 | Registros (logs) **sin datos personales**: nada de teléfonos, emails ni contraseñas. Registrar ids y eventos. |
| S-15 | Mensajes de error genéricos hacia afuera; el detalle va al log. |
| S-16 | Encabezados de seguridad (`X-Content-Type-Options`, `X-Frame-Options`/`frame-ancestors`, `Referrer-Policy`). Django ya trae varios por middleware. |
| S-17 | Dependencias sin vulnerabilidades conocidas: `pip-audit` en CI. |
| S-18 | Secretos solo en variables de entorno o gestor de secretos del hosting. Un `.env.example` sin valores reales va en el repo; el `.env` real, en `.gitignore`. |
| S-19 | Alta del administrador por comando de gestión (`createsuperuser`), nunca por registro público (Definido, ADR 0001). |
| S-20 | Backups automáticos de la base y prueba de restauración (en la cuenta del cliente). |

### 7.3 Privacidad (RNF-04, Definido)

- Guardar solo datos mínimos del cliente. Sin información clínica.
- Los comprobantes no se borran automáticamente y su eliminación es manual. Sigue pendiente definir retención/anonimización de datos personales de clientes.
- El cliente puede pedir que se borren o anonimicen sus datos: dejar previsto un servicio `anonimizar_cliente` (reemplaza nombre, teléfono y email, conserva los turnos para reportes). Implementar cuando se apruebe la política.

## 8. Calidad de código

- **Q-01.** Formato y lint con `ruff` (`ruff format` y `ruff check`). Sin discusiones de estilo: manda la herramienta.
- **Q-02.** Anotaciones de tipos en los servicios y la lógica pura.
- **Q-03.** Funciones cortas con una sola responsabilidad. Si una función necesita un comentario para explicar qué hace, dividirla o renombrarla.
- **Q-04.** Nombres del dominio en español y descriptivos (`horarios_libres`, no `lst`). Sin abreviaturas crípticas.
- **Q-05.** Sin números mágicos: los plazos y límites configurables tienen nombre; el intervalo entre inicios es un campo del negocio, no una constante (RN-11).
- **Q-06.** Comentarios explican el **por qué** y citan el requisito (`# RN-01`), no repiten el código.
- **Q-07.** Cero código muerto, cero `print`, cero `TODO` sin ticket o ID.
- **Q-08.** Evitar el problema N+1: usar `select_related` / `prefetch_related` en listados (agenda, exportación).
- **Q-09.** Duplicar no: si la misma regla aparece en dos lugares (consulta y reserva), extraer a una función.
- **Q-10.** Manejo de errores: capturar excepciones **específicas**; nunca `except:` ni `except Exception: pass`.
- **Q-11.** Las tareas de lectura no deben escribir; las de escritura no deben devolver listas grandes.
- **Q-12.** Registrar eventos importantes con `logging` (reserva creada, cancelación, falla de mail), sin datos personales.
- **Q-13.** Un `if`, `while`, ternario o filtro de comprensión con más de una condición (`and`/`or`) se extrae a una función con nombre que explique la regla (`_es_carga_de_comprobante(request)`). La única excepción es esa misma función predicado, cuyo cuerpo es `return <condición>`.
- **Q-14.** Sin anidar estructuras de control: ni `if` dentro de `if`, ni bucle dentro de bucle, ni `if` dentro de un bucle. Usar cláusulas de guarda (`return` temprano), extraer el cuerpo a una función, `itertools.product`/`chain` o comprensiones con un solo filtro.
- **Q-15.** Funciones de 30 líneas como máximo, contando la firma y sin contar el docstring. Si una operación tiene variantes (acciones de un turno, métodos HTTP), usar una tabla de despacho en lugar de cadenas de `if/elif`.
- **Q-16.** Un solo `return` por función. Para resultados alternativos, usar una variable asignada en `if/elif/else` (sin anidar) o un ternario simple. En las vistas, lo que falla corta lanzando una excepción (`RespuestaDeError` o un error de dominio) y el decorador `vista_api(traduccion)` de `routes/api.py` la convierte en la respuesta JSON según la tabla de traducción del grupo de rutas; así cada vista se lee en línea recta y termina en un único `return`.
- **Q-17.** Toda función declara su tipo de retorno y tiene docstring. Las públicas (sin `_` inicial) llevan contrato en formato Google: propósito con el requisito que cumple (RF/RN/CU), `Precondiciones:` si las hay, `Args:` con el *significado* de cada parámetro (el tipo va solo en la anotación), `Returns:`, `Raises:` con las excepciones que puede propagar y `Postcondición:` si deja efectos además del retorno. Las vistas documentan los códigos HTTP en `Returns:`. Las auxiliares privadas llevan una línea de propósito. No se listan las funciones auxiliares que se usan: el editor ya lo muestra y la lista se desactualiza.

## 9. Pruebas (estándares mínimos)

El detalle por requisito va en un plan de pruebas aparte; acá, los estándares que el código debe cumplir.

- **T-01.** Toda regla de negocio tiene al menos una prueba que **falla si la regla se rompe**.
- **T-02.** Pirámide: muchas pruebas unitarias de lógica pura (rápidas), algunas de integración (servicios + base), pocas de extremo a extremo (flujo de reserva completo y panel).
- **T-03.** Casos obligatorios de disponibilidad: extremos contiguos, solapamiento parcial, turno que termina justo al cierre, descanso, día bloqueado, día no atendido, anticipación mínima, turno cancelado que libera, medianoche.
- **T-04.** **Concurrencia (RNF-06):** dos reservas simultáneas del mismo horario sobre **PostgreSQL real**; exactamente una gana, la otra recibe `HorarioNoDisponible`. Con `pytest.mark.django_db(transaction=True)` y dos hilos.
- **T-05.** Transiciones: todas las permitidas y **todas las prohibidas** (Atendido terminal, cliente no confirma).
- **T-06.** Seguridad: rutas del panel sin sesión -> `401` JSON; recurso ajeno -> 404; código de cancelación incorrecto -> sin efecto; archivo con extensión falsa -> rechazado; fórmula en nombre -> neutralizada en el Excel.
- **T-07.** Restricciones de base: probar que la base rechaza lo inválido aunque se saltee el servicio (`IntegrityError`).
- **T-08.** Reloj inyectado: nunca depender de la hora real.
- **T-09.** Mail: fallo del envío no deshace la reserva y deja `notificado=False`.
- **T-10.** Datos de prueba con *fixtures*/fábricas; cada prueba es independiente del orden.
- **T-11.** Cobertura mínima propuesta: **90 %** en servicios y lógica pura, **80 %** global. La cobertura es piso, no objetivo: una prueba sin aserciones no cuenta.
- **T-12.** Una prueba flaky (a veces falla, a veces no) es un bug y se arregla o se elimina con justificación; no se reintenta hasta que pase.

## 10. Definición de terminado (DoD)

Una tarea de backend está terminada solo si **todo** esto es cierto:

- [ ] Cita el requisito que implementa (RF/RN/RNF/CU).
- [ ] Las reglas cumplen etiqueta **Definido** (o **Propuesto** aprobado); nada **Pendiente** implementado.
- [ ] Restricciones en base de datos para sus invariantes, con migración revisada.
- [ ] Validación en las capas que correspondan.
- [ ] Pruebas nuevas (feliz, inválido, permisos) y **toda la suite en verde**.
- [ ] `ruff check`, `ruff format --check`, `makemigrations --check` y `check --deploy` sin errores.
- [ ] Sin secretos, sin datos personales en logs, sin `print`.
- [ ] Documentación actualizada en el mismo cambio (spec, docs de backend, trazabilidad).
- [ ] Revisada (PR) según `reglas_de_cambios.md`.

## 11. Puesta en marcha local

```bash
python -m venv ..\.venv                  # desde backend/; Windows
..\.venv\Scripts\Activate.ps1            # desde backend/; PowerShell
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser         # después de crear el Negocio
python manage.py runserver
```

Sin `DATABASE_URL`, el entorno local usa SQLite. En producción se selecciona
`config.settings_prod`; definir las variables obligatorias y montar primero el
volumen privado persistente indicado en la sección 7.1.

## 12. Orden de implementación sugerido

1. Cerrar los pendientes funcionales del apéndice A que bloqueen los flujos que se quieran habilitar.
2. Completar calidad e integración continua con PostgreSQL, pruebas de concurrencia y `pip-audit`.
3. Verificar SMTP real, programar el comando de vencimientos y probar el volumen privado persistente.
4. Implementar rate limiting, backups/restauración y revisión de seguridad antes de producción.

## Apéndice A. Pendientes con valor propuesto (requieren aprobación)

Los valores pendientes permiten avanzar sin bloquearse. Los acuerdos aprobados
se documentan en la especificación y en `docs/decisiones/`, y no forman parte
de esta lista.

| Pendiente | Valor propuesto | Dónde vive |
| :--- | :--- | :--- |
| Identidad del cliente | Teléfono normalizado | Servicio `obtener_o_crear_cliente` |
| Motivo de cancelación | Campo `motivo_cancelacion` opcional | `Turno` |
| Plantillas de mensajes | Texto configurable guardado en `Negocio` | `Negocio` |
| Recuperación de acceso del administrador | Comando de gestión (`changepassword`) | Documentación de instalación |
| Retención de datos personales | Política de anonimización pendiente; comprobantes sin borrado automático | Privacidad |

Ya resueltos y fuera de esta lista: estado del comprobante, restaurar
cancelados, varias franjas por día (ADR 0001), monto de seña (ADR 0006 y
0007), formatos de comprobante, alta del administrador con `createsuperuser`
(ADR 0001), varios turnos por cliente el mismo día (RN-13), cruce de
medianoche no soportado y reintento manual de correos desde el panel.

**Cómo se cierra un pendiente:** se aprueba, se registra en la especificación (cambia a **Definido**), se actualizan los documentos de backend afectados y recién entonces se implementa.
