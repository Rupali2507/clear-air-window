# Clear Air Window 🌍

**Find a better air window. Make informed outdoor decisions.**

Clear Air Window is an evidence-based outdoor activity intelligence platform. It helps sports captains and activity organisers compare air-quality evidence around multiple grounds before deciding where to practise.

Rather than displaying a single pollution number, the application discovers nearby monitoring stations, compares their readings, evaluates distance and observation freshness, explains which station is being used as evidence, and avoids inventing a “best time of day” when historical coverage is insufficient.

> **AWS is the backbone of the production system.** AWS Amplify delivers the React frontend, Amazon API Gateway exposes the HTTPS API, AWS Lambda executes the Python backend, and Amazon DynamoDB provides the persistence layer for historical readings. OpenAQ is the external air-quality data provider.

🌐 **Live application:** https://clear-air-window-9s94ib.amplify.app/  
**Source repository:** https://github.com/Rupali2507/clear-air-window  
**AWS Region:** `ap-southeast-2` (Asia Pacific — Sydney)

---

## Contents

- [Why Clear Air Window?](#why-clear-air-window)
- [Product capabilities](#product-capabilities)
- [AWS-first production architecture](#aws-first-production-architecture)
- [Request lifecycle](#request-lifecycle)
- [Evidence and decision methodology](#evidence-and-decision-methodology)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Local development](#local-development)
- [AWS deployment notes](#aws-deployment-notes)
- [Historical data and scheduled collection](#historical-data-and-scheduled-collection)
- [Reliability and failure handling](#reliability-and-failure-handling)
- [Testing and production verification](#testing-and-production-verification)
- [Security and cost considerations](#security-and-cost-considerations)
- [Limitations and roadmap](#limitations-and-roadmap)
- [Data source and disclaimer](#data-source-and-disclaimer)

---

## Why Clear Air Window?

Outdoor activities such as cricket practice and football training are affected by environmental conditions. Organisers may know that air pollution is a concern, but it is not always easy to answer practical questions:

- Which monitoring stations are close enough to provide useful context?
- How recent are their measurements?
- If nearby stations disagree, which one provides stronger evidence?
- Is there enough historical data to identify a recurring time-of-day pattern?
- When the data is incomplete, can the application communicate uncertainty instead of guessing?

Clear Air Window turns monitoring-station observations into transparent, location-specific evidence. It is a **decision-support tool**, not an official AQI service, medical product, or forecasting system.

## Product capabilities

### Single-ground comparison

- Accepts a ground/location and a station-search radius.
- Discovers nearby monitoring stations.
- Compares up to the configured station limit (15 by default in the current design).
- Retrieves pollutant observations from OpenAQ.
- Calculates station-to-ground distance.
- Evaluates observation age and evidence reliability.
- Returns partial results when some stations fail instead of discarding all successful results.

### Multi-ground comparison

- Compares between one and four grounds in a single request.
- Performs station discovery and comparison independently for each ground.
- Shows how many stations were found and successfully compared.
- Identifies an evidence station and also shows the nearest station, which may be different.
- Explains when a nearer station was not selected as the strongest evidence.
- Builds a historical PM2.5 time-of-day profile from stored readings when sufficient history exists.
- Reports insufficient history rather than manufacturing a recommended practice window.

### Evidence transparency

- PM2.5 and PM10 are displayed as measured concentrations in `µg/m³`.
- Freshness labels communicate how old an observation is.
- Distance and freshness contribute to evidence-quality assessment.
- Unavailable, stale, and incomplete evidence remains visible.
- The nearest station is not automatically treated as the most reliable station.

---

## AWS-first production architecture

AWS is the central production platform: it hosts the user interface, exposes the API, executes the backend, and stores application data. OpenAQ supplies external monitoring data; it does not host the application.

### Production architecture diagram

The diagram distinguishes the deployed comparison request path from the separately implemented historical-collection path. Solid arrows show the primary live request flow. Dashed arrows represent optional or separately defined infrastructure that must be independently verified before being described as active.

```mermaid
flowchart TB
    USER([User / Sports organiser])

    subgraph AWS["AWS Cloud — ap-southeast-2 (Sydney)"]
        direction TB

        subgraph FRONTEND["Frontend delivery"]
            AMPLIFY["AWS Amplify Hosting<br/>React + Vite frontend"]
        end

        subgraph COMPUTE["API and serverless compute"]
            APIGW["Amazon API Gateway<br/>HTTP API<br/>POST /compare<br/>POST /compare-grounds"]
            LAMBDA["AWS Lambda<br/>clear-air-window-api<br/>Python 3.12"]
            ENGINE["Comparison services<br/>discovery · parallel fetch<br/>distance · freshness · evidence"]
            PROFILE["Historical profile service<br/>hour-of-day PM2.5 analysis"]
        end

        subgraph STORAGE["Persistence"]
            READINGS[("Amazon DynamoDB<br/>ClearAirReadings<br/>historical pollutant readings")]
            LEGACY[("Amazon DynamoDB<br/>ClearAirObservations<br/>legacy table")]
            CACHE[("Amazon DynamoDB<br/>ClearAirCache<br/>optional shared cache")]
        end

        subgraph COLLECTION["Separate historical collection path"]
            EVENTBRIDGE["Amazon EventBridge<br/>scheduled trigger"]
            COLLECTOR["AWS Lambda<br/>clear-air-window-collector"]
            RUNS[("Amazon DynamoDB<br/>ClearAirCollectionRuns")]
        end

        S3["Amazon S3<br/>Lambda deployment package"]
    end

    OPENAQ["OpenAQ API v3<br/>external data provider"]

    USER --> AMPLIFY
    AMPLIFY -->|"HTTPS request"| APIGW
    APIGW -->|"Lambda integration"| LAMBDA
    LAMBDA --> ENGINE
    ENGINE <-->|"station discovery and latest readings"| OPENAQ
    ENGINE -.->|"shared cache, when enabled"| CACHE
    ENGINE --> LAMBDA
    LAMBDA -->|"JSON response"| APIGW
    APIGW --> AMPLIFY

    LAMBDA --> PROFILE
    PROFILE -->|"query station history"| READINGS

    S3 -.->|"deployment package"| LAMBDA

    EVENTBRIDGE -.->|"scheduled invocation"| COLLECTOR
    COLLECTOR -.->|"collect observations"| OPENAQ
    COLLECTOR -.->|"persist readings"| READINGS
    COLLECTOR -.->|"record collection outcome"| RUNS

    LEGACY -.->|"legacy / compatibility resource"| LAMBDA

    classDef aws fill:#fff3d6,stroke:#d97706,color:#402400,stroke-width:1.5px;
    classDef compute fill:#ffe3bf,stroke:#c56a00,color:#402400,stroke-width:2px;
    classDef data fill:#e2f1ff,stroke:#2878b8,color:#092d4a,stroke-width:1.5px;
    classDef external fill:#e8f5e9,stroke:#39834a,color:#173d20,stroke-width:1.5px;
    class AMPLIFY,APIGW,S3,EVENTBRIDGE aws;
    class LAMBDA,ENGINE,PROFILE,COLLECTOR compute;
    class READINGS,LEGACY,CACHE,RUNS data;
    class OPENAQ external;
```

**Deployment-status note:** The comparison Lambda, API Gateway routes, Amplify frontend, and `ClearAirReadings` table have been verified in the production workflow. The collector and its supporting resources are defined in the repository's SAM template, but the scheduled EventBridge-to-collector path should be independently verified in AWS before treating it as an active production schedule. The shared cache is also conditional on its table, environment configuration, and IAM permissions being present.

### AWS services and responsibilities

| AWS service | Responsibility | Project implementation |
|---|---|---|
| **AWS Amplify Hosting** | Frontend hosting and delivery | Hosts the React + Vite application and is connected to the GitHub repository. |
| **Amazon API Gateway (HTTP API)** | Public backend entry point | Exposes HTTPS routes and forwards requests to Lambda. |
| **AWS Lambda** | Serverless backend execution | Runs `clear-air-window-api` using Python 3.12. Single-ground and multi-ground logic share this function. |
| **Amazon DynamoDB — ClearAirReadings** | Historical observation storage | Uses `station_id` as the partition key and `sk` as the sort key. |
| **Amazon DynamoDB — ClearAirObservations** | Existing/legacy storage | Retained as an existing project resource; not the target of the new hourly-profile query path. |
| **Amazon S3** | Deployment artifact storage | Stores the Lambda ZIP package used for code deployment. |
| **Amazon EventBridge + collector Lambda** | Scheduled collection | Defined in the infrastructure implementation as a separate historical collection path; verify live activation independently. |

### Production endpoints and resources

| Resource | Value |
|---|---|
| Frontend | https://clear-air-window-9s94ib.amplify.app/ |
| API Gateway base URL | `https://9fst28sxh0.execute-api.ap-southeast-2.amazonaws.com` |
| Single-ground route | `POST /compare` |
| Multi-ground route | `POST /compare-grounds` |
| API Lambda | `clear-air-window-api` |
| AWS region | `ap-southeast-2` |

The multi-ground request can also be handled by the `/compare` path when the request body contains the supported `grounds` payload. The deployed API Gateway has a dedicated `POST /compare-grounds` route attached to the same Lambda integration.

### Why AWS is central to this architecture

1. **Managed frontend delivery:** Amplify serves the frontend without a self-managed web server.
2. **Managed API entry point:** API Gateway provides the HTTPS endpoint and route-to-integration mapping.
3. **Serverless execution:** Lambda runs backend logic on demand instead of requiring an always-on application server.
4. **Purpose-built persistence:** DynamoDB supports station-partitioned historical reads and observation storage.
5. **Independent service boundaries:** Frontend hosting, API routing, compute, and persistence are separate components.
6. **Deployment artifact workflow:** The Lambda package is staged in S3 and then deployed to the existing Lambda function.

---

## Request lifecycle

### Single-ground request

1. The user selects a ground and search radius in the React interface.
2. The frontend sends a JSON request to API Gateway.
3. API Gateway invokes `clear-air-window-api`.
4. Lambda validates the request and applies backend request controls.
5. The comparison engine discovers nearby OpenAQ stations, using cache when available.
6. The engine selects candidate stations within its configured comparison limit.
7. Station measurements are fetched concurrently with bounded timeouts and retry behaviour.
8. The backend evaluates pollutant values, timestamps, distance, freshness, and evidence reliability.
9. Lambda returns JSON through API Gateway.
10. The frontend renders station-level details, warnings, and the comparison summary.

### Multi-ground request

1. The user adds up to four grounds.
2. The frontend sends the grounds in one request.
3. API Gateway forwards the request to the same Lambda function.
4. Lambda recognises the `grounds` payload and invokes the multi-ground comparison service.
5. Each ground is validated and compared independently within the request budget.
6. The service selects candidate evidence stations and requests stored hourly PM2.5 profiles.
7. Each ground receives its own result, including station coverage and historical-profile status.
8. The frontend renders a separate result card for each ground.

### Historical profile request

The profile service queries `ClearAirReadings` for a station and pollutant over a requested time range. It groups observations by local hour in the `Asia/Kolkata` timezone, averages readings within each day, and uses the resulting per-day values to calculate hourly medians and percentiles. A best window is returned only when the configured history requirements are met.

---

## Evidence and decision methodology

### Evidence factors

| Factor | Meaning |
|---|---|
| Distance | How far the monitoring station is from the selected ground. |
| Freshness | How long ago the pollutant observation was reported. |
| Pollutant availability | Whether a valid pollutant reading is available for assessment. |

The current heuristic weighting documented in the project is:

| Factor | Weight |
|---|---:|
| Distance | 40% |
| Data freshness | 40% |
| PM2.5 availability | 20% |

These weights are a product heuristic, not a scientifically calibrated probability or official standard.

### Observation freshness

| Observation age | Classification |
|---|---|
| Up to 30 minutes | Fresh |
| Up to 60 minutes | Aging |
| Up to 180 minutes | Stale |
| Above 180 minutes | Very stale |

The interface should show the reported age alongside the category, rather than relying on a colour or label alone.

### Station selection versus evidence selection

The closest station and the strongest evidence station can be different. Distance is only one input. The application evaluates available observations and their freshness/reliability before selecting an evidence station, and exposes the distinction in the results.

### Historical time-of-day analysis

The hourly-profile implementation:

- Queries up to 14 days of PM2.5 history by default.
- Converts timestamps to India local time (`Asia/Kolkata`).
- Averages readings within each hour for each date so a day with more readings does not dominate.
- Uses per-hour median and 75th-percentile summaries.
- Requires at least three distinct days overall before attempting to identify a best window.
- Requires at least five distinct days for every hour in a candidate window.
- Returns `insufficient_history` when those requirements are not met.

The UI may show “not enough stored history yet.” This is an intentional evidence safeguard, not a failed comparison.

### Scientific and product guardrails

- PM2.5 and PM10 are raw pollutant concentrations in `µg/m³`; they are **not AQI**.
- A nearby station is a proxy for the ground's surroundings, not a direct measurement at the ground.
- A lower PM2.5 value does not by itself prove that a ground is safe.
- A freshness label describes observation age, not health risk.
- The reliability score is heuristic and is not a calibrated probability.
- Missing observations are not fabricated, interpolated, or silently treated as zero.
- The product does not currently forecast future air quality.
- The product does not issue medical advice or guarantee outdoor safety.

---

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite |
| Styling | Tailwind CSS v4 |
| HTTP client | Axios |
| Maps/location UI | Leaflet, React Leaflet |
| Charts | Recharts |
| Local backend API | Python, FastAPI, Uvicorn |
| Production backend | Python 3.12 on AWS Lambda |
| External data provider | OpenAQ API v3 |
| API routing | Amazon API Gateway HTTP API |
| Frontend hosting | AWS Amplify |
| Database | Amazon DynamoDB |
| Deployment artifact storage | Amazon S3 |
| Infrastructure definition | AWS SAM / CloudFormation template |
| Tests | pytest, moto (DynamoDB mocks) |
| Version control | Git, GitHub |

---

## Repository structure

```text
clear-air-window/
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   └── GroundCompare.jsx
│   │   ├── services/
│   │   │   └── api.js
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   └── index.css
│   ├── package.json
│   └── .env                 # local only; do not commit
│
├── backend/
│   ├── services/
│   │   ├── providers/       # provider abstraction and OpenAQ adapter
│   │   ├── cache.py
│   │   ├── comparison_engine.py
│   │   ├── ground_comparison.py
│   │   ├── hourly_profile.py
│   │   ├── http_client.py
│   │   ├── rate_limit.py
│   │   ├── evidence.py
│   │   ├── observation_store.py
│   │   ├── collector.py
│   │   └── coverage.py
│   ├── tests/
│   ├── lambda_function.py   # production comparison handler
│   ├── collector_handler.py # separate collector handler
│   ├── main.py              # local FastAPI application
│   ├── history_cli.py
│   ├── requirements.txt
│   └── .env                 # local only; do not commit
│
├── infra/
│   └── phase2-template.yaml
├── docs/
│   ├── phase2-decisions.md
│   └── phase3-decisions.md
├── samconfig.toml
└── README.md
```

This is a high-level tree of the main application and infrastructure files; individual tests and supporting modules may evolve.

---

## Local development

### Prerequisites

- Python 3.12 recommended.
- Node.js and npm.
- Git.
- An OpenAQ API key.
- AWS credentials with required DynamoDB permissions if testing AWS-backed features locally.

### 1. Clone the repository

```bash
git clone https://github.com/Rupali2507/clear-air-window.git
cd clear-air-window
```

### 2. Set up the backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create `backend/.env`:

```env
OPENAQ_API_KEY=your_openaq_api_key
READINGS_TABLE=ClearAirReadings
RUNS_TABLE=ClearAirCollectionRuns
```

Do not put a real API key in source control, screenshots, terminal transcripts, or issue reports. Keep the key private and ensure the local backend process loads the intended environment file.

Start the local API:

```bash
uvicorn main:app --reload
```

Local backend: `http://127.0.0.1:8000`

### 3. Set up the frontend

Open a second terminal:

```bash
cd frontend
npm install
```

Create `frontend/.env`:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Start Vite:

```bash
npm run dev
```

Open the local URL printed by Vite (usually `http://localhost:5173`).

### 4. Frontend API configuration

The frontend reads its API base URL from `VITE_API_BASE_URL`. The multi-ground path can be overridden using `VITE_MULTI_GROUND_PATH`; otherwise the frontend defaults to `/compare-grounds`.

For the deployed frontend, configure the API base URL in the Amplify app's environment variables:

```env
VITE_API_BASE_URL=https://9fst28sxh0.execute-api.ap-southeast-2.amazonaws.com
```

If the frontend is configured to use the `/compare` route for multi-ground requests:

```env
VITE_MULTI_GROUND_PATH=/compare
```

If it uses the dedicated API Gateway route:

```env
VITE_MULTI_GROUND_PATH=/compare-grounds
```

After changing Amplify environment variables, trigger or rerun the frontend build because Vite variables are embedded in the generated static assets. The frontend path and API Gateway route must agree.

---

## AWS deployment notes

### Production comparison Lambda

The production comparison function is:

- Function: `clear-air-window-api`
- Runtime: Python 3.12
- Handler: `lambda_function.lambda_handler`
- Region: `ap-southeast-2`
- Integration: API Gateway HTTP API

The Lambda package was built from backend code and its dependencies, uploaded to an S3 deployment bucket, and applied to the existing Lambda function. The function update was checked with `get-function-configuration` and reported `State=Active` and `LastUpdateStatus=Successful`.

### API Gateway route setup

The deployed HTTP API uses the existing API Gateway API and Lambda integration. During multi-ground deployment verification, the frontend initially returned HTTP 404 with a browser CORS error because API Gateway did not have a `POST /compare-grounds` route.

The route was created and attached to the existing `clear-air-window-api` Lambda integration. Auto-deploy was enabled on the existing stage, so the route change was published without creating a new stage. The deployed multi-ground comparison subsequently worked.

**Operational lesson:** A Lambda handler can contain the route's logic while API Gateway still returns 404 if the corresponding API Gateway route is absent.

### Safe deployment verification

Use filtered CLI output. Avoid printing Lambda environment variables because they may contain secrets.

```bash
aws lambda get-function-configuration \
  --function-name clear-air-window-api \
  --region ap-southeast-2 \
  --query '{State:State,LastUpdateStatus:LastUpdateStatus,LastModified:LastModified}'
```

Expected successful state:

```json
{
  "State": "Active",
  "LastUpdateStatus": "Successful"
}
```

The AWS CLI identity used for deployment may not have permission to inspect API Gateway routes. In that case, use the AWS Console rather than broadening IAM permissions unnecessarily.

---

## Historical data and scheduled collection

The historical data model is designed around one immutable item per pollutant observation.

### DynamoDB reading model

| Attribute | Meaning |
|---|---|
| Partition key `station_id` | Monitoring station identifier |
| Sort key `sk` | Pollutant and UTC timestamp, e.g. `pm25#2026-12-19T06:30:00Z` |
| `value` | Raw pollutant concentration |
| `unit` | Original unit |
| `observed_at` | Timestamp reported for this pollutant |
| `collected_at` | Time the application collected the observation |
| `source` | Data provider |
| `expires_at` | DynamoDB TTL timestamp |

A separate timestamp for each pollutant avoids overwriting one pollutant's observation when another pollutant reports at a different time. Queries are designed around partition-key and sort-key access rather than table scans.

### Collector implementation

The repository includes a separate `collector_handler.lambda_handler` and `services/collector.py`. The SAM template in `infra/phase2-template.yaml` defines:

- `ClearAirReadings` for pollutant observations.
- `ClearAirCollectionRuns` for collection-job outcomes.
- `ClearAirCache` for shared station/sensor metadata cache entries.
- A separate `clear-air-window-collector` Lambda.
- An EventBridge schedule (default `rate(30 minutes)` in the template).
- DynamoDB TTL configuration.

**Deployment-status distinction:** The collector and its infrastructure are implemented in the repository, but the existence of the template is not proof that the collector Lambda, EventBridge schedule, run table, or shared cache are deployed and actively operating in AWS. Verify those resources in the AWS account before relying on continuous historical collection. The deployed comparison Lambda's historical profile reads `ClearAirReadings`; if the table does not yet contain enough observations, the UI correctly reports insufficient history.

---

## Reliability and failure handling

The backend includes resilience mechanisms around upstream data retrieval:

- **Station cap:** limits the number of nearest stations compared (default 15).
- **Parallel fetching:** station data is fetched concurrently (default 5 workers).
- **Request deadline:** bounds total comparison time and allows completed station results to be returned.
- **Timeouts:** connect and read timeouts are bounded by the remaining request deadline.
- **Retries:** transient HTTP 429, 5xx, timeout, and connection failures may be retried with bounded exponential backoff and jitter. Other 4xx errors, including 401, are not retried.
- **Circuit breaker:** repeated upstream failures open a short cool-down period to avoid continuously sending requests to an unavailable provider.
- **Rate limiting:** an in-process token bucket provides a secondary per-client limit. It is per Lambda execution environment, not a globally shared quota.
- **Caching:** station lists and sensor metadata use an in-memory cache, with an optional shared DynamoDB cache layer. Expired cache entries may be served as stale only when upstream requests fail and are labelled as stale.
- **Partial results:** individual station failures are represented in the response rather than silently discarded.
- **No-data behaviour:** if no usable reading or cache entry exists, the API reports upstream unavailability rather than inventing readings.

The Phase 3 design decisions are documented in [`docs/phase3-decisions.md`](docs/phase3-decisions.md).

---

## Testing and production verification

The latest recorded backend test run during this development cycle completed with:

```text
123 passed in 17.93s
```

This verifies the tested local code paths at that point in time. It does not by itself prove that every AWS permission, deployed environment variable, upstream API credential, scheduled collector, or production data path is configured correctly.

Production verification completed during this deployment cycle:

- The Lambda code update reached `Active` / `Successful`.
- The deployed API Gateway accepted single-ground requests.
- The missing `POST /compare-grounds` API Gateway route was added and attached to the same Lambda integration.
- The deployed Amplify frontend subsequently completed multi-ground comparisons.
- The live UI displayed station counts, measured PM2.5 values, distance, observation age, evidence-station selection, and insufficient-history states.

A successful HTTP response alone does not prove that every station fetch succeeded. Check per-station status, `stations_found`, `stations_compared`, and failed-station details when evaluating a result.

---

## Security and cost considerations

### Security

- Keep `backend/.env` and `frontend/.env` local; never commit them.
- Never commit OpenAQ API keys, AWS access keys, session tokens, or other credentials.
- Store the production OpenAQ key in Lambda environment configuration or a dedicated secrets service; do not include it in deployment logs or CLI output.
- If a key is pasted into a chat, issue, screenshot, or shared terminal transcript, treat it as compromised and rotate it.
- Use least-privilege IAM permissions for Lambda and deployment identities.
- Do not print the full Lambda configuration when checking deployment status; filter the response to non-secret fields.

### Cost awareness

The project uses managed/serverless AWS services to avoid maintaining an always-on application server. However, serverless does not automatically mean free. Review actual usage and billing for:

- Lambda invocations, duration, and memory allocation.
- API Gateway requests.
- DynamoDB read/write capacity and storage.
- S3 artifact storage and requests.
- CloudWatch Logs ingestion and retention.
- Amplify build minutes, hosting, and bandwidth.
- EventBridge invocations if the historical schedule is activated.

The SAM template specifies capacity settings for its defined resources. Review throughput and expected usage before deploying it. Do not create duplicate tables, schedules, or collector functions without checking existing resources first.

---

## Limitations and roadmap

### Current limitations

- OpenAQ coverage and publication cadence vary by location and station.
- Some stations may fail or return no valid measurement.
- A nearby station is not a ground-level sensor at the selected activity location.
- Historical profiles depend on sufficient stored observations; newly created or sparsely populated history returns `insufficient_history`.
- The product does not forecast future PM2.5 or PM10.
- The evidence score is heuristic and has not been calibrated as a probability.
- The shared DynamoDB cache and scheduled collector must be verified independently in AWS before being treated as active production capabilities.
- Load-test results should not be interpreted as a comprehensive live OpenAQ/AWS capacity assessment.

### Roadmap

- Verify and operationalise scheduled historical collection.
- Confirm DynamoDB permissions, retention, and collection coverage.
- Add production monitoring and alarms for Lambda/API failures and collector health.
- Measure real OpenAQ latency and rate limits, then tune concurrency and deadlines.
- Evaluate additional authoritative data sources, including suitable India-specific sources.
- Improve mobile usability and progressive loading.
- Expand historical trend and coverage analysis without inventing missing data.

---

## Data source and disclaimer

Air-quality observations are retrieved from the **OpenAQ API v3**: https://docs.openaq.org/

Clear Air Window is an informational decision-support application. It is not an official AQI reporting service, medical advice, a forecasting system, or a guarantee of outdoor safety. Consult official local air-quality advisories and use appropriate judgement when planning outdoor activities.
