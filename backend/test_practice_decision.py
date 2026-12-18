from services.practice_decision import generate_practice_decision


sample_comparisons = [
    {
        "station_name": "Rajbansi Nagar",
        "pollution": {
            "pm25": {
                "value": 46.0,
                "unit": "µg/m³"
            }
        },
        "data_reliability": {
            "freshness": {
                "status": "stale"
            },
            "confidence": {
                "confidence_score": 62.72,
                "confidence_label": "Medium"
            }
        }
    },
    {
        "station_name": "Muradpur",
        "pollution": {
            "pm25": {
                "value": 77.0,
                "unit": "µg/m³"
            }
        },
        "data_reliability": {
            "freshness": {
                "status": "fresh"
            },
            "confidence": {
                "confidence_score": 73.0,
                "confidence_label": "Medium"
            }
        }
    }
]


result = generate_practice_decision(sample_comparisons)

import json

print(json.dumps(result, indent=4))