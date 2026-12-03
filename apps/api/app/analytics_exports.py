"""Exports of the authorized academic aggregate report."""
import io
import csv

from app.dataset import FIELDS
from app.xlsx_export import styled_xlsx_bytes as xlsx_bytes
from app.analytics_pdf import pdf_bytes


def report_csv_bytes(data):
    output = io.StringIO(newline="")
    metadata_fields = ["generated_at", "period_days", "filter_course_id", "filter_cohort_id"]
    writer = csv.DictWriter(output, fieldnames=metadata_fields + FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in data["rows"] or [{}]:
        writer.writerow({"generated_at": data["generated_at"], "period_days": data["period_days"],
                         "filter_course_id": data["filters"]["course_id"] or "",
                         "filter_cohort_id": data["filters"]["cohort_id"] or "", **row})
    return output.getvalue().encode("utf-8")
