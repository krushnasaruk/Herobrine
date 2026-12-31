"""Location checks: what is flagged, and what a normal reporter may do unflagged."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from app.services.location_signals import LocationReport, distance_km, find_signals

START = datetime(2026, 12, 30, 6, 0, tzinfo=UTC)
NANDED = (19.1383, 77.3210)
KINWAT = (19.6330, 78.2000)
MUMBAI = (19.0760, 72.8777)


def _report(number: int, *, minutes: int = 0, **changes: Any) -> LocationReport:
    values: dict[str, Any] = {
        "complaint_id": f"HF-2026-{number}",
        "reporter": "web:one",
        "location": "Station road, Loha",
        "area": "Loha Taluka",
        "category_code": "c001",
        "created_at": START + timedelta(minutes=minutes),
        **changes,
    }
    return LocationReport(**values)


def _photo(number: int, place: tuple[float, float], minutes: int) -> LocationReport:
    return _report(
        number,
        minutes=minutes,
        location=f"Place {number}",
        latitude=place[0],
        longitude=place[1],
        accuracy_m=20.0,
        captured_at=START + timedelta(minutes=minutes),
    )


def _codes(*reports: LocationReport) -> dict[str, list[str]]:
    return {
        key[-1]: [signal.code for signal in signals]
        for key, signals in find_signals(reports).items()
    }


def test_same_place_reported_again_and_again_by_one_account() -> None:
    spelled = ["Station road, Loha", "station ROAD loha", "Station road Loha."]
    reports = [_report(n, minutes=n, location=text) for n, text in enumerate(spelled, 1)]
    assert _codes(*reports) == {str(n): ["repeated_place"] for n in (1, 2, 3)}
    signal = find_signals(reports)["HF-2026-1"][0]
    assert "3 times" in signal.detail
    assert signal.related == ("HF-2026-2", "HF-2026-3")


def test_neighbours_and_slow_repeats_are_not_flagged() -> None:
    neighbours = [_report(n, reporter=f"web:{n}") for n in (1, 2, 3)]
    over_days = [_report(n, minutes=n * 60 * 13) for n in (1, 2, 3)]
    other_problems = [_report(n, category_code=f"c00{n}") for n in (1, 2, 3)]
    assert _codes(*neighbours) == _codes(*over_days) == _codes(*other_problems) == {}


def test_one_account_across_many_talukas_in_a_day() -> None:
    talukas = ["Loha", "Kinwat", "Mukhed", "Biloli"]
    reports = [
        _report(n, minutes=n, area=name, location=f"Market, {name}")
        for n, name in enumerate(talukas, 1)
    ]
    assert _codes(*reports) == {str(n): ["many_areas"] for n in (1, 2, 3, 4)}
    assert _codes(*reports[:3]) == {}


def test_photo_positions() -> None:
    assert 100 < distance_km(NANDED, KINWAT) < 115
    assert _codes(_photo(1, MUMBAI, 0)) == {"1": ["photo_outside_district"]}
    assert _codes(_photo(1, NANDED, 0), _photo(2, KINWAT, 10)) == {
        "1": ["impossible_travel"],
        "2": ["impossible_travel"],
    }
    # The same trip in three hours is an ordinary drive.
    assert _codes(_photo(1, NANDED, 0), _photo(2, KINWAT, 180)) == {}


def test_text_that_cannot_be_a_place() -> None:
    assert _codes(_report(1, location="....")) == {"1": ["no_real_place"]}
    assert _codes(_report(1, location="12345")) == {"1": ["no_real_place"]}
    assert _codes(_report(1, location="aaaaaaa")) == {"1": ["no_real_place"]}
    for place in ("Loha", "लोहा", "Ward 5", "शाळेजवळ"):
        assert _codes(_report(1, location=place)) == {}
