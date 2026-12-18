from services.intelligence import (
    calculate_distance,
    calculate_freshness,
    calculate_reliability
)

# Example ground and monitoring station coordinates
ground = (25.615, 85.142)

station = (25.619651, 85.147382)

distance = calculate_distance(
    ground[0], ground[1],
    station[0], station[1]
)

freshness = calculate_freshness(
    "2026-12-17T14:15:00Z"
)

reliability = calculate_reliability(
    distance,
    freshness["age_minutes"],
    True
)

print("Distance:", distance, "km")
print("Freshness:", freshness)
print("Reliability:", reliability)
