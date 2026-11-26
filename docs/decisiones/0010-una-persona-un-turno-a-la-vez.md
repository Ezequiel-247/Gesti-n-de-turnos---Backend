# 0010 - Una persona, un turno a la vez; reservas para otra persona

- Estado: Aceptada; backend implementado, frontend pendiente (etapa 4 del ADR 0009)
- Alcance: reserva pública y manual, panel y exportación
- Trazabilidad: RN-09, RN-10, RN-22, RN-27, RN-28, RF-01, RF-22

## Contexto

Con una sola agenda por negocio, una persona no podía tener dos turnos a la
misma hora. Con varios profesionales (ADR 0009) el sistema aceptaba que la
misma persona reservara corte con Lucía y coloración con Martín a las 10:00,
lo que no tiene sentido: no puede estar en dos sillas a la vez.

A la vez, es habitual que alguien reserve para su hijo o su pareja usando su
propio teléfono y email. Eso debe seguir permitido, y el emprendedor tiene que
saber que el teléfono guardado no es de la persona que se atiende.

El sistema no tiene cuentas de cliente: cada reserva guarda sus propios datos
de `Cliente`.

## Decisiones

1. **Quién se atiende y quién es el contacto.** `nombre` y `apellido` son de
   la persona que se atiende; `telefono` y `email` son el contacto de quien
   reserva.
2. **Reservar para otra persona.** `Cliente.reservado_por` (opcional, hasta
   200 caracteres) guarda el nombre de quien reservó. Vacío: el contacto es de
   quien se atiende. Con valor: el contacto es de quien reservó. El panel y el
   Excel lo muestran.
3. **Misma persona.** Dos clientes de turno son la misma persona si comparten
   contacto (teléfono equivalente o email igual) y el mismo nombre completo,
   sin distinguir mayúsculas, acentos ni espacios. Dos teléfonos son
   equivalentes si sus dígitos coinciden o uno termina al otro con al menos 8
   dígitos (`+54 9 11 2233-4455` y `1122334455`).
4. **Regla (RN-27).** Una reserva se rechaza si la misma persona ya tiene un
   turno Pendiente o Confirmado del mismo negocio que se superpone, con
   cualquier profesional. Los pendientes vencidos (RN-08) y los cancelados no
   cuentan.
5. **Error.** `409 client_overlap`, en la API pública y en el panel, con el
   mensaje "Ya tenés un turno a esa hora. Si es para otra persona, poné su
   nombre."
6. **Alcance.** Se valida al crear turnos (reserva pública y manual), dentro
   del bloqueo del negocio (RN-23), así que dos reservas simultáneas de la
   misma persona tampoco se cuelan. La reprogramación desde el panel no la
   valida: es una decisión explícita del emprendedor.
7. **Frontend.** El formulario ofrece "Para mí" / "Para otra persona" (dos
   opciones fijas del frontend). En "Para otra persona" pide nombre y apellido
   de quien se atiende, el nombre de quien reserva (`reservado_por`) y su
   teléfono y email.

## Alternativas consideradas

- Permitir la superposición: descartada; una persona no puede atenderse con
  dos profesionales a la vez.
- Rechazar por contacto solamente: descartada; impediría reservar para hijos
  o pareja.
- Un campo booleano "para otra persona": descartado; no dice a quién llamar.
- Cuentas de cliente: fuera de la v1.

## Consecuencias

- Alguien puede eludir la regla cambiando el nombre. Es aceptable: no es una
  medida antifraude y existen los límites de frecuencia por teléfono y email.
- Una homónima con otro contacto no se considera la misma persona.
- El contrato API agrega `reservado_por` en la reserva y en `turno.cliente`,
  la columna "Reservado por" en el Excel y el código `client_overlap`.
