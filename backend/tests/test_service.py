import json

from services.aqi_service import get_station_data

data = get_station_data(10599)

print(json.dumps(data, indent=4))
