"""Africa/Lagos calendar boundaries for ops and earnings figures.

RouteFlow operates in Abuja, so "today" in the admin overview and rider
earnings means the Lagos calendar day, not the UTC day. Stored
timestamps stay timezone-aware UTC; only the boundary calculation is
local.
"""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")


def aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def lagos_day_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """UTC instants for [Lagos midnight today, Lagos midnight tomorrow)."""
    current = (now or datetime.now(UTC)).astimezone(LAGOS)
    start_local = current.replace(hour=0, minute=0, second=0, microsecond=0)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def lagos_period_starts(
    now: datetime | None = None,
) -> tuple[datetime, datetime, datetime]:
    """UTC instants for Lagos today, this week (Monday), and this month."""
    current = (now or datetime.now(UTC)).astimezone(LAGOS)
    today_local = current.replace(hour=0, minute=0, second=0, microsecond=0)
    week_local = today_local - timedelta(days=today_local.weekday())
    month_local = today_local.replace(day=1)
    return (
        today_local.astimezone(UTC),
        week_local.astimezone(UTC),
        month_local.astimezone(UTC),
    )


def in_window(value: datetime | None, start: datetime, end: datetime) -> bool:
    moment = aware(value)
    return moment is not None and start <= moment < end
