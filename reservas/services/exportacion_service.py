from io import BytesIO

from django.db.models import QuerySet
from openpyxl import Workbook

from reservas.models import Negocio, Turno

PREFIJOS_DE_FORMULA = ("=", "+", "-", "@", "\t", "\r")
ENCABEZADOS = [
    "Fecha",
    "Hora",
    "Cliente",
    "Teléfono",
    "Reservado por",
    "Servicio",
    "Profesional",
    "Estado",
    "Seña recibida",
    "Monto de seña",
]


def _parece_formula(valor) -> bool:
    """Texto que Excel interpretaría como fórmula."""
    return isinstance(valor, str) and valor.startswith(PREFIJOS_DE_FORMULA)


def neutralizar_formula(valor) -> object:
    """Evita la inyección de fórmulas en el Excel exportado (X-01).

    Args:
        valor: contenido de una celda; solo se modifican los textos.

    Returns:
        El texto con un apóstrofo delante si empieza con `=`, `+`, `-`,
        `@`, tabulación o retorno; cualquier otro valor, sin cambios.
    """
    return "'" + valor if _parece_formula(valor) else valor


def _turnos_del_rango(negocio: Negocio, desde, hasta) -> "QuerySet[Turno]":
    """Turnos del negocio en el rango, por fecha y hora."""
    return (
        Turno.objects.filter(servicio__negocio=negocio, fecha__range=(desde, hasta))
        .select_related("cliente", "servicio", "profesional")
        .order_by("fecha", "hora_inicio")
    )


def _fila(turno: Turno) -> list:
    """X-02: solo columnas necesarias; nunca email ni código de cancelación."""
    cliente = turno.cliente
    return [
        turno.fecha,
        turno.hora_inicio,
        neutralizar_formula(f"{cliente.nombre} {cliente.apellido}".strip()),
        neutralizar_formula(cliente.telefono),
        neutralizar_formula(cliente.reservado_por),  # ADR 0010
        neutralizar_formula(turno.servicio.nombre),
        neutralizar_formula(turno.profesional.nombre),  # RN-26
        neutralizar_formula(turno.get_estado_display()),
        "Sí" if turno.sena_recibida else "No",
        turno.monto_sena,
    ]


def generar_excel_turnos(*, negocio: Negocio, desde, hasta) -> bytes:
    """Arma el Excel de turnos de un rango (RF-22, RNF-09).

    Args:
        negocio: negocio del usuario autenticado.
        desde: primera fecha, inclusive.
        hasta: última fecha, inclusive.

    Returns:
        Contenido del archivo .xlsx; sin email ni códigos (X-02).
    """
    workbook = Workbook()
    hoja = workbook.active
    hoja.title = "Turnos"
    hoja.append(ENCABEZADOS)
    for turno in _turnos_del_rango(negocio, desde, hasta):
        hoja.append(_fila(turno))
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
