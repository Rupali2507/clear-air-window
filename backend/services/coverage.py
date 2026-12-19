"""
Coverage reporting over collected history (Roadmap Phase 2: audit #35).

Pure functions over observation / run lists, plus thin helpers that load them
from the store with Query calls (never Scans). Nothing here interpolates or
fills gaps: a missing hour is reported as missing.
"""

from datetime import datetime, timedelta, timezone
from statistics import median

from services.evidence import POLLUTANTS, parse_timestamp
from services.observation_store import query_readings, recent_runs

# Indian government monitors relayed through OpenAQ publish hourly values.
# This is only the yardstick for "expected"; the observed median interval is
# reported next to it so a different real cadence is visible.
DEFAULT_EXPECTED_INTERVAL_MINUTES = 60


def summarize_coverage(
    observations,
    start,
    end,
    expected_interval_minutes=DEFAULT_EXPECTED_INTERVAL_MINUTES,
):
    """
    Coverage of one station + pollutant over [start, end].

    observations: dicts with ``observed_at`` (ISO UTC), oldest or newest first.
    """
    times = sorted(
        parse_timestamp(o["observed_at"])
        for o in observations
        if parse_timestamp(o["observed_at"])
    )

    window_minutes = (end - start).total_seconds() / 60
    expected = max(1, int(window_minutes // expected_interval_minutes))

    intervals = [
        (b - a).total_seconds() / 60 for a, b in zip(times, times[1:])
    ]

    count = len(times)

    return {
        "window_start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "window_end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "observations": count,
        "expected_observations": expected,
        "expected_interval_minutes": expected_interval_minutes,
        # Capped at 100: more points than expected is not "extra coverage".
        "coverage_percent": round(min(1.0, count / expected) * 100, 1),
        "first_observed_at": times[0].strftime("%Y-%m-%dT%H:%M:%SZ") if times else None,
        "last_observed_at": times[-1].strftime("%Y-%m-%dT%H:%M:%SZ") if times else None,
        "last_observation_age_minutes": (
            round((end - times[-1]).total_seconds() / 60, 1) if times else None
        ),
        "median_interval_minutes": round(median(intervals), 1) if intervals else None,
        "largest_gap_minutes": round(max(intervals), 1) if intervals else None,
    }


def summarize_runs(runs):
    """Collection success over a list of run records."""
    total = len(runs)

    if not total:
        return {
            "runs": 0,
            "run_success_rate_percent": None,
            "station_success_rate_percent": None,
            "by_status": {},
            "last_run_at": None,
            "last_success_at": None,
        }

    by_status = {}
    for run in runs:
        by_status[run["status"]] = by_status.get(run["status"], 0) + 1

    attempted = sum(r.get("stations_attempted", 0) for r in runs)
    succeeded = sum(r.get("stations_succeeded", 0) for r in runs)

    ordered = sorted(runs, key=lambda r: r["started_at"], reverse=True)
    last_success = next((r for r in ordered if r["status"] == "success"), None)

    return {
        "runs": total,
        "run_success_rate_percent": round(by_status.get("success", 0) / total * 100, 1),
        "station_success_rate_percent": (
            round(succeeded / attempted * 100, 1) if attempted else None
        ),
        "by_status": by_status,
        "readings_new": sum(r.get("readings_new", 0) for r in runs),
        "readings_rejected": sum(r.get("readings_rejected", 0) for r in runs),
        "last_run_at": ordered[0]["started_at"],
        "last_success_at": last_success["started_at"] if last_success else None,
    }


# ---------- store-backed helpers ----------

def station_coverage(
    station_id,
    hours=168,
    now=None,
    expected_interval_minutes=DEFAULT_EXPECTED_INTERVAL_MINUTES,
    table=None,
):
    """Per-pollutant coverage for one station over the last ``hours``."""
    end = now or datetime.now(timezone.utc)
    start = end - timedelta(hours=hours)

    return {
        "station_id": str(station_id),
        "hours": hours,
        "by_pollutant": {
            pollutant: summarize_coverage(
                query_readings(station_id, pollutant, start, end, table=table),
                start,
                end,
                expected_interval_minutes,
            )
            for pollutant in POLLUTANTS
        },
    }


def collection_summary(hours=168, now=None, runs_table=None):
    """Run-level success rate over the last ``hours``."""
    end = now or datetime.now(timezone.utc)

    return {
        "hours": hours,
        **summarize_runs(
            recent_runs(end - timedelta(hours=hours), end, table=runs_table)
        ),
    }
