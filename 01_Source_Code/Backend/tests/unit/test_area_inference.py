"""Finding the area in a citizen's own words, without guessing."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "Other_Files" / "scripts"))

from seed_nanded_hierarchy import (
    build_official_localities,
    build_synthetic_nanded_seed,
)

from app.services.area_inference import infer_area

_SEED, _ = build_synthetic_nanded_seed(now=datetime(2026, 12, 1, tzinfo=UTC))
_TALUKAS = {
    unit.name.removesuffix(" Taluka"): unit for unit in _SEED if unit.unit_type.value == "taluka"
}
_UNITS = (*_SEED, *build_official_localities(_TALUKAS))


@pytest.mark.parametrize(
    ("text", "unit_code"),
    [
        ("Near the bus stand, Loha", "tal-loha"),
        ("Loha, Nanded", "tal-loha"),
        ("Station Road, Nanded", "tal-nanded"),
        ("Vazirabad Chowk, Nanded", "loc-nanded-wazirabad"),
        ("शिवाजी नगर, नांदेड", "loc-nanded-shivaji_nagar"),
        ("Sonkhed, Nanded", "loc-loha-sonkhed"),
        ("Tamsa", "loc-hadgaon-tamsa"),
        ("KANDHAR taluka", "tal-kandhar"),
    ],
)
def test_names_one_area(text: str, unit_code: str) -> None:
    area = infer_area(text, _UNITS)
    assert area is not None
    assert area.unit.unit_code == unit_code


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Near the big tree",
        "Road between Loha and Kandhar",  # two talukas
        "Behind Ravi's shop",  # a person's name that is also a village
        "Lohagaon, Pune",  # only part of a word
    ],
)
def test_says_nothing_when_unsure(text: str) -> None:
    assert infer_area(text, _UNITS) is None


def test_two_streets_of_one_taluka_stay_apart() -> None:
    station = infer_area("Station Road, Nanded", _UNITS)
    same = infer_area("station road Nanded", _UNITS)
    market = infer_area("Old Market, Nanded", _UNITS)
    assert station is not None and same is not None and market is not None
    assert station.place_words == same.place_words == ("road", "station")
    assert market.place_words != station.place_words
