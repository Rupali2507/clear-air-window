"""Single best-ground recommendation with an honest confidence label (Task 3)."""

NEAR_KM = 3.0
MID_KM = 10.0
from services.guidance import DISCLAIMER, band_for
# Adjusts a value for how much we trust it (a heuristic, not a probability).
PENALTY = {"High": 1.0, "Medium": 1.15, "Low": 1.4}
TIE_RATIO = 1.10   # scores within 10% of the best count as about equal


def _closeness(e):
    distance = e["distance_km"] if e["distance_km"] is not None else 1e9
    return (distance, e["adjusted"])


def _rank_key(e, solid, contenders):
    in_tie = any(e is c for c in contenders)
    return (
        not any(e is s for s in solid),
        not in_tie,
        _closeness(e) if in_tie else (e["adjusted"], 0.0),
    )
from services.intelligence import (
    AGING_MAX_MINUTES,
    FRESH_MAX_MINUTES,
    STALE_MAX_MINUTES,
)

def _hour(h):
    h = int(h) % 24
    return f"{h % 12 or 12} {'pm' if h >= 12 else 'am'}"


def _confidence(station, window_ok):
    distance = station.get("distance_km")
    age = station.get("age_minutes")
    points, reasons, improve = 0, [], []

    if distance is not None and distance <= NEAR_KM:
        points += 2
        reasons.append(f"station {distance:.1f} km away")
    elif distance is not None and distance <= MID_KM:
        points += 1
        reasons.append(f"station {distance:.1f} km away (not next door)")
        improve.append("a station closer to the ground")
    else:
        d = f"{distance:.1f} km" if distance is not None else "an unknown distance"
        reasons.append(f"nearest usable station is {d} away")
        improve.append("a station closer to the ground")

    if age is not None and age <= FRESH_MAX_MINUTES:
        points += 2
        reasons.append("reading is fresh")
    elif age is not None and age <= AGING_MAX_MINUTES:
        points += 2
        reasons.append("reading is current (within the usual hourly delay)")
    elif age is not None and age <= STALE_MAX_MINUTES:
        points += 1
        reasons.append("reading is a few hours old")
        improve.append("a fresher reading")
    else:
        reasons.append("reading is old")
        improve.append("a fresher reading")

    if window_ok:
        points += 2
        reasons.append("a time-of-day pattern from stored history")
    else:
        reasons.append("not enough stored history for a time-of-day pattern")
        improve.append("more stored history (collected automatically)")

    label = "High" if points >= 5 else "Medium" if points >= 3 else "Low"
    return label, reasons, improve


def _entry(ground):
    ev = ground.get("evidence_station")
    pm25 = (ev or {}).get("pm25") or {}
    if not ev or pm25.get("value") is None:
        return {
            "ground_name": ground.get("ground_name"),
            "usable": False,
            "reason": ground.get("reason") or "No usable PM2.5 reading.",
        }

    w = ev.get("window") or {}
    window = w.get("best_window") if w.get("status") == "ok" else None
    label, reasons, improve = _confidence(ev, window is not None)
    return {
        "ground_name": ground.get("ground_name"),
        "usable": True,
        "station_name": ev.get("station_name"),
        "distance_km": ev.get("distance_km"),
        "age_minutes": ev.get("age_minutes"),
        "current_value": pm25["value"],
        "band": band_for(pm25["value"]),
        "window": window,
        "confidence": label,
        "confidence_reasons": reasons,
        "would_raise_confidence": improve,
    }


def decide(grounds):
    entries = [_entry(g) for g in grounds]
    usable = [e for e in entries if e["usable"]]

    if not usable:
        return {
            "status": "no_evidence",
            "headline": "No ground has usable PM2.5 evidence right now.",
            "recommended": None,
            "ranking": entries,
            "basis": None,
            "caveats": _caveats(),
        }

    window_basis = all(e["window"] for e in usable)
    for e in usable:
        e["value"] = e["window"]["p75"] if window_basis else e["current_value"]
        e["adjusted"] = round(e["value"] * PENALTY[e["confidence"]], 1)
        e["value_band"] = band_for(e["value"])

    solid = [e for e in usable if e["confidence"] in ("High", "Medium")]
    pool = solid or usable
    status = "recommended" if solid else "tentative"

    best = min(e["adjusted"] for e in pool)
    contenders = [e for e in pool if e["adjusted"] <= best * TIE_RATIO]
    winner = min(contenders, key=_closeness)
    tied = [e for e in contenders if e is not winner]

    for e in usable:
        if (e is not winner and e["confidence"] == "Low"
                and e["value"] < winner["value"]):
            e["note"] = (
                f"Reads lower ({e['value']:.1f} µg/m³) but the evidence is "
                f"weak: {e['confidence_reasons'][0]}, "
                f"{e['confidence_reasons'][1]}."
            )

    usable.sort(key=lambda e: _rank_key(e, solid, contenders))
    for rank, e in enumerate(usable, start=1):
        e["rank"] = rank
    ranking = usable + [e for e in entries if not e["usable"]]

    return {
        "status": status,
        "headline": _headline(winner, status, window_basis,tied),
        "tied_with": [e["ground_name"] for e in tied],
        "recommended": {
            "ground_name": winner["ground_name"],
            "confidence": winner["confidence"],
            "window": winner["window"] if window_basis else None,
            "value": winner["value"],
            "band": winner["value_band"],
        },
        "ranking": ranking,
        "basis": "typical_window" if window_basis else "current_reading",
        "caveats": _caveats(),
    }


def _headline(winner, status, window_basis, tied=()):
    name, conf = winner["ground_name"], winner["confidence"]
    if status == "tentative":
        return (f"Tentative: {name} looks best, but the evidence is weak "
                f"({conf} confidence).")
    if window_basis:
        w = winner["window"]
        text = (f"Best choice: {name}, {_hour(w['start_hour'])} to "
                f"{_hour(w['end_hour'])}. {conf} confidence.")
    else:
        text = (f"Best choice right now: {name}. {conf} confidence. "
                "A time-of-day pattern is not available yet.")
    if tied:
        names = ", ".join(e["ground_name"] for e in tied)
        text += (f" {names} read about the same; {name} has the closer "
                 "station.")
    return text

def _caveats():
    return [
        "PM2.5 values are raw concentrations in µg/m³, not AQI.",
        "Stations do not measure the air at the ground itself.",
        "Time-of-day windows come from past readings, not a forecast.",
    ]