from django.urls import path

from reservas.routes.panel import (
    dia_bloqueado_routes as panel_dia_bloqueado,
    exportacion_routes as panel_exportacion,
    horario_routes as panel_horario,
    negocio_routes as panel_negocio,
    profesional_routes as panel_profesional,
    reporte_routes as panel_reporte,
    servicio_routes as panel_servicio,
    sesion_routes as panel_sesion,
    turno_routes as panel_turno,
)
from reservas.routes.publico import (
    disponibilidad_routes as publico_disponibilidad,
    servicio_routes as publico_servicio,
    turno_routes as publico_turno,
)

app_name = "reservas"

urlpatterns = [
    path(
        "api/publico/servicios/",
        publico_servicio.servicios_publicos,
        name="servicios_publicos",
    ),
    path(
        "api/publico/disponibilidad/",
        publico_disponibilidad.horarios_disponibles,
        name="horarios_disponibles",
    ),
    path(
        "api/publico/disponibilidad/dias/",
        publico_disponibilidad.calendario_disponibilidad,
        name="calendario_disponibilidad",
    ),
    path("api/publico/reservas/", publico_turno.crear_reserva_publica, name="reservar"),
    path(
        "api/publico/turnos/<str:codigo>/",
        publico_turno.detalle_turno_publico,
        name="turno_detalle",
    ),
    path(
        "api/publico/turnos/<str:codigo>/calendario/",
        publico_turno.calendario_turno_publico,
        name="turno_calendario",
    ),
    path(
        "api/publico/turnos/<str:codigo>/comprobante/",
        publico_turno.adjuntar_comprobante_publico_api,
        name="turno_comprobante_publico",
    ),
    path(
        "api/publico/turnos/<str:codigo>/cancelacion/",
        publico_turno.cancelar_turno_publico_api,
        name="cancelar_turno_publico",
    ),
    path("api/panel/csrf/", panel_sesion.csrf_token, name="csrf_token"),
    path("api/panel/sesion/", panel_sesion.sesion, name="sesion"),
    path("api/panel/agenda/", panel_turno.agenda_panel, name="panel_agenda"),
    path("api/panel/negocio/", panel_negocio.negocio_panel, name="negocio_panel"),
    path(
        "api/panel/servicios/", panel_servicio.servicios_panel, name="servicios_panel"
    ),
    path(
        "api/panel/servicios/<int:servicio_id>/",
        panel_servicio.servicio_panel,
        name="servicio_panel",
    ),
    path(
        "api/panel/profesionales/",
        panel_profesional.profesionales_panel,
        name="profesionales_panel",
    ),
    path(
        "api/panel/profesionales/<int:profesional_id>/",
        panel_profesional.profesional_panel,
        name="profesional_panel",
    ),
    path("api/panel/horarios/", panel_horario.horarios_panel, name="horarios_panel"),
    path(
        "api/panel/horarios/<int:horario_id>/",
        panel_horario.horario_panel,
        name="horario_panel",
    ),
    path(
        "api/panel/horarios/<int:horario_id>/descansos/",
        panel_horario.descansos_panel,
        name="descansos_panel",
    ),
    path(
        "api/panel/descansos/<int:descanso_id>/",
        panel_horario.descanso_panel,
        name="descanso_panel",
    ),
    path(
        "api/panel/dias-bloqueados/",
        panel_dia_bloqueado.dias_bloqueados_panel,
        name="dias_bloqueados_panel",
    ),
    path(
        "api/panel/dias-bloqueados/<int:dia_bloqueado_id>/",
        panel_dia_bloqueado.dia_bloqueado_panel,
        name="dia_bloqueado_panel",
    ),
    path("api/panel/turnos/", panel_turno.turnos_panel, name="turnos_panel"),
    path(
        "api/panel/reportes/diario/",
        panel_reporte.reporte_diario_panel,
        name="reporte_diario_panel",
    ),
    path(
        "api/panel/exportaciones/turnos/",
        panel_exportacion.exportar_turnos_panel,
        name="exportar_turnos_panel",
    ),
    path(
        "api/panel/turnos/<int:turno_id>/",
        panel_turno.turno_panel,
        name="turno_panel",
    ),
    path(
        "api/panel/turnos/<int:turno_id>/disponibilidad/",
        panel_turno.disponibilidad_turno_panel,
        name="disponibilidad_turno_panel",
    ),
    path(
        "api/panel/turnos/<int:turno_id>/comprobante/",
        panel_turno.comprobante_turno_panel,
        name="comprobante_turno_panel",
    ),
]
