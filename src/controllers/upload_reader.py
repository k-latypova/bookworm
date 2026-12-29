from fastapi import UploadFile

from src.services.upload_policy import check_upload_size


async def read_upload(file: UploadFile, maximum: int) -> bytes:
    content = bytearray()
    while True:
        # Read at most one byte beyond the limit to detect oversized uploads.
        chunk = await file.read(min(64 * 1024, maximum - len(content) + 1))
        if not chunk:
            return bytes(content)
        check_upload_size(len(content) + len(chunk), maximum)
        content.extend(chunk)
