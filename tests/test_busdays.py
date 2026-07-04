from datetime import date

from auditor.busdays import add_months, business_days_between, federal_holidays


def test_saturday_counts_sunday_does_not():
    # Delivered Fri 2025-05-09, closing Mon 2025-05-12:
    # Sat 10 counts (#1), Sun 11 skipped, Mon 12 counts (#2)
    count, log = business_days_between(date(2025, 5, 9), date(2025, 5, 12))
    assert count == 2
    assert [r["counted"] for r in log] == [True, False, True]
    assert log[1]["reason"] == "Sunday"


def test_federal_holiday_skipped_by_name():
    # Delivered Wed 2025-07-02, closing Sat 2025-07-05:
    # Thu 3 (#1), Fri 4 = Independence Day skipped, Sat 5 (#2)
    count, log = business_days_between(date(2025, 7, 2), date(2025, 7, 5))
    assert count == 2
    assert log[1]["counted"] is False
    assert "Independence" in log[1]["reason"]


def test_three_day_waiting_period_boundary():
    # Received Monday -> Tue(1) Wed(2) Thu(3): closing Thursday = 3 (compliant)
    count, _ = business_days_between(date(2025, 5, 12), date(2025, 5, 15))
    assert count == 3
    # closing Friday = 4
    count, _ = business_days_between(date(2025, 5, 12), date(2025, 5, 16))
    assert count == 4


def test_holidays_include_juneteenth_and_observed_rules_not_applied():
    h = federal_holidays(2026)
    assert date(2026, 6, 19) in h
    # July 4, 2026 is a Saturday; the statutory date itself is the excluded day.
    assert date(2026, 7, 4) in h
    assert date(2026, 7, 3) not in h


def test_add_months_clamps_day():
    assert add_months(date(2025, 1, 31), 1) == date(2025, 2, 28)
    assert add_months(date(2025, 5, 16), 180) == date(2040, 5, 16)
