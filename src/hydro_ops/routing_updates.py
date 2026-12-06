"""Identify routing days affected by revised calendar-day CHRTOUT collections."""
from datetime import date, timedelta
from pathlib import Path


def affected_months(receipts, start, old_end, end):
    """A revised 00–23 file can affect both its own day and the preceding UTC day."""
    start, old_end, end = map(date.fromisoformat, (start, old_end, end))
    if end < old_end:
        raise ValueError('Routing coverage would regress')
    days = set()
    for item in receipts:
        path = Path(item['path'])
        stat = path.stat()  # Missing inputs are errors, never silently ignored.
        if stat.st_size != item['size'] or stat.st_mtime_ns != item['mtime_ns']:
            stamp = path.name[:8]
            day = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))
            days.update((day-timedelta(days=1), day))
    day = old_end+timedelta(days=1)
    while day <= end:
        days.add(day)
        day += timedelta(days=1)
    return sorted({d.strftime('%Y-%m') for d in days if start <= d <= end})
