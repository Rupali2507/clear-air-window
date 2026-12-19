# Clear Air Window 🌍

**Find a better air window. Make informed outdoor decisions.**

Clear Air Window is a location-independent, evidence-based air-quality assessment platform designed to help outdoor activity organizers make informed decisions before planning outdoor activities.

The application discovers nearby air-quality monitoring stations, compares pollutant concentrations, evaluates observation freshness, and assesses the reliability of available monitoring evidence through an interactive dashboard.

🌐 **Live Demo:** https://clear-air-window-9s94ib.amplify.app/

---

## 🎯 Problem Statement

Outdoor activities such as cricket practice, football training, and other sports are influenced by environmental conditions, particularly air quality.

However, organizers often face challenges:

- Identifying nearby air-quality monitoring stations.
- Comparing pollutant concentrations across multiple stations.
- Understanding how recent available measurements are.
- Evaluating whether monitoring data is reliable enough to support a decision.
- Making informed decisions without confusing pollutant concentrations with official AQI measurements.

Clear Air Window addresses these challenges by transforming raw monitoring data into understandable, evidence-based insights.

## ✨ Key Features

- **Location-Based Discovery:** Find nearby air-quality monitoring stations using geographical coordinates.
- **Multi-Station Comparison:** Compare pollutant measurements across multiple stations.
- **Pollutant Analysis:** Evaluate PM2.5 and PM10 concentrations.
- **Distance Assessment:** Calculate the distance between the selected location and monitoring stations.
- **Data Freshness Evaluation:** Classify observations based on their age.
- **Evidence Reliability Scoring:** Evaluate monitoring evidence using distance, freshness, and pollutant availability.
- **Pollution Ranking:** Compare stations based on pollutant concentrations.
- **Reliability Ranking:** Identify stations with stronger monitoring evidence.
- **Evidence-Based Practice Assessment:** Avoid unsupported recommendations when monitoring evidence is insufficient.
- **Historical Data Storage:** Store observations using Amazon DynamoDB.

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Frontend | React.js, Vite |
| Styling | Tailwind CSS |
| Backend | Python, FastAPI |
| External Data | OpenAQ API v3 |
| Database | Amazon DynamoDB |
| Serverless Compute | AWS Lambda |
| API Management | Amazon API Gateway |
| Frontend Hosting | AWS Amplify |
| Version Control | Git, GitHub |

## 🏗️ System Architecture

```text
                 USER
                   |
                   v
          React + Vite Frontend
                   |
                   v
             AWS Amplify
                   |
                   v
           Amazon API Gateway
                   |
                   v
              AWS Lambda
                   |
          +--------+--------+
          |                 |
          v                 v
      OpenAQ API         DynamoDB
          |                 |
          v                 v
   Monitoring Data    Historical Storage
          |
          v
    Comparison Engine
          |
    +-----+------+----------------+
    |            |                |
    v            v                v
 Distance     Freshness      Reliability
 Assessment   Evaluation      Scoring
    |            |                |
    +------------+----------------+
                 |
                 v
        Practice Assessment
                 |
                 v
          Results Dashboard
```

### AWS Deployment

The application is deployed using AWS serverless infrastructure.

| AWS Service | Responsibility |
|---|---|
| AWS Amplify | Hosts the React frontend |
| AWS API Gateway | Exposes the backend HTTP endpoint |
| AWS Lambda | Executes backend comparison logic |
| Amazon DynamoDB | Stores historical observations |

**Production frontend:**  
https://clear-air-window-9s94ib.amplify.app/

**Backend API:**  
`https://9fst28sxh0.execute-api.ap-southeast-2.amazonaws.com`

## 🧠 Evidence Intelligence

The application evaluates monitoring evidence using three factors:

| Factor | Weight |
|---|---:|
| Distance | 40% |
| Data Freshness | 40% |
| PM2.5 Availability | 20% |

### Observation Freshness Classification

| Observation Age | Status |
|---|---|
| Up to 30 minutes | Fresh |
| Up to 60 minutes | Aging |
| Up to 180 minutes | Stale |
| Above 180 minutes | Very Stale |

The reliability score is a heuristic designed to compare evidence quality. It is not an official air-quality standard or calibrated probability.

### Responsible Decision-Making

Clear Air Window follows an evidence-first approach:

- PM2.5 and PM10 values represent pollutant concentrations in µg/m³, not AQI.
- Nearby monitoring stations do not directly measure conditions at the selected ground.
- Lower pollutant concentrations do not automatically establish that a location is safe.
- Stale or insufficient observations must not produce unsupported practice recommendations.
- The application does not currently predict future air quality.

## 📁 Project Structure

```text
clear-air-window/
│
├── frontend/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── main.jsx
│   │   ├── index.css
│   │   └── services/
│   │       └── api.js
│   ├── package.json
│   └── .env
│
├── backend/
│   ├── main.py
│   ├── services/
│   │   ├── station_service.py
│   │   ├── aqi_service.py
│   │   ├── intelligence.py
│   │   ├── comparison_engine.py
│   │   ├── practice_decision.py
│   │   ├── evidence.py
│   │   ├── observation_store.py   # per-pollutant history store
│   │   ├── collector.py           # scheduled collection run
│   │   ├── coverage.py            # coverage and collection success
│   │   ├── http_client.py         # timeouts, retries, circuit breaker, deadline
│   │   ├── cache.py               # memory + shared DynamoDB cache
│   │   ├── rate_limit.py          # per-client token bucket
│   │   ├── providers/             # data-source adapter (OpenAQ)
│   │   └── dynamodb_service.py
│   ├── lambda_function.py         # compare API
│   ├── collector_handler.py       # scheduled collector (EventBridge)
│   ├── history_cli.py             # inspect stored history
│   └── .env
│
├── infra/
│   └── phase2-template.yaml       # tables, TTL, collector, schedule
├── docs/
│   ├── phase2-decisions.md
│   └── phase3-decisions.md
│
└── README.md
```

## ⚙️ Local Setup

### Prerequisites

- Python 3.10+
- Node.js and npm
- AWS account
- OpenAQ API key

### 1. Clone the repository

```bash
git clone https://github.com/Rupali2507/clear-air-window.git
cd clear-air-window
```

### 2. Backend Setup

```bash
cd backend

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

Create a `.env` file inside the backend directory:

```env
OPENAQ_API_KEY=your_openaq_api_key
READINGS_TABLE=ClearAirReadings
RUNS_TABLE=ClearAirCollectionRuns
```

`DYNAMODB_TABLE` (the legacy `ClearAirObservations` table) is no longer written.
See `docs/phase2-decisions.md`.

Configure AWS credentials securely if using DynamoDB locally.

Start the backend:

```bash
uvicorn main:app --reload
```

Backend runs at:

`http://127.0.0.1:8000`

### 3. Frontend Setup

Open another terminal:

```bash
cd frontend
npm install
```

Create a `.env` file:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

Start the frontend:

```bash
npm run dev
```

Open the local Vite URL displayed in the terminal.

### Production Environment Configuration

For the deployed frontend, configure the following environment variable in AWS Amplify:

```env
VITE_API_BASE_URL=https://9fst28sxh0.execute-api.ap-southeast-2.amazonaws.com
```

Environment variables must be configured separately for local development and production.

Never commit API keys, AWS credentials, or `.env` files.

### Historical collection

```bash
pip install -r requirements-dev.txt     # tests (moto mocks DynamoDB)
python -m pytest test_phase2.py test_1.py

python history_cli.py collect           # one collection run now
python history_cli.py runs --hours 168  # run success rate
python history_cli.py coverage --station <id> --hours 168
python history_cli.py history  --station <id> --pollutant pm25 --hours 24
```

Deploy the tables and the scheduled collector with `infra/phase2-template.yaml`
(`sam deploy --template-file infra/phase2-template.yaml --guided`).

## 🚀 Future Enhancements

- Integration of additional authoritative air-quality data sources.
- Progressive loading of station comparisons.
- Historical air-quality trend analysis.
- Hourly air-quality comparisons.
- More robust evidence-based practice recommendations.
- Improved mobile responsiveness.
- Enhanced production monitoring and observability.

## 📊 Project Status

**Live Deployment – Development and Enhancement Ongoing**

The project currently includes:

- React frontend deployed on AWS Amplify.
- Python backend deployed using AWS Lambda.
- HTTP API integration through Amazon API Gateway.
- OpenAQ API v3 integration.
- DynamoDB observation storage, one item per pollutant observation.
- Scheduled collection (EventBridge + collector Lambda) with per-run status records and coverage reporting.
- Request time budget with partial results, retries with backoff, circuit breaker, shared DynamoDB cache and per-client rate limiting (`docs/phase3-decisions.md`).
- Location-based monitoring station discovery.
- Pollutant comparison and evidence reliability assessment.
- Production frontend successfully communicating with the deployed backend.

Further work is focused on improving performance, historical analysis, data coverage, and the quality of evidence-based recommendations.

## 📡 Data Source

Air-quality observations are retrieved from the OpenAQ API.

Documentation: https://docs.openaq.org/

## ⚠️ Disclaimer

Clear Air Window is an informational decision-support application. Its results should not be interpreted as official AQI measurements, medical advice, or a guarantee of outdoor safety.

Always consider official local air-quality advisories when making outdoor activity decisions.