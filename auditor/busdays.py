"""Business-day math for the CD waiting-period check (Rule P4-3).

Business day here follows the TILA/Reg Z "precise" definition used for the
Closing Disclosure waiting period: all calendar days except Sundays and the
legal public holidays specified in 5 U.S.C. 6103(a). The statutory holiday
date itself is excluded (no shift to an observed weekday) — the report prints
the day-by-day math including which days were skipped and why, so the auditor
can verify the count by hand.
"""

from __future__ import annotations

from datetime import date, timedelta

HOLIDAY_NAMES = {
    "new_years": "New Year's Day",
    "mlk": "Birthday of Martin Luther King, Jr.",
    "washington": "Washington's Birthday",
    "memorial": "Memorial Day",
    "juneteenth": "Juneteenth National Independence Day",
    "independence": "Independence Day",
    "labor": "Labor Day",
    "columbus": "Columbus Day",
    "veterans": "Veterans Day",
    "thanksgiving": "Thanksgiving Day",
    "christmas": "Christmas Day",
}


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        d = date(year, 12, 31)
    else:
        d = date(year, month + 1, 1) - timedelta(days=1)
    offset = (d.weekday() - weekday) % 7
    return d - timedelta(days=offset)


def federal_holidays(year: int) -> dict[date, str]:
    """Legal public holidays (5 U.S.C. 6103(a)), statutory dates."""
    return {
        date(year, 1, 1): HOLIDAY_NAMES["new_years"],
        _nth_weekday(year, 1, 0, 3): HOLIDAY_NAMES["mlk"],
        _nth_weekday(year, 2, 0, 3): HOLIDAY_NAMES["washington"],
        _last_weekday(year, 5, 0): HOLIDAY_NAMES["memorial"],
        date(year, 6, 19): HOLIDAY_NAMES["juneteenth"],
        date(year, 7, 4): HOLIDAY_NAMES["independence"],
        _nth_weekday(year, 9, 0, 1): HOLIDAY_NAMES["labor"],
        _nth_weekday(year, 10, 0, 2): HOLIDAY_NAMES["columbus"],
        date(year, 11, 11): HOLIDAY_NAMES["veterans"],
        _nth_weekday(year, 11, 3, 4): HOLIDAY_NAMES["thanksgiving"],
        date(year, 12, 25): HOLIDAY_NAMES["christmas"],
    }


def day_status(d: date, holidays: dict[date, str]) -> tuple[bool, str]:
    """(is_business_day, reason)."""
    if d.weekday() == 6:
        return False, "Sunday"
    if d in holidays:
        return False, holidays[d]
    return True, "business day"


def business_days_between(delivery: date, closing: date) -> tuple[int, list[dict]]:
    """Count business days after `delivery` through `closing` inclusive.

    Under the waiting-period convention, consummation on the 3rd business day
    following receipt satisfies "3+ business days" (e.g. received Monday ->
    Tuesday(1), Wednesday(2), Thursday(3): closing Thursday counts 3).

    Returns (count, day_log) where day_log lists every calendar day in the
    span with whether it counted and why not if it didn't.
    """
    if closing < delivery:
        return 0, []
    holidays: dict[date, str] = {}
    for y in range(delivery.year, closing.year + 1):
        holidays.update(federal_holidays(y))
    log: list[dict] = []
    count = 0
    d = delivery + timedelta(days=1)
    while d <= closing:
        is_bd, reason = day_status(d, holidays)
        if is_bd:
            count += 1
            log.append({"date": d, "counted": True, "n": count, "reason": reason})
        else:
            log.append({"date": d, "counted": False, "n": None, "reason": reason})
        d += timedelta(days=1)
    return count, log


def format_day_log(delivery: date, closing: date, count: int, log: list[dict],
                   delivery_label: str = "CD delivered") -> str:
    """Human-checkable day-by-day math for the report."""
    lines = [
        f"{delivery_label}: {delivery.strftime('%A, %B %d, %Y')}",
        f"Closing: {closing.strftime('%A, %B %d, %Y')}",
        "Counting business days after delivery through closing "
        "(all days except Sundays and federal holidays):",
    ]
    for row in log:
        ds = row["date"].strftime("%a %b %d, %Y")
        if row["counted"]:
            lines.append(f"  {ds}  -> business day #{row['n']}")
        else:
            lines.append(f"  {ds}  -> not counted ({row['reason']})")
    lines.append(f"Total: {count} business day(s) between CD delivery and closing.")
    return "\n".join(lines)


def add_months(d: date, months: int) -> date:
    """Calendar-month addition, clamping the day (Jan 31 + 1mo -> Feb 28/29)."""
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    # clamp day to end of month
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    raise ValueError("unreachable")
