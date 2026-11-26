# Modelos del backend

## Alcance

Modelo lógico independiente de la tecnología. La v1 administra un único negocio por instalación y una agenda individual. Los nombres de campos son conceptuales; se pueden adaptar al lenguaje elegido, manteniendo su significado.

## Convenciones

- Los identificadores son claves primarias; las referencias a otras entidades son claves foráneas.
- **Propuesto:** representar precios y montos con un tipo decimal exacto, nunca con punto flotante binario.
- **Propuesto:** guardar contraseñas con hash seguro para contraseñas, nunca cifradas de forma reversible ni en texto plano.
- Las fechas y horas de los turnos corresponden a `America/Argentina/Buenos_Aires` (definido en RNF-08).
- Los campos no deben contener información clínica.

## Entidades

### Negocio

| Campo | Regla |
| :--- | :--- |
| `id_Negocio` | PK. |
| `nombre`, `rubro`, `telefono`, `direccion`, `email`, `alias` | Datos y medios de contacto del negocio. |
| `plazo_cancelacion_horas` | Nullable. Hasta que el emprendedor lo configure no se habilita la cancelación pública. Admite valores sugeridos 12, 24, 48 y 72, o un entero personalizado positivo (RN-06). |
| `intervalo_inicios_minutos` | Minutos entre inicios de turno ofrecidos. Por defecto 30; la base exige un valor entre 5 y 240 (RN-11, ADR 0008). |

En v1 existe un único registro de Negocio por instalación. El rubro y los textos configurables no deben requerir cambios de código. La especificación aún no define dónde persistir las plantillas de mensajes.

### Usuario

| Campo | Regla |
| :--- | :--- |
| `id_Usuario` | PK. |
| `id_Negocio` | FK a Negocio; único en v1 si se mantiene la relación 1 a 1 indicada por la especificación. |
| `email` | Único según el modelo preliminar; se usa para iniciar sesión en el backend inicial. |
| `contrasena` | Hash seguro; el nombre del campo no implica almacenar la contraseña original. |
| `nombre` | Nombre del usuario administrador. |

No hay registro público de usuarios en la v1. El primer usuario se crea con el comando `createsuperuser`, después de crear el negocio.

### Servicio

| Campo | Regla |
| :--- | :--- |
| `id_Servicio` | PK. |
| `id_Negocio` | FK a Negocio. |
| `nombre` | Nombre visible al reservar. |
| `duracion_servicio` | Duración en minutos. **Propuesto:** debe ser mayor que cero. |
| `precio` | Precio actual. **Propuesto:** debe ser mayor o igual a cero. |
| `modalidad_sena` | `sin_sena`, `opcional` u `obligatoria`. En el caso opcional, el cliente decide al reservar. |
| `monto_sena` | Seña mínima. Cero cuando no hay seña; mayor que cero y menor o igual al precio para modalidad opcional u obligatoria. |
| `esta_activo` | Los servicios inactivos no se ofrecen en nuevas reservas; los turnos existentes se conservan. |

El turno guarda el monto de seña efectivamente elegido al reservar. Así, la
modalidad y el monto configurados después en el servicio no cambian la
obligación de pago de turnos existentes.

### HorarioAtencion

| Campo | Regla |
| :--- | :--- |
| `id_Horario` | PK. |
| `id_Negocio` | FK a Negocio. |
| `dia_semana` | Día de semana, numerado del 1 al 7 según ISO (1 = lunes, 7 = domingo). |
| `hora_inicio`, `hora_fin` | Límites de la jornada. El fin debe ser posterior al inicio. |

El backend inicial permite varias franjas por día de semana, en línea con la necesidad de configurar horarios de atención. Los rangos de cada franja no pueden cruzar medianoche.

### Descanso

| Campo | Regla |
| :--- | :--- |
| `id_Descanso` | PK. |
| `id_Horario` | FK a HorarioAtencion. |
| `hora_inicio`, `hora_fin` | Rango dentro de la jornada asociada; fin posterior al inicio. |

### DiaBloqueado

| Campo | Regla |
| :--- | :--- |
| `id_DiaBloqueado` | PK. |
| `id_Negocio` | FK a Negocio. |
| `fecha` | Fecha que no acepta reservas. |
| `motivo` | Motivo opcional o descriptivo; su obligatoriedad está pendiente. |

Bloquear una fecha no cancela automáticamente los turnos ya existentes.

### Cliente

| Campo | Regla |
| :--- | :--- |
| `id_Cliente` | PK. |
| `nombre`, `apellido`, `telefono`, `email` | Datos mínimos requeridos por la reserva pública. En un turno manual el email puede faltar. Nombre y apellido son de quien se atiende; teléfono y email, del contacto (RN-28). |
| `reservado_por` | Texto opcional (200). Vacío: el contacto es de quien se atiende. Con valor: nombre de quien reservó para otra persona y dueño del teléfono y email (ADR 0010). Migración `0012_cliente_reservado_por`. |

No hay unicidad de cliente: cada reserva guarda sus datos. Para RN-27, la misma persona se reconoce comparando nombre completo normalizado y contacto (`core/personas.py`), sin restricciones en la base de datos.

### Turno

| Campo | Regla |
| :--- | :--- |
| `id_Turno` | PK. |
| `id_Cliente` | FK a Cliente. |
| `id_Servicio` | FK a Servicio. |
| `fecha`, `hora_inicio`, `hora_fin` | Fecha y rango reservado, en la zona horaria de Buenos Aires. `hora_fin` debe corresponder a la duración aplicada al crear o reprogramar el turno. |
| `estado` | Uno de: `Pendiente`, `Confirmado`, `Atendido`, `Cancelado`. |
| `sena_recibida` | Indica validación de la seña por el emprendedor. |
| `monto_sena` | Importe de seña elegido al reservar: entre el mínimo del servicio y `precio_cobrado`. El saldo pendiente se deriva de este campo, `sena_recibida`, `precio_cobrado` y `estado` (ADR 0007). |
| `precio_cobrado` | Copia del precio al momento de reservar; cambiar el precio del servicio no altera turnos existentes. |
| `comprobante` | Referencia/ruta privada del PDF/JPG/JPEG/PNG de hasta 10 MB, no el contenido publicado en una URL abierta. |
| `estado_comprobante` | Vacío, `recibido`, `rechazado` o `validado`; se conserva separado del estado del turno. |
| `codigo_cancelacion` | Código único, no secuencial y difícil de adivinar para la cancelación por enlace. |
| `notificado` | Indica si se pudo enviar la notificación prevista; el turno no se pierde si falla el envío. |
| `creado_en` | Marca temporal de creación. |

La duración, el precio y el monto de seña elegidos deben conservarse aunque el servicio se edite después. El campo de duración aplicada no está separado en el modelo preliminar; guardar `hora_fin` permite conservar el intervalo. Si se necesita informar la duración original directamente, agregar un campo requiere decisión de diseño.

## Varios profesionales

Según el [ADR 0009](decisiones/0009-varios-profesionales-con-agenda-propia.md).
`Profesional` y su relación con `Servicio` (etapa 1), y las referencias de
`HorarioAtencion` y `DiaBloqueado` (etapa 2) y `Turno.profesional`
(etapa 3) están **implementados**.

| Entidad / campo | Regla |
| :--- | :--- |
| `Profesional` | `id`, FK `negocio` (`PROTECT`), `nombre` (único por negocio), `esta_activo`. Inactivo = sin reservas nuevas; conserva turnos. Implementado. |
| `Profesional.servicios` | Muchos a muchos con `Servicio`, única por par. Solo servicios del mismo negocio (validado en el panel). Implementado. |
| `HorarioAtencion.profesional` | FK obligatoria (`CASCADE`); las franjas son del profesional y no se superponen dentro del mismo profesional y día. Los descansos siguen colgando de la franja. `negocio` se conserva junto a `profesional` (CAM-43); quitarlo requiere otra decisión. Implementado. |
| `DiaBloqueado.profesional` | FK opcional: vacía = bloqueo de todo el local; con valor = franco o vacaciones de ese profesional. Únicos: una fecha por local y una por profesional. Implementado. |
| `Turno.profesional` | FK obligatoria con `PROTECT` (`related_name="turnos"`): un profesional con turnos no se borra, se desactiva. Al reservar o reprogramar debe estar activo y realizar el servicio, salvo agenda única. Implementado. |

La migración `0009_profesional_principal` creó un "Profesional principal" por
negocio con todos sus servicios. `0010_agenda_por_profesional` le asignó las
franjas existentes y `0011_turno_profesional` los turnos existentes (si el
negocio no tenía profesional, lo crea).

## Relaciones

| Relación | Cardinalidad | Restricción |
| :--- | :--- | :--- |
| Negocio - Usuario | 1 a 1 en v1 | `Usuario.id_Negocio` FK única, según el modelo preliminar. |
| Negocio - Servicio | 1 a muchos | Cada servicio pertenece a un negocio. |
| Negocio - HorarioAtencion | 1 a muchos | Cada franja pertenece a un negocio. |
| Negocio - DiaBloqueado | 1 a muchos | Cada bloqueo pertenece a un negocio. |
| HorarioAtencion - Descanso | 1 a muchos | Cada descanso pertenece a una franja. |
| Cliente - Turno | 1 a muchos | Cada turno tiene un cliente. |
| Servicio - Turno | 1 a muchos | Cada turno referencia el servicio reservado. |

## Reglas de integridad

- No borrar físicamente un Servicio referenciado por turnos; desactivarlo.
- No borrar físicamente turnos cancelados si se necesitan para historial, reportes o auditoría.
- No permitir referencias a servicios, clientes u horarios inexistentes.
- No aceptar rangos donde el fin sea igual o anterior al inicio.
- La protección contra turnos superpuestos debe funcionar también ante solicitudes concurrentes; una validación previa aislada no alcanza.
- Comprobantes: PDF/JPG/JPEG/PNG de hasta 10 MB, validados por firma, sin borrado automático (decisión 10 de la especificación).

## Pendientes del modelo

- Persistencia de plantillas de mensajes configurables.
- Recuperación de acceso del administrador.
- Unicidad de email/teléfono de Cliente y tratamiento de clientes duplicados.
- Si la duración aplicada se guarda como campo explícito en Turno (el precio ya se copia en `precio_cobrado` y el intervalo en `hora_fin`).
- Campos de actualización y auditoría, política de borrado y retención de datos.

## Decisiones adoptadas para el primer modelo Django

- El usuario del emprendedor es un modelo Django personalizado desde la migración inicial y usa email único para iniciar sesión.
- Un negocio tiene como máximo un usuario administrador en v1, y cada usuario pertenece a un negocio.
- Se permiten varias franjas horarias en un mismo día. La validación de que no se solapen entre sí y de que los descansos queden dentro de una franja corresponde a la lógica de dominio.
- El turno requiere que la operación de creación indique explícitamente el estado, el intervalo, el precio cobrado y el monto de seña efectivamente elegido; esas reglas las aplica el servicio de dominio.
- Los comprobantes se guardan con nombre generado en almacenamiento privado. No se sirve el almacenamiento directamente desde una ruta pública.