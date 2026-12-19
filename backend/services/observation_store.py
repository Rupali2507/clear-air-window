"""
Historical observation store (Roadmap Phase 2: audit #30, #32, #33, #34).

Record model
------------
One DynamoDB item per POLLUTANT OBSERVATION, so PM2.5 and PM10 each keep
their own timestamp and neither can overwrite the other.

    Table  ClearAirReadings
    PK     station_id   (S)   e.g. "5528"
    SK     sk           (S)   "<pollutant>#<observed_at UTC, ISO-8601 Z>"
                              e.g. "pm25#2026-12-19T06:30:00Z"

Because the sort key starts with the pollutant and the timestamp is a
fixed-width UTC string, every query the product needs is a single-partition
Query (never a Scan):

    station + pollutant + time window   -> sk BETWEEN "pm25#<from>" AND "pm25#<to>"
    latest N for a station + pollutant  -> sk begins_with "pm25#", newest first, Limit N
    all history of a station            -> one Query per pollutant

Items are immutable and idempotent: an observation is written once
(conditional put). Re-collecting the same hourly value is a harmless
"duplicate", which is also how the collector tells NEW observations from
repeats when it measures coverage.

Retention
---------
Every item carries ``expires_at`` (epoch seconds) for DynamoDB TTL. See
docs/phase2-decisions.md for the retention reasoning.

Run records
-----------
    Table  ClearAirCollectionRuns
    PK     job          (S)   "collector"
    SK     started_at   (S)   ISO-8601 UTC

One item per collection run (see services/collector.py).
"""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from services.evidence import POLLUTANTS, SOURCE_NAME, parse_timestamp

READINGS_TABLE = os.getenv("READINGS_TABLE", "ClearAirReadings")
RUNS_TABLE = os.getenv("RUNS_TABLE", "ClearAirCollectionRuns")
REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "ap-southeast-2"

# Raw observations are small (a few hundred bytes), so a year of hourly
# data for a few dozen stations costs pennies. Kept long enough for the
# Phase 7 pattern analysis. Override with RETENTION_DAYS.
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "365"))

# Run records are tiny; keep them as long as the readings they describe.
RUN_RETENTION_DAYS = int(os.getenv("RUN_RETENTION_DAYS", str(RETENTION_DAYS)))

JOB_NAME = "collector"

WRITE_NEW = "new"
WRITE_DUPLICATE = "duplicate"

_tables = {}


def _get_table(name):
    """Lazily create the table handle (keeps imports free of AWS calls)."""
    if name not in _tables:
        _tables[name] = boto3.resource("dynamodb", region_name=REGION).Table(name)
    return _tables[name]


def readings_table():
    return _get_table(READINGS_TABLE)


def runs_table():
    return _get_table(RUNS_TABLE)


# ---------- keys and conversion ----------

def normalise_timestamp(timestamp):
    """
    Canonical UTC form "YYYY-MM-DDTHH:MM:SSZ". Fixed width, so string order
    equals time order, which the sort key and BETWEEN queries rely on.
    """
    parsed = timestamp if isinstance(timestamp, datetime) else parse_timestamp(timestamp)

    if parsed is None or parsed.tzinfo is None:
        raise ValueError(f"unusable timestamp: {timestamp!r}")

    return parsed.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_sort_key(pollutant, observed_at):
    return f"{pollutant}#{normalise_timestamp(observed_at)}"


def _to_decimal(value):
    return Decimal(str(value))


def _from_decimal(value):
    """Decimal -> int/float, recursively (DynamoDB returns Decimals)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)

    if isinstance(value, list):
        return [_from_decimal(v) for v in value]

    if isinstance(value, dict):
        return {k: _from_decimal(v) for k, v in value.items()}

    return value


def _dynamo_safe(value):
    """float -> Decimal, recursively (DynamoDB rejects Python floats)."""
    if isinstance(value, float):
        return Decimal(str(value))

    if isinstance(value, list):
        return [_dynamo_safe(v) for v in value]

    if isinstance(value, dict):
        return {k: _dynamo_safe(v) for k, v in value.items() if v is not None}

    return value


def _epoch(moment):
    return int(moment.timestamp())


def build_reading_item(
    station_id,
    station_name,
    pollutant,
    reading,
    collected_at=None,
    collected_by="collector",
    retention_days=None,
):
    """One storable item for ONE pollutant observation (raw value kept as received)."""
    collected_at = collected_at or datetime.now(timezone.utc)
    observed_at = normalise_timestamp(reading["observed_at"])
    observed_dt = parse_timestamp(observed_at)

    days = RETENTION_DAYS if retention_days is None else retention_days

    lag_minutes = max(0.0, (collected_at - observed_dt).total_seconds() / 60)

    return {
        "station_id": str(station_id),
        "sk": f"{pollutant}#{observed_at}",
        "pollutant": pollutant,
        "value": _to_decimal(reading["value"]),
        "unit": reading["unit"],
        "observed_at": observed_at,
        "station_name": station_name,
        "source": SOURCE_NAME,
        "collected_at": collected_at.astimezone(timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        "lag_minutes": _to_decimal(round(lag_minutes, 1)),
        "collected_by": collected_by,
        # DynamoDB TTL attribute (epoch seconds). Based on the observation's
        # own age so retention means "how old data may get".
        "expires_at": _epoch(observed_dt + timedelta(days=days)),
    }


def build_items_from_observation(observation, collected_at=None, collected_by="collector"):
    """
    Fan one station observation ({"station_id", "station_name", "pm25", "pm10"},
    each pollutant a validated reading or None) out to one item per pollutant.
    """
    items = []

    for pollutant in POLLUTANTS:
        reading = observation.get(pollutant)

        if not reading:
            continue

        items.append(
            build_reading_item(
                observation["station_id"],
                observation.get("station_name"),
                pollutant,
                reading,
                collected_at=collected_at,
                collected_by=collected_by,
            )
        )

    return items


# ---------- writes ----------

def write_reading(item, table=None):
    """
    Store one observation if it is not already stored.
    Returns WRITE_NEW or WRITE_DUPLICATE; raises on any other error.
    """
    table = table or readings_table()

    try:
        table.put_item(
            Item=item,
            ConditionExpression="attribute_not_exists(station_id)",
        )
    except ClientError as error:
        if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return WRITE_DUPLICATE
        raise

    return WRITE_NEW


def write_readings(items, table=None):
    """
    Write many items, never letting one failure hide the rest.
    Returns {"new", "duplicate", "failed", "errors"}.
    """
    table = table or readings_table()

    result = {"new": 0, "duplicate": 0, "failed": 0, "errors": []}

    for item in items:
        try:
            outcome = write_reading(item, table)
        except Exception as error:
            result["failed"] += 1

            if len(result["errors"]) < 5:
                result["errors"].append(
                    f"{item['station_id']}/{item['sk']}: "
                    f"{type(error).__name__}: {str(error)[:150]}"
                )

            continue

        result[outcome] += 1

    return result


# ---------- reads (all Query, never Scan) ----------

def _public(item):
    return {
        "station_id": item["station_id"],
        "station_name": item.get("station_name"),
        "pollutant": item["pollutant"],
        "value": _from_decimal(item["value"]),
        "unit": item["unit"],
        "observed_at": item["observed_at"],
        "collected_at": item.get("collected_at"),
        "lag_minutes": _from_decimal(item.get("lag_minutes")),
        "collected_by": item.get("collected_by"),
        "source": item.get("source", SOURCE_NAME),
    }


def _query_all(table, **kwargs):
    items = []

    while True:
        response = table.query(**kwargs)
        items.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")
        limit = kwargs.get("Limit")

        if not last_key or (limit is not None and len(items) >= limit):
            break

        kwargs["ExclusiveStartKey"] = last_key

    return items


def query_readings(station_id, pollutant, start, end, table=None):
    """
    Observations for one station and pollutant between ``start`` and ``end``
    (inclusive), oldest first. A single-partition Query.
    """
    table = table or readings_table()

    items = _query_all(
        table,
        KeyConditionExpression=(
            Key("station_id").eq(str(station_id))
            & Key("sk").between(
                build_sort_key(pollutant, start),
                build_sort_key(pollutant, end),
            )
        ),
        ScanIndexForward=True,
    )

    return [_public(item) for item in items]


def latest_readings(station_id, pollutant, count=10, table=None):
    """The newest ``count`` observations for a station and pollutant, newest first."""
    table = table or readings_table()

    items = _query_all(
        table,
        KeyConditionExpression=(
            Key("station_id").eq(str(station_id))
            & Key("sk").begins_with(f"{pollutant}#")
        ),
        ScanIndexForward=False,
        Limit=count,
    )

    return [_public(item) for item in items[:count]]


# ---------- collection run records ----------

def record_run(run, table=None):
    """Persist one collection-run record. ``run`` needs ``started_at`` (ISO UTC)."""
    table = table or runs_table()

    started = parse_timestamp(run["started_at"])

    item = {
        "job": JOB_NAME,
        "started_at": normalise_timestamp(started),
        "expires_at": _epoch(started + timedelta(days=RUN_RETENTION_DAYS)),
    }

    for key, value in run.items():
        if key in item or value is None:
            continue

        item[key] = _dynamo_safe(value)

    table.put_item(Item=item)

    return item


def recent_runs(since, until=None, limit=None, table=None):
    """Run records between ``since`` and ``until`` (default now), newest first."""
    table = table or runs_table()
    until = until or datetime.now(timezone.utc)

    kwargs = {
        "KeyConditionExpression": (
            Key("job").eq(JOB_NAME)
            & Key("started_at").between(
                normalise_timestamp(since), normalise_timestamp(until)
            )
        ),
        "ScanIndexForward": False,
    }

    if limit:
        kwargs["Limit"] = limit

    runs = _query_all(table, **kwargs)

    if limit:
        runs = runs[:limit]

    return [
        {
            key: _from_decimal(value)
            for key, value in run.items()
            if key not in ("job", "expires_at")
        }
        for run in runs
    ]
