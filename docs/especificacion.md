# Sistema de Gestión de Reservas - Documento de Especificación v1

**Fecha:** Oct 13, 2026  
**Autor:** @Eze  

---

## 1. Visión y alcance

El sistema permite que un emprendedor gestione su agenda de turnos y que sus clientes reserven desde el celular, sin crear cuenta, y reciban la confirmación por mail o WhatsApp junto con un recordatorio para su calendario.

* **Problema que resuelve:** Los negocios chicos manejan los turnos por WhatsApp, Instagram o agenda de papel. Eso genera horarios superpuestos, tiempo perdido contestando mensajes y ningún registro útil para la contabilidad.
* **Objetivo de la v1:** Construir un modelo base funcional, configurable para distintos rubros, para mostrarlo a futuros clientes. Las adaptaciones a cada cliente vienen después.
* **Usuarios objetivo:** Emprendedores y locales pequeños con uno o más profesionales, cada uno con su agenda: peluquerías, estudios de uñas, estética y consultorios particulares (dentista, kinesiología, etc.). Ver sección 5.5.

### Dentro de la v1
* Un solo negocio por instalación.
* Reserva pública desde el celular, sin login.
* Panel de administración para el emprendedor: turnos, servicios, horarios y días disponibles.
* Confirmación por mail, link de WhatsApp con el mensaje armado y archivo de calendario (`.ics`).
* Registro de la seña por alias con comprobante adjunto (aprobado para la demo, ver sección 7).
* Exportación de turnos a Excel y reporte diario.
* Varios profesionales en el mismo local, cada uno con su propia agenda y sus servicios (aprobado; backend completo, frontend en implementación: sección 5.5 y ADR 0009).

### Fuera de la v1 (futuro)
* Varios negocios compartiendo una misma instalación (multi-negocio).
* Sucursales.
* Pagos integrados con Mercado Pago.
* Envío automático de WhatsApp por API y recordatorios automáticos.
* Facturación electrónica, historia clínica, obras sociales o prepagas.
* App móvil propia.
* **Previsto para la v2:** retención de datos (anonimizar clientes y borrar comprobantes a los 12 meses, conservando montos para los reportes) y resumen por período (semana, mes o rango) con desglose por profesional y servicio y Excel con hojas de resumen y detalle. No es contabilidad formal ni facturación.

### Principios y restricciones
* El rubro se configura con datos (servicios, duraciones, precios, textos), nunca con código.
* Se guardan solo los datos mínimos del cliente. No se almacena información clínica (Ley 25.326 de Protección de Datos Personales).
* El sistema se despliega en un servidor accesible desde internet, porque la reserva pública lo exige.

---

## 2. Actores y glosario

Hay dos actores humanos con necesidades muy distintas, y un servicio externo que envía los mensajes.

| Actor | Quién es | Acceso |
| :--- | :--- | :--- |
| **Cliente final** | Persona que reserva un turno desde su celular. No le paga al desarrollador, pero es el usuario más importante. | Público, sin login |
| **Emprendedor** | Dueño del negocio y comprador del sistema. Administra servicios, horarios y turnos. | Panel con usuario y contraseña |
| **Servicios de mensajería** | Mail (SMTP) y WhatsApp. Reciben órdenes del sistema para notificar. | Interno |

### Glosario
| Término | Definición |
| :--- | :--- |
| **Turno** | Reserva de un servicio en una fecha y hora para un cliente. |
| **Servicio** | Prestación que ofrece el negocio, con nombre, duración, precio y seña. |
| **Franja horaria** | Rango de horas en que el negocio atiende en un día. |
| **Descanso** | Rango de horas dentro de la jornada en que no se toman turnos. |
| **Día disponible** | Día de la semana o fecha puntual habilitada para reservar. |
| **Profesional** | Persona del local que atiende turnos (por ejemplo, un peluquero o una peluquera), con sus servicios y su agenda propia. |
| **Seña** | Pago parcial anticipado que confirma el turno. |
| **Slot** | Intervalo libre de la agenda en el que cabe un servicio completo. |
| **Archivo .ics** | Archivo estándar de evento que se agrega al calendario del celular. |

### Permisos por actor y recurso

La autorización se aplica en el servidor aunque la interfaz oculte acciones. No
existe registro público de clientes ni de emprendedores.

| Recurso | Cliente final (sin cuenta) | Emprendedor autenticado | Restricciones |
| :--- | :--- | :--- | :--- |
| Negocio | Leer los datos públicos para reservar. | Leer y editar datos, alias, plazo de cancelación e intervalo de inicios. | No se borra desde operaciones normales. |
| Usuario | Ninguna. | Iniciar y cerrar sesión. | El alta se hace con `createsuperuser` (ADR 0001); nunca se exponen hashes ni credenciales. |
| Servicio | Listar los activos. | Crear, editar, activar y desactivar. | Con turnos asociados se desactiva, no se borra. |
| Horario y descanso | Solo ve la disponibilidad resultante. | Crear, editar y quitar. | Fin posterior al inicio; descansos dentro de su franja; sin solapamientos. |
| Día bloqueado | Ve los días completos, no el motivo. | Crear, editar y quitar. | RN-17. |
| Cliente | Envía sus datos al reservar. | Ve los datos desde el turno. | Sin listado propio ni deduplicación (pendiente). |
| Turno | Consultar disponibilidad, reservar y, con su código: ver, cancelar, adjuntar comprobante y descargar `.ics`. | Listar, crear manualmente, reprogramar, validar o rechazar seña, marcar atendido, cancelar y reenviar confirmación. | RN-02, RN-06, RN-15 y sección 5.1. |
| Reporte y exportación | Ninguna. | Reporte diario y Excel por rango. | El Excel no incluye email ni códigos de cancelación. |

Un proceso interno envía notificaciones y aplica vencimientos (RN-08), sin
exponer operaciones administrativas al público.

---

## 3. Requisitos funcionales

La v1 tiene 28 requisitos: 9 para el cliente final, 14 para el emprendedor y 5 para varios profesionales (RF-24 a RF-28, en implementación). Los requisitos dicen qué hace el sistema, no con qué tecnología; por eso acá se habla de "exportar a Excel" y la librería se decide en el diseño.

### Cliente final

| ID | Requisito | Prioridad |
| :--- | :--- | :--- |
| RF-01 | Ver los servicios disponibles con su duración y precio. | Alta |
| RF-02 | Elegir una fecha y ver solo los horarios libres para el servicio elegido. | Alta |
| RF-03 | Reservar ingresando nombre, apellido, teléfono y email. | Alta |
| RF-04 | Reservar sin crear cuenta ni iniciar sesión. | Alta |
| RF-05 | Informar si abona la seña y adjuntar el comprobante. | Media |
| RF-06 | Recibir un mail de confirmación con el resumen del turno. | Alta |
| RF-07 | Abrir un link de WhatsApp con el mensaje de confirmación ya armado. | Media |
| RF-08 | Agregar el turno al calendario del celular mediante un archivo `.ics`. | Alta |
| RF-09 | Cancelar su turno desde un link único, dentro del plazo permitido. | Media |

### Emprendedor

| ID | Requisito | Prioridad |
| :--- | :--- | :--- |
| RF-10 | Iniciar sesión en el panel de administración. | Alta |
| RF-11 | Crear, editar y desactivar servicios (nombre, duración, precio, seña). | Alta |
| RF-12 | Definir el horario de atención de cada día de la semana. | Alta |
| RF-13 | Definir uno o más descansos dentro de la jornada. | Alta |
| RF-14 | Habilitar o bloquear días puntuales (feriados, vacaciones). | Alta |
| RF-15 | Que el sistema detecte cuándo un día ya no tiene horarios libres y lo muestre como completo. | Alta |
| RF-16 | Ver los turnos por día o por semana y filtrarlos por estado. | Alta |
| RF-17 | Cargar un turno manualmente (por ejemplo, el que un cliente pidió por WhatsApp). | Alta |
| RF-18 | Editar y reprogramar un turno. | Media |
| RF-19 | Cancelar o eliminar un turno. | Alta |
| RF-20 | Cambiar el estado de un turno (pendiente, confirmado, atendido, cancelado). | Media |
| RF-21 | Revisar el comprobante y marcar la seña como recibida. | Media |
| RF-22 | Exportar los turnos a un archivo Excel. | Alta |
| RF-23 | Ver el reporte del día: turnos, atendidos, cancelados, señas cobradas y total. | Media |

#### Varios profesionales (aprobado, en implementación: ADR 0009)

| ID | Requisito | Prioridad |
| :--- | :--- | :--- |
| RF-24 | Alta, edición y desactivación de profesionales desde el panel. | Alta |
| RF-25 | Asignar a cada profesional los servicios que realiza. | Alta |
| RF-26 | Definir franjas, descansos y días bloqueados de cada profesional, y bloquear fechas para todo el local. | Alta |
| RF-27 | Al reservar, el cliente elige un profesional entre los que realizan el servicio y ve solo sus horarios libres. | Alta |
| RF-28 | Ver la agenda del panel por profesional. | Media |

---

## 4. Requisitos no funcionales

Estos requisitos dicen cómo debe comportarse el sistema, más allá de lo que hace. Los dos que más condicionan el diseño son el acceso desde internet (RNF-01) y la imposibilidad de reservar dos veces el mismo horario (RNF-06).

| ID | Requisito | Categoría |
| :--- | :--- | :--- |
| RNF-01 | El sistema debe poder desplegarse en un servidor accesible desde internet, con HTTPS. | Despliegue |
| RNF-02 | La pantalla de reserva debe verse y usarse bien en un celular, sin zoom ni scroll horizontal. | Usabilidad |
| RNF-03 | El panel del emprendedor debe estar protegido por usuario y contraseña; las contraseñas se guardan cifradas (hash). | Seguridad |
| RNF-04 | Solo se guardan los datos mínimos del cliente (nombre, apellido, teléfono, email) y ningún dato clínico, conforme a la Ley 25.326. | Privacidad |
| RNF-05 | Nombre del negocio, servicios, horarios, precios y textos de los mensajes se cambian desde el panel, sin modificar código. | Configurabilidad |
| RNF-06 | Dos personas no pueden reservar el mismo horario, ni siquiera si lo intentan a la vez. | Integridad |
| RNF-07 | La base de datos tiene respaldos periódicos que permiten recuperar los turnos ante una falla. | Confiabilidad |
| RNF-08 | Todas las fechas y horas se manejan en la zona horaria de Buenos Aires. | Datos |
| RNF-09 | El archivo Excel exportado se abre sin errores en Excel y en Google Sheets. | Interoperabilidad |
| RNF-10 | Las reglas de disponibilidad y de estados del turno cuentan con pruebas automáticas. | Mantenibilidad |

---

## 5. Reglas de negocio

Esta sección es la **única fuente** de reglas de negocio del sistema. Los demás
documentos (modelos, instrucciones de implementación, contrato API) las citan
por su ID y no las repiten. Cada regla indica su estado:

- **Definido**: aprobado; se implementa tal cual.
- **Propuesto**: decisión técnica razonable pendiente de aprobación.
- **Pendiente**: no decidido; no se implementa hasta aprobarlo (sección 9).

| ID | Regla |
| :--- | :--- |
| RN-01 | Un turno ocupa la agenda desde su hora de inicio hasta el inicio más la duración del servicio elegido. |
| RN-02 | Solo se puede reservar un horario libre: dentro del horario de atención, fuera de los descansos, en un día habilitado y sin superponerse con otro turno activo. |
| RN-03 | Los turnos pendientes, confirmados y atendidos ocupan la agenda. Un turno cancelado libera el horario. |
| RN-04 | Un día se muestra como completo cuando no queda ningún horario libre para el servicio activo más corto. |
| RN-05 | Para una reserva pública hace falta una anticipación mínima de 2 horas; el límite exacto está permitido. |
| RN-06 | El emprendedor configura el plazo de cancelación pública en horas. El panel ofrece 12, 24, 48 y 72 horas, además de permitir un valor personalizado. La cancelación pública permanece deshabilitada hasta que se configure un plazo. Una vez configurado, el cliente puede cancelar hasta ese número de horas antes del turno, inclusive; después, el enlace muestra el contacto del negocio y no cancela. |
| RN-07 | Cada servicio configura una modalidad de seña: sin seña, opcional u obligatoria. En las modalidades opcional y obligatoria, el monto configurado es la seña mínima: debe ser mayor que cero y no superar el precio del servicio. Al reservar, el cliente puede abonar ese mínimo o un importe mayor, hasta el precio completo. En la modalidad opcional, el cliente decide al reservar si la abona; si no la elige, el turno queda Confirmado. La seña obligatoria o elegida deja el turno Pendiente hasta que el emprendedor valida el comprobante. Si el monto equivale al precio, al validar se considera pagado el servicio completo. La seña validada se descuenta del saldo pendiente; las devoluciones por cancelación se resuelven fuera del sistema (ADR 0007). |
| RN-08 | Un turno pendiente de seña sin comprobante se libera a las 24 horas desde su creación. La disponibilidad deja de considerarlo ocupado y una tarea programada lo marca Cancelado. |
| RN-09 | Para una reserva pública son obligatorios nombre, apellido, teléfono, email, servicio, fecha y hora. |
| RN-10 | El emprendedor puede crear un turno manualmente aunque falte el email; en ese caso solo se envía el link de WhatsApp. |
| RN-27 | Una persona no puede tener dos turnos Pendientes o Confirmados superpuestos en el mismo negocio, con ningún profesional. Misma persona = mismo nombre completo (sin distinguir mayúsculas, acentos ni espacios) y mismo teléfono o email. Se rechaza con 409 `client_overlap` ([ADR 0010](decisiones/0010-una-persona-un-turno-a-la-vez.md)). |
| RN-28 | Nombre y apellido son de quien se atiende; teléfono y email, del contacto. Quien reserva para otra persona indica su nombre en `reservado_por`, que el panel y el Excel muestran ([ADR 0010](decisiones/0010-una-persona-un-turno-a-la-vez.md)). |
| RN-11 | Los horarios de inicio avanzan desde el comienzo de cada franja cada `intervalo_inicios_minutos` minutos, valor que configura cada negocio (30 por defecto; entre 5 y 240). No se ofrecen inicios en los que el turno completo no quepa antes del cierre de la franja (ADR 0008). |
| RN-12 | Una reserva pública se puede hacer desde hoy hasta 20 días hacia adelante, inclusive. |
| RN-13 | Un cliente puede reservar más de un turno por día si los horarios no se superponen. |
| RN-14 | Dos intervalos se superponen si `inicio_nuevo < fin_existente` y `fin_nuevo > inicio_existente`. Dos turnos contiguos (uno termina 11:00 y otro empieza 11:00) no se superponen. |
| RN-15 | Las reservas y reprogramaciones hechas desde el panel no aplican RN-05 ni RN-12, pero sí RN-02: solo horarios futuros, dentro de la atención y sin conflictos (ADR 0005). |
| RN-16 | Editar servicios, horarios, precios, señas o el intervalo de inicios no modifica turnos existentes. El turno conserva el precio (`precio_cobrado`), el intervalo y la seña elegidos al reservar. La reprogramación vuelve a validar el intervalo nuevo. |
| RN-17 | Bloquear una fecha con turnos existentes informa cuántos hay y no los cancela automáticamente. |

### 5.1 Estados y transiciones

| Estado | Significado | Ocupa agenda |
| :--- | :--- | :--- |
| **Pendiente** | Reservado, a la espera de la validación de la seña. | Sí |
| **Confirmado** | Validado por el emprendedor, o reservado sin seña. | Sí |
| **Atendido** | El cliente fue y el servicio se realizó. | Sí |
| **Cancelado** | Anulado por el cliente o por el emprendedor. | No |

| Estado actual | Acción | Estado resultante |
| :--- | :--- | :--- |
| Nuevo, sin seña (o seña opcional no elegida) | Crear reserva | Confirmado |
| Nuevo, con seña obligatoria o elegida | Crear reserva | Pendiente |
| Pendiente | El emprendedor valida el comprobante | Confirmado |
| Pendiente | El emprendedor rechaza el comprobante | Pendiente (se puede adjuntar otro) |
| Pendiente sin comprobante, 24 h después de creado | Vencimiento (RN-08) | Cancelado |
| Pendiente o Confirmado | El cliente (dentro del plazo de RN-06) o el emprendedor cancela | Cancelado |
| Confirmado | El emprendedor marca realizado | Atendido |
| Atendido | Cualquier cambio | No permitido (terminal) |
| Cancelado | Reactivar o reprogramar | No permitido: se crea una reserva nueva |

El cliente nunca puede llevar un turno a Confirmado ni a Atendido.

### 5.2 Detalle de señas y comprobantes

- Una seña obligatoria o elegida ocupa el horario mientras espera validación.
- El importe se valida en el servidor: entre la seña mínima del servicio y el
  precio, inclusive; si se omite, se aplica el mínimo (ADR 0007).
- Si el comprobante no corresponde o su importe no coincide con el declarado,
  el emprendedor lo rechaza manualmente; el turno sigue Pendiente.
- Comprobantes: PDF, JPG/JPEG o PNG de hasta 10 MB, validados por contenido,
  guardados en almacenamiento privado y sin borrado automático.
- Saldo pendiente: precio cobrado menos la seña validada para turnos Pendientes
  o Confirmados; cero para Atendidos y Cancelados (ADR 0007).
- Vencimiento (RN-08): si una reserva nueva ocupa el intervalo de un pendiente
  vencido, este se cancela en la misma transacción. No se acepta un comprobante
  para un pendiente que ya venció. Un turno que tiene comprobante no vence por
  esta regla. Al validar una seña se vuelve a comprobar que no haya solapamiento.

### 5.3 Cancelaciones

- El enlace de cancelación autoriza solo ese turno y no revela datos del
  cliente. Usa un código único, no secuencial y difícil de adivinar.
- El emprendedor puede cancelar cualquier turno que no esté Atendido.
- Cancelar es la operación normal para anular; el registro se conserva para el
  historial y los reportes.

### 5.4 Datos, notificaciones y reportes

- La reserva pública no requiere cuenta del cliente (RF-04).
- Se guardan solo los datos mínimos del cliente y ningún dato clínico (RNF-04).
- Tras registrar el turno se envía un mail con el resumen y el `.ics` adjunto.
  Si el envío falla, el turno se conserva marcado como no notificado y el
  emprendedor puede reintentarlo desde el panel (CU-03).
- El teléfono del negocio es opcional; si se carga, debe estar en formato
  internacional (`+`, código de país, 8 a 15 dígitos). Se usa para el link
  `wa.me`; sin un teléfono válido no se genera el link.
- El reporte del día suma los `precio_cobrado` de los turnos Atendidos. La seña
  es parte de ese precio y no se suma aparte (CU-07, ADR 0007).
- **Pendiente:** feriados automáticos. **Previsto para la v2:** retención y
  anonimización de los datos personales de clientes (sección 1). **Definido:** un turno no cruza la medianoche.

### 5.5 Varios profesionales (aprobado; backend completo)

Estas reglas están aprobadas ([ADR 0009](decisiones/0009-varios-profesionales-con-agenda-propia.md))
y se implementan por etapas. RN-01 a RN-17 siguen vigentes y, donde hablan de
la agenda del negocio, se aplican a la agenda de cada profesional según
RN-20 a RN-26.

**Agenda única:** si el negocio tiene un solo profesional activo, ese
profesional atiende todos los servicios activos y el cliente no necesita
elegirlo. Con dos o más, rige RN-20 completa.

**Avance:** etapas 1 a 3 completadas en el backend: profesionales con sus
servicios (RN-18, RN-19), agenda y bloqueos por profesional (RN-21), y
disponibilidad, reserva, reprogramación y exportación por profesional
(RN-20, RN-22 a RN-26). Pendiente la etapa 4: elegir profesional en el
frontend y gestionarlos desde el panel. Hasta entonces, el frontend solo
funciona con un profesional activo.

| ID | Regla | Estado |
| :--- | :--- | :--- |
| RN-18 | Un negocio tiene uno o más profesionales. Un profesional inactivo no recibe reservas nuevas y conserva sus turnos. | Definido |
| RN-19 | El emprendedor asigna desde el panel los servicios que realiza cada profesional. Precio, duración y seña son del servicio e iguales para todos. | Definido |
| RN-20 | Al reservar, el cliente elige siempre un profesional activo que realice el servicio; no existe "cualquiera disponible". La reserva manual también exige profesional. Un profesional no disponible se rechaza con 409; con agenda única la elección es implícita. | Implementado (backend) |
| RN-21 | Franjas, descansos y días bloqueados pertenecen a cada profesional. El negocio puede bloquear una fecha para todos los profesionales. | Implementado (backend) |
| RN-22 | RN-02 se evalúa por profesional: un turno solo entra en conflicto con turnos del mismo profesional; dos profesionales pueden atender a la misma hora. | Implementado (backend) |
| RN-23 | RNF-06 se mantiene con varios profesionales: la reserva y la reprogramación se serializan sobre la fila del negocio y validan conflictos por profesional. Serializar por profesional queda como optimización futura. | Implementado (backend); falta prueba PostgreSQL |
| RN-24 | El día completo (RN-04) se calcula para el profesional y el servicio elegidos. Sin profesional, un día está completo solo si ningún profesional del servicio tiene lugar. | Implementado (backend) |
| RN-25 | Desde el panel se puede reprogramar un turno a otro profesional que realice el servicio y tenga el horario libre. | Implementado (backend) |
| RN-26 | La exportación Excel incluye el profesional; el reporte diario sigue siendo del local completo. | Implementado |

---

## 6. Casos de uso

Siete casos de uso cubren todos los requisitos funcionales: cuatro del cliente final (CU-01 a CU-04) y tres del emprendedor (CU-05 a CU-07). Cada uno indica el flujo normal y qué pasa cuando algo sale distinto.

### CU-01 Reservar un turno
* **Actor:** cliente final. 
* **Requisitos:** RF-01 a RF-04. 
* **Precondición:** el negocio tiene al menos un servicio activo y sus horarios cargados.

1. El cliente abre el link de reservas desde su celular.
2. Elige un servicio.
3. Elige una fecha entre los días habilitados.
4. El sistema muestra solo los horarios libres para ese servicio.
5. Elige un horario.
6. Ingresa nombre, apellido, teléfono y email.
7. Si el servicio ofrece seña opcional, el sistema pregunta si el cliente quiere abonarla; si es obligatoria, informa el monto y la requiere. Si no corresponde seña, no muestra esa opción.
8. El cliente confirma.
9. El sistema registra el turno, bloquea el horario y envía la confirmación (CU-03).

**Alternativas:**
* **4a.** No hay horarios libres ese día: el sistema lo informa y propone otra fecha.
* **8a.** Alguien tomó ese horario mientras el cliente completaba sus datos: el sistema avisa y vuelve a mostrar los horarios libres.
* **8b.** Falta un dato obligatorio o el email es inválido: el sistema marca el campo y no avanza.

* **Resultado:** turno en estado Confirmado (sin seña o cuando se rechaza la opcional) o Pendiente (cuando se exige o acepta una seña).

---

### CU-02 Abonar la seña
* **Actor:** cliente final. 
* **Requisitos:** RF-05, RF-21. 
* **Precondición:** el turno está Pendiente y tiene un monto de seña registrado.

1. El sistema muestra el monto y el alias de cobro del negocio.
2. El cliente transfiere desde su app de pagos.
3. El cliente adjunta el comprobante (PDF, JPG o PNG de hasta 10 MB) al turno.
4. El sistema guarda el comprobante y lo deja a la vista del emprendedor.
5. El emprendedor lo revisa y marca la seña como recibida (CU-06).
6. El turno pasa a Confirmado.
7. Si el monto de la seña equivale al precio guardado del turno, el servicio queda marcado como pagado.

**Alternativas:**
* **3a.** El cliente no adjunta el comprobante: el turno sigue Pendiente y ocupa agenda hasta 24 horas después de la reserva (RN-08).
* **5a.** El comprobante no corresponde o su importe no coincide con el declarado: el emprendedor lo rechaza manualmente y el turno sigue Pendiente.

---

### CU-03 Recibir la confirmación
* **Actor:** cliente final. 
* **Requisitos:** RF-06 a RF-08. 
* **Precondición:** el turno fue registrado.

1. El sistema envía un mail con nombre, fecha, hora, servicio, estado de la seña y el archivo `.ics` adjunto.
2. La respuesta de la reserva incluye el enlace al resumen, la descarga `.ics` y el botón de WhatsApp con el mensaje armado.
3. El cliente abre el `.ics` y el turno queda guardado en su calendario.

**Alternativas:**
* **1a.** El mail no se puede enviar: el turno igual queda registrado y el panel lo marca como "sin notificar"; el emprendedor puede reintentar el envío manualmente.

---

### CU-04 Cancelar un turno
* **Actor:** cliente final. 
* **Requisito:** RF-09. 
* **Precondición:** el turno está Pendiente o Confirmado.

1. El cliente abre el link único que recibió por mail.
2. El sistema muestra el turno y verifica el plazo de RN-06.
3. El cliente confirma la cancelación.
4. El turno pasa a Cancelado y el horario queda libre.

**Alternativas:**
* **2a.** Pasó el plazo: el sistema no permite cancelar y muestra el contacto del negocio.

---

### CU-05 Configurar servicios y disponibilidad
* **Actor:** emprendedor. 
* **Requisitos:** RF-10 a RF-15. 
* **Precondición:** el emprendedor tiene su usuario creado.

1. Inicia sesión en el panel.
2. Crea o edita sus servicios: nombre, duración, precio, modalidad de seña (sin seña, opcional u obligatoria) y monto. La seña debe ser mayor que cero y no superar el precio.
3. Define el horario de atención de cada día de la semana.
4. Define los descansos de la jornada.
5. Bloquea o habilita días puntuales (feriados, vacaciones).
6. El sistema guarda y aplica los cambios a las reservas nuevas.

**Alternativas:**
* **2a.** Desactiva un servicio que tiene turnos futuros: los turnos se mantienen y el servicio deja de ofrecerse para reservas nuevas.
* **3a.** La hora de fin es anterior a la de inicio, o un descanso queda fuera de la jornada: el sistema rechaza el cambio.
* **5a.** Bloquea un día que ya tiene turnos: el sistema informa cuántos hay y no los cancela solo; el emprendedor decide en CU-06.

* **Resultado:** la pantalla de reserva ofrece solo lo configurado, y los días sin horarios libres aparecen como completos (RN-04).

---

### CU-06 Gestionar turnos
* **Actor:** emprendedor. 
* **Requisitos:** RF-16 a RF-21. 
* **Precondición:** sesión iniciada.

1. Abre la agenda y elige un día o una semana.
2. Ve el listado con hora, cliente, servicio, estado y seña.
3. Si quiere, filtra por estado.
4. Abre un turno y puede editarlo o reprogramarlo, cambiar su estado, validar el comprobante de la seña o cancelarlo.
5. Para un turno pedido por WhatsApp, usa "Nuevo turno" y carga los datos a mano.
6. El sistema valida las reglas RN-02 y RN-10 y actualiza la agenda.

**Alternativas:**
* **4a.** Reprograma a un horario ocupado: el sistema lo rechaza y muestra los horarios libres.
* **4b.** Elimina un turno: el sistema pide confirmación y la acción no se puede deshacer. Para conservar el historial del reporte conviene cancelar en lugar de eliminar.

---

### CU-07 Exportar turnos y ver el reporte del día
* **Actor:** emprendedor. 
* **Requisitos:** RF-22, RF-23. 
* **Precondición:** sesión iniciada.

1. Elige "Exportar" y un rango de fechas.
2. El sistema genera un Excel con una fila por turno: fecha, hora, cliente, teléfono, servicio, estado y seña.
3. El emprendedor descarga el archivo.
4. Abre el reporte del día: cantidad de turnos, atendidos, cancelados, señas cobradas y total del día (suma de los precios de los turnos atendidos).

**Alternativas:**
* **2a.** El rango no tiene turnos: el sistema avisa y no genera un archivo vacío.

* **Resultado:** el emprendedor tiene los datos listos para su contabilidad.

---

## 7. Decisiones de arquitectura

Siete decisiones definen la forma del sistema antes de elegir lenguaje y librerías. Cada una queda registrada con su porqué, para poder explicarla a un cliente o revisarla más adelante.

| Tema | Opciones | Decisión | Por qué |
| :--- | :--- | :--- | :--- |
| **Despliegue** | PC local o nube | Nube, con HTTPS | La reserva pública exige que el sistema esté encendido y accesible las 24 horas. Una PC local depende de que esté prendida, expuesta a internet y con backups a cargo del cliente. |
| **Dueño del hosting** | Cuenta del cliente o cuenta propia | Cuenta del cliente *(propuesta)* | Los datos son suyos y vos no asumís disponibilidad ni backups de varios negocios. Hospedar vos con un abono mensual tiene sentido recién con multi-negocio. |
| **Alcance de la v1** | Un negocio o varios | Un negocio por instalación | Los servicios, horarios y textos son datos configurables. Pasar a multi-negocio después es agregar una entidad Negocio, no reescribir. |
| **WhatsApp** | Link wa.me con mensaje armado o API de WhatsApp Business | Link wa.me en la v1 *(aprobado)* | No tiene costo ni requiere aprobación: el cliente toca el botón y envía el mensaje. La API permite el envío automático, pero exige una cuenta Business aprobada y tiene costo. |
| **Calendario del celular** | Archivo `.ics` o link a Google Calendar | Archivo `.ics` adjunto al mail y botón en la pantalla final *(aprobado)* | Funciona con cualquier calendario del celular, sin integraciones ni cuentas. |
| **Cobro de la seña** | Alias con comprobante o Mercado Pago | Alias con comprobante para la demo *(aprobado)* | El alias no necesita integración, pero el emprendedor valida a mano. Mercado Pago confirma el pago solo, aunque exige una cuenta y credenciales por cada cliente y suma desarrollo. Queda como mejora futura. |
| **Exportación** | Excel con Pandas u otra librería | Excel (`.xlsx`) | Es lo que pide el enunciado original. Usar Pandas implica un sistema en Python; el resto del stack se define en el documento de diseño. |

---

## 8. Modelo de datos preliminar

Ocho entidades alcanzan para la v1. El "tipo de servicio" pasó de ser un texto a la entidad `Servicio`, y "abono" dejó de ser un solo sí/no para poder registrar monto y comprobante. Los nombres de campo van sin `ñ` ni tildes para evitar problemas en la base de datos y en el código.

### Entidades y atributos ($PK =$ clave primaria, $FK =$ clave foránea)

* **Negocio:** `id_Negocio` (PK), `nombre`, `rubro`, `telefono`, `direccion`, `email`, `alias`. *(Un único registro por instalación en la v1. Tiene un Usuario administrador).*
* **Usuario:** `id_Usuario` (PK), `id_Negocio` (FK), `email` (único), `contrasena` (se guarda cifrada), `nombre`. *(Es el emprendedor que administra el Negocio).*
* **Servicio:** `id_Servicio` (PK), `id_Negocio` (FK), `nombre`, `duracion_servicio` (en minutos), `precio`, `modalidad_sena` (`sin_sena`, `opcional`, `obligatoria`), `monto_sena`, `esta_activo`.
* **HorarioAtencion:** `id_Horario` (PK), `id_Negocio` (FK), `dia_semana`, `hora_inicio`, `hora_fin`. *(Define la jornada de un día).*
* **Descanso:** `id_Descanso` (PK), `id_Horario` (FK), `hora_inicio`, `hora_fin`. *(Cae dentro de un HorarioAtencion).*
* **DiaBloqueado:** `id_DiaBloqueado` (PK), `id_Negocio` (FK), `fecha`, `motivo`. *(Anula la atención de esa fecha).*
* **Cliente:** `id_Cliente` (PK), `nombre`, `apellido`, `telefono`, `email`, `reservado_por` (opcional, RN-28).
* **Turno:** `id_Turno` (PK), `id_Cliente` (FK), `id_Servicio` (FK), `fecha`, `hora_inicio`, `hora_fin`, `estado`, `sena_recibida`, `monto_sena`, `precio_cobrado`, `comprobante`, `codigo_cancelacion` (único), `notificado`, `creado_en`.

### Relaciones del diagrama

| Relación | Cardinalidad | Campo que la sostiene |
| :--- | :--- | :--- |
| Negocio - Usuario | 1 a 1 | `Usuario.id_Negocio` |
| Negocio - Servicio | 1 a muchos | `Servicio.id_Negocio` |
| Negocio - HorarioAtencion | 1 a muchos | `HorarioAtencion.id_Negocio` |
| Negocio - DiaBloqueado | 1 a muchos | `DiaBloqueado.id_Negocio` |
| HorarioAtencion - Descanso | 1 a muchos | `Descanso.id_Horario` |
| Cliente - Turno | 1 a muchos | `Turno.id_Cliente` |
| Servicio - Turno | 1 a muchos | `Turno.id_Servicio` |

### Decisiones del modelo
* No hay una tabla aparte de tipos de servicio: `Servicio` ya cumple ese rol y cada servicio se escribe una sola vez. Si en el futuro hace falta agruparlos (Cabello, Uñas), se agrega una entidad de categorías.
* Turno llega al Negocio a través de Servicio, para no repetir el dato.
* `precio_cobrado` copia el precio del servicio al momento de reservar, así los reportes y el Excel no cambian cuando se modifica un precio.
* `estado` admite solo los cuatro valores de la sección 5; `dia_semana` se guarda como número (1 a 7); `comprobante` guarda la ruta del archivo, no la imagen.
* **Pendiente:** los textos de los mensajes (RNF-05) todavía no están en el diagrama. Pueden ser campos de Negocio o una tabla aparte.

---

## 9. Decisiones abiertas y próximos documentos

Las siguientes decisiones de producto cambian valores de las reglas o de la arquitectura y deben cerrarse antes de habilitar la funcionalidad relacionada.

| N.º | Decisión | Propuesta | Referencia | Tu decisión |
| :---: | :--- | :--- | :---: | :---: |
| 1 | Rubro de ejemplo para la demo | Peluquería, la más fácil de explicar | Datos de ejemplo | |
| 2 | Anticipación mínima para reservar | 2 horas | RN-05 | Aprobado |
| 3 | Plazo de cancelación para el cliente | Configurable por emprendedor: 12, 24, 48, 72 horas o personalizado; deshabilitado hasta configurar | RN-06 | Aprobado |
| 4 | Plazo para liberar un turno sin comprobante de seña | 24 horas desde la creación; disponibilidad lo libera y una tarea programada lo marca Cancelado | RN-08 | Aprobado |
| 5 | Cobro de la seña | Alias con comprobante en la demo; Mercado Pago como mejora futura | Sección 7 | Aprobado |
| 6 | Dueño del hosting | Cuenta del cliente | Sección 7 | |
| 7 | Más de un turno por cliente el mismo día | Permitirlo si los turnos no se superponen | RN-13 | Aprobado |
| 8 | Paso entre inicios disponibles | Configurable por negocio, 30 minutos por defecto, desde el inicio de cada franja (ADR 0008; reemplaza al ADR 0002) | RN-11 | Aprobado |
| 9 | Horizonte máximo para reservar | 20 días hacia adelante, inclusive | RN-12 | Aprobado |
| 10 | Comprobantes | PDF, JPG o PNG; máximo 10 MB; sin borrado automático | CU-02, privacidad | Aprobado |
| 11 | Reactivación de turnos cancelados | No se reactivan ni reprograman; se crea un turno nuevo | Estados | Aprobado |
| 12 | WhatsApp y calendario | Link wa.me y archivo .ics adjunto al correo y disponible al crear la reserva | CU-03 | Aprobado |
| 13 | Modalidad y monto de seña | Por servicio: sin seña, opcional u obligatoria; si hay seña, el monto configurado es un mínimo mayor que cero y hasta el precio inclusive; el cliente puede abonar más, hasta el precio (ADR 0007). El cliente elige la opcional; monto igual al precio representa el servicio pagado al validar el comprobante. | RN-07 | Aprobado |
| 14 | Varios profesionales con agenda propia | El cliente siempre elige profesional; servicios asignados por profesional desde el panel; solo el dueño usa el panel; agenda y bloqueos por profesional más bloqueos del local | Sección 5.5, ADR 0009 | Aprobado; backend completo, frontend pendiente |
| 15 | Detalles de varios profesionales | Día completo por profesional y servicio; reprogramar a otro profesional; columna de profesional en el Excel | RN-24 a RN-26 | Implementado (backend) |
| 16 | Misma persona y reservas para otra persona | Una persona no ocupa dos turnos superpuestos; se puede reservar para otra persona indicando quién reserva; selector "Para mí / Para otra persona" en el frontend | RN-27, RN-28, ADR 0010 | Implementado (backend) |

### Documentos derivados
| Documento | Estado |
| :--- | :--- |
| Stack tecnológico y arquitectura | Hecho: `documentacion/backend/instrucciones_backend.md` y `docs/decisiones/` |
| Modelo de datos del backend | Hecho: `documentacion/backend/modelos_backend.md` |
| Plan de pruebas | Hecho: `documentacion/backend/plan_de_pruebas_backend.md` |
| Contrato frontend-backend | Hecho: `frontend/contrato-api-backend.md` |
| Diseño de interfaz | En curso: `frontend/README.md` |
| Modelo de dominio (diagrama de clases) | Pendiente |
| Backlog y plan de trabajo por etapas | Pendiente |