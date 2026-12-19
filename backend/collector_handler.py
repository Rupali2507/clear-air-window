"""
AWS Lambda entry point for the scheduled collector (EventBridge).

Kept separate from lambda_function.py (the user-facing compare API) so the
two can be timed, scaled, permissioned and alarmed independently.

Handler:  collector_handler.lambda_handler
"""

from services.collector import run_collection


def lambda_handler(event, context):

    run = run_collection(event if isinstance(event, dict) else {})

    # A run that stored nothing because everything failed should show up as a
    # Lambda error so the Phase 4 alarm on Errors catches it. Partial runs do
    # not raise: they are visible in the run record.
    if run["status"] == "failed":
        raise RuntimeError(
            f"collection run {run['run_id']} failed: "
            f"{run['stations_attempted']} stations attempted, "
            f"{run['error_count']} errors"
        )

    return run
