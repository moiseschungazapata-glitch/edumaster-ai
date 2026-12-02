"""Branded verifiable certificate, rendered with built-in PDF fonts."""

from datetime import datetime

import qrcode


def render_certificate(course: str, student: str, code: str, issued_at: datetime,
                       verification_url: str, heading: str = "Certificado de finalización",
                       signatory: str = "EduMaster.ai") -> bytes:
    def escape(value: str) -> str:
        return (value.encode("cp1252", "replace").decode("latin-1")
                .replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)"))

    def color(value: str) -> str:
        return " ".join(f"{int(value[i:i + 2], 16) / 255:.3f}" for i in (0, 2, 4))

    commands: list[str] = []

    def rect(x: int, y: int, w: int, h: int, tint: str):
        commands.append(f"{color(tint)} rg {x} {y} {w} {h} re f")

    def border(x: int, y: int, w: int, h: int, tint: str):
        commands.append(f"{color(tint)} RG 1 w {x} {y} {w} {h} re S")

    def rule(x: int, y: int, end: int, tint: str):
        commands.append(f"{color(tint)} RG 1 w {x} {y} m {end} {y} l S")

    def text(value: str, x: int, y: int, size: float, tint: str = "eff8ff", bold: bool = False):
        font = "F2" if bold else "F1"
        commands.append(f"BT /{font} {size:g} Tf {color(tint)} rg 1 0 0 1 {x} {y} Tm "
                        f"({escape(value)}) Tj ET")

    def wrap(value: str, limit: int) -> list[str]:
        result: list[str] = []
        for paragraph in value.splitlines() or [""]:
            current = ""
            for original in paragraph.split():
                word = original
                while len(word) > limit:
                    if current:
                        result.append(current)
                        current = ""
                    result.append(word[:limit])
                    word = word[limit:]
                if len(current) + len(word) + bool(current) > limit:
                    result.append(current)
                    current = word
                else:
                    current = f"{current} {word}" if current else word
            if current:
                result.append(current)
        return result or [""]

    # Landscape A4: same navy, cyan, violet, and teal palette as the web app.
    rect(0, 0, 842, 595, "06152b")
    rect(17, 17, 808, 561, "0b2443")
    border(17, 17, 808, 561, "285a7d")
    border(24, 24, 794, 547, "1d4166")
    rect(24, 567, 525, 4, "39d6fa")
    rect(549, 567, 269, 4, "9572e9")
    rect(24, 24, 794, 5, "123a60")

    rect(59, 490, 43, 43, "156dbe")
    rect(62, 493, 37, 37, "1aa3dc")
    text("e", 72, 498, 33, bold=True)
    rect(89, 520, 5, 5, "ffffff")
    text("edumaster.ai", 115, 512, 20, bold=True)
    text("INTELLIGENT LEARNING", 116, 494, 7.5, "39d6fa", True)
    text("APRENDE  /  PRACTICA  /  DESTACA", 594, 509, 8, "9eb9d1", True)
    rule(60, 473, 782, "285a7d")

    text("RECONOCIMIENTO ACADEMICO", 62, 444, 9, "42dcc4", True)
    title_lines = wrap(heading, 41)
    for index, content in enumerate(title_lines[:3]):
        text(content, 62, 411 - 27 * index, 23 if len(content) < 35 else 20, bold=True)
    text("Se certifica que", 62, 335, 11, "9eb9d1")
    for index, content in enumerate(wrap(student, 46)[:2]):
        text(content, 62, 303 - 23 * index, 17 if len(content) < 40 else 15, "39d6fa", True)
    rule(62, 266, 562, "247998")
    text("completó satisfactoriamente el curso", 62, 242, 11, "9eb9d1")
    course_lines = wrap(course, 42)
    for index, content in enumerate(course_lines[:4]):
        text(content, 62, 212 - 20 * index, 18 if len(content) < 36 else 16, bold=True)

    # A white quiet zone keeps the QR scannable against the dark background.
    rect(609, 218, 173, 211, "102f51")
    border(609, 218, 173, 211, "3184a9")
    text("VERIFICACION", 628, 402, 8.5, "39d6fa", True)
    rect(632, 253, 126, 126, "ffffff")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=1, border=4)
    qr.add_data(verification_url)
    qr.make(fit=True)
    matrix = qr.get_matrix()
    module = 116 / len(matrix)
    commands.append("0 0 0 rg")
    for row_index, row in enumerate(matrix):
        for column_index, dark in enumerate(row):
            if dark:
                commands.append(f"{637 + column_index * module:.3f} "
                                f"{258 + (len(matrix) - row_index - 1) * module:.3f} "
                                f"{module:.3f} {module:.3f} re f")
    text("Escanea para validar", 636, 236, 8.5, "9eb9d1")

    rule(60, 137, 782, "285a7d")
    text("FECHA DE EMISION", 62, 111, 8, "9eb9d1", True)
    text(f"{issued_at:%d/%m/%Y}", 62, 92, 13, bold=True)
    text("EMITIDO POR", 270, 111, 8, "9eb9d1", True)
    for index, content in enumerate(wrap(signatory, 30)[:4]):
        text(content, 270, 92 - index * 13, 11, bold=True)
    text("CODIGO DE VERIFICACION", 62, 63, 8, "9eb9d1", True)
    for index, content in enumerate(wrap(code, 84)[:2]):
        text(content, 62, 48 - index * 9, 7.5, "39d6fa")
    text("Verificar en linea", 609, 102, 9, "39d6fa", True)
    text("Abrir verificacion", 609, 86, 9)
    text("Documento verificable", 609, 49, 8, "9eb9d1")

    stream = ("\n".join(commands) + "\n").encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] "
        b"/Resources << /Font << /F1 4 0 R /F2 6 0 R >> >> "
        b"/Contents 5 0 R /Annots [7 0 R] >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
        ("<< /Type /Annot /Subtype /Link /Rect [609 77 782 122] /Border [0 0 0] "
         f"/A << /S /URI /URI ({escape(verification_url)}) >> >>").encode("latin-1"),
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)
