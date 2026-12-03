"""Readable branded PDF keeps the authorized course labels and every data row."""

import io

from pypdf import PdfReader

from app.analytics_exports import pdf_bytes


def test_pdf_export_is_paginated_and_uses_course_names():
    course_id = "7d86180e-eab9-4f85-cc3f-e4628c7189ea"
    data = {
        "generated_at": "2026-12-03T14:00:00+00:00", "period_days": 30,
        "filters": {"course_id": None, "cohort_id": None},
        "version": "a" * 64, "source": "PostgreSQL academic_events",
        "courses": [{"id": course_id, "title": "Análisis de datos para decisiones"}],
        "cohorts": [],
        "totals": {"enrollments": 1, "lesson_completions": 1,
                   "assessment_passes": 1, "assessment_failures": 0},
        "indicators": {"enrolled_students": 1, "active_students": 1, "study_hours": 0,
                       "attempts": 1, "submitted": 0, "completed_enrollments": 1,
                       "completion_percent": 100, "issued_certificates": 1},
        "rows": [{"date": f"2026-12-{day:02d}", "course_id": course_id,
                  "enrollments": 1, "lesson_completions": 1, "assessment_passes": 1,
                  "assessment_failures": 0, "active_actors": 1} for day in range(1, 29)],
    }
    content = pdf_bytes(data)
    reader = PdfReader(io.BytesIO(content))
    assert len(reader.pages) > 2
    summary = reader.pages[0].extract_text()
    details = "\n".join(page.extract_text() for page in reader.pages[1:])
    assert "edumaster.ai" in summary and "Finalización de matrículas" in summary
    assert "Análisis de datos para decisiones" in details
    assert "2026-12-28" in details
    assert course_id not in details
