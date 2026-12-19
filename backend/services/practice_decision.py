from services.evidence import is_current, is_valid


def generate_practice_decision(comparisons):

    limitations = [
        "Measurements are from nearby monitoring stations, not directly from the ground.",
        "Station readings may not represent conditions across the entire practice area.",
        "The reliability score is a heuristic, not a calibrated probability.",
        "PM2.5 and PM10 are raw concentrations (ug/m3), not AQI.",
        "This assessment does not establish whether outdoor practice is safe."
    ]

    # Stations with a valid PM2.5 reading (current or stale)
    stations_with_pm25 = [
        station for station in comparisons
        if is_valid(station["pollution"]["pm25"])
    ]

    # Stations whose PM2.5 reading is current enough to be ranked.
    # Stale readings must never be presented as the best current option.
    current_pm25_stations = [
        station for station in stations_with_pm25
        if is_current(station["pollution"]["pm25"])
    ]

    # Stations whose OWN PM2.5 timestamp is fresh
    fresh_stations = [
        station for station in current_pm25_stations
        if station["pollution"]["pm25"]["freshness"] == "fresh"
    ]

    # Best reported PM2.5 among CURRENT readings only
    best_pm25 = None

    if current_pm25_stations:

        best_station = min(
            current_pm25_stations,
            key=lambda station: station["pollution"]["pm25"]["value"]
        )

        best_pm25 = {
            "station": best_station["station_name"],
            "value": best_station["pollution"]["pm25"]["value"],
            "unit": best_station["pollution"]["pm25"]["unit"],
            "observed_at": best_station["pollution"]["pm25"]["observed_at"],
            "age_minutes": best_station["pollution"]["pm25"]["age_minutes"]
        }

    # Strongest available evidence
    strongest_evidence = None

    if comparisons:

        strongest_station = max(
            comparisons,
            key=lambda station: station["data_reliability"]
            ["confidence"]["confidence_score"]
        )

        strongest_evidence = {
            "station": strongest_station["station_name"],
            "score": strongest_station["data_reliability"]
            ["confidence"]["confidence_score"],
            "label": strongest_station["data_reliability"]
            ["confidence"]["confidence_label"],
            "basis": strongest_station["data_reliability"]["basis"]
        }

    # Evidence-based status
    if not fresh_stations:

        decision_status = "INSUFFICIENT_EVIDENCE"

        summary = (
            "There are no fresh PM2.5 observations available. "
            "A meaningful current assessment cannot be made."
        )

    else:

        decision_status = "REVIEW_REQUIRED"

        summary = (
            "Fresh monitoring observations are available. "
            "Review pollution concentrations, station distances "
            "and evidence reliability before making a practice decision."
        )

    return {
        "decision_status": decision_status,
        "summary": summary,

        "stations_with_pm25": len(stations_with_pm25),
        "stations_with_current_pm25": len(current_pm25_stations),
        "fresh_stations": len(fresh_stations),

        "best_reported_pm25": best_pm25,

        "strongest_evidence": strongest_evidence,

        "limitations": limitations
    }