# Clear Air Window 🌍

**Evidence-based air quality insights for outdoor activity planning.**

Clear Air Window is a location-independent application designed to help outdoor activity organizers assess nearby air-quality monitoring stations before planning outdoor activities.

The application discovers nearby monitoring stations, retrieves pollutant observations, evaluates data freshness and evidence reliability, and presents comparisons through an interactive dashboard.

## 🎯 Problem Statement

Outdoor activities such as cricket practice, football training and other sports are affected by air quality.

However, organizers often face challenges:
- Identifying nearby air-quality monitoring stations.
- Comparing pollutant concentrations across stations.
- Understanding how recent the available measurements are.
- Determining whether the available data is reliable enough to support a decision.

Clear Air Window aims to make this information easier to understand.

## ✨ Key Features

- Location-based air-quality station discovery.
- Comparison of nearby monitoring stations.
- PM2.5 and PM10 concentration analysis.
- Distance calculation between monitoring stations and selected locations.
- Observation freshness classification.
- Evidence reliability scoring.
- Pollution and reliability rankings.
- Evidence-based practice assessment.
- Historical observation storage using DynamoDB.

## 🛠️ Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, Vite |
| Styling | Tailwind CSS |
| Backend | Python, FastAPI |
| External Data | OpenAQ API v3 |
| Database | Amazon DynamoDB |
| Serverless Compute | AWS Lambda |
| API Management | Amazon API Gateway |
| Scheduling | Amazon EventBridge |
| Frontend Hosting | AWS Amplify |

## 🏗️ Architecture

```text
React Frontend
      |
      v
API Gateway
      |
      v
AWS Lambda / Backend API
      |
      +------------------+
      |                  |
      v                  v
   OpenAQ             DynamoDB
      |
      v
Station Observations
      |
      v
Comparison Engine
      |
      +------------------+
      |         |        |
      v         v        v
  Distance  Freshness  Reliability
      |         |        |
      +---------+--------+
                |
                v
        Practice Assessment
                |
                v
          Dashboard
```

EventBridge is intended to trigger scheduled data collection through Lambda.

## 🧠 Intelligence and Assessment

Clear Air Window evaluates monitoring evidence using three factors:

| Factor | Weight |
|---|---:|
| Distance | 40% |
| Data Freshness | 40% |
| PM2.5 Availability | 20% |

The current freshness classification is:

| Observation Age | Status |
|---|---|
| Up to 30 minutes | Fresh |
| Up to 60 minutes | Aging |
| Up to 180 minutes | Stale |
| Above 180 minutes | Very Stale |

The reliability score is a heuristic designed to help compare evidence quality. It is not an official air-quality standard or calibrated probability.

### Important Limitations

- PM2.5 and PM10 values represent pollutant concentrations, not AQI.
- Nearby monitoring stations do not directly measure conditions at the selected ground.
- A lower pollutant concentration does not automatically establish that a location is safe.
- The application does not currently predict future air quality.
- Practice-time recommendations require sufficient historical observations and further validation.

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
│   │   └── dynamodb_service.py
│   ├── lambda_function.py
│   └── .env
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
git clone <YOUR_REPOSITORY_URL>
cd clear-air-window
```

### 2. Backend setup

```bash
cd backend

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

Create a `.env` file inside the backend directory:

```env
OPENAQ_API_KEY=your_openaq_api_key
DYNAMODB_TABLE=ClearAirObservations
```

Configure AWS credentials securely if using DynamoDB locally.

Start the backend:

```bash
uvicorn main:app --reload
```

Backend runs at:

```text
http://127.0.0.1:8000
```

### 3. Frontend setup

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

Open the local Vite URL shown in the terminal.

## ☁️ AWS Deployment

The planned production architecture uses:

1. AWS Lambda for serverless backend execution.
2. Amazon API Gateway for HTTP access.
3. Amazon DynamoDB for observation storage.
4. Amazon EventBridge for scheduled collection.
5. AWS Amplify for frontend hosting.

Deployment configuration and environment variables must be set separately for each environment.

Never commit API keys, AWS credentials or `.env` files.

## 🚀 Future Enhancements

- Integration of additional authoritative air-quality data sources.
- Improved caching and API rate-limit handling.
- Progressive loading of station comparisons.
- Historical air-quality trend analysis.
- Hourly air-quality comparisons.
- More robust evidence-based practice recommendations.
- Improved mobile responsiveness.
- Production deployment and monitoring.

## 📊 Project Status

**Development in progress.**

The backend comparison pipeline, OpenAQ integration and DynamoDB storage have been implemented and tested locally.

Frontend stabilization, performance improvements and final cloud deployment are ongoing.

## 📄 Data Source

Air-quality observations are currently retrieved from the OpenAQ API.

Official documentation: https://docs.openaq.org/

## ⚠️ Disclaimer

Clear Air Window is an informational decision-support application. Its results should not be interpreted as official AQI measurements, medical advice or a guarantee of outdoor safety.

Always consider official local air-quality advisories when making outdoor activity decisions.