"""Explicit PRISM sample membership for aligned constraints and diagnostics.

PRISM dates label noon-ending days. Accumulations use right endpoints;
instantaneous samples require a separately stated sampling convention.
"""
from datetime import UTC, date, datetime, time, timedelta


def window_samples(day: date, *, kind: str) -> tuple[datetime, ...]:
    """Return 24 UTC samples, without conflating state and accumulation semantics."""
    if kind not in {"precipitation_interval_end", "temperature_instantaneous_right",
                    "temperature_instantaneous_left"}:
        raise ValueError(f"Unknown PRISM sampling convention: {kind}")
    end = datetime.combine(day, time(12), tzinfo=UTC)
    first = end - timedelta(hours=24 if kind == "temperature_instantaneous_left" else 23)
    return tuple(first + timedelta(hours=i) for i in range(24))


def precipitation_day(valid_time: datetime) -> date:
    """Label of the PRISM total owning an hourly accumulation endpoint."""
    if valid_time.tzinfo is None or valid_time.utcoffset() != timedelta(0):
        raise ValueError("Require explicit UTC timestamps")
    if valid_time.minute or valid_time.second or valid_time.microsecond:
        raise ValueError("Require whole-hour endpoints")
    return (valid_time - timedelta(hours=13)).date() + timedelta(days=1)
