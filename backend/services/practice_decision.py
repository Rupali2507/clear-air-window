def generate_practice_decision(comparisons):

    limitations = [
        "Measurements are from nearby monitoring stations, not directly from the ground.",
        "Station readings may not represent conditions across the entire practice area.",
        "The reliability score is a heuristic, not a calibrated probability.",
        "This assessment does not establish whether outdoor practice is safe."
    ]

    # Stations with PM2.5 measurements
    stations_with_pm25 = [
        station for station in comparisons
        if station["pollution"]["pm25"] is not None
    ]

    # Stations with fresh PM2.5 observations
    fresh_stations = [
        station for station in stations_with_pm25
        if station["data_reliability"]["freshness"]["status"] == "fresh"
    ]

    # Best reported PM2.5 concentration
    best_pm25 = None

    if stations_with_pm25:

        best_station = min(
            stations_with_pm25,
            key=lambda station: station["pollution"]["pm25"]["value"]
        )

        best_pm25 = {
            "station": best_station["station_name"],
            "value": best_station["pollution"]["pm25"]["value"],
            "unit": best_station["pollution"]["pm25"]["unit"]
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
            ["confidence"]["confidence_label"]
        }

    # Evidence-based status
    if not stations_with_pm25 or not fresh_stations:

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
        "fresh_stations": len(fresh_stations),

        "best_reported_pm25": best_pm25,

        "strongest_evidence": strongest_evidence,

        "limitations": limitations
    }