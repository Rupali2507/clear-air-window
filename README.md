# Clear Air Window 🌍

**Pick a practice ground and a time window during winter smog, and see exactly how much to trust the answer.**

Clear Air Window helps a campus cricket captain decide **where** and **when** to practise when the air is bad. It compares readings from nearby air-quality stations for several candidate grounds, shows **when each station last reported**, and returns one recommendation with an honest confidence label. It is built to handle the hard case: one ground has a station next door, another has only a distant reading from hours ago.

🌐 **Live demo:** https://clear-air-window-9s94ib.amplify.app/



![Decision card](docs/images/decision-card.png)
![Demo scenario](docs/images/demo-scenario.png)
![Single-ground view](docs/images/single-ground.png)


---

## Table of contents

1. [The problem](#1-the-problem)
2. [Features](#2-features)
3. [How a recommendation is made](#3-how-a-recommendation-is-made)
4. [Worked example](#4-worked-example)
5. [Architecture](#5-architecture)
6. [Data model](#6-data-model)
7. [The collector](#7-the-collector)
8. [Backend reliability](#8-backend-reliability)
9. [API reference](#9-api-reference)
10. [Project structure](#10-project-structure)
11. [Local setup](#11-local-setup)
12. [Testing](#12-testing)
13. [Deployment](#13-deployment)
14. [Cost and the AWS free tier](#14-cost-and-the-aws-free-tier)
15. [Security](#15-security)
16. [Troubleshooting](#16-troubleshooting)
17. [Design decisions](#17-design-decisions)
18. [Limitations](#18-limitations)
19. [Roadmap](#19-roadmap)
20. [Data source and disclaimer](#20-data-source-and-disclaimer)

---

## 1. The problem

> Help a campus cricket captain pick a time and ground for practice during a spell of winter smog. Compare nearby air-quality readings and show when each station last reported.
>
> **The hard part:** making a useful comparison when one ground has a station next door and another has only a distant reading from hours ago.

| Requirement | How this project handles it |
|---|---|
| Compare nearby readings | Each ground is checked against its own nearby stations (OpenAQ v3), for PM2.5 and PM10 |
| Show when each station last reported | Every reading shows its age ("last reported 1 h 38 min ago"), with the exact timestamp on hover |
| Pick a ground | Up to 4 candidate grounds are compared side by side |
| Pick a time | A time-of-day pattern built from readings that a scheduled collector stores every 30 minutes |
| Near station vs distant old reading | Evidence is graded by distance, age and available history. A lower number from weak evidence never beats solid evidence |

**Required stack:** EventBridge (collector schedule), Lambda (compare API and collector), DynamoDB (history, run log, cache), Amplify (frontend hosting). API Gateway fronts the compare Lambda.

---

## 2. Features

- **Multi-ground comparison.** Add up to 4 grounds. Each gets its own station search, evidence station and time window.
- **One recommendation with a confidence label.** "Best choice: *Ground A*, 2 pm to 4 pm. High confidence." When the evidence is weak the result is labelled *tentative*, not hidden.
- **Evidence in plain language.** "Measured nearby: station 0.8 km away, last reported 25 min ago" versus "Estimated from a station 14 km away, last reported 8 h ago".
- **Time-of-day windows.** The lowest-PM2.5 two-hour window inside practice hours (06:00 to 19:00 IST), from up to 14 days of stored readings.
- **Practice guidance bands.** PM2.5 is shown against CPCB-style categories (Good to Severe), labelled as guidance, not AQI.
- **Honest near-ties.** Grounds within 10% of each other are treated as equal, and the closer station wins.
- **"Why not the lower number?" notes.** A ground that reads lower but rests on weak evidence is listed with an explanation.
- **Demo mode.** A seeded scenario that always shows the near-fresh versus far-stale contrast, run through the real decision logic and clearly marked as demo data.
- **Single-ground view.** Station table with sortable columns, reliability bars, an interactive map, older and inactive stations, and the practice-assessment panel.
- **Resilient backend.** Request time budget with partial results, retries with backoff, circuit breaker, two-level cache, and per-client rate limiting.
- **Historical collection.** EventBridge triggers a collector Lambda every 30 minutes; each run is logged with success and coverage metrics.

---

## 3. How a recommendation is made

### 3.1 Evidence station

For each ground the app finds stations within the chosen radius, fetches their latest PM2.5 and PM10 readings, and scores every station. The **evidence station** is the most reliable station that has a PM2.5 reading. The **nearest station** may be a different one, for example when the closest station has no PM2.5 data. The UI shows both when they differ, so the captain can see why.

### 3.2 Station reliability score (0 to 100)

Used to order stations inside a ground (`services/intelligence.py`):

```
confidence = 0.4 * distance_score + 0.4 * freshness_score + 0.2 * availability_score

distance_score     = max(0, 100 - 10 * distance_km)
freshness_score    = fresh 100 | aging 75 | stale 40 | very_stale 10
availability_score = 100 if a valid reading exists, else 0
```

Labels: **High** ≥ 80, **Medium** ≥ 50, otherwise **Low**. The score is a heuristic, not a probability or an accuracy figure.

### 3.3 Freshness policy

Government monitors publish hourly with a delay, so a reading is normally one to two hours old when it appears. The bands allow for that:

| Age of reading | Status | Treatment |
|---|---|---|
| up to 75 min | Fresh | ranked as current |
| up to 150 min | Aging | ranked as current |
| up to 360 min | Stale | shown, not ranked as current |
| over 360 min | Very stale | shown, not ranked as current |
| no reading for 24 h | Inactive | listed separately |

These are heuristic bands, not an official standard. The thresholds are returned with every response so the UI never drifts from the backend.

### 3.4 Decision confidence

For each ground, the decision layer (`services/decision.py`) awards points from three checks:

| Check | 2 points | 1 point | 0 points |
|---|---|---|---|
| Distance to the evidence station | up to 3 km | up to 10 km | beyond 10 km |
| Age of the reading | up to 150 min | up to 360 min | older |
| Stored history | a usable time-of-day pattern | | not enough history |

**High** needs 5 or more points, **Medium** 3 or more, otherwise **Low**. Every ground also lists the reasons behind its label and what would raise it ("a fresher reading", "more stored history").

### 3.5 Ranking and the final answer

1. The value used for ranking is the ground's best-window typical value (75th percentile) when **every** compared ground has a usable time-of-day pattern; otherwise it is the current reading.
2. The value is adjusted for trust: ×1.0 for High, ×1.15 for Medium, ×1.4 for Low confidence.
3. Grounds with **Low** confidence are never recommended over grounds with High or Medium confidence, even when they read lower. They are listed last with an explanatory note.
4. Among the remaining grounds, anything within **10%** of the best adjusted value is treated as tied, and the ground with the **closer station** wins. The headline says so.
5. If every ground has Low confidence, the status is **tentative** and the headline says the evidence is weak.
6. If no ground has a usable PM2.5 reading, the status is **no evidence** and nothing is recommended.

### 3.6 Time-of-day window

`services/hourly_profile.py` builds the pattern from stored readings:

1. Query the last 14 days of PM2.5 readings for a station.
2. Convert timestamps to **Asia/Kolkata** local time and bucket by hour of day.
3. Average readings within each (hour, calendar day) first, so a day with extra readings does not outweigh the others.
4. For each hour, take the **median** and **75th percentile** across days.
5. An hour counts only if it has at least **5 distinct days** of data; the station needs at least **3 days** overall.
6. Slide a **2-hour** window across 06:00 to 19:00 and rank windows by median. The best window and a non-overlapping runner-up are returned.

This describes **past patterns, not a forecast**. Profiles are cached for one hour (memory plus the shared DynamoDB cache) and computed only for the top three most reliable PM2.5 stations of each ground, which keeps reads inside the free-tier capacity.

### 3.7 Practice guidance bands

`services/guidance.py` maps PM2.5 (µg/m³) to CPCB-style categories:

| PM2.5 | Band | Guidance shown |
|---|---|---|
| ≤ 30 | Good | Low concern for outdoor practice |
| ≤ 60 | Satisfactory | Low concern; sensitive players may notice minor effects |
| ≤ 90 | Moderate | Consider lighter sessions; players with breathing problems should take care |
| ≤ 120 | Poor | Consider shortening practice or moving it indoors |
| ≤ 250 | Very poor | Avoid strenuous outdoor practice |
| > 250 | Severe | Avoid outdoor practice |

CPCB defines its categories for 24-hour averages, so applying them to a single hourly reading is a rough guide. They are labelled "practice guidance", never AQI or "safe". Verify the breakpoints against the official CPCB source before relying on them; they live in one file.

---

## 4. Worked example

The seeded demo scenario (`{"demo": true}`) runs through the real logic. All values are fixed demo data.

| Ground | Evidence station | Reading | Age | Best window (p75) | Points | Confidence | Adjusted value |
|---|---|---|---|---|---|---|---|
| NIT Patna Cricket Ground | 0.8 km | 78 µg/m³ | 25 min | 2 pm to 4 pm (62) | 2 + 2 + 2 = 6 | High | 62 × 1.0 = 62 |
| Gandhi Maidan | 4.2 km | 91 µg/m³ | 3 h 20 min | 3 pm to 5 pm (85) | 1 + 1 + 2 = 4 | Medium | 85 × 1.15 = 97.75 |
| Danapur Cantonment Ground | 14 km (closest station has no PM2.5) | 41 µg/m³ | 8 h | 1 pm to 3 pm (38) | 0 + 0 + 2 = 2 | Low | 38 × 1.4 = 53.2 |

- Danapur has the **lowest number**, but its only usable reading comes from a distant station and is 8 hours old.
- Because Low-confidence grounds never compete with High or Medium ones, the result is **"Best choice: NIT Patna Cricket Ground, 2 pm to 4 pm. High confidence."**
- Danapur is ranked third and carries a note that it reads lower but the evidence is weak.

This is exactly the situation in the problem statement.

---

## 5. Architecture

```
                         USER
                           |
                           v
                React + Vite (AWS Amplify)
                           |
                           v
                  Amazon API Gateway
                           |
                           v
                 Lambda: compare API  <------------------+
                           |                              |
        +------------------+--------------+               |
        |                  |              |               |
        v                  v              v               |
    OpenAQ v3       DynamoDB cache    DynamoDB readings   |
  (stations, data)  (ClearAirCache)  (ClearAirReadings)   |
                                          ^               |
                                          |               |
              EventBridge (every 30 min) --> Lambda: collector
                                          |
                                          v
                              DynamoDB run log (ClearAirCollectionRuns)
```

| AWS service | Responsibility |
|---|---|
| Amplify | Hosts the React frontend and rebuilds it from GitHub |
| API Gateway | Public HTTP endpoint for the compare API |
| Lambda: compare | Station discovery, readings, scoring, time windows, decision |
| EventBridge | Triggers the collector every 30 minutes |
| Lambda: collector | Fetches the latest readings for configured locations and stores them |
| DynamoDB | Readings history, collection-run log and shared cache, all with TTL |

**Request flow (multi-ground):** the handler checks the rate limit, validates the grounds, then compares each one in turn under a shared time budget. For each ground it discovers stations, fetches readings in parallel, scores them, attaches time windows for the top stations, and finally calls the decision layer.

---

## 6. Data model

All tables use on-demand-free provisioned capacity (see [section 14](#14-cost-and-the-aws-free-tier)) and TTL.

### `ClearAirReadings`: one item per pollutant observation

| Attribute | Type | Notes |
|---|---|---|
| `station_id` | S, partition key | OpenAQ location id |
| `sk` | S, sort key | `<pollutant>#<observed_at>`, e.g. `pm25#2026-12-19T07:15:00Z` |
| `value` | N | concentration |
| `unit` | S | `µg/m³` |
| `observed_at` | S | when the station measured it (UTC) |
| `collected_at` | S | when the collector stored it |
| `lag_minutes` | N | `collected_at − observed_at` |
| `pollutant` | S | `pm25` or `pm10` |
| `station_name`, `source`, `collected_by` | S | metadata |
| `expires_at` | N | TTL (epoch seconds); default retention 365 days |

The sort key lets one `Query` fetch a station's readings for a pollutant and time range with `begins_with` or `between`. Writes are idempotent: a reading that already exists is counted as a duplicate, not rewritten.

### `ClearAirCollectionRuns`: one item per collector run

Partition key `job`, sort key `started_at`, plus status, stations attempted, succeeded, failed, readings new, duplicate and rejected, error list, and TTL.

### `ClearAirCache`: shared cache

Partition key `cache_key`. Stores a JSON `payload`, `stored_at`, `fresh_until` and an `expires_at` that includes a stale grace period, so an expired entry can still be served, clearly labelled, if the data source is down. Used for station lists, sensor metadata and time-of-day profiles.

---

## 7. The collector

`collector_handler.py` runs on an EventBridge schedule (default `rate(30 minutes)`):

1. Reads `COLLECTION_LOCATIONS`, a JSON list such as `[{"name":"Patna","latitude":25.5941,"longitude":85.1376,"radius":25000}]`.
2. Discovers stations around each location and fetches their latest PM2.5 and PM10 readings.
3. Validates each reading (value, unit, timestamp) and stores the valid ones; rejected readings are counted, never altered.
4. Writes a run record with success and coverage numbers, and **fails the invocation** if discovery fails, so a broken key or outage is visible in the Lambda metrics.

Government monitors publish hourly, so a 30-minute schedule catches each value soon after it appears; duplicates are skipped. Automatic Lambda retries are disabled because the next scheduled run is the retry and writes are idempotent.

Inspect it from the command line:

```bash
python history_cli.py runs --hours 168                          # run success rate
python history_cli.py coverage --station <id> --hours 168       # observations vs expected
python history_cli.py history  --station <id> --pollutant pm25 --hours 24
```

**Important:** history only exists for stations near locations listed in `COLLECTION_LOCATIONS`. A ground outside those areas will show "not enough stored history" for its time-of-day pattern.

---

## 8. Backend reliability

| Concern | Mechanism |
|---|---|
| Slow data source | Per-request deadline (default 20 s per ground; 24 s total for multi-ground) with partial results; each ground gets an equal share of the remaining time and is skipped if less than 4 s remain |
| Parallel fetches | Thread pool (default 5 workers) per ground; stragglers are abandoned at the deadline |
| Transient failures | Retries with backoff in the HTTP client |
| Upstream outage | Circuit breaker; if every ground fails because the source is unavailable, the API returns `503` with `Retry-After` |
| Repeated lookups | Two-level cache: Lambda memory, then shared DynamoDB cache, then upstream; stale entries are served and labelled when the upstream is down |
| Abuse and quota | Per-client token bucket; a multi-ground request spends one token per ground (up to 4) |
| One bad ground | Failures are isolated per ground and reported as `error` or `skipped` entries |
| Last-known values | For stations that cannot be fetched, the last **stored** observation is attached, labelled as old, and never used in rankings |

---

## 9. API reference

One Lambda handler serves three request shapes. Send `POST` with a JSON body.

### Single ground

```json
{ "ground_name": "NIT Patna", "latitude": 25.62, "longitude": 85.17, "radius": 10000 }
```

`radius` is in metres (1,000 to 50,000). The response includes `pollution_ranking`, `older_pm25_readings`, `reliability_ranking`, `failed_stations`, `inactive_stations`, `freshness_policy`, `practice_decision`, `data_coverage` and request metadata.

### Multiple grounds

```json
{
  "grounds": [
    { "ground_name": "A", "latitude": 25.62, "longitude": 85.17, "radius": 10000 },
    { "ground_name": "B", "latitude": 25.63, "longitude": 85.04, "radius": 10000 }
  ]
}
```

Abbreviated response:

```json
{
  "grounds": [
    {
      "ground_name": "A",
      "status": "complete",
      "stations_found": 5,
      "stations_compared": 5,
      "nearest_station": { "station_name": "...", "distance_km": 0.8 },
      "evidence_station": {
        "station_name": "...",
        "distance_km": 0.8,
        "age_minutes": 25,
        "freshness": "fresh",
        "pm25": { "value": 78.0, "unit": "µg/m³", "observed_at": "..." },
        "window": { "status": "ok", "days_of_history": 9,
                    "best_window": { "start_hour": 14, "end_hour": 16, "median": 55.0, "p75": 62.0 } }
      },
      "stations": [ ... ],
      "failed_stations": [],
      "inactive_stations": []
    }
  ],
  "decision": {
    "status": "recommended",
    "headline": "Best choice: A, 2 pm to 4 pm. High confidence.",
    "recommended": { "ground_name": "A", "confidence": "High", "window": { ... }, "band": { ... } },
    "ranking": [ ... ],
    "basis": "typical_window",
    "tied_with": [],
    "caveats": [ ... ]
  },
  "request": { "grounds_requested": 2, "budget_seconds": 24, "elapsed_seconds": 8.4 }
}
```

`decision.status` is `recommended`, `tentative` or `no_evidence`. `decision.basis` is `typical_window` or `current_reading`.

### Demo scenario

```json
{ "demo": true }
```

Returns the seeded scenario from [section 4](#4-worked-example) with `"demo": true` and a notice, and runs through the real decision logic.

### Status codes

| Code | Meaning |
|---|---|
| 200 | Success (a multi-ground response may contain `error` or `skipped` grounds) |
| 400 | Invalid input, with an error message |
| 429 | Rate limited; `Retry-After` header and `retry_after_seconds` |
| 503 | Data source unavailable; `Retry-After` header |
| 500 | Internal error |

Locally (FastAPI) the routes are `POST /compare` and `POST /compare-grounds`. All Lambda responses include CORS headers.

---

## 10. Project structure

```
clear-air-window/
├── frontend/
│   └── src/
│       ├── App.jsx                     # single-ground view and mode toggle
│       ├── components/
│       │   ├── GroundCompare.jsx       # multi-ground UI, decision card, demo button
│       │   └── StationMap.jsx
│       └── services/api.js
├── backend/
│   ├── main.py                         # FastAPI app (local)
│   ├── lambda_function.py              # compare API handler (single, multi, demo)
│   ├── collector_handler.py            # scheduled collector (EventBridge)
│   ├── history_cli.py                  # inspect stored history
│   ├── services/
│   │   ├── comparison_engine.py        # one ground: stations, readings, rankings
│   │   ├── ground_comparison.py        # several grounds under one time budget
│   │   ├── hourly_profile.py           # hour-of-day profile and best window
│   │   ├── decision.py                 # confidence, ranking, recommendation
│   │   ├── guidance.py                 # PM2.5 practice guidance bands
│   │   ├── demo_scenario.py            # seeded demo data through the real logic
│   │   ├── intelligence.py             # distance, freshness policy, reliability
│   │   ├── evidence.py                 # per-pollutant validation and states
│   │   ├── practice_decision.py        # single-ground evidence assessment
│   │   ├── observation_store.py        # readings history store
│   │   ├── collector.py, coverage.py
│   │   ├── http_client.py, cache.py, rate_limit.py
│   │   └── providers/                  # data-source adapter (OpenAQ)
│   └── tests/
├── infra/phase2-template.yaml          # tables, TTL, collector, schedule (AWS SAM)
├── docs/                               # design decision notes
└── README.md
```

---

## 11. Local setup

**Prerequisites:** Python 3.12, Node.js and npm, an [OpenAQ](https://openaq.org) API key, and AWS credentials with access to the `ClearAir*` tables if you want stored history locally.

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env` (never commit it):

```
OPENAQ_API_KEY=your_openaq_api_key
READINGS_TABLE=ClearAirReadings
RUNS_TABLE=ClearAirCollectionRuns
SHARED_CACHE_TABLE=ClearAirCache
```

```bash
uvicorn main:app --reload        # http://127.0.0.1:8000
```

### Frontend

```bash
cd frontend
npm install
```

Create `frontend/.env`:

```
VITE_API_BASE_URL=http://127.0.0.1:8000
```

```bash
npm run dev
```

### Backend configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `OPENAQ_API_KEY` | none | OpenAQ API key |
| `READINGS_TABLE` | `ClearAirReadings` | readings history |
| `RUNS_TABLE` | `ClearAirCollectionRuns` | collector run log |
| `SHARED_CACHE_TABLE` | `ClearAirCache` | shared cache (empty string disables it) |
| `COLLECTION_LOCATIONS` | Patna, 25 km | locations the collector gathers |
| `RETENTION_DAYS` | 365 | how long readings are kept |
| `MAX_WORKERS` | 5 | parallel station fetches per ground |
| `REQUEST_DEADLINE_SECONDS` | 20 | time budget for one ground |
| `MULTI_GROUND_BUDGET_SECONDS` | 24 | total budget for a multi-ground request |
| `LAST_KNOWN_FALLBACK` | true | attach last stored value for failed stations |
| `PERSIST_IN_REQUEST` | false | write in the request path (the collector normally owns history) |

### Frontend configuration reference

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | base URL of the backend |
| `VITE_MULTI_GROUND_PATH` | route used for multi-ground requests (`/compare-grounds` locally, `/compare` on the deployed API) |

---

## 12. Testing

```bash
cd backend
pip install -r requirements-dev.txt     # includes moto for mocked DynamoDB
python -m pytest tests -q
```

The suite covers, among other things:

- time-of-day profiles: a midday dip is found, sparse hours are skipped, hours are bucketed in local time;
- multi-ground comparison: input validation, budget exhaustion, one failing ground not breaking the rest;
- the decision layer: near-fresh beats far-stale **even when the far reading is lower**, tentative results, no-evidence results, near-ties, determinism, and age bands matching the shared freshness policy;
- guidance bands at their boundaries;
- the handler: routing, per-ground rate-limit tokens, 400, 429 and 503 mapping, CORS headers;
- the demo scenario: the recommended ground, the flagged low-evidence ground, and the nearest station without PM2.5 not being the evidence station;
- the collector, history store and coverage calculations.

---

## 13. Deployment

### 13.1 Collector, tables and schedule (AWS SAM)

```bash
sam build --template-file infra/phase2-template.yaml
sam deploy --template-file infra/phase2-template.yaml --guided --region ap-southeast-2
```

- Use credentials that can create CloudFormation stacks, Lambda functions, IAM roles, DynamoDB tables and EventBridge rules. A temporary admin user that you delete afterwards is a safe pattern.
- The OpenAQ key is a `NoEcho` template parameter. After deploying, confirm the function's `OPENAQ_API_KEY` has the right length (OpenAQ keys are 64 characters); a blank or malformed value shows up as `HTTP 401` in the collector logs.
- `CollectionLocations` controls which areas are collected. Set it to cover the grounds you compare.
- Check the build folder before deploying: `.venv` and `.env` must not be inside the package.
- Run one collection manually to verify, then confirm the EventBridge rule is enabled:

```bash
aws lambda invoke --function-name clear-air-window-collector --region ap-southeast-2 /tmp/out.json && cat /tmp/out.json
```

### 13.2 Compare API (Lambda)

1. Build a zip containing `lambda_function.py`, the `services/` folder and the third-party dependencies (not `boto3`, which Lambda provides; not `fastapi` or `uvicorn`, which only `main.py` uses). Build dependencies for the Lambda's platform (`x86_64` or `arm64`).
2. Upload the zip (directly or through S3) and set the handler to `lambda_function.lambda_handler`.
3. Set the **timeout to 30 seconds or more**.
4. Environment variables: `OPENAQ_API_KEY`, `READINGS_TABLE=ClearAirReadings`, `SHARED_CACHE_TABLE=ClearAirCache`.
5. The function role needs `dynamodb:Query` on `ClearAirReadings`, and `dynamodb:GetItem` plus `dynamodb:PutItem` on `ClearAirCache`.
6. Set CloudWatch log retention (for example two weeks).

### 13.3 Frontend (Amplify)

Connect the GitHub repository and set:

```
VITE_API_BASE_URL=https://<your-api-id>.execute-api.ap-southeast-2.amazonaws.com
VITE_MULTI_GROUND_PATH=/compare
```

Pushes to the main branch trigger a rebuild.

---

## 14. Cost and the AWS free tier

The project is designed to stay inside the AWS free tier, but free-tier terms differ by account type and can change, so check your own Free Tier page.

- **DynamoDB:** the three tables use **provisioned** capacity on the Standard table class: readings 5 RCU / 10 WCU, runs 2 / 2, cache 5 / 5. The total (12 RCU, 17 WCU) stays under the 25 / 25 always-free allowance, which is shared across all tables and indexes in a region. On-demand billing is **not** covered by that allowance, so avoid it. Point-in-time recovery and on-demand backups are off.
- **Lambda:** about 1,440 collector invocations a month, far below the monthly free request allowance.
- **Reads stay small on purpose:** time-of-day profiles are cached for an hour and computed for only a few stations per ground, so reads fit within 5 RCU.
- **Retention:** TTL on every table, and 14-day log retention on the collector.
- **Safety nets:** a $1 monthly AWS Budget with an email alert, and Free Tier usage alerts in Billing preferences.

---

## 15. Security

- No secrets in the repository. `.env`, `samconfig.toml` and `.aws-sam/` are git-ignored, and deployment packages are checked for `.env` and `.venv` before upload.
- The OpenAQ key is a Lambda environment variable (moving it to SSM Parameter Store is on the roadmap).
- Least-privilege IAM: the collector can only write to the readings, runs and cache tables; the compare Lambda can only read readings and read/write the cache; the local development user has access limited to `ClearAir*` tables.
- Temporary admin credentials used for deployment are deleted after use.
- Input is validated (coordinates, radius, number of grounds), and requests are rate limited per client.
- The API returns `Access-Control-Allow-Origin: *` because it serves public, non-personal data; restrict it if you add private features.

---

## 16. Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| Collector fails with `HTTP 401` on `discovery` | `OPENAQ_API_KEY` missing, malformed or expired | Re-enter the key on the Lambda (no quotes or spaces; 64 characters); test it with a direct request |
| `ResourceNotFoundException` from `history_cli.py` | Tables not deployed, wrong names, or wrong region | Deploy the SAM stack; check `READINGS_TABLE`, `RUNS_TABLE` and the AWS region |
| `AccessDeniedException` on `dynamodb:Query` | The IAM policy covers old tables only | Extend the policy to `table/ClearAir*` and `table/ClearAir*/index/*` |
| `{"message":"Not Found"}` from the API | The URL has no route path | Call the route configured in API Gateway (for example `/compare`) |
| Multi-ground request returns a 400 about `ground_name` | The deployed Lambda still has the old code | Upload the new package and confirm the handler |
| `UnrecognizedClientException` (invalid security token) | Access key deleted or deactivated | Expected after cleanup; use a profile with valid keys |
| "Not enough stored history yet" | Fewer than 3 days collected, or the ground is outside the collected areas | Wait for the collector, and add the area to `COLLECTION_LOCATIONS` |
| `429` from the API | Rate limit reached | Wait for the `Retry-After` period |
| Slow multi-ground response | Several grounds with many stations | Lower `MAX_WORKERS` if the source returns `429`; confirm the Lambda timeout is 30 s or more |

---

## 17. Design decisions

- **Evidence over optimism.** A low reading is not good news if it comes from a distant or old source, so low-confidence grounds are never promoted over solid ones.
- **Show the age, always.** The problem statement asks when each station last reported, so every number carries its age.
- **Absolute age, not relative cadence.** The captain cares how old a reading is, not whether it is late for that station. Per-station cadence is a possible refinement.
- **History is collected, not fetched.** A scheduled collector builds the data that time-of-day windows need, instead of querying the source on every request.
- **Past pattern, not prediction.** Windows are labelled as past patterns because forecasting would claim more than the data supports.
- **Ties favour proximity.** A 2 µg/m³ difference is noise, so the closer station breaks near-ties.
- **Provisioned, not on-demand.** Provisioned capacity inside the free allowance keeps the project at zero cost with predictable limits.
- **Demo through the real logic.** The seeded scenario exercises the same decision code as live data, so it demonstrates the product rather than a mock-up.

---

## 18. Limitations

- PM2.5 and PM10 values are raw concentrations in µg/m³, **not AQI**.
- Stations do not measure the air at the ground itself. Distance and age are shown so you can judge.
- Time-of-day windows describe past patterns, **not a forecast**.
- A window needs history: at least 3 days overall and 5 days for each hour. Right after the collector starts, the app says so instead of guessing.
- Confidence labels, reliability scores and freshness bands are heuristics, not calibrated probabilities or official standards.
- Guidance bands apply 24-hour categories to single hourly readings.
- Station coverage and update timing depend on OpenAQ and the government monitors behind it.
- History is collected only around the configured locations.

---

## 19. Roadmap

- Per-station reporting cadence estimated from stored history.
- Forecast-based windows once enough history exists.
- Additional authoritative data sources.
- Secrets in SSM Parameter Store.
- Full infrastructure-as-code for the compare API, API Gateway and frontend.
- Saved grounds per user.

---

## 20. Data source and disclaimer

Air-quality observations come from the [OpenAQ API](https://docs.openaq.org/).

Clear Air Window is an informational decision-support tool. Its results are not official AQI measurements, medical advice, or a guarantee of outdoor safety. Always follow official local air-quality advisories.