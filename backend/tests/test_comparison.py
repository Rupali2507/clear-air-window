from services.comparison_engine import compare_ground


# DEMO LOCATION: PATNA
ground_name = "Patna Cricket Ground"
latitude = 25.5941
longitude = 85.1376
radius = 25000


print("\n========== FIRST SEARCH ==========")

result1 = compare_ground(
    ground_name,
    latitude,
    longitude,
    radius
)

print("\nFirst search completed.")
print("Stations compared:", result1["stations_compared"])


print("\n========== SECOND SEARCH ==========")

result2 = compare_ground(
    ground_name,
    latitude,
    longitude,
    radius
)

print("\nSecond search completed.")
print("Stations compared:", result2["stations_compared"])


print("\n========== CACHE TEST COMPLETE ==========")