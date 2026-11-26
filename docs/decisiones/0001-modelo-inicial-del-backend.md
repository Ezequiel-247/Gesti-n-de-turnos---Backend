# 0001 - Modelo inicial del backend

- Estado: Aceptada
- Alcance: arranque del backend y primer DER persistente
- Identificador de tarea: DER-01
- Trazabilidad: RF-03, RF-10 a RF-21, RN-01 a RN-10, RNF-03, RNF-04, RNF-06 y RNF-08

## Contexto

La documentación del DER define un negocio por instalación y una agenda individual. Antes de crear la primera migración había que cerrar decisiones que afectan a las tablas y a la identidad del usuario administrador.

## Decisiones

1. Crear el backend inicial con Django 6.1.2 y PostgreSQL mediante Psycopg 3.3.6. SQLite queda disponible como base local sin `DATABASE_URL`.
2. Crear un modelo de usuario Django personalizado desde la primera migración. El email único identifica al emprendedor al iniciar sesión; no hay alta pública. La creación inicial se hace con `createsuperuser`.
3. Relacionar cada usuario con un único negocio y permitir varias franjas de atención por día.
4. Mantener como reglas de servicio las validaciones entre franjas y descansos. El esquema sí impide rangos de hora no positivos.
5. No fijar todavía límites ni coherencia entre el monto de seña y el precio, plazos de vencimiento/cancelación, ni identidad única del cliente.
6. Guardar comprobantes con nombres generados en un directorio privado fuera del almacenamiento público, resuelto desde la configuración de cada entorno y no desde una ruta absoluta de desarrollo.
7. En producción, exigir secretos y conexión PostgreSQL configurados, `DEBUG=False` y un directorio privado escribible montado sobre un volumen persistente. Usar `dj-database-url` para conservar parámetros TLS de la URL.

## Alternativas consideradas

- Usuario/contraseña separados: se eligió email como identificador para que el acceso administrativo use el dato único previsto por el DER.
- Una franja por día: se eligió permitir varias para representar jornadas partidas sin modelarlas como descansos artificiales.
- Implementar ahora las reglas pendientes de seña: se descartó para no convertir propuestas del documento en reglas aprobadas.

## Consecuencias

- El modelo de usuario y las franjas horarias quedan fijados en la migración inicial; cambios posteriores pueden requerir migraciones de datos.
- Para crear el primer usuario administrador, primero debe existir un registro de `Negocio`.
- Las restricciones de solapamiento temporal de franjas y las validaciones de disponibilidad deben implementarse en los servicios del dominio.
