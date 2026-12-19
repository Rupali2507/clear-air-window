"""Test environment: never reach real AWS or the real data source."""

import os

os.environ.setdefault("AWS_DEFAULT_REGION", "ap-southeast-2")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")

# Shared cache and last-known fallback talk to DynamoDB: off unless a test
# turns them on against a mocked table.
os.environ["SHARED_CACHE_TABLE"] = ""
os.environ["LAST_KNOWN_FALLBACK"] = "false"
