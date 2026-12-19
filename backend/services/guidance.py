"""Practice guidance bands for PM2.5 (Task 4).

Breakpoints follow India's CPCB PM2.5 categories (µg/m³). CPCB defines them
for 24-hour averages, so applying them to one hourly reading is a rough guide,
not an official AQI. Verify the numbers on the official CPCB source.
"""

BANDS = [
    (30, "good", "Good",
     "Low concern for outdoor practice."),
    (60, "satisfactory", "Satisfactory",
     "Low concern; sensitive players may notice minor effects."),
    (90, "moderate", "Moderate",
     "Consider lighter sessions; players with breathing problems should take care."),
    (120, "poor", "Poor",
     "Consider shortening practice or moving it indoors."),
    (250, "very_poor", "Very poor",
     "Avoid strenuous outdoor practice."),
    (float("inf"), "severe", "Severe",
     "Avoid outdoor practice."),
]

DISCLAIMER = (
    "Practice guidance based on CPCB PM2.5 categories applied to a single "
    "reading. Not an official AQI or a health or safety guarantee."
)


def band_for(value):
    if value is None:
        return None
    for upper, key, label, note in BANDS:
        if value <= upper:
            return {"key": key, "label": label, "note": note}
    return None