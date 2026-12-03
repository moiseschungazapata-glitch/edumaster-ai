"""The workbook should open and preserve authorized aggregate values as safe cells."""

import io
import zipfile

from openpyxl import load_workbook

from app.analytics_exports import xlsx_bytes


def report(rows):
    return {
        "generated_at": "2026-12-02T10:00:00+00:00",
        "period_days": 30,
        "filters": {"course_id": None, "cohort_id": None},
        "version": "a" * 64,
        "source": "PostgreSQL academic_events",
        "indicators": {"enrolled_students": 2, "completion_percent": 75},
        "courses": [{"id": '=HYPERLINK("bad")', "title": '=HYPERLINK("bad")'}],
        "rows": rows,
    }


def test_styled_xlsx_opens_with_filters_dates_styles_and_safe_values():
    row = {"date": "2026-12-01", "course_id": '=HYPERLINK("bad")',
           "enrollments": 2, "lesson_completions": 3, "assessment_passes": 1,
           "assessment_failures": 0, "active_actors": 2}
    content = xlsx_bytes(report([row]))
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.testzip() is None
    workbook = load_workbook(io.BytesIO(content))
    assert workbook.sheetnames == ["Resumen", "Datos"]
    data = workbook["Datos"]
    assert data.auto_filter.ref == "A4:G5"
    assert data.freeze_panes == "C5"
    assert data["A5"].value.strftime("%Y-%m-%d") == "2026-12-01"
    assert data["C5"].value == 2
    assert data["B5"].value == '=HYPERLINK("bad")'
    assert data["B5"].data_type == "s"
    assert data["A4"].fill.fgColor.rgb == "00176A9D"
    assert data["B5"].fill.fgColor.rgb == "00FFFFFF"
    assert workbook["Resumen"]["B13"].value == 2


def test_styled_xlsx_empty_state_opens_without_filter():
    workbook = load_workbook(io.BytesIO(xlsx_bytes(report([]))))
    data = workbook["Datos"]
    assert data.auto_filter.ref is None
    assert data["A5"].value == "Sin eventos para los filtros aplicados."
