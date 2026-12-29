"""Local document parsing shared by upload validation and text ingestion."""

from io import BytesIO
from zipfile import ZipFile

import pymupdf
import pypdf
from bs4 import BeautifulSoup
from defusedxml import ElementTree

from src.errors import InvalidUploadError, UnreadableUploadError, UnsupportedUploadError, UploadTooLargeError
from src.services.upload_policy import compatible_media_type

WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TYPES = "{http://schemas.openxmlformats.org/package/2006/content-types}"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def docx_text(content: bytes, expanded_limit: int) -> str:
    if not content.startswith(b"PK"):
        raise UnsupportedUploadError("Content does not match the DOCX extension.")
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 10000 or sum(item.file_size for item in entries) > expanded_limit:
                raise UploadTooLargeError("Expanded DOCX exceeds the processing limit.")
            if any(item.flag_bits & 1 for item in entries):
                raise UnreadableUploadError("Encrypted DOCX is unsupported.")
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise UnreadableUploadError("DOCX contains duplicate archive entries.")
            if not {"[Content_Types].xml", "word/document.xml"}.issubset(names):
                raise UnsupportedUploadError("Archive is not a DOCX document.")
            if archive.testzip() is not None:
                raise UnreadableUploadError("DOCX archive is corrupt.")
            types = ElementTree.fromstring(archive.read("[Content_Types].xml"))
            valid_type = any(
                node.get("PartName") == "/word/document.xml" and node.get("ContentType") == DOCX_TYPE
                for node in types.findall(TYPES + "Override")
            )
            root = ElementTree.fromstring(archive.read("word/document.xml"))
            if not valid_type or root.tag != WORD + "document" or root.find(WORD + "body") is None:
                raise UnreadableUploadError("DOCX structure is invalid.")
            return "\n".join(
                "".join(node.text or "" for node in paragraph.iter(WORD + "t"))
                for paragraph in root.iter(WORD + "p")
            )
    except InvalidUploadError:
        raise
    except Exception as exc:
        raise UnreadableUploadError("DOCX could not be read.") from exc


def html_text(content: bytes) -> str:
    try:
        soup = BeautifulSoup(content, "html.parser")
        if soup.contains_replacement_characters:
            raise UnreadableUploadError("HTML could not be decoded.")
        if "\x00" in str(soup) or not soup.find([
            "html", "head", "body", "title", "main", "article", "section", "div", "p",
            "span", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table",
            "pre", "blockquote", "a", "br", "img", "header", "footer", "strong", "em",
        ]):
            raise UnsupportedUploadError("Content does not match the HTML extension.")
        for node in soup(["script", "style", "template"]):
            node.decompose()
        return soup.get_text(separator="\n", strip=True)
    except InvalidUploadError:
        raise
    except Exception as exc:
        raise UnreadableUploadError("HTML could not be read.") from exc


def validate_document(content: bytes, extension: str, media_type: str | None, expanded_limit: int) -> None:
    if not compatible_media_type(extension, media_type):
        raise UnsupportedUploadError("Declared media type does not match the file format.")
    if extension == ".docx":
        docx_text(content, expanded_limit)
    elif extension == ".html":
        html_text(content)
    else:
        if not content.lstrip().startswith(b"%PDF-"):
            raise UnsupportedUploadError("Content does not match the PDF extension.")
        try:
            with pymupdf.open(stream=content, filetype="pdf") as pdf:
                if not pdf.is_pdf or pdf.needs_pass or len(pdf) == 0:
                    raise UnreadableUploadError("PDF is unreadable or password-protected.")
            reader = pypdf.PdfReader(BytesIO(content))
            if reader.is_encrypted or not reader.pages:
                raise UnreadableUploadError("PDF is unreadable or password-protected.")
        except InvalidUploadError:
            raise
        except Exception as exc:
            raise UnreadableUploadError("PDF could not be read.") from exc
