# 0005 - Reservas manuales sin límites de anticipación públicos

- Estado: Aceptada
- Trazabilidad: RN-05, RN-10

## Contexto

La anticipación mínima de dos horas y el horizonte de veinte días se diseñaron
para las reservas públicas. Aplicarlos también al panel impedía registrar
reservas solicitadas por teléfono o en persona con poca anticipación, y
reprogramar turnos próximos.

## Decisión

Las reservas y reprogramaciones realizadas desde el panel no aplican la
anticipación mínima ni el horizonte público. El panel solo permite horarios
futuros que estén dentro de la atención configurada, fuera de descansos y días
bloqueados, y que no se superpongan con otros turnos. No se habilitan reservas
fuera del horario de atención.

Las reservas públicas conservan la anticipación mínima de dos horas y el
horizonte de veinte días.

## Consecuencias

- El origen de la operación se indica explícitamente al validar disponibilidad.
- La lógica común de franjas, descansos, bloqueos y conflictos se mantiene entre
  el panel y el flujo público.
- Las pruebas cubren ambos comportamientos y la API del panel.
