import os
import requests
import json
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OPENAQ_API_KEY")

LOCATION_ID = 5652

url = f"https://api.openaq.org/v3/locations/{LOCATION_ID}/latest"

headers = {
    "X-API-Key": API_KEY
}

response = requests.get(
    url,
    headers=headers,
    params={"limit": 100},
    timeout=30
)

print("Status:", response.status_code)

response.raise_for_status()

data = response.json()

print(json.dumps(data, indent=4))