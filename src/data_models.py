from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Message:
    id: int
    book_id: int
    page_num: int
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    chapter_num: Optional[int] = None
    highlight_start: Optional[int] = None
    highlight_end: Optional[int] = None

