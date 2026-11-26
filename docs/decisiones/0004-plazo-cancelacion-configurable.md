# 0004 - Plazo de cancelación configurable por negocio

- Estado: Aceptada
- Trazabilidad: RN-06, CU-04

## Contexto

La especificación proponía un plazo fijo de 24 horas, pero el negocio puede
requerir una política distinta. El usuario aprobó que cada emprendedor configure
el plazo y que pueda elegir un valor propio.

## Decisión

El panel ofrece 12, 24, 48 y 72 horas, además de aceptar un entero positivo
personalizado. El valor queda sin configurar al crear el negocio; en ese estado
la cancelación pública no está habilitada. Una vez configurado, el cliente puede
cancelar con su código único hasta el límite (inclusive). Fuera del plazo, la API
no cambia el turno y devuelve el contacto del negocio.

## Consecuencias

- El plazo se guarda en `Negocio.plazo_cancelacion_horas`.
- La misma política se valida en el servicio de dominio, no solo en la vista.
- La regla aplica a turnos Pendientes y Confirmados; los atendidos y cancelados
  no se pueden volver a cancelar.
