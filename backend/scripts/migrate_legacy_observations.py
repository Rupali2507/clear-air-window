"""
OPTIONAL one-off: copy surviving records from the legacy table
(ClearAirObservations: one item per station + newest timestamp, with
pm25_observed_at / pm10_observed_at attributes) into the per-pollutant model.

Only observations still present in the legacy table can be recovered;
observations the old key overwrote are gone. Safe to run more than once
(writes are idempotent). A Scan is acceptable here: it is a one-time job.

    python scripts/migrate_legacy_observations.py [--dry-run]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import boto3

from services import observation_store as store

LEGACY_TABLE = os.getenv("LEGACY_TABLE", "ClearAirObservations")


def legacy_items(table):
    kwargs = {}
    while True:
        page = table.scan(**kwargs)
        yield from page["Items"]
        if "LastEvaluatedKey" not in page:
            return
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    table = boto3.resource("dynamodb", region_name=store.REGION).Table(LEGACY_TABLE)

    built = []
    for old in legacy_items(table):
        for pollutant in ("pm25", "pm10"):
            if pollutant not in old or f"{pollutant}_observed_at" not in old:
                continue
            built.append(store.build_reading_item(
                old["station_id"],
                old.get("station_name"),
                pollutant,
                {
                    "value": float(old[pollutant]),
                    "unit": old.get(f"{pollutant}_unit"),
                    "observed_at": old[f"{pollutant}_observed_at"],
                },
                collected_by="legacy-migration",
            ))

    print(f"Recoverable observations: {len(built)}")

    if args.dry_run:
        return

    result = store.write_readings(built)
    print({k: v for k, v in result.items() if k != "errors"}, result["errors"])


if __name__ == "__main__":
    main()
