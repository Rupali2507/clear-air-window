"""Hour-of-day PM profile built from stored readings (Task 1)."""
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import mean, median
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Asia/Kolkata")
MIN_DAYS_PER_HOUR = 5      # an hour needs this many distinct days to be usable
MIN_DAYS_OVERALL = 3       # below this, we report insufficient history
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

_table = None


def _readings_table():
    global _table
    if _table is None:
        import boto3
        region = (os.environ.get("AWS_REGION")
                  or os.environ.get("AWS_DEFAULT_REGION")
                  or "ap-southeast-2")
        _table = boto3.resource("dynamodb", region_name=region).Table(
            os.environ.get("READINGS_TABLE", "ClearAirReadings"))
    return _table

def _percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    pos = (len(sorted_vals) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def fetch_series(station_id, pollutant="pm25", days=14, table=None, now=None):
    """Return [(observed_at_utc, value)] for one station and pollutant."""
    import boto3
    from boto3.dynamodb.conditions import Key

    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=days)
    if table is None:
      table = _readings_table()

    kwargs = {
        "KeyConditionExpression": Key("station_id").eq(str(station_id))
        & Key("sk").between(
            f"{pollutant}#{start.strftime(TS_FORMAT)}",
            f"{pollutant}#{now.strftime(TS_FORMAT)}",
        )
    }
    series = []
    while True:
        resp = table.query(**kwargs)
        for item in resp.get("Items", []):
            ts = datetime.strptime(item["observed_at"], TS_FORMAT).replace(
                tzinfo=timezone.utc)
            series.append((ts, float(item["value"])))
        if "LastEvaluatedKey" not in resp:
            break
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
    return series


def build_profile(series, tz=LOCAL_TZ):
    """Bucket readings by local hour of day.

    Each (hour, date) pair is averaged first, so a day with extra readings
    does not outweigh other days. Returns (profile, days_of_history).
    """
    by_hour = defaultdict(lambda: defaultdict(list))
    for ts, value in series:
        local = ts.astimezone(tz)
        by_hour[local.hour][local.date()].append(value)

    profile, all_days = {}, set()
    for hour, per_day in by_hour.items():
        day_values = sorted(mean(v) for v in per_day.values())
        all_days.update(per_day.keys())
        profile[hour] = {
            "median": round(median(day_values), 1),
            "p75": round(_percentile(day_values, 0.75), 1),
            "days": len(day_values),
        }
    return profile, len(all_days)


def best_window(profile, start_hour=6, end_hour=19, width=2,
                min_days=MIN_DAYS_PER_HOUR):
    """All usable windows inside practice hours, best (lowest median) first."""
    candidates = []
    for h in range(start_hour, end_hour - width + 1):
        hours = range(h, h + width)
        if not all(x in profile and profile[x]["days"] >= min_days
                   for x in hours):
            continue
        candidates.append({
            "start_hour": h,
            "end_hour": h + width,
            "median": round(mean(profile[x]["median"] for x in hours), 1),
            "p75": round(mean(profile[x]["p75"] for x in hours), 1),
            "min_days": min(profile[x]["days"] for x in hours),
        })
    candidates.sort(key=lambda c: (c["median"], c["start_hour"]))
    return candidates


def profile_for_station(station_id, pollutant="pm25", days=14, table=None,
                        now=None, **window_kwargs):
    series = fetch_series(station_id, pollutant, days, table, now)
    profile, days_of_history = build_profile(series)
    result = {
        "station_id": str(station_id),
        "pollutant": pollutant,
        "observations": len(series),
        "days_of_history": days_of_history,
        "profile": profile,
        "best_window": None,
        "runner_up": None,
        "status": "insufficient_history",
    }
    if days_of_history < MIN_DAYS_OVERALL:
        return result
    candidates = best_window(profile, **window_kwargs)
    if not candidates:
        return result
    best = candidates[0]
    result["best_window"] = best
    result["runner_up"] = next(
        (c for c in candidates[1:]
         if c["end_hour"] <= best["start_hour"]
         or c["start_hour"] >= best["end_hour"]),
        None,
    )
    result["status"] = "ok"
    return result


if __name__ == "__main__":
    import json
    import sys

    station = sys.argv[1]
    pollutant = sys.argv[2] if len(sys.argv) > 2 else "pm25"
    print(json.dumps(profile_for_station(station, pollutant), indent=2))