"""Portable, dependency-free XLSX/PDF exports of the authorized aggregate report."""
import io
import csv
import unicodedata

from app.dataset import FIELDS
from app.xlsx_export import styled_xlsx_bytes as xlsx_bytes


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


def _pdf_text(value):
    plain = unicodedata.normalize('NFKD', str(value)).encode('ascii', 'ignore').decode('ascii')
    return plain.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')


def pdf_bytes(data):
    lines = ["EduMaster.ai - Reporte academico agregado", f"Generado UTC: {data['generated_at']}",
             f"Periodo: {data['period_days']} dias", f"Curso: {data['filters']['course_id'] or 'Todos'}",
             f"Cohorte: {data['filters']['cohort_id'] or 'Todas'}", f"Version SHA-256: {data['version']}",
             f"Origen: {data['source']}", "", "Indicadores:"]
    lines += [f"  {key}: {value}" for key, value in data['indicators'].items()]
    lines += ["", "Eventos agregados por dia y curso:"]
    lines += [" | ".join(str(row[field]) for field in FIELDS) for row in data['rows']]
    if not data['rows']:
        lines.append("Sin eventos para los filtros aplicados.")
    pages = [lines[index:index + 45] for index in range(0, len(lines), 45)]
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    page_ids = []
    for page in pages:
        page_id = len(objects) + 1
        content_id = page_id + 1
        page_ids.append(page_id)
        instructions = 'BT /F1 9 Tf 36 790 Td 12 TL ' + ' '.join(
            f'({_pdf_text(line)[:155]}) Tj T*' for line in page) + ' ET'
        content = instructions.encode('ascii')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>'.encode())
        objects.append(b'<< /Length ' + str(len(content)).encode() + b' >>\nstream\n' + content + b'\nendstream')
    objects[1] = f'<< /Type /Pages /Count {len(page_ids)} /Kids [ '.encode() + b' '.join(
        f'{item} 0 R'.encode() for item in page_ids) + b' ] >>'
    output = bytearray(b'%PDF-1.4\n')
    offsets = [0]
    for index, item in enumerate(objects, 1):
        offsets.append(len(output))
        output += f'{index} 0 obj\n'.encode() + item + b'\nendobj\n'
    xref = len(output)
    output += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode()
    output += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    output += f'trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF'.encode()
    return bytes(output)
