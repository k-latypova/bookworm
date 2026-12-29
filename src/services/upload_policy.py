"""Shared upload contract for validation and document loader selection."""

import re
import unicodedata
from pathlib import Path
from types import MappingProxyType

from src.errors import InvalidUploadError, UnsupportedUploadError, UploadTooLargeError
SUPPORTED_MEDIA_TYPES = MappingProxyType({
    ".pdf": frozenset({"application/pdf"}),
    ".docx": frozenset({
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
    }),
    ".html": frozenset({"text/html"}),
})
GENERIC_MEDIA_TYPE = "application/octet-stream"


def canonical_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def compatible_media_type(extension: str, media_type: str | None) -> bool:
    allowed = SUPPORTED_MEDIA_TYPES.get(extension)
    if allowed is None:
        return False
    declared = (media_type or "").split(";", 1)[0].strip().lower()
    return not declared or declared == GENERIC_MEDIA_TYPE or declared in allowed


def validate_filename(filename: str | None) -> str:
    if not filename or not filename.strip():
        raise InvalidUploadError("Filename is required.")
    if (
        any(character in '<>:"/\\|?*' for character in filename)
        or any(unicodedata.category(character) in {"Cc", "Cs"} for character in filename)
        or filename.endswith((" ", "."))
        or re.fullmatch(
            r"(?i)(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])",
            filename.split(".")[0].rstrip(),
        )
    ):
        raise InvalidUploadError("Filename contains an unsafe path or reserved name.")
    # Keep the original display name alongside a UUID within common filesystem limits.
    if len(filename.encode("utf-8")) + 37 > 255:
        raise InvalidUploadError("Filename is too long.")
    extension = canonical_extension(filename)
    if extension not in SUPPORTED_MEDIA_TYPES:
        raise UnsupportedUploadError("Supported file formats are PDF, DOCX and HTML.")
    return extension


def check_upload_size(size: int, maximum: int) -> None:
    if size > maximum:
        raise UploadTooLargeError(f"File exceeds the {maximum}-byte upload limit.")


def validate_upload_input(filename: str | None, content: bytes, maximum: int) -> str:
    extension = validate_filename(filename)
    check_upload_size(len(content), maximum)
    if not content:
        raise InvalidUploadError("Uploaded file is empty.")
    return extension
