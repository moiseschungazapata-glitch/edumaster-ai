"""Excel export of the authorized academic aggregate, with readable native styles."""

import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.dataset import FIELDS


NAVY = "183B63"
BLUE = "176A9D"
WHITE = "FFFFFF"
PALE = "EAF4FB"
TEXT = "203A53"
MUTED = "5C7890"
LINE = "D8E6F0"

HEADINGS = ["Fecha (UTC)", "Curso", "Matrículas", "Lecciones completadas",
            "Evaluaciones aprobadas", "Sin aprobar", "Participantes activos"]
INDICATORS = {
    "enrolled_students": "Estudiantes matriculados",
    "active_students": "Estudiantes activos",
    "study_hours": "Horas de estudio registradas",
    "attempts": "Intentos enviados",
    "submitted": "Entregas pendientes de calificar",
    "completed_enrollments": "Matrículas finalizadas",
    "completion_percent": "Finalización de matrículas (%)",
    "issued_certificates": "Certificados emitidos y vigentes",
}


def _banner(sheet, title, subtitle, columns):
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=columns)
    sheet["A1"] = title
    sheet["A2"] = subtitle
    for row, size, fill, color in ((1, 20, NAVY, WHITE), (2, 11, PALE, BLUE)):
        sheet.row_dimensions[row].height = 35 if row == 1 else 30
        for cells in sheet.iter_rows(min_row=row, max_row=row, max_col=columns):
            for cell in cells:
                cell.fill = PatternFill("solid", fgColor=fill)
        cell = sheet.cell(row, 1)
        cell.font = Font(name="Aptos", size=size, bold=True, color=color)
        cell.alignment = Alignment(vertical="center", indent=1)
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.page_setup.orientation = "landscape"
    sheet.print_options.horizontalCentered = True
    sheet.sheet_properties.outlinePr.summaryBelow = True
    sheet.sheet_properties.pageSetUpPr.autoPageBreaks = False


def _header(sheet, row, labels):
    sheet.row_dimensions[row].height = 34
    for column, label in enumerate(labels, 1):
        cell = sheet.cell(row, column, label)
        cell.fill = PatternFill("solid", fgColor=BLUE)
        cell.font = Font(name="Aptos", size=10, bold=True, color=WHITE)
        cell.alignment = Alignment(vertical="center", wrap_text=True, indent=1)


def _body_row(sheet, row, values):
    sheet.row_dimensions[row].height = 28
    fill = PatternFill("solid", fgColor=WHITE if row % 2 else PALE)
    for column, value in enumerate(values, 1):
        cell = sheet.cell(row, column, value)
        if isinstance(value, str):
            cell.data_type = "s"  # Keep user-controlled text as text, never a formula.
        cell.fill = fill
        cell.font = Font(name="Aptos", size=10, color=TEXT)
        cell.alignment = Alignment(vertical="center", indent=1, wrap_text=column == 2)
        cell.border = Border(bottom=Side(style="hair", color=LINE))


def styled_xlsx_bytes(data):
    workbook = Workbook()
    records = workbook.active
    records.title = "Datos"
    records.sheet_properties.tabColor = "39BBD9"
    summary = workbook.create_sheet("Resumen", 0)
    summary.sheet_properties.tabColor = "9572E9"

    _banner(records, "EduMaster.ai  |  Actividad académica", f"Período: {data['period_days']} días · Eventos por fecha y curso", 7)
    records.merge_cells("A3:G3")
    records["A3"] = "Datos agregados de tu institución · Fechas en UTC · Consulta la hoja Resumen para los filtros"
    records["A3"].font = Font(name="Aptos", size=10, color=MUTED)
    records["A3"].alignment = Alignment(vertical="center", indent=1)
    records.row_dimensions[3].height = 27
    _header(records, 4, HEADINGS)
    titles = {str(course["id"]): course["title"] for course in data.get("courses", [])}
    for index, item in enumerate(data["rows"], 5):
        values = [item[field] for field in FIELDS]
        values[0] = date.fromisoformat(str(values[0]))
        values[1] = titles.get(str(values[1]), str(values[1]))
        _body_row(records, index, values)
        records.cell(index, 1).number_format = "yyyy-mm-dd"
    if not data["rows"]:
        _body_row(records, 5, ["Sin eventos para los filtros aplicados."])
    last = max(5, len(data["rows"]) + 4)
    records.auto_filter.ref = f"A4:G{last}" if data["rows"] else None
    records.freeze_panes = "C5"
    records.print_title_rows = "1:4"
    records.print_area = f"A1:G{last}"
    for index, width in enumerate((18, 41, 18, 24, 24, 19, 23), 1):
        records.column_dimensions[get_column_letter(index)].width = width

    _banner(summary, "EduMaster.ai  |  Resumen", "Indicadores y trazabilidad del reporte", 4)
    _header(summary, 4, ["Filtro o indicador", "Valor", "", ""])
    selected_course = next((c["title"] for c in data.get("courses", []) if str(c["id"]) == str(data["filters"]["course_id"])), None)
    selected_cohort = next((c["name"] for c in data.get("cohorts", []) if str(c["id"]) == str(data["filters"]["cohort_id"])), None)
    details = [
        ("Generado (UTC)", data["generated_at"]),
        ("Período (días)", data["period_days"]),
        ("Curso", selected_course or data["filters"]["course_id"] or "Todos"),
        ("Cohorte", selected_cohort or data["filters"]["cohort_id"] or "Todas"),
        ("Versión SHA-256", data["version"]),
        ("Origen", data["source"]),
    ]
    for index, pair in enumerate(details, 5):
        _body_row(summary, index, pair)
    _header(summary, 12, ["Indicador académico", "Valor", "", ""])
    for index, (key, value) in enumerate(data["indicators"].items(), 13):
        _body_row(summary, index, [INDICATORS.get(key, key.replace("_", " ").capitalize()), value])
    summary.column_dimensions["A"].width = 38
    summary.column_dimensions["B"].width = 88
    summary.column_dimensions["C"].width = 4
    summary.column_dimensions["D"].width = 4
    summary.freeze_panes = "B5"
    summary.print_area = f"A1:B{max(12, 12 + len(data['indicators']))}"

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()
