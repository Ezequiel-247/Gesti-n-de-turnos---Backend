# 0003 - Exponer el backend mediante API JSON

- Estado: Aceptada
- Trazabilidad: decisión del producto; conserva las reglas funcionales existentes

## Contexto

La interfaz visual se desarrollará después del backend. Las vistas HTML
provisionales no forman parte del entregable del backend y acoplaban la capa HTTP
a plantillas y redirecciones.

## Decisión

Las operaciones disponibles se exponen como endpoints JSON bajo `/api/`. El
panel mantiene autenticación por sesión de Django y protección CSRF; el cliente
obtiene la cookie CSRF mediante `GET /api/panel/csrf/` y envía el token en
`X-CSRFToken` para operaciones de escritura.

Las respuestas de error usan `{"error": {"code": "...", "message": "..."}}`;
los errores de validación pueden incluir `fields`. Las lecturas y escrituras del
panel se limitan al negocio asociado a la sesión. Las rutas públicas no exponen
datos de contacto del cliente ni el código de cancelación salvo en la respuesta
inicial de creación de la reserva.

## Consecuencias

- El frontend futuro consume el contrato HTTP y no requiere cambios de dominio.
- Las plantillas provisionales se retiraron.
- La cancelación pública usa un plazo configurable por negocio y permanece
  deshabilitada hasta que el emprendedor lo establezca.
- Los comprobantes y notificaciones permanecen bloqueados por decisiones de
  formatos, retención y configuración externa documentadas en las reglas de negocio.
- Las pruebas cubren respuestas JSON, sesión, CSRF, aislamiento y escrituras.
