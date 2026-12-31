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
# Without stored spellings, like a database that was seeded before they existed.
_UNITS = tuple(
    unit.model_copy(update={"metadata": {}})
    for unit in (*_SEED, *build_official_localities(_TALUKAS))
)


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
        ("शिवाजी चौक भोकर", "tal-bhokar"),
        ("शिवाजी चौक, भोकरमध्ये", "tal-bhokar"),
        ("भोकरला", "tal-bhokar"),
        ("भोकर में पानी की टंकी के पास", "tal-bhokar"),
        ("लोहा, नांदेड", "tal-loha"),
        ("लोह्यात", "tal-loha"),
        ("देगलुर", "tal-degloor"),
        ("देगलुरात", "tal-degloor"),
        ("मुदखेड़", "tal-mudkhed"),
        ("नान्देड", "tal-nanded"),
        ("बस स्थानक, हदगावात", "tal-hadgaon"),
        ("तामसा", "loc-hadgaon-tamsa"),
        ("तामसा, हदगाव", "loc-hadgaon-tamsa"),
        ("सोनखेड, नांदेड", "loc-loha-sonkhed"),
        ("भोकर शहर", "loc-bhokar-bhokar_town"),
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
        "नांदेडकर यांच्या घराजवळ",  # a surname
        "लोहार गल्ली",  # the blacksmiths' lane
        "लोहा आणि कंधार रस्ता",  # two talukas
        "लहान पूल",  # a small bridge, not Lahan
        "शिवाजी चौक",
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


def test_a_marathi_ending_does_not_change_the_place() -> None:
    plain = infer_area("शिवाजी चौक, भोकर", _UNITS)
    joined = infer_area("शिवाजी चौक, भोकरमध्ये", _UNITS)
    assert plain is not None and joined is not None
    assert plain.place_words == joined.place_words == ("चौक", "शिवाजी")
