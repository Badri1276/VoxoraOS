"""Safe text extraction for the file types accepted by the Knowledge Base."""

from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_DOCUMENT_PAGES = 150
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".txt", ".md", ".csv", ".pdf", ".docx"}


class DocumentExtractionError(ValueError):
    pass


def extract_document_text(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.casefold()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise DocumentExtractionError("Upload a TXT, Markdown, CSV, PDF, or DOCX file.")
    if not data:
        raise DocumentExtractionError("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentExtractionError("The maximum upload size is 10 MB.")

    if suffix in {".txt", ".md"}:
        try:
            return data.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise DocumentExtractionError("Text files must use UTF-8 encoding.") from exc

    if suffix == ".csv":
        try:
            text = data.decode("utf-8-sig", errors="strict")
            rows = csv.reader(io.StringIO(text))
            return "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)
        except (UnicodeDecodeError, csv.Error) as exc:
            raise DocumentExtractionError("The CSV file could not be read as UTF-8.") from exc

    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise DocumentExtractionError("The uploaded file is not a valid PDF.")
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise DocumentExtractionError("Password-protected PDFs are not supported.")
            if len(reader.pages) > MAX_DOCUMENT_PAGES:
                raise DocumentExtractionError("PDFs can contain up to 150 pages.")
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except DocumentExtractionError:
            raise
        except Exception as exc:
            raise DocumentExtractionError("The PDF could not be read.") from exc

    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if (
                    len(entries) > 5_000
                    or sum(entry.file_size for entry in entries) > MAX_DOCX_UNCOMPRESSED_BYTES
                    or "word/document.xml" not in {entry.filename for entry in entries}
                ):
                    raise DocumentExtractionError("The DOCX file is invalid or too large to extract.")
            from docx import Document

            document = Document(io.BytesIO(data))
            text_parts = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    text_parts.append(" | ".join(cell.text for cell in row.cells))
            return "\n".join(part for part in text_parts if part.strip())
        except DocumentExtractionError:
            raise
        except Exception as exc:
            raise DocumentExtractionError("The DOCX file could not be read.") from exc

    raise DocumentExtractionError("This file type is not supported.")
