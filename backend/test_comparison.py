import json

from services.comparison_engine import compare_ground

result = compare_ground(
    ground_name="Demo Cricket Ground",
    latitude=25.615,
    longitude=85.142,
    radius=25000
)

print("\n========== POLLUTION COMPARISON ==========\n")

for station in result["pollution_ranking"]:

    pm25 = station["pollution"]["pm25"]

    print(
        station["station_name"],
        "| PM2.5:", pm25["value"],
        "| Distance:", station["distance_km"],
        "km"
    )


print("\n========== DATA RELIABILITY RANKING ==========\n")

for station in result["reliability_ranking"]:

    confidence = station["data_reliability"]["confidence"]

    print(
        station["station_name"],
        "| Confidence:", confidence["confidence_score"],
        "| Label:", confidence["confidence_label"]
    )

print("\n========== PRACTICE DECISION ==========\n")

import json

print(json.dumps(
    result["practice_decision"],
    indent=4
))    

print("\n========== DATA COVERAGE ==========\n")
print(json.dumps(result["data_coverage"], indent=4))