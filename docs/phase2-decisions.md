# Phase 2: Historical collection foundation - decisions

Roadmap items: #32 retention, #33 query patterns, #34 job status, #35 coverage,
plus the fixes arising from #28 (scheduled collection), #29 (permissions) and
#30 (record semantics).

## 1. Record model (#30)

**Finding (from code; confirm against the real table in Phase 0).**
The old table was keyed `station_id` + `observed_at`, where `observed_at` was
the NEWEST of the PM2.5 / PM10 timestamps. The other pollutant's own timestamp
was only an attribute. Whenever the lagging pollutant caught up to the same
newest timestamp, the next write replaced the item and its previous value was
lost (example: PM10 09:00 was overwritten once PM10 10:00 arrived, because
both items shared the key at PM2.5's 10:00). History was therefore
incomplete by construction.

**Decision.** One item per pollutant observation.

| | |
|---|---|
| Table | `ClearAirReadings` |
| Partition key | `station_id` |
| Sort key | `sk` = `<pollutant>#<observed_at UTC>`, e.g. `pm25#2026-12-19T06:30:00Z` |
| Writes | conditional put (`attribute_not_exists`): observations are immutable; repeats are counted as duplicates |
| Stored as received | value, unit, source, station name; plus `collected_at`, `lag_minutes`, `collected_by`, `expires_at` |
| Stored | only valid readings (state `ok` or `stale`); invalid and inactive readings are counted in the run record, never stored |

Timestamps are normalised to UTC `YYYY-MM-DDTHH:MM:SSZ`, so string order is
time order.

**Migration vs restart.** The legacy table cannot be re-keyed in place, and
observations it already overwrote are unrecoverable. Default: start fresh.
`backend/scripts/migrate_legacy_observations.py` optionally copies whatever
survives (idempotent, `--dry-run` available).

## 2. Query patterns (#33)

| Need | Query |
|---|---|
| Station + pollutant + time window | `station_id = X AND sk BETWEEN 'pm25#from' AND 'pm25#to'` |
| Latest N | `sk begins_with 'pm25#'`, `ScanIndexForward=False`, `Limit=N` |
| Station history, both pollutants | one query per pollutant |

All are single-partition Queries; no Scans and no secondary indexes. The tests
fail if any history read uses `scan`. A "latest reading of every station"
view is answered by one `Limit=1` query per station.

## 3. Scheduled collection (#28, #29)

* `collector_handler.lambda_handler`, separate from the compare API.
* EventBridge rule (`rate(30 minutes)` by default; sources publish hourly).
* Stations: nearby stations for each configured location
  (`COLLECTION_LOCATIONS`, default Patna) plus optional `COLLECTION_STATION_IDS`.
  Stations a user searches for are also stored by the compare path, but only
  configured stations are collected continuously.
* IAM: the collector role can only `PutItem` and `Query` on the two new tables.
* **Action needed on the existing compare Lambda:** it still writes
  observations (until Phase 3 moves that out). Give its role `dynamodb:PutItem`
  on `ClearAirReadings` and set `READINGS_TABLE=ClearAirReadings`. Keys are
  deterministic, so collector and compare writes of the same observation are
  stored once.
* Not verified here: whether an EventBridge rule already exists in your AWS
  account (Phase 0). If one does, point it at the collector or delete it
  rather than running two schedulers.

## 4. Job status (#34)

One record per run in `ClearAirCollectionRuns` (`job` + `started_at`): run id,
start/end, duration, stations attempted / succeeded / failed / without data,
readings new / duplicate / rejected / write-failed, error count and the first
10 errors. Status: `success`, `partial` (some stations or discovery failed),
`failed` (nothing succeeded). A `failed` run also raises in Lambda so the
Phase 4 error alarm fires; the record is written first. Phase 4 alarms on
consecutive failed or missing runs.

## 5. Coverage (#35)

`services/coverage.py` (and `history_cli.py`), computed on demand from stored
data:

* per station and pollutant: observations vs expected for the window,
  coverage % (capped at 100), first/last observation, age of the last
  observation, median interval, largest gap;
* collection: run success rate, station success rate, status counts, last run
  and last successful run.

"Expected" assumes hourly publishing; the observed median interval is shown
beside it so a different real cadence is visible rather than hidden. Gaps are
reported, never filled or interpolated.

## 6. Retention (#32)

* DynamoDB TTL on `expires_at` = observation time + `RETENTION_DAYS`
  (default **365**). Run records use the same default.
* Cost reasoning (planning estimate): 15 stations x 2 pollutants x 24 hourly
  values x 365 days is about 263,000 items of a few hundred bytes, i.e. tens
  of MB, which costs cents per month on-demand. A year keeps seasonal
  patterns available for Phase 7 analysis, and storage is not the cost
  driver. No S3 archive for now; revisit if the number of collected stations
  grows by orders of magnitude.
* TTL deletion is lazy (typically within a couple of days of expiry); do not
  rely on it for exact cut-offs.
* Point-in-time recovery is enabled on the readings table.

## Limits worth knowing

* OpenAQ's `/latest` returns only each sensor's newest value, so history is
  built by polling. If the collector is down for longer than the source's
  publishing interval, those observations are missing for good. Coverage
  reporting makes that visible.
* Concurrency (`COLLECTOR_WORKERS=3`) and the schedule are conservative
  defaults; Phase 3 tunes them against measured OpenAQ rate limits.
* The collector API key is a Lambda environment variable for now; Phase 4
  moves it to Secrets Manager.
