"""외부에서 받은 시각 문자열을 한국 시간으로 바꾼다."""
import re
from datetime import datetime

from .models import KST

DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")


def parse_due(text) -> datetime | None:
    """날짜만 있으면 그날 23:59, 오프셋이 없으면 한국 시간. 빈 값은 None."""
    if not text:
        return None
    moment = datetime.fromisoformat(text)
    if DATE_ONLY.fullmatch(text):
        moment = moment.replace(hour=23, minute=59)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=KST)
    return moment.astimezone(KST)
