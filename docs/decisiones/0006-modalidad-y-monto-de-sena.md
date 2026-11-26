# 0006 - Modalidad y monto de seña

- Estado: Aceptada; puntos 4 (monto del turno) y 6 reemplazados por [0007](0007-sena-minima-con-monto-elegible.md)
- Alcance: configuración de servicios y reservas v1
- Trazabilidad: RF-05, RF-11, RF-21, RN-07 y RN-08

## Contexto

La configuración anterior solo permitía exigir una seña o no exigirla. No
representaba servicios para los que el cliente puede elegir si quiere dejarla.
También faltaba fijar límites para el monto.

## Decisiones

1. Cada servicio configura una modalidad: sin seña, opcional u obligatoria.
2. Si es opcional, el cliente elige al reservar. Si no la acepta, el turno queda
   confirmado; si la acepta, queda pendiente de comprobante.
3. La seña obligatoria se aplica siempre y el turno queda pendiente hasta que
   el emprendedor valide el comprobante.
4. Sin seña, el monto configurado debe ser cero. En las otras modalidades debe
   ser mayor que cero y menor o igual al precio del servicio.
5. Si el monto validado equivale al precio histórico guardado en el turno, la
   API indica que el servicio está pagado por completo.
6. El turno guarda el monto de seña efectivamente elegido. Los cambios
   posteriores en la configuración del servicio no alteran las reservas
   existentes.
7. El pago de la v1 sigue siendo manual mediante alias y comprobante; Mercado
   Pago queda fuera de alcance.

## Consecuencias

- `Servicio.modalidad_sena` reemplaza `Servicio.exige_sena`.
- La reserva pública recibe únicamente la elección booleana del cliente para
  una seña opcional; monto y estado se determinan en el servidor.
- La migración convierte servicios anteriores sin seña a `sin_sena` y los que
  exigían seña a `obligatoria`. Si una seña obligatoria existente es cero o
  supera el precio, la migración falla y solicita corregir esa configuración
  antes de aplicarse.
- Una modalidad opcional no puede expresarse en el campo anterior; por eso la
  migración no es reversible sin perder esa decisión.
