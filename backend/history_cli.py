"""
Small command-line view of collected history (Phase 2).

    python history_cli.py runs --hours 168
    python history_cli.py coverage --station 5528 --hours 168
    python history_cli.py history  --station 5528 --pollutant pm25 --hours 24
    python history_cli.py collect                      # one collection run now

Uses the same AWS credentials/region as the rest of the backend.
"""

import argparse
import json
from datetime import datetime, timedelta, timezone

from services.coverage import collection_summary, station_coverage
from services.observation_store import query_readings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    runs = sub.add_parser("runs", help="collection success over a window")
    runs.add_argument("--hours", type=int, default=168)

    cov = sub.add_parser("coverage", help="per-pollutant coverage for a station")
    cov.add_argument("--station", required=True)
    cov.add_argument("--hours", type=int, default=168)

    hist = sub.add_parser("history", help="stored observations for a station")
    hist.add_argument("--station", required=True)
    hist.add_argument("--pollutant", choices=["pm25", "pm10"], required=True)
    hist.add_argument("--hours", type=int, default=24)

    sub.add_parser("collect", help="run one collection pass now")

    args = parser.parse_args()

    if args.command == "runs":
        result = collection_summary(args.hours)
    elif args.command == "coverage":
        result = station_coverage(args.station, args.hours)
    elif args.command == "history":
        end = datetime.now(timezone.utc)
        result = query_readings(
            args.station, args.pollutant, end - timedelta(hours=args.hours), end
        )
    else:
        from services.collector import run_collection

        result = run_collection()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
