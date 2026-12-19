# Phase 3: Backend reliability and performance - decisions

Roadmap items: #1, #2, #19, #20, #21, #23, #24, #25, #26, #27.

Measured numbers are NOT included here: nothing in this phase was run against
the live OpenAQ API or AWS. Use `backend/scripts/load_test_compare.py` to
produce the baseline (also the Phase 0 latency task) and fill in the defaults
below from real data.

## Behaviour of one compare request

```
rate limit check (per client)                         -> 429 + Retry-After
discover stations (cache -> OpenAQ, stale if down)    -> 503 if nothing at all
fetch up to MAX_STATIONS stations in parallel
   each call: short timeouts, retry transient errors, circuit breaker
wait at most (REQUEST_DEADLINE_SECONDS - 1.5 s), then return what finished
rank / score / decide (as before)
```

## Decisions

| # | Decision | Default | Config |
|---|---|---|---|
| #19 | Nearest N stations only; response says how many were in range and that the cap applied | 15 | `MAX_STATIONS` |
| #20 | Worker count is configurable and measured, not guessed | 5 | `MAX_WORKERS` |
| #21 | Per-call timeouts 3 s connect / 8 s read, always capped by what is left of an overall request deadline (20 s, gateway limit is 30 s). When the deadline hits, finished stations are returned and the rest are listed as `timeout` | 20 s | `REQUEST_DEADLINE_SECONDS`, `UPSTREAM_*_TIMEOUT` |
| #23 | The compare path no longer writes to DynamoDB; the Phase 2 collector owns history. Old behaviour: `PERSIST_IN_REQUEST=true` | off | `PERSIST_IN_REQUEST` |
| #2/#24 | Station lists (6 h) and sensor metadata (24 h) cached in memory, then in a shared DynamoDB table (`ClearAirCache`, TTL). A cold start or parallel environment reuses another's fetch. Expired entries are kept 7 days and served, flagged stale, only when OpenAQ is down | on | `SHARED_CACHE_TABLE` (empty disables) |
| #26 | HTTP 200 + `status: "partial"` + `failed_stations[]` (each with `state`, `code`, `reason`). `code` is one of `upstream_error`, `timeout`, `circuit_open`, `processing_error` | | |
| #27 | Retry only 429 / 5xx / timeouts / connection errors; exponential backoff with full jitter; max 2 retries; `Retry-After` honoured (max 5 s); never past the deadline. Other 4xx are not retried. Circuit breaker per host: opens after 5 consecutive failures, 30 s cool-down, then one trial request | | `UPSTREAM_MAX_RETRIES`, `BREAKER_*` |
| #25 | In-Lambda token bucket per client IP (burst 10, 30/min). Second layer only: counters are per execution environment. The real quota is API Gateway throttling (Phase 4) | | `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_BURST` (0 disables) |
| #1 | `services/providers/` adapter interface; OpenAQ is the first implementation. Adding a source means one class implementing `discover_stations` and `get_station_data` | `openaq` | `DATA_PROVIDER` |

## When the data source is down

* **Some stations fail**: 200, `status: "partial"`, each failure listed with a
  reason. If readings for that station were STORED earlier by the collector,
  the failure entry carries `last_known` with the value, observed time and its
  age, plus the note "Last stored observation, not a current reading". It is
  never ranked and never used in the practice decision.
* **Station list unavailable but cached**: the cached list is used and the
  response warns that it is an older copy.
* **Nothing usable at all**: HTTP 503, `code: "upstream_unavailable"`,
  `Retry-After`, no result body. Nothing is invented.
* **Circuit open**: calls fail immediately (`circuit_open`) instead of piling
  up on a failing upstream.

## Response additions (all existing fields unchanged)

`status`, `warnings`, `station_selection` {stations_available,
stations_compared_limit, cap_applied}, `request` {deadline_seconds,
elapsed_seconds, deadline_reached}, `data_sources` {provider, station_list
cache info}, and `code` / `last_known` on `failed_stations` entries.

## AWS changes needed on the existing compare Lambda

* Env: `SHARED_CACHE_TABLE=ClearAirCache`, `READINGS_TABLE=ClearAirReadings`,
  optionally `REQUEST_DEADLINE_SECONDS`, `MAX_STATIONS`, `MAX_WORKERS`.
* IAM: `dynamodb:GetItem` + `PutItem` on the cache table, `dynamodb:Query` on
  the readings table. It no longer needs `PutItem` on readings. Missing
  permissions degrade gracefully (cache miss / no `last_known`) rather than
  failing requests.
* Memory/timeout: keep the Lambda timeout above `REQUEST_DEADLINE_SECONDS`
  (for example 28 s) and below the API Gateway 30 s limit.

## Known limits

* In-memory state (cache, breaker, rate limiter) is per Lambda execution
  environment. The shared cache covers the cache; breaker and rate limiter are
  deliberately local.
* Threads still running when the deadline passes are not killed; they stop at
  their own (capped) timeout. In Lambda they are frozen once the response is
  returned.
* Station cache cells are ~1 km (coordinates rounded to 2 decimals) plus
  radius; a point near a cell edge can see a slightly different set at the
  radius boundary. Distances are always computed from the exact point.
* `MAX_WORKERS`, the cap, the deadline and the schedule are defaults until the
  load test is run against real OpenAQ limits (Phase 0 / Phase 6).
