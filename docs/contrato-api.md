# Contrato entre el frontend y el backend

Este documento describe el contrato HTTP que debe respetar cualquier interfaz
web o móvil de reservas. La implementación del backend es la fuente de verdad:
el frontend presenta datos, recoge elecciones y muestra las respuestas; no
recalcula ni sustituye reglas de negocio.

## 1. Reglas generales

- Todas las rutas parten de la raíz del mismo sitio y usan el prefijo `/api/`.
- Enviar JSON con `Content-Type: application/json` y cuerpos como objetos JSON.
  Los cuerpos JSON inválidos, arrays o valores que no sean objetos se rechazan.
- Las fechas se envían como `YYYY-MM-DD`; las horas, como `HH:MM`, en la zona
  local del negocio `America/Argentina/Buenos_Aires`.
- Los importes se reciben en JSON como cadenas decimales (por ejemplo,
  `"2500.00"`). No convertir importes a `float` para operaciones monetarias.
- Los identificadores internos de servicios, turnos y configuración se usan
  únicamente dentro de la interfaz del panel. Para acceder a un turno público
  se usa su código no secuencial.
- Las respuestas de error JSON tienen esta forma:

  ```json
  {
    "error": {
      "code": "validation_error",
      "message": "Los datos enviados no son válidos.",
      "fields": {}
    }
  }
  ```

  `fields` puede omitirse. La interfaz debe mostrar errores por campo cuando
  estén disponibles y no asumir que todo error trae `fields`.
- Los errores de dominio más frecuentes son `validation_error` (400),
  `invalid_json` (400), `invalid_query` (400), `date_out_of_range` (400),
  `authentication_required` (401), `invalid_credentials` (401),
  `not_found` (404), `time_unavailable` o `conflict` (409),
  `service_inactive` (409), `professional_unavailable` (409),
  `client_overlap` (409),
  `rate_limited` (429) y `csrf_failed` (403).
  Una respuesta 429 puede incluir el encabezado `Retry-After`, en segundos.
- No reenviar automáticamente una escritura que tuvo un resultado de red
  incierto: la API no implementa claves de idempotencia. Informar el problema
  y volver a consultar el recurso antes de permitir otro envío.

## 2. Sesión del panel, cookies y CSRF

El panel autentica mediante sesión Django y cookie; no usa tokens Bearer.
Todas las escrituras (`POST`, `PATCH`, `DELETE`), incluidas las públicas,
requieren un token CSRF.

1. Antes de una escritura, hacer `GET /api/panel/csrf/`.
2. Conservar las cookies de la respuesta.
3. Enviar el valor de la cookie `csrftoken` en el encabezado `X-CSRFToken`.
4. Enviar y aceptar cookies de sesión en las solicitudes. Si frontend y API
   quedan en orígenes distintos, el despliegue debe habilitar cookies
   credentialed y CORS/CSRF confiables; no asumir que esto ya está configurado.

Rutas de sesión:

| Método | Ruta | Contrato |
|---|---|---|
| `GET` | `/api/panel/csrf/` | Configura la cookie CSRF. Devuelve `{"detail":"Cookie CSRF configurada."}`. |
| `GET` | `/api/panel/sesion/` | Devuelve `{"usuario":{"id":1,"email":"...","nombre":"..."}}`; sin sesión: 401. |
| `POST` | `/api/panel/sesion/` | JSON `{"email":"...","password":"..."}`. Inicia sesión. Credenciales incorrectas: 401. |
| `DELETE` | `/api/panel/sesion/` | Cierra sesión; devuelve `{"detail":"Sesión cerrada."}`. |

Todas las demás rutas `/api/panel/` requieren sesión. La sesión debe seguir
incluyéndose en solicitudes autenticadas.

## 3. Flujo público de reservas

### Servicios disponibles

`GET /api/publico/servicios/`

Devuelve el negocio y sus servicios activos:

```json
{
  "negocio": {
    "nombre": "Estudio",
    "rubro": "Peluquería",
    "telefono": "+549...",
    "direccion": "",
    "email": "",
    "alias": "alias.del.negocio",
    "plazo_cancelacion_horas": 24,
    "intervalo_inicios_minutos": 30
  },
  "servicios": [
    {
      "id": 1,
      "nombre": "Coloración",
      "duracion_minutos": 90,
      "precio": "12000.00",
      "modalidad_sena": "opcional",
      "modalidad_sena_label": "Seña opcional",
      "monto_sena": "3000.00",
      "activo": true
    }
  ],
  "profesionales": [
    {"id": 3, "nombre": "Lucía", "servicios": [1]}
  ]
}
```

Si no hay negocio configurado, `negocio` es `null`; si no hay servicios
activos, `servicios` es `[]`.

`profesionales` lista los profesionales activos, ordenados por nombre, con los
ids de los servicios que atienden (ADR 0009). Si el negocio tiene un solo
profesional activo (agenda única), ese profesional atiende todos los
servicios activos y su lista los incluye a todos: el frontend puede omitir la
elección. Con dos o más, el cliente debe elegir un profesional que tenga el
servicio en su lista.

La modalidad es una de:

- `sin_sena`: no mostrar elección de seña; monto configurado cero.
- `opcional`: mostrar la elección al cliente; si acepta, solicitar un importe.
- `obligatoria`: solicitar un importe de seña.

En servicios con seña, `monto_sena` es el mínimo configurado por el negocio.
El importe que el cliente acuerda para ese turno debe ser igual o mayor a ese
mínimo y no superar el precio total.

### Calendario y horarios

| Método y ruta | Respuesta / uso |
|---|---|
| `GET /api/publico/disponibilidad/dias/?servicio_id=1&profesional_id=3` | `{"servicio_id":1,"profesional_id":3,"dias":[{"fecha":"YYYY-MM-DD","completo":false}]}`. Lista el horizonte que entrega el backend (hoy hasta 20 días inclusive). Ambos parámetros son opcionales: sin `servicio_id` se usa el servicio activo más corto; sin `profesional_id` un día es `completo` solo si ningún profesional del servicio tiene lugar (RN-24). Sin negocio o sin servicios activos, devuelve `{"servicio_id":null,"profesional_id":null,"dias":[]}`. Un parámetro no entero responde `400 invalid_query`; un profesional que no atiende el servicio, `409 professional_unavailable`. |
| `GET /api/publico/disponibilidad/?servicio_id=1&fecha=YYYY-MM-DD&profesional_id=3` | Devuelve `{"servicio_id":1,"fecha":"YYYY-MM-DD","horarios":["09:00","09:30"]}` para el servicio y el profesional elegidos. `profesional_id` puede omitirse solo con agenda única; con varios profesionales, omitirlo responde 400. En una consulta inválida responde 400; servicio inexistente, 404; servicio inactivo, 409; profesional no disponible, `409 professional_unavailable`; fecha fuera del horizonte, 400. |

`completo` corresponde al criterio del backend, no a una disponibilidad
universal para todos los servicios. Consultar siempre los horarios para el
servicio seleccionado. Los inicios se ofrecen cada
`negocio.intervalo_inicios_minutos` minutos (30 por defecto); la duración completa del servicio debe caber dentro de la franja y no superponerse
con descansos ni turnos existentes. Un día completo o una lista vacía no debe
convertirse en horarios inventados por el frontend.

### Crear una reserva pública

`POST /api/publico/reservas/`

JSON requerido:

```json
{
  "servicio": "1",
  "fecha": "YYYY-MM-DD",
  "hora_inicio": "09:00",
  "nombre": "Ana",
  "apellido": "Pérez",
  "telefono": "1122334455",
  "email": "ana@example.com",
  "profesional": 3,
  "reservado_por": "",
  "abonar_sena": true,
  "monto_sena": "4500.00"
}
```

`profesional` es el id del profesional elegido (RN-20). Puede omitirse solo con
agenda única; con varios profesionales activos, omitirlo responde
`400 validation_error`. Un profesional inexistente, inactivo, de otro negocio o
que no realiza el servicio responde `409 professional_unavailable`.

`nombre` y `apellido` son de la persona que se atiende; `telefono` y `email`,
del contacto ([ADR 0010](decisiones/0010-una-persona-un-turno-a-la-vez.md)).
El formulario ofrece dos opciones fijas:

- **Para mí:** `reservado_por` vacío u omitido.
- **Para otra persona:** nombre y apellido de quien se atiende, y en
  `reservado_por` el nombre de quien reserva (máximo 200 caracteres), dueño
  del teléfono y el email.

Si la misma persona (mismo nombre completo, sin distinguir mayúsculas, acentos
ni espacios, y mismo teléfono o email) ya tiene un turno pendiente o
confirmado que se superpone, con cualquier profesional, la reserva responde
`409 client_overlap`.

`monto_sena` es opcional para mantener compatibilidad con clientes anteriores;
si se omite cuando la seña aplica, el backend usa el mínimo configurado.
El cliente puede enviar un valor superior al mínimo, pero nunca superior al
precio del servicio. `abonar_sena` se interpreta como `false` si se omite y
solo expresa la decisión del cliente sobre una seña opcional:

- `sin_sena`: enviar `false` u omitirlo; enviar `true` se rechaza.
- `opcional`: `true` aplica `monto_sena` o, si se omite, el mínimo configurado
  y crea el turno Pendiente; `false` u omisión crea el turno Confirmado sin
  seña. No enviar `monto_sena` si no se elige señar.
- `obligatoria`: el backend exige una seña aunque `abonar_sena` se omita o sea
  `false`. El turno queda Pendiente; si `monto_sena` se omite, aplica el mínimo.
- Cuando `monto_sena` equivale al precio total, la seña cubre el servicio. El
  servicio solo se informa pagado después de que el negocio valida el pago.
- Si el comprobante no coincide con el importe declarado, el negocio lo
  rechaza y el cliente puede adjuntar otro. Las devoluciones por cancelación
  se acuerdan fuera del sistema.

El backend rechaza montos menores al mínimo, superiores al precio o importes
enviados cuando no se eligió una seña opcional. Para entradas inválidas,
devuelve `400 validation_error` con el campo `monto_sena`.

El servidor vuelve a validar servicio, horario, anticipación, horizonte,
conflictos y monto. La disponibilidad que vio el cliente no garantiza que el
horario siga libre al enviar la reserva.

En éxito devuelve HTTP 201:

```json
{
  "turno": {
    "id": 1,
    "fecha": "YYYY-MM-DD",
    "hora_inicio": "09:00",
    "hora_fin": "10:30",
    "estado": "pendiente",
    "servicio": {"id": 1, "nombre": "Coloración"},
    "profesional": {"id": 3, "nombre": "Lucía"},
    "precio_cobrado": "12000.00",
    "monto_sena": "3000.00",
    "sena_recibida": false,
    "servicio_pagado": false,
    "saldo_pendiente": "12000.00",
    "comprobante_adjunto": false,
    "estado_comprobante": ""
  },
  "codigo_cancelacion": "codigo-no-secuencial",
  "calendario_url": "https://...",
  "whatsapp_url": "https://wa.me/..."
}
```

El `codigo_cancelacion` se entrega al crear la reserva: conservarlo de forma
segura y usarlo solo en las rutas públicas de ese turno. `whatsapp_url` puede
ser `null` si el negocio no tiene un teléfono internacional válido. El correo
puede fallar sin deshacer la reserva.

Cuando el turno queda `pendiente` por una seña, el cliente adjunta el
comprobante después de crear la reserva, usando el código recibido. La API
permite reemplazar un archivo anterior mientras el turno siga pendiente; el
negocio es quien valida el pago.

## 4. Acceso público al turno y comprobante

| Método y ruta | Contrato |
|---|---|
| `GET /api/publico/turnos/{codigo}/` | Devuelve `{"turno":{...}}` con los datos no sensibles del turno. No incluye datos del cliente ni el código de cancelación. |
| `GET /api/publico/turnos/{codigo}/calendario/` | Descarga un archivo `.ics` (`text/calendar`). |
| `POST /api/publico/turnos/{codigo}/comprobante/` | `multipart/form-data` con el campo `comprobante`. Acepta PDF/JPG/JPEG/PNG de hasta 10 MiB, con firma de archivo válida. Devuelve el turno y estado de comprobante `recibido`; no confirma el pago. |
| `POST /api/publico/turnos/{codigo}/cancelacion/` | JSON objeto, normalmente `{}`. Si el plazo configurado permite cancelar, devuelve `{"detail":"El turno fue cancelado.","turno":{...}}`. Fuera del plazo o sin plazo configurado: 409 con `contacto` del negocio. |

El comprobante queda Pendiente de revisión; solo el emprendedor puede validarlo
o rechazarlo. Si se rechaza, el cliente puede adjuntar un reemplazo. La
validación del archivo no implica que el pago se haya recibido.

Las rutas de acceso por código son privadas aunque no requieran sesión: no
registrar esos códigos en analítica, URLs de terceros, logs del frontend ni
mensajes públicos. Las respuestas públicas sensibles usan `no-store`.

## 5. Contratos del panel

Todos los ejemplos de escritura son cuerpos JSON y requieren sesión y CSRF.
Las respuestas de una eliminación exitosa son HTTP 204 sin cuerpo.

### Negocio

| Método y ruta | Contrato |
|---|---|
| `GET /api/panel/negocio/` | Devuelve `{"negocio":{...},"opciones_plazo_cancelacion_horas":[12,24,48,72],"permite_plazo_personalizado":true,"opciones_intervalo_inicios_minutos":[15,20,30,45,60]}`. |
| `PATCH /api/panel/negocio/` | Actualiza campos enviados entre `nombre`, `rubro`, `telefono`, `direccion`, `email`, `alias`, `plazo_cancelacion_horas`, `intervalo_inicios_minutos`. El intervalo debe ser un entero entre 5 y 240. El teléfono nuevo debe ser internacional (`+` y 8–15 dígitos); plazo `null` deshabilita la cancelación pública y un valor configurado debe ser positivo. Devuelve la misma estructura que GET. |

### Servicios

| Método y ruta | Contrato |
|---|---|
| `GET /api/panel/servicios/` | `{"servicios":[servicio,...]}`; incluye activos e inactivos. |
| `POST /api/panel/servicios/` | Campos: `nombre`, `duracion_servicio`, `precio`, `modalidad_sena`, `monto_sena`, `esta_activo`. Devuelve `{"servicio":...}` con HTTP 201. |
| `PATCH /api/panel/servicios/{id}/` | Actualiza los campos enviados; devuelve `{"servicio":...}`. |
| `DELETE /api/panel/servicios/{id}/` | Borra si no tiene turnos históricos; si los tiene, responde conflicto. Para dejar de ofrecerlo, usar `PATCH {"esta_activo":false}`. |

La respuesta del servicio usa `duracion_minutos`, `activo`,
`modalidad_sena_label`, además de los campos de configuración públicos. Las
modalidades permitidas son `sin_sena`, `opcional` y `obligatoria`; el backend
rechaza combinaciones de monto inválidas.

### Profesionales (ADR 0009)

| Método y ruta | Contrato |
|---|---|
| `GET /api/panel/profesionales/` | `{"profesionales":[{"id":1,"nombre":"Lucía","activo":true,"servicios":[1,2]}]}`, ordenados por nombre; incluye activos e inactivos. `servicios` son ids de servicios del negocio. |
| `POST /api/panel/profesionales/` | `{"nombre":"Lucía","esta_activo":true,"servicios":[1,2]}`; `esta_activo` es `true` si se omite y `servicios`, `[]`. Devuelve `{"profesional":...}` con HTTP 201. |
| `PATCH /api/panel/profesionales/{id}/` | Actualiza los campos enviados; `servicios` reemplaza la lista completa. Devuelve `{"profesional":...}`. |
| `DELETE /api/panel/profesionales/{id}/` | Elimina el profesional (HTTP 204). Si tiene turnos responde `409 conflict`: para dejar de ofrecerlo, usar `PATCH {"esta_activo":false}`. |

El nombre es obligatorio (máximo 120 caracteres) y único dentro del negocio.
Un id de servicio de otro negocio o inexistente responde `400 validation_error`
en `fields.servicios`. Un profesional inactivo no recibe reservas nuevas y
conserva sus turnos.

### Horarios, descansos y días bloqueados

| Método y ruta | Contrato |
|---|---|
| `GET /api/panel/horarios/` | `{"horarios":[{"id":1,"profesional_id":3,"dia_semana":1,"hora_inicio":"09:00","hora_fin":"17:00","descansos":[{"id":2,"hora_inicio":"13:00","hora_fin":"14:00"}]}]}`. Día ISO: lunes `1` a domingo `7`. `?profesional={id}` filtra por profesional. |
| `POST /api/panel/horarios/` | `{"profesional":3,"dia_semana":1,"hora_inicio":"09:00","hora_fin":"17:00"}`; respuesta `{"horario":...}` con HTTP 201. `profesional` puede omitirse si el negocio tiene un solo profesional; con varios, omitirlo responde 400. |
| `PATCH /api/panel/horarios/{id}/` | Actualización parcial con los mismos campos; devuelve `{"horario":...}`. |
| `DELETE /api/panel/horarios/{id}/` | Elimina la franja. |
| `POST /api/panel/horarios/{id}/descansos/` | `{"hora_inicio":"13:00","hora_fin":"14:00"}`; devuelve `{"descanso":{"id":1,"horario_id":1,"hora_inicio":"13:00","hora_fin":"14:00"}}` con HTTP 201. |
| `PATCH /api/panel/descansos/{id}/` | Actualización parcial de `hora_inicio` y/o `hora_fin`; devuelve `{"descanso":...}`. |
| `DELETE /api/panel/descansos/{id}/` | Elimina el descanso. |
| `GET /api/panel/dias-bloqueados/` | `{"dias_bloqueados":[{"id":1,"profesional_id":null,"fecha":"YYYY-MM-DD","motivo":""}]}`. `profesional_id` null = bloqueo de todo el local. |
| `POST /api/panel/dias-bloqueados/` | `{"fecha":"YYYY-MM-DD","motivo":"...","profesional":3}`; `profesional` es opcional (sin él bloquea todo el local). Devuelve el día y `turnos_existentes` con HTTP 201; 400 si la fecha ya está bloqueada para el local o ese profesional. |
| `PATCH /api/panel/dias-bloqueados/{id}/` | Actualiza los campos enviados; devuelve el día y `turnos_existentes`. |
| `DELETE /api/panel/dias-bloqueados/{id}/` | Quita el bloqueo; no modifica ni cancela turnos. |

Horarios y descansos deben tener fin posterior al inicio; descansos deben quedar
dentro de su franja y no solaparse. Un profesional puede tener varias franjas
en el mismo día si no se superponen; profesionales distintos sí pueden
superponerse (RN-21). Un bloqueo del local quita los horarios de todos; el de
un profesional, solo los suyos. Al bloquear una fecha con turnos, mostrar el
conteo que responde el backend (los del profesional si el bloqueo es suyo); no
asumir que el bloqueo los cancela.

### Agenda, turnos y comprobantes del panel

| Método y ruta | Contrato |
|---|---|
| `GET /api/panel/agenda/?fecha=YYYY-MM-DD&profesional=3` | `{"fecha":"YYYY-MM-DD","turnos":[turno,...]}` para agenda diaria. Si se omite la fecha, el backend usa la fecha local actual. `profesional` es opcional y filtra la agenda (RF-28); un valor no entero responde `400 invalid_query`. |
| `GET /api/panel/turnos/?fecha=YYYY-MM-DD&estado=...&profesional=3` | Lista turnos para una fecha; `estado` y `profesional` son opcionales. Estados: `pendiente`, `confirmado`, `atendido`, `cancelado`. |
| `GET /api/panel/turnos/?desde=YYYY-MM-DD&hasta=YYYY-MM-DD&estado=...` | Lista turnos para un rango inclusivo; ambos límites son obligatorios si no se envía `fecha`. |
| `POST /api/panel/turnos/` | Crea una reserva manual. Campos requeridos: `servicio`, `fecha`, `hora_inicio`, `nombre`, `apellido`, `telefono`; `email`, `reservado_por`, `abonar_sena` y `monto_sena` son opcionales. También aplica `409 client_overlap`. `profesional` sigue la misma regla que en la reserva pública (un profesional no disponible responde `409 conflict`). `monto_sena` es el importe acordado; si la seña aplica y se omite, se usa el mínimo del servicio. Se aplican las mismas modalidades y límites de monto que en reserva pública. |
| `GET /api/panel/turnos/{id}/` | Devuelve `{"turno":...}` e incluye datos del cliente. |
| `GET /api/panel/turnos/{id}/disponibilidad/?fecha=YYYY-MM-DD&profesional=3` | Devuelve `{"turno_id":1,"fecha":"YYYY-MM-DD","horarios":["09:00"]}` usando el servicio del turno y excluyendo el propio turno del cálculo. Sin `profesional`, usa la agenda del profesional del turno; con él, la del profesional indicado (para reprogramar a otro). Requiere sesión del panel, no usa el horizonte ni los límites de frecuencia de la disponibilidad pública y solo admite turnos pendientes o confirmados. |
| `POST /api/panel/turnos/{id}/` | Ejecuta una acción: `{"accion":"cancelar"}`, `{"accion":"validar_sena"}`, `{"accion":"rechazar_comprobante"}`, `{"accion":"marcar_atendido"}`, `{"accion":"reenviar_confirmacion"}` o `{"accion":"reprogramar","fecha":"YYYY-MM-DD","hora_inicio":"HH:MM","profesional":3}` (`profesional` opcional: sin él conserva el del turno; con él, debe estar activo y realizar el servicio, RN-25). Devuelve el turno actualizado; para reenvío incluye `correo_enviado`. |
| `GET /api/panel/turnos/{id}/comprobante/` | Descarga el archivo privado del negocio autenticado. Puede responder 404 si no existe o no está disponible. |

El objeto `turno` contiene `id`, `fecha`, `hora_inicio`, `hora_fin`, `estado`,
`servicio`, `profesional` (`{"id","nombre"}`), `precio_cobrado`, `monto_sena`, `sena_recibida`,
`servicio_pagado`, `comprobante_adjunto`, `estado_comprobante` y, en el panel,
`notificado` y `cliente` (`id`, `nombre`, `apellido`, `telefono`, `email`,
`reservado_por`). Si `reservado_por` tiene valor, mostrar el contacto como de
esa persona ("Contacto: Ana Pérez (reservó)"). `servicio_pagado` es verdadero solo cuando se validó
la seña y esta equivale al precio histórico guardado en el turno.
`saldo_pendiente` (cadena decimal) es `precio_cobrado` menos la seña validada
para turnos `pendiente` o `confirmado`, y `"0.00"` para `atendido` y
`cancelado`. Mostrarlo tal cual; no recalcularlo en el frontend.

Acciones de estado y comprobante son decisiones del emprendedor; no simularlas
localmente. Un turno Atendido es terminal. Un turno Cancelado no se reactiva ni
se reprograma: crear otro turno. La reprogramación vuelve a validar el horario.
La reserva manual puede usar horarios futuros sin los límites públicos de
anticipación y horizonte, pero siempre dentro de la atención y sin conflictos.

### Reportes y exportación

| Método y ruta | Contrato |
|---|---|
| `GET /api/panel/reportes/diario/?fecha=YYYY-MM-DD` | Devuelve `{"reporte":{"fecha":"...","cantidad_turnos":0,"atendidos":0,"cancelados":0,"senas_cobradas":"0.00","total_dia":"0.00"}}`. Si se omite `fecha`, usa la fecha local actual. |
| `GET /api/panel/exportaciones/turnos/?desde=YYYY-MM-DD&hasta=YYYY-MM-DD` | Descarga `.xlsx` con Fecha, Hora, Cliente, "Reservado por" (RN-28), Servicio, "Profesional" (RN-26), Precio, Estado, Seña recibida y Monto de seña. Sin teléfono ni email del cliente (X-02). Al final, separada por una fila en blanco, "Total atendido": fórmula que suma el precio de los turnos Atendidos, como `total_dia` del reporte. `hasta` debe ser igual o posterior a `desde`. Si no hay turnos responde 404 `no_turnos`. No esperar JSON en éxito. |

## 6. Errores y estados que debe mostrar la interfaz

- `400 validation_error`: corregir formulario; `error.fields` puede relacionar
  nombres de campo con errores.
- `400 date_out_of_range` / `invalid_query`: solicitar fecha o parámetros
  válidos.
- `401 authentication_required`: iniciar sesión; `invalid_credentials`:
  informar credenciales inválidas sin indicar cuál falló.
- `403 csrf_failed`: renovar cookie CSRF y repetir solo después de confirmar
  que no se ejecutó la acción.
- `404 not_found`: el recurso/código no está disponible. No intentar adivinar
  códigos públicos.
- `409 time_unavailable`: actualizar disponibilidad y pedir elegir otro
  horario. Para cancelación fuera de plazo, mostrar `contacto` si viene en la
  respuesta.
- `409 conflict` / `service_inactive`: presentar el mensaje y actualizar los
  datos del recurso.
- `409 professional_unavailable`: el profesional elegido ya no atiende ese
  servicio o se desactivó; volver a pedir los servicios públicos y elegir
  otro.
- `409 client_overlap`: mostrar "Ya tenés un turno a esa hora. Si es para
  otra persona, elegí 'Para otra persona' y poné su nombre."
- `413 file_too_large` / `400 validation_error`: pedir un comprobante permitido
  y dentro del tamaño. El archivo debe ser PDF/JPG/JPEG/PNG.
- `429 rate_limited`: respetar `Retry-After`; no reintentar en bucle.

## 7. Lo que el frontend no debe hacer

- No fabricar disponibilidad ni declarar una reserva confirmada sin respuesta
  satisfactoria del backend.
- No decidir la modalidad, precio ni mínimo configurado del servicio. Para
  crear un turno, enviar `monto_sena` solo como importe elegido por el cliente
  o el operador; el backend vuelve a validarlo contra mínimo y precio.
- No enviar precio calculado, `hora_fin`, estado o `sena_recibida` para que el
  backend los acepte como autoridad.
- No permitir saltar una seña obligatoria ni mostrar elección para un servicio
  sin seña.
- No considerar que subir un comprobante significa que el pago fue validado.
- No exponer datos del cliente en vistas públicas ni guardar el código de
  cancelación en almacenamiento analítico.
- No borrar ni cambiar datos del negocio/servicio en estado local como si el
  servidor los hubiera persistido si una escritura falla.

## 8. Fuera del contrato implementado

- No hay paginación ni claves de idempotencia para reservas.
- El backend no sirve la aplicación frontend ni define estilos, textos finales,
  moneda visual o navegación.
- La infraestructura de producción debe configurar HTTPS, dominio, CORS/CSRF
  si corresponde, límite de cuerpo en el proxy, SMTP, PostgreSQL y
  almacenamiento privado persistente. El frontend no puede sustituir esas
  configuraciones.

Si el backend cambia una ruta, campo o comportamiento, actualizar este
documento junto con la API y sus pruebas. Si este documento y la respuesta real
del backend difieren, prevalece la implementación documentada por pruebas y se
debe corregir el contrato antes de integrar.
