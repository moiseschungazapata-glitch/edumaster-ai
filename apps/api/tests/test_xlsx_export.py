"""The styled workbook must keep its aggregate values and safe, usable cells."""

import io
import zipfile
from xml.etree import ElementTree as ET

from app.analytics_exports import xlsx_bytes


NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def report(rows):
    return {
        'generated_at': '2026-12-02T10:00:00+00:00',
        'period_days': 30,
        'filters': {'course_id': None, 'cohort_id': None},
        'version': 'a' * 64,
        'source': 'PostgreSQL academic_events',
        'indicators': {'enrolled_students': 2, 'completion_percent': 75},
        'rows': rows,
    }


def test_styled_xlsx_has_filter_frozen_headers_dates_and_safe_values():
    row = {'date': '2026-12-01', 'course_id': '=HYPERLINK("bad")',
           'enrollments': 2, 'lesson_completions': 3, 'assessment_passes': 1,
           'assessment_failures': 0, 'active_actors': 2}
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes(report([row])))) as archive:
        assert archive.testzip() is None
        workbook = ET.fromstring(archive.read('xl/workbook.xml'))
        sheets = workbook.findall('s:sheets/s:sheet', NS)
        assert [sheet.get('name') for sheet in sheets] == ['Datos', 'Resumen']
        data = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        summary = ET.fromstring(archive.read('xl/worksheets/sheet2.xml'))
        styles = ET.fromstring(archive.read('xl/styles.xml'))
        assert data.find('s:autoFilter', NS).get('ref') == 'A4:G5'
        assert data.find('s:sheetViews/s:sheetView/s:pane', NS).get('state') == 'frozen'
        assert len(styles.find('s:cellXfs', NS)) == 11
        assert data.find(".//s:c[@r='A5']/s:v", NS).text == '46357'
        assert data.find(".//s:c[@r='C5']/s:v", NS).text == '2'
        course = data.find(".//s:c[@r='B5']", NS)
        assert course.get('t') == 'inlineStr'
        assert course.find('s:is/s:t', NS).text == '=HYPERLINK("bad")'
        assert data.find('.//s:f', NS) is None
        assert summary.find(".//s:c[@r='B13']/s:v", NS).text == '2'


def test_styled_xlsx_shows_empty_state_without_a_broken_filter():
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes(report([])))) as archive:
        data = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
        assert data.find('s:autoFilter', NS) is None
        assert data.find(".//s:c[@r='A5']/s:is/s:t", NS).text == 'Sin eventos para los filtros aplicados.'
