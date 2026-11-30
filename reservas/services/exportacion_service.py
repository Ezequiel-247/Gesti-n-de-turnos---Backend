from io import BytesIO

from django.db.models import QuerySet
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from reservas.models import EstadoTurno, Negocio, Turno

PREFIJOS_DE_FORMULA = ("=", "+", "-", "@", "\t", "\r")
FORMATO_MONEDA = '"$" #,##0.00'

# X-02: encabezado, ancho y formato de cada columna. Sin teléfono ni email:
# el panel ya los muestra por turno y una planilla circula sin control.
COLUMNAS = [
    ("Fecha", 12, "DD/MM/YYYY"),
    ("Hora", 8, "HH:MM"),
    ("Cliente", 28, None),
    ("Reservado por", 22, None),
    ("Servicio", 26, None),
    ("Profesional", 18, None),
    ("Precio", 14, FORMATO_MONEDA),
    ("Estado", 14, None),
    ("Seña recibida", 14, None),
    ("Monto de seña", 16, FORMATO_MONEDA),
]
ENCABEZADOS = [encabezado for encabezado, _, _ in COLUMNAS]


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
    """X-02: solo columnas necesarias; nunca teléfono, email ni código de cancelación."""
    cliente = turno.cliente
    return [
        turno.fecha,
        turno.hora_inicio,
        neutralizar_formula(f"{cliente.nombre} {cliente.apellido}".strip()),
        neutralizar_formula(cliente.reservado_por),  # ADR 0010
        neutralizar_formula(turno.servicio.nombre),
        neutralizar_formula(turno.profesional.nombre),  # RN-26
        turno.precio_cobrado,
        neutralizar_formula(turno.get_estado_display()),
        "Sí" if turno.sena_recibida else "No",
        turno.monto_sena,
    ]


def _dar_formato(hoja) -> None:
    """Encabezado en negrita y fijo, filtros, anchos y formatos por columna."""
    for celda in hoja[1]:
        celda.font = Font(bold=True)
    for indice, (_, ancho, formato) in enumerate(COLUMNAS, start=1):
        letra = get_column_letter(indice)
        hoja.column_dimensions[letra].width = ancho
        for (celda,) in hoja.iter_rows(min_row=2, min_col=indice, max_col=indice):
            celda.number_format = formato or celda.number_format
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = hoja.dimensions


def _letra(encabezado: str) -> str:
    """Letra de la columna con ese encabezado."""
    return get_column_letter(ENCABEZADOS.index(encabezado) + 1)


def _agregar_total_atendido(hoja) -> None:
    """Fila final con la suma de precios de los turnos Atendidos.

    Mismo criterio que el reporte diario (`total_dia`). Va separada por una
    fila en blanco, fuera del rango de filtros, y es una fórmula: si se
    corrige una celda, el total se actualiza.
    """
    ultima = hoja.max_row
    precio, estado = _letra("Precio"), _letra("Estado")
    fila = ultima + 2
    etiqueta = hoja[f"{_letra('Profesional')}{fila}"]
    total = hoja[f"{precio}{fila}"]
    etiqueta.value = "Total atendido"
    total.value = (
        f"=SUMIFS({precio}2:{precio}{ultima},{estado}2:{estado}{ultima},"
        f'"{EstadoTurno.ATENDIDO.label}")'
    )
    total.number_format = FORMATO_MONEDA
    etiqueta.font = total.font = Font(bold=True)


def generar_excel_turnos(*, negocio: Negocio, desde, hasta) -> bytes:
    """Arma el Excel de turnos de un rango (RF-22, RNF-09).

    Args:
        negocio: negocio del usuario autenticado.
        desde: primera fecha, inclusive.
        hasta: última fecha, inclusive.

    Returns:
        Contenido del archivo .xlsx; sin teléfono, email ni códigos (X-02).
    """
    workbook = Workbook()
    hoja = workbook.active
    hoja.title = "Turnos"
    hoja.append(ENCABEZADOS)
    for turno in _turnos_del_rango(negocio, desde, hasta):
        hoja.append(_fila(turno))
    _dar_formato(hoja)
    _agregar_total_atendido(hoja)
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
