"""Styled XLSX academic report using only Python's standard library."""

import io
import zipfile
from datetime import date
from html import escape

from app.dataset import FIELDS


MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'


def _cell(value, reference, style, as_date=False):
    if as_date:
        try:
            value = (date.fromisoformat(str(value)) - date(1899, 12, 30)).days
        except ValueError:
            pass
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{reference}" s="{style}"><v>{value}</v></c>'
    # Inline strings keep user-controlled content from becoming spreadsheet formulas.
    plain = ''.join(char for char in str(value if value is not None else '')
                    if char in '\t\n\r' or 32 <= ord(char) <= 0xD7FF
                    or 0xE000 <= ord(char) <= 0xFFFD
                    or 0x10000 <= ord(char) <= 0x10FFFF)
    return f'<c r="{reference}" s="{style}" t="inlineStr"><is><t>{escape(plain, quote=False)}</t></is></c>'


def _row(number, values, styles, height=26, columns=7):
    cells = ''.join(_cell(values[index] if index < len(values) else '', f'{chr(65 + index)}{number}',
                          styles[index] if index < len(styles) else styles[-1])
                    for index in range(columns))
    return f'<row r="{number}" ht="{height}" customHeight="1">{cells}</row>'


def _styles():
    # XF indexes: 0 background, 1 brand, 2 caption, 3 header, 4/5 data,
    # 6 metadata label, 7 indicator value, 8 alternate indicator, 9/10 Excel date.
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<styleSheet xmlns="{MAIN}">
<fonts count="7">
<font><sz val="10"/><color rgb="FF20334B"/><name val="Aptos"/></font>
<font><b/><sz val="19"/><color rgb="FFEAF3FF"/><name val="Aptos Display"/></font>
<font><b/><sz val="10"/><color rgb="FF135C89"/><name val="Aptos"/></font>
<font><b/><sz val="10"/><color rgb="FFEAF3FF"/><name val="Aptos"/></font>
<font><sz val="10"/><color rgb="FF20334B"/><name val="Aptos"/></font>
<font><sz val="10"/><color rgb="FF62768D"/><name val="Aptos"/></font>
<font><b/><sz val="10"/><color rgb="FF12618D"/><name val="Aptos"/></font>
</fonts>
<fills count="7">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF173A63"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFEDF5FC"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFFFFFF"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF17618F"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFDAEAF7"/></patternFill></fill>
</fills>
<borders count="2">
<border><left/><right/><top/><bottom/><diagonal/></border>
<border><left/><right/><top/><bottom style="hair"><color rgb="FFD4E2EF"/></bottom><diagonal/></border>
</borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="11">
<xf numFmtId="0" fontId="4" fillId="2" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
<xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="5" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1" wrapText="1"/></xf>
<xf numFmtId="0" fontId="4" fillId="3" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1" wrapText="1"/></xf>
<xf numFmtId="0" fontId="4" fillId="4" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1" wrapText="1"/></xf>
<xf numFmtId="0" fontId="5" fillId="3" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1" wrapText="1"/></xf>
<xf numFmtId="0" fontId="6" fillId="3" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1" wrapText="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="4" borderId="1" xfId="0" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
<xf numFmtId="14" fontId="4" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
<xf numFmtId="14" fontId="4" fillId="4" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''


def _sheet(rows, end, widths, merges, accent, pane='', filter_ref='', print_height=0):
    cols = ''.join(f'<col min="{index}" max="{index}" width="{width}" customWidth="1"/>'
                   for index, width in enumerate(widths, 1))
    merged = ''.join(f'<mergeCell ref="{reference}"/>' for reference in merges)
    filter_xml = f'<autoFilter ref="{filter_ref}"/>' if filter_ref else ''
    return (f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{MAIN}">'
            f'<sheetPr><tabColor rgb="{accent}"/><pageSetUpPr fitToPage="1"/></sheetPr>'
            f'<dimension ref="A1:{end}"/>'
            '<sheetViews><sheetView showGridLines="0" workbookViewId="0">'
            f'{pane}</sheetView></sheetViews><sheetFormatPr defaultRowHeight="23"/>'
            f'<cols>{cols}</cols><sheetData>{"".join(rows)}</sheetData>'
            f'<mergeCells count="{len(merges)}">{merged}</mergeCells>{filter_xml}'
            '<printOptions horizontalCentered="1"/>'
            '<pageMargins left="0.25" right="0.25" top="0.5" bottom="0.5" header="0.2" footer="0.2"/>'
            f'<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="{print_height}"/>'
            '</worksheet>')


def styled_xlsx_bytes(data):
    data_rows = [
        _row(1, ['edumaster.ai'], [1], 39),
        _row(2, ['INTELLIGENT LEARNING   /   EVENTOS ACADÉMICOS'], [2], 29),
        _row(3, [f'Periodo: {data["period_days"]} días    |    Datos agregados por fecha y curso'], [2], 28),
        _row(4, FIELDS, [3] * len(FIELDS), 36),
    ]
    for number, item in enumerate(data['rows'], 5):
        style = 4 if number % 2 else 5
        values = [item[field] for field in FIELDS]
        cells = ''.join(_cell(value, f'{chr(65 + index)}{number}',
                              (9 if style == 4 else 10) if index == 0 else style,
                              as_date=index == 0)
                        for index, value in enumerate(values))
        data_rows.append(f'<row r="{number}" ht="26" customHeight="1">{cells}</row>')
    if not data['rows']:
        data_rows.append(_row(5, ['Sin eventos para los filtros aplicados.'], [6], 32))
    last = max(5, len(data['rows']) + 4)
    data_xml = _sheet(data_rows, f'G{last}', [17, 41, 19, 23, 23, 23, 19],
                      ['A1:G1', 'A2:G2', 'A3:G3'], 'FF39D6FA',
                      '<pane ySplit="4" topLeftCell="A5" activePane="bottomLeft" state="frozen"/>'
                      '<selection pane="bottomLeft" activeCell="A5" sqref="A5"/>',
                      f'A4:G{last}' if data['rows'] else '')

    metadata = [
        ('Generado (UTC)', data['generated_at']),
        ('Periodo (días)', data['period_days']),
        ('Curso', data['filters']['course_id'] or 'Todos'),
        ('Cohorte', data['filters']['cohort_id'] or 'Todas'),
        ('Versión SHA-256', data['version']),
        ('Origen', data['source']),
    ]
    summary_rows = [
        _row(1, ['edumaster.ai'], [1], 39, 4),
        _row(2, ['REPORTE ACADÉMICO   /   RESUMEN'], [2], 31, 4),
        _row(3, ['INDICADORES Y CONTEXTO DEL REPORTE'], [2], 26, 4),
        _row(4, ['FILTROS   /   TRAZABILIDAD'], [3], 28, 4),
    ]
    for number, (key, value) in enumerate(metadata, 5):
        summary_rows.append(_row(number, [key, value], [6, 4 if number % 2 else 5],
                                 42 if key == 'Origen' else 26, 4))
    summary_rows.extend([_row(11, [], [0], 15, 4),
                         _row(12, ['INDICADORES ACADÉMICOS'], [3], 28, 4)])
    for number, (key, value) in enumerate(data['indicators'].items(), 13):
        summary_rows.append(_row(number, [key.replace('_', ' ').capitalize(), value],
                                 [6, 7 if number % 2 else 8], 27, 4))
    last_summary = max(12, 12 + len(data['indicators']))
    summary_xml = _sheet(summary_rows, f'D{last_summary}', [34, 88, 4, 4],
                         ['A1:D1', 'A2:D2', 'A3:D3', 'A4:D4', 'A12:D12'], 'FF9572E9',
                         print_height=1)

    files = {
        '[Content_Types].xml': ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'),
        '_rels/.rels': (f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PKG_REL}">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        'xl/workbook.xml': (f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{MAIN}" xmlns:r="{REL}">'
            '<bookViews><workbookView activeTab="0"/></bookViews><sheets>'
            '<sheet name="Datos" sheetId="1" r:id="rId1"/>'
            '<sheet name="Resumen" sheetId="2" r:id="rId2"/></sheets></workbook>'),
        'xl/_rels/workbook.xml.rels': (f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{PKG_REL}">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'),
        'xl/styles.xml': _styles(),
        'xl/worksheets/sheet1.xml': data_xml,
        'xl/worksheets/sheet2.xml': summary_xml,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, value in files.items():
            archive.writestr(name, value.encode('utf-8'))
    return buffer.getvalue()
