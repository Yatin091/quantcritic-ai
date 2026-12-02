"""Common next-open entry constraints; never gate open-position management."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from .schedule_days import DAYS

DAY = 86400000


class EntryPolicy:
    def __init__(self, strategy):
        self.days = strategy.effective_weekdays()
        self.cap = strategy.effective_daily_limit()
        self.window = strategy.trading_window
        self.zone = ZoneInfo(self.window.timezone) if self.window else None
        self.counts = {}

    def in_window(self, timestamp):
        if not self.window:
            return True
        local = (
            datetime.fromtimestamp(timestamp / 1000, timezone.utc)
            .astimezone(self.zone)
            .strftime("%H:%M")
        )
        w = self.window
        return (
            w.start <= local < w.end
            if w.start < w.end
            else local >= w.start or local < w.end
        )

    def reason(self, timestamp):
        day = timestamp // DAY
        if self.days is not None and DAYS[(day + 3) % 7] not in self.days:
            return "weekday_excluded"
        if not self.in_window(timestamp):
            return "session_excluded"
        if self.cap is not None and self.counts.get(day, 0) >= self.cap:
            return "daily_limit"
        return None

    def record(self, timestamp):
        day = timestamp // DAY
        self.counts[day] = self.counts.get(day, 0) + 1
