# 0008 - Intervalo entre inicios de turno configurable por negocio

- Estado: Aceptada
- Reemplaza: [0002](0002-inicios-segun-duracion-servicio.md)
- Trazabilidad: RN-11, RN-04, RF-02, RF-15, RNF-05

## Contexto

El ADR 0002 hacía avanzar los inicios según la duración del servicio. En la
práctica eso dejaba huecos: con un servicio de 90 minutos solo se ofrecían
9:00, 10:30, 12:00, y un turno corto cancelado no se podía aprovechar. Para
poder ver y ocupar la jornada completa, el código pasó a ofrecer un inicio cada
30 minutos (lo que tarda aproximadamente un corte), pero sin una decisión
registrada. Un valor fijo, además, no sirve para otros rubros (por ejemplo,
turnos de 20 o 45 minutos).

## Decisión

1. Cada negocio configura `intervalo_inicios_minutos`: cada cuántos minutos se
   ofrece un inicio de turno, contando desde el comienzo de cada franja.
2. El valor por defecto es 30. El panel sugiere 15, 20, 30, 45 y 60 y acepta un
   entero entre 5 y 240; la base de datos impone el mismo rango.
3. La duración del servicio sigue determinando cuánto ocupa el turno (RN-01):
   un inicio solo se ofrece si el turno completo cabe en la franja y no se
   superpone con descansos ni con turnos que ocupan agenda.
4. La misma regla aplica a la consulta pública, la reserva, la reserva manual,
   la reprogramación y el cálculo de días completos.
5. La grilla visual de la agenda del panel es una decisión de interfaz,
   independiente de este valor.

## Alternativas consideradas

- Inicios según la duración del servicio (ADR 0002): rechazada por los huecos
  que genera.
- Paso fijo de 30 minutos: rechazada porque no se adapta a otros rubros sin
  cambiar código (RNF-05).

## Consecuencias

- Migración `0007_negocio_intervalo_inicios`: los negocios existentes quedan
  con 30 minutos, que coincide con el comportamiento previo.
- Con un intervalo menor que la duración de los servicios, puede quedar tiempo
  libre entre turnos que no alcanza para un servicio completo; es el costo de
  ofrecer más opciones de horario.
- Cambiar el intervalo no modifica turnos existentes.
