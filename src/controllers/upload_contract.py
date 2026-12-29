"""OpenAPI contract for staged upload validation implementation."""

from pydantic import BaseModel

from src.services.upload_policy import SUPPORTED_MEDIA_TYPES


class UploadErrorResponse(BaseModel):
    detail: str


UPLOAD_RESPONSES = {
    status: {
        "model": UploadErrorResponse,
        "description": description,
        "content": {"application/json": {"example": {"detail": detail}}},
    }
    for status, description, detail in (
        (400, "Empty file, missing filename, or unsafe filename", "Uploaded file is empty."),
        (413, "File exceeds MAX_UPLOAD_BYTES or DOCX expansion exceeds MAX_DOCX_EXPANDED_BYTES",
         "File exceeds the configured upload limit."),
        (415, "Unsupported extension, media type, or content mismatch",
         "Supported file formats are PDF, DOCX and HTML."),
        (500, "Unexpected upload or persistence failure", "Unable to save the uploaded book."),
    )
}

class UploadRequestErrorResponse(BaseModel):
    detail: list[dict]


UPLOAD_RESPONSES[422] = {
    "model": UploadErrorResponse | UploadRequestErrorResponse,
    "description": "Missing file field or an unreadable or password-protected document",
    "content": {"application/json": {
        "examples": {
            "missing_file": {"value": {"detail": [
                {"loc": ["body", "file"], "msg": "Field required", "type": "missing"},
            ]}},
            "unreadable_document": {"value": {"detail": "Document could not be read."}},
        },
    }},
}

UPLOAD_DESCRIPTION = (
    "Upload a book using the multipart field file. "
    f"Supported extensions are {', '.join(SUPPORTED_MEDIA_TYPES)} (case-insensitive). "
    "Declared media types must match the extension. A missing media type or "
    "application/octet-stream requires successful content validation. "
    "MAX_UPLOAD_BYTES configures the file size limit. "
    "The response includes indexed, indicating whether indexing completed."
)
