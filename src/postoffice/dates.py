"""Date parsing and display helpers for Postoffice."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Optional

from bbsengine6 import util


def as_datetime(value: Any) -> Optional[datetime]:
    """Normalize common Postoffice/IMAP date values to a datetime instance."""
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None

    text = value.strip()
    try:
        return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except (TypeError, ValueError, OverflowError):
        return None


def format_datestamp(value: Any) -> str:
    """Format a date with bbsengine6, always passing a datetime instance."""
    parsed = as_datetime(value)
    if parsed is None:
        return ""
    return util.datestamp(parsed)
