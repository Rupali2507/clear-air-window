"""
Latency and concurrency measurements for the compare path
(Phase 0 baseline #22, Phase 3 tuning #20, Phase 6 load test #69).

Two modes:

  Deployed API (the number that matters against the 30 s gateway limit):
    python scripts/load_test_compare.py --url https://<api>/v1/compare \
        --runs 10 --parallel 1

  In-process, sweeping MAX_WORKERS against the real OpenAQ API
  (needs OPENAQ_API_KEY; watch for HTTP 429s in the output):
    python scripts/load_test_compare.py --workers 2 3 5 8 --runs 5

Reports p50 / p95 / max seconds and how many responses were partial or
failed. Results are measurements, not guarantees: run at different times of
day and keep the output next to the config it was taken with.
"""

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PLACES = {
    "small": (25.5941, 85.1376, 5000),      # few stations
    "medium": (25.5941, 85.1376, 15000),
    "large": (25.5941, 85.1376, 25000),     # most stations
}


def percentile(values, pct):
    if not values:
        return None

    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round(pct / 100 * len(ordered)) - 1))
    return ordered[index]


def summarize(label, timings, outcomes):
    print(
        f"{label:<28} n={len(timings):<3} "
        f"p50={percentile(timings, 50):.2f}s  "
        f"p95={percentile(timings, 95):.2f}s  "
        f"max={max(timings):.2f}s  "
        f"complete={outcomes.count('complete')} "
        f"partial={outcomes.count('partial')} "
        f"error={sum(o.startswith('error') for o in outcomes)}"
    )


def call_url(url, lat, lon, radius):
    body = json.dumps({"ground_name": "load-test", "latitude": lat,
                       "longitude": lon, "radius": radius}).encode()
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"})

    start = time.perf_counter()

    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            outcome = json.loads(response.read()).get("status", "complete")
    except urllib.error.HTTPError as error:
        outcome = f"error:{error.code}"
    except Exception as error:
        outcome = f"error:{type(error).__name__}"

    return time.perf_counter() - start, outcome


def call_local(lat, lon, radius):
    from services import comparison_engine

    start = time.perf_counter()

    try:
        outcome = comparison_engine.compare_ground("load-test", lat, lon, radius)["status"]
    except Exception as error:
        outcome = f"error:{type(error).__name__}"

    return time.perf_counter() - start, outcome


def run_batch(task, runs, parallel):
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        results = list(pool.map(lambda _: task(), range(runs)))

    return [r[0] for r in results], [r[1] for r in results]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", help="deployed compare endpoint")
    parser.add_argument("--runs", type=int, default=10)
    parser.add_argument("--parallel", type=int, default=1,
                        help="concurrent requests (client side)")
    parser.add_argument("--workers", type=int, nargs="*",
                        help="in-process: MAX_WORKERS values to compare")
    args = parser.parse_args()

    if args.url:
        for name, (lat, lon, radius) in PLACES.items():
            timings, outcomes = run_batch(
                lambda: call_url(args.url, lat, lon, radius), args.runs, args.parallel)
            summarize(f"{name} r={radius}m x{args.parallel}", timings, outcomes)
        return

    from services import comparison_engine, http_client

    for workers in args.workers or [comparison_engine.MAX_WORKERS]:
        comparison_engine.MAX_WORKERS = workers

        for name, (lat, lon, radius) in PLACES.items():
            http_client.reset_breakers()
            timings, outcomes = run_batch(
                lambda: call_local(lat, lon, radius), args.runs, 1)
            summarize(f"workers={workers} {name}", timings, outcomes)


if __name__ == "__main__":
    main()
