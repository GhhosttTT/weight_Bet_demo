"""Time boundaries shared by plan write operations."""

from datetime import datetime, timezone


def plan_has_ended(end_date: datetime, at: datetime) -> bool:
    """Use the existing settlement cutoff, interpreting naive database dates as UTC."""
    def utc(value: datetime) -> datetime:
        return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)

    return utc(at) >= utc(end_date)
