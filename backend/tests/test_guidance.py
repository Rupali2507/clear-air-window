import pytest

from services.guidance import band_for


@pytest.mark.parametrize("value,key", [
    (0, "good"), (30, "good"), (30.5, "satisfactory"), (22.8, "good"),
    (79.7, "moderate"), (106.0, "poor"), (156.5, "very_poor"),
    (250, "very_poor"), (300, "severe"),
])
def test_bands(value, key):
    assert band_for(value)["key"] == key


def test_missing_value_has_no_band():
    assert band_for(None) is None