"""Branded, paginated PDF for authorized academic analytics (certificates are separate)."""

import io

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas


PAGE_W, PAGE_H = landscape(A4)
MARGIN = 42
NAVY = HexColor("#102B4C")
DEEP = HexColor("#081D37")
BLUE = HexColor("#176FA5")
CYAN = HexColor("#46C7D9")
TEAL = HexColor("#168B77")
INK = HexColor("#183650")
MUTED = HexColor("#5C7488")
PALE = HexColor("#EEF6FA")
LINE = HexColor("#DCE8F0")
WHITE = HexColor("#FFFFFF")

DETAILS = [
    ("Estudiantes matriculados", "enrolled_students"),
    ("Estudiantes activos", "active_students"),
    ("Horas de estudio", "study_hours"),
    ("Intentos enviados", "attempts"),
    ("Entregas por calificar", "submitted"),
    ("Matrículas finalizadas", "completed_enrollments"),
    ("Finalización de matrículas", "completion_percent"),
    ("Certificados vigentes", "issued_certificates"),
]


def _text(pdf, x, y, value, size=9, color=INK, bold=False):
    pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    pdf.setFillColor(color)
    pdf.drawString(x, y, str(value))


def _right(pdf, x, y, value, size=9, color=INK, bold=False):
    pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    pdf.setFillColor(color)
    pdf.drawRightString(x, y, str(value))


def _wrapped(pdf, text, x, y, width, size=9, leading=12, color=INK, bold=False):
    font = "Helvetica-Bold" if bold else "Helvetica"
    lines = simpleSplit(str(text), font, size, width) or [""]
    for line in lines:
        _text(pdf, x, y, line, size, color, bold)
        y -= leading
    return y


def _header(pdf, label, page):
    pdf.setFillColor(DEEP)
    pdf.rect(0, PAGE_H - 100, PAGE_W, 100, fill=1, stroke=0)
    pdf.setFillColor(CYAN)
    pdf.rect(0, PAGE_H - 103, PAGE_W, 3, fill=1, stroke=0)
    pdf.setFillColor(BLUE)
    pdf.roundRect(MARGIN, PAGE_H - 72, 39, 39, 9, fill=1, stroke=0)
    _text(pdf, MARGIN + 12, PAGE_H - 61, "e", 29, WHITE, True)
    _text(pdf, MARGIN + 52, PAGE_H - 48, "edumaster.ai", 20, WHITE, True)
    _text(pdf, MARGIN + 53, PAGE_H - 67, "INTELLIGENT LEARNING  /  ANALÍTICA EDUCATIVA", 8, HexColor("#9DD5EC"), True)
    _right(pdf, PAGE_W - MARGIN, PAGE_H - 50, label.upper(), 9, HexColor("#86E2ED"), True)
    _right(pdf, PAGE_W - MARGIN, PAGE_H - 67, "DATOS ACADÉMICOS REGISTRADOS", 7, HexColor("#A4C8DD"))
    pdf.setStrokeColor(LINE)
    pdf.line(MARGIN, 44, PAGE_W - MARGIN, 44)
    _text(pdf, MARGIN, 28, "EduMaster.ai  ·  Reporte académico agregado", 8, MUTED)
    _right(pdf, PAGE_W - MARGIN, 28, f"Página {page}", 8, MUTED)


def _selected(data, collection, key, label, fallback):
    selection = data["filters"].get(key)
    if not selection:
        return fallback
    return next((item[label] for item in data.get(collection, []) if str(item["id"]) == str(selection)), str(selection))


def _metric(pdf, x, y, width, label, value, number):
    pdf.setFillColor(PALE)
    pdf.roundRect(x, y, width, 78, 9, fill=1, stroke=0)
    pdf.setFillColor(CYAN)
    pdf.roundRect(x, y, 3, 78, 1, fill=1, stroke=0)
    _text(pdf, x + 15, y + 56, label.upper(), 8, MUTED, True)
    _text(pdf, x + 15, y + 20, value, 24, NAVY, True)
    _right(pdf, x + width - 13, y + 57, number, 8, TEAL, True)


def _summary(pdf, data):
    _header(pdf, "Resumen del período", 1)
    _text(pdf, MARGIN, 459, "Reporte de actividad", 17, NAVY, True)
    _text(pdf, MARGIN, 441, f"Últimos {data['period_days']} días  ·  Generado {data['generated_at'][:16].replace('T', ' ')} UTC", 9, MUTED)
    course = _selected(data, "courses", "course_id", "title", "Todos los cursos")
    cohort = _selected(data, "cohorts", "cohort_id", "name", "Todas las cohortes")
    _wrapped(pdf, f"Curso: {course}  ·  Cohorte: {cohort}", MARGIN, 423, PAGE_W - 2 * MARGIN, 9, 12, MUTED)
    cards = [("Matrículas", data["totals"]["enrollments"]),
             ("Lecciones completadas", data["totals"]["lesson_completions"]),
             ("Evaluaciones aprobadas", data["totals"]["assessment_passes"]),
             ("Estudiantes activos", data["indicators"]["active_students"])]
    gap = 12
    width = (PAGE_W - 2 * MARGIN - gap * 3) / 4
    for index, (label, value) in enumerate(cards):
        _metric(pdf, MARGIN + index * (width + gap), 321, width, label, value, f"{index + 1:02d}")
    _text(pdf, MARGIN, 293, "OTROS INDICADORES", 9, BLUE, True)
    for index, (label, key) in enumerate(DETAILS):
        column, row = index % 4, index // 4
        x = MARGIN + column * (width + gap)
        y = 229 - row * 59
        pdf.setFillColor(WHITE if row else PALE)
        pdf.setStrokeColor(LINE)
        pdf.roundRect(x, y, width, 51, 6, fill=1, stroke=1)
        _text(pdf, x + 10, y + 32, label, 8, MUTED)
        value = data["indicators"].get(key, 0)
        _text(pdf, x + 10, y + 11, f"{value}%" if key == "completion_percent" else value, 14, INK, True)
    _text(pdf, MARGIN, 136, "TRAZABILIDAD", 8, BLUE, True)
    _text(pdf, MARGIN, 120, f"Versión SHA-256: {data['version']}", 8, MUTED)
    _wrapped(pdf, f"Origen: {data['source']}", MARGIN, 105, PAGE_W - 2 * MARGIN, 8, 11, MUTED)
    _text(pdf, MARGIN, 65, "Los eventos corresponden al período; matrícula y finalización se calculan sobre matrículas actuales.", 8, MUTED)
    pdf.showPage()


WIDTHS = (72, 253, 80, 82, 82, 82, 107)
HEADERS = ("FECHA UTC", "CURSO", "MATRÍCULAS", "LECCIONES", "APROBADAS", "SIN APROBAR", "PARTICIPANTES")


def _table_header(pdf, page):
    _header(pdf, "Detalle por día y curso", page)
    _text(pdf, MARGIN, 456, "Actividad registrada", 17, NAVY, True)
    _text(pdf, MARGIN, 438, "Eventos agregados por fecha UTC y curso · las filas no contienen datos personales", 9, MUTED)
    pdf.setFillColor(BLUE)
    pdf.roundRect(MARGIN, 391, PAGE_W - 2 * MARGIN, 34, 5, fill=1, stroke=0)
    x = MARGIN
    for heading, width in zip(HEADERS, WIDTHS):
        _text(pdf, x + 8, 403, heading, 7.5, WHITE, True)
        x += width
    return 391


def _rows(pdf, data):
    page = 2
    y = _table_header(pdf, page)
    titles = {str(item["id"]): item["title"] for item in data.get("courses", [])}
    if not data["rows"]:
        _text(pdf, MARGIN + 10, y - 30, "Sin eventos para los filtros aplicados.", 10, MUTED)
    for index, row in enumerate(data["rows"]):
        course = titles.get(str(row["course_id"]), str(row["course_id"]))
        lines = simpleSplit(course, "Helvetica", 8.5, WIDTHS[1] - 18) or [""]
        height = max(29, 12 * len(lines) + 12)
        if y - height < 64:
            pdf.showPage()
            page += 1
            y = _table_header(pdf, page)
        pdf.setFillColor(PALE if index % 2 == 0 else WHITE)
        pdf.rect(MARGIN, y - height, PAGE_W - 2 * MARGIN, height, fill=1, stroke=0)
        pdf.setStrokeColor(LINE)
        pdf.line(MARGIN, y - height, PAGE_W - MARGIN, y - height)
        _text(pdf, MARGIN + 8, y - 19, row["date"], 8.5, INK)
        for line_no, line in enumerate(lines):
            _text(pdf, MARGIN + WIDTHS[0] + 8, y - 19 - 12 * line_no, line, 8.5, INK)
        x = MARGIN + WIDTHS[0] + WIDTHS[1]
        for width, key in zip(WIDTHS[2:], ("enrollments", "lesson_completions", "assessment_passes", "assessment_failures", "active_actors")):
            _right(pdf, x + width - 10, y - 19, row[key], 9, INK, True)
            x += width
        y -= height
    pdf.showPage()


def pdf_bytes(data):
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(PAGE_W, PAGE_H), pageCompression=1, pdfVersion=(1, 4))
    pdf.setTitle("EduMaster.ai - Analítica educativa")
    pdf.setAuthor("EduMaster.ai")
    _summary(pdf, data)
    _rows(pdf, data)
    pdf.save()
    return output.getvalue()
