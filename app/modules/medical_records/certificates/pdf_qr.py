from __future__ import annotations

import base64
import io
import struct
import zlib

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from app.modules.medical_records.prescriptions.qrcodegen import encode_qr_matrix


def _matrix_to_png_bytes(matrix, scale: int = 8, border: int = 4) -> bytes:
    n = len(matrix)
    size = (n + border * 2) * scale
    # grayscale PNG
    def row_bytes(y):
        row = bytearray([0])  # filter type 0
        for x in range(size):
            mx = (x // scale) - border
            my = (y // scale) - border
            on = 0 <= mx < n and 0 <= my < n and matrix[my][mx]
            row.extend([0, 0, 0] if on else [255, 255, 255])
        return bytes(row)
    raw = b"".join(row_bytes(y) for y in range(size))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        return c
    out = b"\x89PNG\r\n\x1a\n"
    out += chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
    out += chunk(b"IDAT", zlib.compress(raw, 9))
    out += chunk(b"IEND", b"")
    return out


def build_qr_data_uri(text: str) -> str:
    matrix, _version = encode_qr_matrix(text)
    png = _matrix_to_png_bytes(matrix)
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _draw_wrapped(c: canvas.Canvas, text: str, x: float, y: float, max_width: float, leading: float = 12) -> float:
    from reportlab.lib.utils import simpleSplit
    for line in simpleSplit(text or "-", "Helvetica", 10, max_width):
        c.drawString(x, y, line)
        y -= leading
    return y


def generar_pdf_certificado(*, folio: str, entidad: str, paciente_nombre: str, paciente_mask: str, medico_nombre: str,
                            matricula: str, tipo: str, fecha_emision: str, fecha_inicio: str, fecha_fin: str,
                            dias_reposo: int, diagnostico_resumen: str | None, observaciones: str | None,
                            estado: str, hash_documento: str, verify_url: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    width, height = A4
    y = height - 20 * mm
    c.setFont("Helvetica-Bold", 14)
    c.drawString(20 * mm, y, entidad or "Entidad de salud")
    y -= 8 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawString(20 * mm, y, "CERTIFICADO MÉDICO DIGITAL")
    c.setFont("Helvetica", 9)
    c.drawRightString(width - 20 * mm, y, f"Folio: {folio}")
    y -= 10 * mm
    c.setFont("Helvetica", 10)
    for label, value in [
        ("Estado", estado),
        ("Tipo", tipo),
        ("Fecha emisión", fecha_emision),
        ("Paciente", paciente_nombre),
        ("Médico emisor", medico_nombre),
        ("Matrícula", matricula or "-"),
        ("Periodo reposo", f"{fecha_inicio} al {fecha_fin} ({dias_reposo} días)"),
    ]:
        c.drawString(20 * mm, y, f"{label}: {value}")
        y -= 6 * mm
    y -= 2 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(20 * mm, y, "Diagnóstico / resumen:")
    y -= 5 * mm
    c.setFont("Helvetica", 10)
    y = _draw_wrapped(c, diagnostico_resumen or "No informado", 20 * mm, y, width - 75 * mm)
    y -= 2 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(20 * mm, y, "Observaciones:")
    y -= 5 * mm
    c.setFont("Helvetica", 10)
    y = _draw_wrapped(c, observaciones or "-", 20 * mm, y, width - 75 * mm)

    # QR
    qr_data_uri = build_qr_data_uri(verify_url)
    qr_bytes = base64.b64decode(qr_data_uri.split(",", 1)[1])
    from reportlab.lib.utils import ImageReader
    c.drawImage(ImageReader(io.BytesIO(qr_bytes)), width - 55 * mm, height - 75 * mm, 30 * mm, 30 * mm, preserveAspectRatio=True, mask='auto')
    c.setFont("Helvetica", 7)
    c.drawString(20 * mm, 22 * mm, f"Hash SHA-256: {hash_documento}")
    c.drawString(20 * mm, 18 * mm, f"Verificación: {verify_url}")
    c.drawString(20 * mm, 14 * mm, "Documento firmado digitalmente (Ed25519). La validez se confirma por QR/código de verificación.")
    c.showPage()
    c.save()
    return buf.getvalue()
