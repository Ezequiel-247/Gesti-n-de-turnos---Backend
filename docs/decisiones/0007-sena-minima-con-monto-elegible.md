# 0007 - Seña mínima con monto elegible por el cliente

- Estado: Aceptada
- Alcance: reservas públicas y manuales, panel y reportes v1
- Reemplaza: punto 4 (en lo que refiere al monto del turno) y punto 6 de
  [0006](0006-modalidad-y-monto-de-sena.md), y la parte de D-03 de
  `instrucciones_backend.md` que impedía recibir un monto del cliente
- Trazabilidad: RF-05, RF-21, RF-23, RN-07, CU-02, CU-07

## Contexto

El ADR 0006 fijaba que el monto de la seña lo determinaba siempre el servidor
a partir del servicio. En la práctica, el emprendedor (por ejemplo, un
peluquero) quiere fijar una seña **base** para asegurar el turno y permitir que
el cliente adelante más dinero, incluso el precio completo. El código ya
implementaba ese comportamiento sin una decisión registrada.

## Decisiones

1. `Servicio.monto_sena` es la **seña mínima** configurada por el emprendedor.
   Sigue valiendo `0 < mínimo <= precio` para las modalidades opcional y
   obligatoria, y cero para `sin_sena`.
2. Al reservar con seña (obligatoria, u opcional aceptada), el cliente o el
   operador del panel puede indicar el importe. El servidor lo valida:
   `mínimo <= monto <= precio del servicio`. Si se omite, aplica el mínimo.
   El servidor no confía en el monto: lo valida; tampoco acepta precio,
   estado ni `hora_fin` del cliente.
3. Si el comprobante no coincide con el importe declarado, el emprendedor lo
   **rechaza manualmente** con el flujo existente; el turno sigue Pendiente y el
   cliente puede adjuntar otro. El sistema no edita el monto al validar.
4. Las **devoluciones** por cancelación se resuelven entre el negocio y el
   cliente, fuera del sistema. La v1 no integra bancos ni Mercado Pago, no
   registra reintegros y cancelar no modifica `monto_sena`.
5. La API informa `saldo_pendiente` en cada turno, calculado sin migración:
   - Pendiente o Confirmado: `precio_cobrado - monto_sena` si la seña fue
     validada; `precio_cobrado` si todavía no lo fue.
   - Atendido: `0.00` (el reporte diario lo considera cobrado).
   - Cancelado: `0.00` (no se cobra).
6. La seña es **parte del precio**, no un ingreso adicional. En el reporte
   diario, `senas_cobradas` informa las señas validadas y `total_dia` suma los
   `precio_cobrado` de los turnos Atendidos; no se suman entre sí.

## Alternativas consideradas

- Monto fijo determinado por el servidor (ADR 0006): rechazado porque impide
  pagar por adelantado más que la seña base.
- Permitir que el emprendedor corrija el monto al validar: descartado para la
  v1; rechazar y pedir un nuevo comprobante alcanza para la demo.
- Persistir el saldo como columna: descartado; se deriva de datos existentes y
  una columna podría quedar desincronizada.

## Consecuencias

- El contrato API documenta `monto_sena` como importe opcional en la reserva y
  agrega `saldo_pendiente` al objeto `turno`.
- Una seña igual al precio marca `servicio_pagado` al validarse y deja saldo
  cero.
- Las devoluciones quedan fuera del alcance; si en el futuro se integra un
  medio de pago, requerirán una decisión nueva.
