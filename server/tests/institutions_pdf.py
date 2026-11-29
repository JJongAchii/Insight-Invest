"""Small PDFs for the institutions tests, built with pypdf only."""

from __future__ import annotations

import io

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(pages: list[str], *, title: str = "", aes_password: str | None = None) -> bytes:
    """One page per string, drawn in Helvetica; empty strings give pages without text."""
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    for text in pages:
        page = writer.add_blank_page(width=612, height=792)
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 72 712 Td ({_escape(text)}) Tj ET".encode() if text else b"")
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
    if title:
        writer.add_metadata({"/Title": title})
    if aes_password is not None:
        writer.encrypt(user_password=aes_password, algorithm="AES-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def wrap_in_upload_envelope(
    pdf: bytes, boundary: str = "94c33bf5-c2d0-4469-af69-29916b4cf90c"
) -> bytes:
    """The multipart upload envelope Wells Fargo's storage serves around its PDFs."""
    head = (
        f"--{boundary}\r\nContent-Type: application/octet-stream\r\n"
        "Content-Disposition: form-data; name=x.pdf; filename=x.pdf\r\n\r\n"
    ).encode()
    return head + pdf + f"\r\n--{boundary}--\r\n".encode()
