# Plan de pruebas del backend

## Propósito y alcance

Este plan convierte los requisitos de `sistema_de_gesti_n_de_reservas.md` y las
reglas técnicas de `instrucciones_backend.md` en escenarios verificables.
Distingue lo probado en el dominio y la API JSON de las decisiones pendientes y
de la validación de infraestructura que todavía requiere PostgreSQL. Un caso
**Planificado** no se considera cubierto ni permite dar por terminado el
requisito.

Las decisiones todavía **Pendientes** no se convierten en expectativas de prueba
hasta ser aprobadas y registradas como **Definidas**.

## Cómo ejecutar las pruebas actuales

Desde `backend/`, con el entorno virtual del proyecto activo:

```powershell
python manage.py test
python manage.py check
python manage.py makemigrations --check --dry-run
```

Los datos de prueba se crean con las funciones de `reservas/tests/fabricas.py`
(T-10): escenario base de un negocio que atiende el 19/10/2026 de 9 a 12, con un
servicio de 30 minutos, y el reloj fijado con `fijar_reloj()`. Una prueba nueva
usa esas funciones en lugar de crear modelos a mano.

La concurrencia y las migraciones de integración deben ejecutarse con PostgreSQL
real en CI; SQLite no valida bloqueo de filas ni semántica de concurrencia.

## Casos automatizados existentes

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| CFG-01 | RNF-03, S-01 | Sin `DJANGO_DEBUG`, la configuración base no activa `DEBUG`. | Implementado |
| CFG-02 | S-01 | Sin `DJANGO_SECRET_KEY`, la configuración productiva falla al iniciar. | Implementado |
| CFG-03 | S-12 | Sin `PRIVATE_MEDIA_ROOT`, la configuración productiva falla al iniciar. | Implementado |
| CFG-04 | S-01, S-02, RNF-01 | Con entorno productivo completo, `DEBUG=False` y cookies de sesión y CSRF seguras. | Implementado |
| CFG-05 | Base de datos | La configuración conserva `sslmode=require` de `DATABASE_URL`. | Implementado |
| CFG-06 | Base de datos | La configuración productiva rechaza SQLite y requiere PostgreSQL. | Implementado |
| DISP-P-01 | RN-01, RN-02, RNF-08 | Lógica pura: cierre exacto, solapamientos, descansos, fecha bloqueada, horarios pasados y varias franjas. | Implementado |
| DISP-P-02 | Disponibilidad | Duración inválida, reloj sin zona y rangos no válidos se rechazan explícitamente. | Implementado |
| SEL-01 | RN-02, RN-03 | Selector de base excluye cancelados y ofrece disponibilidad para servicio activo y día configurado. | Implementado |
| SRV-01 | RN-01, RN-07 | `crear_turno` calcula fin y copia precio; aplica modalidad sin seña, opcional (según elección del cliente) u obligatoria. | Implementado |
| SRV-07 | RN-07 | Monto cero solo para sin seña; monto mayor que cero y menor o igual al precio para opcional/obligatoria; monto igual al precio queda pagado al validar. | Implementado |
| SRV-08 | RN-07, ADR 0007 | `saldo_pendiente` descuenta solo la seña validada (incluida una seña mayor al mínimo), es el precio completo sin seña y es cero para Atendido y Cancelado. | Implementado |
| SRV-02 | RN-02 | `crear_turno` rechaza inicio fuera de disponibilidad y revierte el cliente nuevo al fallar. | Implementado |
| SRV-03 | CU-02, RN-03 | Validar seña confirmada requiere comprobante; cancelar conserva el turno; atender respeta el estado de origen. | Implementado |
| SRV-04 | RF-18, RN-02 | Reprogramación valida disponibilidad, excluye el turno editado y recalcula el fin. | Implementado |
| SRV-05 | RN-08, RNF-06 | Un pendiente sin comprobante vencido no admite carga; al ocupar su intervalo se cancela; validar una seña vuelve a comprobar solapamientos. | Implementado |
| SRV-06 | RN-05, RN-10 | Reserva y reprogramación del panel omiten anticipación/horizonte públicos, pero siguen respetando horarios de atención y no admiten horarios pasados. | Implementado |
| API-01 | RF-01 a RF-04 | API pública lista servicios, consulta disponibilidad, crea una reserva JSON y lee el detalle sin exponer contacto. | Implementado |
| API-02 | S-03, S-04 | Sesión JSON, cookie CSRF, protección de escrituras y respuesta 401 en rutas privadas. | Implementado |
| API-03 | Autorización | Las lecturas y escrituras del panel se limitan al negocio autenticado. | Implementado |
| API-04 | CU-05, RN-10 | CRUD de servicios/horarios/descansos/bloqueos, reserva manual, gestión de turnos y conflicto de horarios. | Implementado |
| API-05 | CU-07, X-01, X-02 | Reporte diario y Excel por rango; los textos potencialmente ejecutables se neutralizan y se excluyen códigos. | Implementado |
| API-06 | RN-06, CU-04 | Plazo configurable, cancelación deshabilitada sin configuración, límite inclusivo y contacto sin cambios después del plazo. | Implementado |
| API-07 | RN-04, RN-12, Q-08 | Calendario de 21 fechas con día completo según servicio activo más corto; horizonte y días bloqueados incluidos, con un máximo de 6 consultas SQL. | Implementado |
| API-08 | RF-05, RF-21, S-12 | Subida PDF/JPG/JPEG/PNG validada por firma, descarga privada del negocio, 404 y log sin datos personales si falta el archivo, rechazo/reemplazo de comprobante. | Implementado |
| API-09 | RF-06, RF-07, RF-08, CU-03 | Respuesta con link wa.me generado desde teléfono internacional normalizado y `.ics`, correo con evento y fallo sin rollback; reintento desde panel. | Implementado |
| API-10 | S-10, S-16 | Las respuestas de consulta, carga y cancelación identificadas por código único se envían con `Cache-Control: no-store`; producción fija `Referrer-Policy: no-referrer`. | Implementado |
| API-11 | S-05, S-13 | Rate limiting por IP/email/teléfono/turno para login, reservas, destinatarios y comprobantes; respuesta 429 incluye `Retry-After`. Contadores almacenan HMAC de identificadores y se purgan tras 48 horas. | Implementado |
| API-12 | S-12 | Middleware rechaza solicitudes de comprobante cuyo `Content-Length` exceda 11 MiB antes de procesar el cuerpo. El proxy de producción también debe imponer un máximo de cuerpo. | Implementado |
| MOD-01 | RNF-03 | El usuario autentica por email y almacena la contraseña con hash. | Implementado |
| MOD-02 | Modelo Usuario | `createsuperuser` puede recibir el ID de negocio y activa permisos administrativos. | Implementado |
| MOD-03 | Modelo Usuario | La base rechaza un segundo usuario para el mismo negocio. | Implementado |
| MOD-04 | Modelo Servicio | La base rechaza duración cero y precio negativo. | Implementado |
| MOD-05 | Horarios | Se pueden registrar varias franjas en un día de semana. | Implementado |
| MOD-06 | Horarios | La base rechaza día fuera de 1..7 y fin anterior o igual al inicio. | Implementado |
| MOD-07 | Descansos | La base rechaza fin anterior al inicio. | Implementado |
| MOD-08 | Días bloqueados | La base rechaza duplicar negocio y fecha. | Implementado |
| MOD-09 | Turnos | La base rechaza estados no permitidos e intervalos sin duración positiva. | Implementado |
| MOD-10 | RF-09, S-10 | El código de cancelación se genera con la longitud prevista y no es secuencial. | Implementado |
| MOD-11 | RF-09, S-10 | La base rechaza dos turnos con el mismo código de cancelación. | Implementado |
| MOD-12 | RNF-04, A-02 | La ruta del comprobante usa nombre UUID generado y conserva solo la extensión. | Implementado |
| MOD-13 | Modelo Turno | El precio e intervalo almacenados no cambian al editar el servicio asociado. | Implementado |
| MOD-20 | RN-06 | El plazo de cancelación del negocio queda sin configurar por defecto y la base rechaza valores no positivos. | Implementado |
| MOD-21 | RF-21 | Estado de comprobante limitado en base a vacío/recibido/rechazado/validado. | Implementado |

## Casos pendientes por capa

### Migraciones e infraestructura

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| INF-01 | CAM-40, CAM-46 | Aplicar todas las migraciones desde una base PostgreSQL vacía. | Planificado |
| INF-02 | CAM-46 | Aplicar una actualización desde el esquema de la versión anterior sin pérdida de datos. | Planificado |
| INF-03 | CAM-12, CAM-36 | Ejecutar la suite completa sobre PostgreSQL real en CI. | Planificado |
| INF-04 | A-02, A-03 | Verificar en el proveedor que el volumen configurado persiste después de reiniciar y desplegar. | Manual antes de producción |
| INF-05 | RNF-07 | Restaurar un backup de base y de comprobantes en un entorno aislado. | Planificado |

### Integridad de modelos

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| MOD-14 | M-03 | No borrar un servicio, cliente o negocio protegido cuando existen referencias históricas. | Implementado (`test_estados_y_proteccion.py`) |
| MOD-15 | RN-07 | La base rechaza modalidad y monto incoherentes, y montos superiores al precio. | Implementado |
| MOD-16 | RNF-04 | Un turno conserva precio e intervalo calculados por el servicio de dominio al crearse. | Implementado |
| MOD-17 | Horarios | Validar en servicio que las franjas del mismo día no se solapen. | Implementado |
| MOD-18 | Descansos | Validar en servicio que cada descanso quede dentro de su franja y no se solape. | Implementado |
| MOD-19 | Clientes | Definir y probar detección de cliente duplicado cuando se apruebe la identidad. | Bloqueado por decisión pendiente |

### Disponibilidad y reservas

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| DISP-01 | RN-01, RN-02 | Turno que termina justo al cierre es válido; el que lo excede no lo es. | Implementado |
| DISP-02 | RN-02 | Inicio fuera de franja, día no atendido o día bloqueado no ofrece horarios. | Implementado |
| DISP-03 | RN-02 | Un turno no se superpone con descansos ni con otro turno activo. | Implementado |
| DISP-04 | RN-03 | Pendiente, Confirmado y Atendido ocupan agenda; Cancelado libera el intervalo. | Implementado |
| DISP-05 | RN-02 | Dos intervalos contiguos pueden compartir extremo sin considerarse superpuestos. | Implementado |
| DISP-06 | RNF-08 | Fechas y horas se interpretan en `America/Argentina/Buenos_Aires`. | Implementado |
| DISP-07 | RN-05, RN-12 | Anticipación de 2 horas, límite inclusivo y horizonte máximo de 20 días con reloj inyectado. | Implementado |
| DISP-08 | RN-04 | Día completo se calcula usando el servicio activo de menor duración. | Implementado |
| DISP-09 | RNF-06 | Dos solicitudes PostgreSQL simultáneas por el mismo intervalo: solo una crea el turno. | Obligatorio antes de habilitar reservas |
| DISP-10 | RNF-06 | Reprogramación concurrente vuelve a validar el intervalo bajo el mismo mecanismo de bloqueo. | Pendiente de prueba PostgreSQL |
| DISP-11 | Modelo de horarios | Sumar una duración que cruza medianoche se rechaza según el alcance v1. | Implementado |
| DISP-12 | RN-11, ADR 0008 | Los inicios avanzan según el intervalo configurado por el negocio desde el comienzo de cada franja; intervalos no enteros o no positivos se rechazan; el panel valida el rango 5-240. | Implementado |

### Varios profesionales (ADR 0009)

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| PROF-01 | RN-18, migración | La migración 0009 crea un "Profesional principal" por negocio con todos sus servicios. | Implementado (franjas: PROF-08; turnos: PROF-09) |
| PROF-06 | RF-24, RF-25, RN-19 | API del panel: alta activa por defecto, edición parcial, reasignación de servicios, rechazo de servicios ajenos y nombres repetidos, 404 para profesionales de otro negocio, borrado y 401 sin sesión. | Implementado |
| PROF-02 | RN-19, RN-20 | No se puede reservar con un profesional inactivo, de otro negocio o que no realiza el servicio (409 `professional_unavailable`); con varios activos, omitirlo responde 400. | Implementado |
| PROF-03 | RN-21 | Un bloqueo del local afecta a todos; uno del profesional solo a él. | Implementado |
| PROF-07 | RN-21, etapa 2 | Franja sin profesional se asigna al único del negocio; con varios, 400; profesionales distintos pueden superponerse y el mismo no; profesional ajeno rechazado; listado filtrable por profesional. | Implementado |
| PROF-08 | Migración | La migración 0010 asigna las franjas existentes al profesional principal. | Implementado |
| PROF-04 | RN-22 | Dos profesionales aceptan turnos a la misma hora; el mismo profesional no. | Implementado (secuencial) |
| PROF-09 | Migración | La migración 0011 asigna los turnos existentes al profesional principal. | Implementado |
| PROF-10 | ADR 0009, agenda única | Con un solo profesional activo, atiende servicios que no tiene asignados y no hace falta indicarlo. | Implementado |
| PROF-11 | RN-24 | Calendario: completo para el profesional bloqueado, con lugar para otro y para la unión sin profesional. | Implementado |
| PROF-12 | RN-25 | Reprogramar a otro profesional; sin indicarlo, el turno conserva el suyo y valida su agenda. | Implementado |
| PROF-13 | RF-27, RF-28, RN-26 | API: reserva pública con profesional, horarios por profesional, servicios públicos con profesionales, agenda del panel filtrada, columna "Profesional" en el Excel y 409 al borrar un profesional con turnos. | Implementado |
| PROF-05 | RN-23, RNF-06 | En PostgreSQL, reservas simultáneas del mismo horario: con el mismo profesional gana una; con profesionales distintos se aceptan ambas. | Planificado |
| PROF-14 | RN-23 | Invariante: reservar, reprogramar y guardar franjas, días bloqueados, servicios, profesionales y configuración toman el bloqueo del negocio. | Implementado |
| PROF-15 | RN-23, ADR 0009 | Casos de borde en secuencia: cierre del local con turno previo, profesional desactivado o sin el servicio, fin de la agenda única y reprogramaciones cruzadas. | Implementado |
| PER-01 | RN-27 | Comparación de personas: nombre normalizado, teléfonos equivalentes con prefijos, email sin mayúsculas, hijo con el mismo contacto y homónima con otro contacto. | Implementado |
| PER-02 | RN-27 | La misma persona no reserva dos turnos superpuestos con distintos profesionales; sí para otra persona, en otro horario o si el anterior está cancelado. | Implementado |
| PER-03 | RN-27, RN-28 | API pública y panel responden 409 `client_overlap`; `reservado_por` se guarda, se devuelve en el panel y sale en el Excel. | Implementado |

### Estados, señas y cancelaciones

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| EST-01 | RN-07 | Sin seña o seña opcional rechazada crea Confirmado; seña opcional aceptada u obligatoria crea Pendiente. | Implementado |
| EST-02 | CU-02 | Validar comprobante cambia Pendiente a Confirmado. | Implementado |
| EST-03 | CU-02 | Rechazar comprobante conserva Pendiente y permite reemplazar el archivo. | Implementado |
| EST-04 | RN-03 | Todas las transiciones permitidas y prohibidas; Atendido es terminal. | Implementado: matriz completa de 5 acciones por 4 estados |
| EST-05 | RN-08 | Pendiente sin comprobante vencido libera el horario y el comando lo marca Cancelado a las 24 h. | Implementado |
| EST-06 | RN-06 | Cancelar desde enlace válido, inválido, vencido y fuera de plazo sin filtrar datos ajenos. | Implementado |
| EST-07 | CU-05 | Bloquear día con turnos informa cantidad y conserva los turnos existentes. | Implementado |

### Archivos, notificaciones y privacidad

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| FILE-01 | A-01, S-12 | Archivo con extensión permitida pero firma inválida se rechaza. | Implementado |
| FILE-02 | A-01, S-12 | Comprobante guardado fuera de ruta pública y descarga restringida al negocio autenticado. | Implementado |
| FILE-03 | A-02 | Guardado fuera de rutas públicas; persistencia del volumen tras reinicio/despliegue. | Implementado localmente; verificación manual pendiente en hosting |
| NOT-01 | CU-03 | Fallo de mail conserva la reserva y deja `notificado=False`; se puede reintentar desde el panel. | Implementado |
| NOT-02 | RNF-04, S-14 | Logs y errores no contienen emails, teléfonos, contraseñas ni códigos internos. | Implementado: aviso de WhatsApp y fallo de correo, sin nombre, contacto ni código |
| PRIV-01 | RNF-04 | No se persiste información clínica en formularios, modelos ni logs. | Implementado: lista cerrada de campos de texto libre; uno nuevo exige decisión |

### Panel, formularios y exportación

| ID | Requisito / regla | Escenario y resultado esperado | Estado |
| :--- | :--- | :--- | :--- |
| WEB-01 | RF-10, S-04 | Toda ruta del panel sin sesión requiere autenticación. | Implementado: todas las rutas y métodos del panel, y rutas desconocidas |
| WEB-02 | R-04 | Recurso ajeno e inexistente producen la misma respuesta externa. | Implementado: 12 operaciones sobre ids; respuestas idénticas y recursos intactos |
| WEB-03 | RN-09, RN-10 | Reserva pública requiere email válido; reserva manual admite email ausente y ofrece WhatsApp. | Implementado |
| EXP-01 | RNF-09, X-01 | Textos de usuario que comienzan con `=`, `+`, `-`, `@`, tab o retorno se neutralizan. | Implementado: todos los prefijos y todas las columnas de texto |
| EXP-02 | X-02 | Exportación omite códigos de cancelación, datos internos y datos de contacto del cliente (teléfono y email). | Implementado (API-05) |
