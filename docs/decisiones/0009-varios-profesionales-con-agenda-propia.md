# 0009 - Varios profesionales con agenda propia

- Estado: Aceptada; backend completo (etapas 1 a 3), frontend pendiente (etapa 4)
- Alcance: modelo, disponibilidad, reserva pública, panel y reportes v1
- Modifica: alcance de la v1 (sección 1 de la especificación), ADR 0001 punto 3
  (franjas por negocio) y la estrategia de bloqueo de RNF-06
- Trazabilidad: RF-02, RF-11 a RF-17, RF-22, RF-24 a RF-28, RN-02, RN-04,
  RN-18 a RN-25, RNF-06

## Contexto

La especificación original dejaba fuera de la v1 a los locales con varios
profesionales. Las peluquerías objetivo suelen tener más de un peluquero o
peluquera, cada uno con sus propios días, horarios y especialidades. Con una
sola agenda, dos clientes no pueden atenderse a la misma hora aunque haya dos
personas trabajando.

## Decisiones

1. **Profesional.** El negocio registra uno o más profesionales (nombre visible
   y estado activo). Un profesional inactivo no recibe reservas nuevas y
   conserva sus turnos.
2. **Servicios por profesional.** Desde el panel, el emprendedor asigna qué
   servicios realiza cada profesional, según lo acordado al contratarlo. El
   precio, la duración y la seña siguen siendo del servicio e iguales para
   todos.
3. **Elección obligatoria.** Al reservar, el cliente elige siempre un
   profesional entre los activos que realizan el servicio elegido, y ve solo
   los horarios de ese profesional. No hay opción "cualquiera disponible".
4. **Agenda propia.** Franjas, descansos y días bloqueados pertenecen a cada
   profesional (francos, vacaciones). El negocio puede además bloquear una
   fecha para todos (feriado, cierre del local).
5. **Disponibilidad y conflictos por profesional.** Un turno solo entra en
   conflicto con turnos del mismo profesional. Dos profesionales pueden
   atender a la misma hora.
6. **Concurrencia.** La reserva y la reprogramación siguen bloqueando la fila
   del negocio dentro de la transacción (ver decisiones de la etapa 3); la
   validación de conflictos sí es por profesional.
7. **Panel.** Solo el dueño accede al panel (se mantiene la relación uno a uno
   Usuario-Negocio). Las cuentas por profesional quedan para más adelante.
8. **Turno.** Cada turno referencia a su profesional. La reserva manual también
   exige elegirlo.

9. **Día completo.** RN-04 se calcula para el profesional y el servicio
   elegidos, ya que el cliente elige ambos antes de ver el calendario.
10. **Reprogramar a otro profesional** desde el panel, siempre que realice
    el servicio y tenga el horario libre.
11. **Exportación.** El Excel incluye una columna de profesional; el reporte
    diario sigue siendo del local completo.

## Alternativas consideradas

- "Cualquiera disponible": descartada por ahora; el cliente siempre elige.
- Todos los profesionales hacen todos los servicios: descartada porque no
  refleja especialidades.
- Precio o duración por profesional: descartada para la v1 por complejidad.
- Usuario por profesional: descartado para la v1; requiere roles.

## Plan de implementación

Cada referencia nueva se agrega en la etapa que la usa, para no dejar columnas
sin uso.

1. **Profesionales y servicios** (completada): entidad `Profesional` con sus
   servicios, API del panel y migración de datos que crea un "Profesional
   principal" por negocio con todos sus servicios.
2. **Agenda por profesional** (completada): `HorarioAtencion.profesional`
   obligatoria y `DiaBloqueado.profesional` opcional (vacío = todo el local);
   la migración `0010_agenda_por_profesional` asigna las franjas existentes
   al profesional principal. API del panel con `profesional` en franjas y
   bloqueos.
3. **Disponibilidad y reservas** (completada en el backend): `Turno.profesional`
   obligatoria (migración `0011_turno_profesional`, que asigna los turnos
   existentes al profesional principal); horarios, calendario y conflictos por
   profesional; bloqueos de un profesional activos; reserva pública y manual
   con profesional; reprogramación a otro profesional; filtro `?profesional=`
   en la agenda y el listado del panel; columna "Profesional" en el Excel.
4. **Frontend y reportes:** elección de profesional en la reserva, gestión de
   profesionales y agenda por profesional en el panel, columna en el Excel.

### Decisiones de transición de la etapa 2

- `HorarioAtencion.negocio` se conserva junto a `profesional` (CAM-43: los
  cambios destructivos se hacen en dos pasos). El servicio garantiza que
  coincidan; se evaluará quitarlo después de la etapa 3.
- En la API, `profesional` es opcional si el negocio tiene un solo
  profesional: la franja se le asigna a él. Así el frontend actual, que no
  envía el campo, sigue funcionando para locales con una sola agenda. Con
  varios profesionales, omitirlo responde 400.
- Las franjas solo se validan contra las del mismo profesional: dos
  profesionales pueden atender a la misma hora.
- Los bloqueos de un profesional se guardan pero recién afectan la
  disponibilidad en la etapa 3, cuando el turno tenga profesional. Los del
  local siguen bloqueando como antes.

### Decisiones de la etapa 3

- **Agenda única.** Si el negocio tiene exactamente un profesional activo, ese
  profesional atiende todos los servicios activos aunque no los tenga
  asignados, y `profesional` es opcional en la reserva, la disponibilidad y el
  calendario. Así el frontend actual sigue funcionando para locales de una sola
  persona. Con dos o más activos, solo cuentan los servicios asignados y
  omitir el profesional responde 400.
- **Bloqueo en el negocio.** La transacción de reserva y reprogramación sigue
  bloqueando la fila del `Negocio` (RN-23). Serializa también reservas de
  profesionales distintos, lo que es aceptable para el volumen de un local
  pequeño y evita carreras al resolver el profesional y la agenda única
  dentro de la misma transacción. Bloquear por profesional queda como
  optimización futura.
- **Error propio.** Un profesional inexistente, de otro negocio, inactivo o
  que no realiza el servicio responde 409 `professional_unavailable`.
- **Calendario.** Sin profesional, el calendario marca un día como completo
  solo si ningún profesional del servicio tiene lugar (unión de agendas);
  con profesional, se calcula para ese profesional (RN-24). La lógica pasó del
  selector al servicio de disponibilidad porque necesita resolver
  profesionales.
- **Reprogramación.** Sin `profesional`, el turno conserva el suyo; con
  `profesional`, debe estar activo y realizar el servicio (RN-25).
- **Borrado.** Un profesional con turnos no se elimina (409): se desactiva.
- **Misma persona en dos sillas.** Con varios profesionales, una persona podía
  reservar dos turnos superpuestos; lo resuelve el
  [ADR 0010](0010-una-persona-un-turno-a-la-vez.md).

### Casos de borde del bloqueo (RN-23)

Todas las escrituras que cambian la disponibilidad (turnos, franjas,
descansos, días bloqueados, servicios, profesionales y configuración del
negocio) toman el mismo bloqueo del negocio. Por eso se eligió mantenerlo en
lugar de bloquear por profesional:

| Caso | Con bloqueo del negocio | Con bloqueo por profesional |
|---|---|---|
| Mismo profesional y hora | Gana una reserva | Igual |
| Distinto profesional y hora | Ambas; la segunda espera milisegundos | Ambas sin espera (única ventaja) |
| Cierre del local mientras se reserva ese día | Se ordenan: el bloqueo cuenta el turno o la reserva ve el cierre | Se puede colar un turno; evitarlo exige `FOR SHARE` en SQL propio |
| Desactivar un profesional o quitarle un servicio | Correcto | Correcto si se bloquea su fila |
| Fin de la agenda única (se activa un segundo profesional) | Correcto | Puede asignar un servicio que el profesional no hace |
| Reprogramaciones cruzadas entre profesionales | Sin riesgo | Riesgo de deadlock sin orden fijo de bloqueo |
| Cambio de franjas o intervalo | Correcto | Igual que el cierre del local |

Las pruebas de `test_bloqueo_por_negocio.py` fijan el invariante (cada
escritura toma el bloqueo) y recorren estos casos en secuencia.

**Criterio para reabrir:** medir esperas en PostgreSQL. Si un negocio tiene
muchos profesionales y las reservas esperan de forma perceptible, evaluar
bloqueo por profesional con `FOR SHARE` sobre el negocio.

Hasta completar la etapa 4, el frontend no ofrece elegir profesional; funciona
mientras el negocio tenga un solo profesional activo.

## Consecuencias

- El contrato API cambiará en las etapas 2 y 3 (`profesional_id` en
  disponibilidad, reserva y reprogramación). Se documentará en el mismo cambio.
- RNF-06 debe volver a probarse en PostgreSQL con dos profesionales: reservas
  simultáneas del mismo horario con profesionales distintos deben ser válidas
  (pendiente; en SQLite está cubierto de forma secuencial por PROF-04).
- Pasar luego a "cualquiera disponible" o a cuentas por profesional será una
  decisión nueva que se apoya en este modelo.
