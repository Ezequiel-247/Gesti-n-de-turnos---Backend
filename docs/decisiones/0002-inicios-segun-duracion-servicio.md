# 0002 - Inicios de turno según la duración del servicio

- Estado: Reemplazada por [0008](0008-intervalo-de-inicios-configurable.md)
- Identificador de tarea: DISP-CORE-01
- Trazabilidad: RN-01, RN-02, RN-11, RF-02 y RF-15

## Contexto

La especificación no definía una granularidad independiente para generar inicios
de turnos. El modelo ya guarda la duración en cada Servicio y permite configurar
varias franjas de atención por día.

## Decisión

Para el servicio elegido, generar posibles inicios desde el comienzo de cada
franja, avanzando en incrementos iguales a la duración de ese servicio. Ofrecer
solo inicios cuyo turno completo quepa dentro de la franja. Descansos, bloqueos,
reservas activas y horarios pasados filtran esos candidatos.

## Alternativas consideradas

- Paso global fijo (por ejemplo, 15 minutos): rechazado porque puede producir
  inicios que no reflejan la duración del servicio y requiere una configuración
  adicional.
- Paso configurable por negocio: rechazado para la v1; agrega un campo y una
  decisión administrativa que el emprendedor no pidió.

## Consecuencias

- La selección de servicio determina tanto la duración como el avance de horarios.
- La misma regla se usa en consulta, creación y reprogramación.
- Una reserva no usa el reloj del sistema dentro de la lógica: recibe `ahora`,
  filtra horarios pasados y aún no aplica anticipación mínima ni horizonte, que
  continúan pendientes.
- La prueba de concurrencia que certifica RNF-06 sigue requiriendo PostgreSQL real.
