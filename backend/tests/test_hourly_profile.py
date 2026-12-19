from datetime import datetime, timedelta, timezone

from services.hourly_profile import LOCAL_TZ, best_window, build_profile

SHAPE = {h: 150 for h in range(24)}
SHAPE.update({h: 130 for h in range(6, 10)})
SHAPE.update({h: 100 for h in range(10, 12)})
SHAPE.update({h: 70 for h in range(12, 16)})    # midday dip
SHAPE.update({h: 110 for h in range(16, 20)})


def make_series(days):
    start = datetime(2026, 12, 1, tzinfo=LOCAL_TZ)
    out = []
    for d in range(days):
        for h in range(24):
            ts = (start + timedelta(days=d, hours=h)).astimezone(timezone.utc)
            out.append((ts, float(SHAPE[h])))
    return out


def test_midday_window_is_best():
    profile, days = build_profile(make_series(10))
    assert days == 10
    best = best_window(profile)[0]
    assert 12 <= best["start_hour"] <= 14
    assert best["median"] == 70.0


def test_hours_with_too_few_days_are_skipped():
    profile, _ = build_profile(make_series(3))
    assert best_window(profile) == []


def test_buckets_use_local_time_not_utc():
    profile, _ = build_profile(make_series(6))
    assert profile[13]["median"] == 70.0