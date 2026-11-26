# Documentación

Cada tema tiene **un solo documento dueño**. Los demás lo enlazan y no repiten
su contenido.

| Tema | Documento dueño |
| :--- | :--- |
| Alcance, requisitos, reglas de negocio (RN), estados, permisos y casos de uso | [Especificación](especificacion.md) |
| Por qué se decidió algo | [Decisiones (ADR)](decisiones/) |
| Entidades, campos y restricciones de datos | [Modelos del backend](modelos_backend.md) |
| Arquitectura, seguridad y criterios técnicos | [Instrucciones para implementar el backend](instrucciones_backend.md) |
| Rutas HTTP, payloads, respuestas y errores | [Contrato de la API](contrato-api.md) |
| Escenarios de prueba y su estado | [Plan de pruebas del backend](plan_de_pruebas_backend.md) |
| Flujo de trabajo y calidad de los cambios | [Reglas de cambios](reglas_de_cambios.md) |
| Instalación, comandos y operación | [README del repositorio](../README.md) |

Si dos documentos se contradicen, prevalece el dueño del tema; si la duda es
de negocio, prevalece la especificación. Un cambio de regla se registra
primero en la especificación (y en un ADR si es una decisión relevante) y
después en el código.

## Decisiones

| ADR | Decisión |
| :--- | :--- |
| [0001](decisiones/0001-modelo-inicial-del-backend.md) | Modelo inicial del backend |
| [0002](decisiones/0002-inicios-segun-duracion-servicio.md) | Inicios según la duración del servicio (reemplazado por 0008) |
| [0003](decisiones/0003-backend-api-json.md) | Backend como API JSON |
| [0004](decisiones/0004-plazo-cancelacion-configurable.md) | Plazo de cancelación configurable |
| [0005](decisiones/0005-reservas-manuales-sin-limites-publicos.md) | Reservas manuales sin los límites públicos |
| [0006](decisiones/0006-modalidad-y-monto-de-sena.md) | Modalidad y monto de seña |
| [0007](decisiones/0007-sena-minima-con-monto-elegible.md) | Seña mínima con monto elegible |
| [0008](decisiones/0008-intervalo-de-inicios-configurable.md) | Intervalo entre inicios configurable |
| [0009](decisiones/0009-varios-profesionales-con-agenda-propia.md) | Varios profesionales con agenda propia |
| [0010](decisiones/0010-una-persona-un-turno-a-la-vez.md) | Una persona, un turno a la vez; reservas para otra persona |

## Rutas mencionadas en los documentos

La especificación y el contrato cubren el sistema completo: este backend y su
frontend React + TypeScript, que vive en otro repositorio. Cuando un documento
nombra `backend/`, se refiere a la raíz de este repositorio; `frontend/` y
`documentacion/` son carpetas del proyecto completo.
