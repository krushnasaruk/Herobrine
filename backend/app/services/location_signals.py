"""Find complaint locations that look like spam or a mistake, for a person to check.

A signal never rejects, hides or delays a complaint. Each one says what was measured, so an
officer can judge it. Nothing is stored: signals are worked out when the page is opened.
"""

from __future__ import annotations

import math
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Any, Literal

from sqlalchemy import ColumnElement, and_, exists, func, select

from app.database.engine import DatabaseManager
from app.database.tables import complaint_photos_table, complaints_table
from app.infrastructure.postgres_repositories import routed_department_expression
from app.interfaces.hierarchy import HierarchyRepository
from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType
from app.services.area_inference import infer_area

SignalCode = Literal[
    "repeated_place", "many_areas", "impossible_travel", "photo_outside_district", "no_real_place"
]

WINDOW = timedelta(hours=24)
LIST_DAYS = 30
REPEATED_REPORTS = 3
AREA_COUNT = 4
_FAST_KMH = 150.0
_FAR_KM = 20.0
# A box around Nanded district with about 10 km to spare on every side.
_SOUTH, _NORTH, _WEST, _EAST = 18.15, 20.05, 76.85, 78.45

_c = complaints_table
_p = complaint_photos_table


@dataclass(frozen=True, slots=True)
class LocationReport:
    """The parts of one complaint that the checks compare."""

    complaint_id: str
    reporter: str
    location: str
    area: str | None
    category_code: str
    created_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    captured_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class LocationSignal:
    """One finding, with the numbers behind it in plain words."""

    code: SignalCode
    detail: str
    related: tuple[str, ...] = ()


def distance_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two latitude and longitude pairs."""
    lat1, lon1, lat2, lon2 = (math.radians(value) for value in (*a, *b))
    half = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(half)))


def _place_key(text: str) -> str:
    kept = (
        char if unicodedata.category(char)[0] in "LMN" else " "
        for char in unicodedata.normalize("NFKC", text).casefold()
    )
    return " ".join("".join(kept).split())


def _is_no_place(text: str) -> bool:
    """True for text such as "....", "12345" or "aaaaaa" that cannot name a place."""
    letters = [char for char in _place_key(text) if char.isalpha()]
    return len(letters) < 2 or (len(letters) > 3 and len(set(letters)) == 1)


def find_signals(reports: Sequence[LocationReport]) -> dict[str, tuple[LocationSignal, ...]]:
    """Return the signals of every report that has at least one."""
    found: defaultdict[str, list[LocationSignal]] = defaultdict(list)
    by_reporter: defaultdict[str, list[LocationReport]] = defaultdict(list)
    for report in reports:
        by_reporter[report.reporter].append(report)
        if _is_no_place(report.location):
            found[report.complaint_id].append(
                LocationSignal("no_real_place", "The location text does not name a place.")
            )
        if (
            report.latitude is not None
            and report.longitude is not None
            and not (_SOUTH <= report.latitude <= _NORTH and _WEST <= report.longitude <= _EAST)
        ):
            found[report.complaint_id].append(
                LocationSignal(
                    "photo_outside_district",
                    "The photo was taken outside Nanded district "
                    f"({report.latitude:.3f}, {report.longitude:.3f}).",
                )
            )
    for mine in by_reporter.values():
        mine.sort(key=lambda item: item.created_at)
        _repeated_places(mine, found)
        _many_areas(mine, found)
        _impossible_travel(mine, found)
    return {complaint_id: tuple(signals) for complaint_id, signals in found.items()}


def _windows(reports: Sequence[LocationReport]) -> list[Sequence[LocationReport]]:
    """The longest run of reports within 24 hours that starts at each report."""
    runs: list[Sequence[LocationReport]] = []
    end = 0
    for start, first in enumerate(reports):
        while end < len(reports) and reports[end].created_at - first.created_at <= WINDOW:
            end += 1
        runs.append(reports[start:end])
    return runs


def _add_once(
    found: defaultdict[str, list[LocationSignal]],
    run: Sequence[LocationReport],
    code: SignalCode,
    detail: str,
) -> None:
    ids = [report.complaint_id for report in run]
    for complaint_id in ids:
        if all(signal.code != code for signal in found[complaint_id]):
            found[complaint_id].append(
                LocationSignal(code, detail, tuple(i for i in ids if i != complaint_id))
            )


def _repeated_places(
    mine: Sequence[LocationReport], found: defaultdict[str, list[LocationSignal]]
) -> None:
    groups: defaultdict[tuple[str, str], list[LocationReport]] = defaultdict(list)
    for report in mine:
        groups[(_place_key(report.location), report.category_code)].append(report)
    for group in groups.values():
        for run in sorted(_windows(group), key=len, reverse=True):
            if len(run) >= REPEATED_REPORTS:
                _add_once(
                    found,
                    run,
                    "repeated_place",
                    f"One account reported this problem at this place {len(run)} times "
                    "within 24 hours.",
                )


def _many_areas(
    mine: Sequence[LocationReport], found: defaultdict[str, list[LocationSignal]]
) -> None:
    located = [report for report in mine if report.area is not None]
    for run in sorted(_windows(located), key=len, reverse=True):
        areas = {report.area for report in run}
        if len(areas) >= AREA_COUNT:
            _add_once(
                found,
                run,
                "many_areas",
                f"One account reported problems in {len(areas)} talukas within 24 hours.",
            )


def _impossible_travel(
    mine: Sequence[LocationReport], found: defaultdict[str, list[LocationSignal]]
) -> None:
    photographed = sorted(
        (r for r in mine if r.latitude is not None and r.captured_at is not None),
        key=lambda item: item.captured_at or item.created_at,
    )
    for before, after in pairwise(photographed):
        if (
            before.latitude is None
            or before.longitude is None
            or after.latitude is None
            or after.longitude is None
            or before.captured_at is None
            or after.captured_at is None
        ):
            continue
        margin_km = ((before.accuracy_m or 0) + (after.accuracy_m or 0)) / 1000
        far = distance_km((before.latitude, before.longitude), (after.latitude, after.longitude))
        hours = (after.captured_at - before.captured_at).total_seconds() / 3600
        if far - margin_km >= _FAR_KM and far - margin_km > _FAST_KMH * hours:
            _add_once(
                found,
                (before, after),
                "impossible_travel",
                f"Two photos of one account were taken {far:.0f} km and "
                f"{hours * 60:.0f} minutes apart.",
            )


class LocationSignals:
    """Loads recent reports and runs the checks on them."""

    def __init__(self, db: DatabaseManager, hierarchy: HierarchyRepository) -> None:
        self._db = db
        self._hierarchy = hierarchy

    async def for_complaint(self, complaint_id: str) -> tuple[LocationSignal, ...]:
        """Signals of one complaint, compared with other reports of the same account."""
        this = _c.alias("this")
        reports = await self._load(
            exists(
                select(this.c.id).where(
                    this.c.complaint_id == complaint_id,
                    this.c.channel == _c.c.channel,
                    this.c.channel_user_key == _c.c.channel_user_key,
                    _c.c.created_at.between(this.c.created_at - WINDOW, this.c.created_at + WINDOW),
                )
            )
        )
        return find_signals([report for report, _ in reports]).get(complaint_id, ())

    async def recent(self, *, now: datetime, department: str | None) -> list[dict[str, Any]]:
        """Complaints of the last 30 days with a signal, newest first."""
        # Other departments' reports count as evidence but are not listed to this caller.
        reports = await self._load(
            and_(_c.c.created_at >= now - timedelta(days=LIST_DAYS), _c.c.created_at <= now)
        )
        signals = find_signals([report for report, _ in reports])
        visible = {
            report.complaint_id
            for report, row in reports
            if department is None or row["department"] == department
        }
        return [
            {
                "complaint_id": report.complaint_id,
                "category_label": row["category_label"],
                "status": row["status"],
                "location": report.location,
                "created_at": report.created_at,
                "signals": [
                    {
                        "code": signal.code,
                        "detail": signal.detail,
                        "related": [i for i in signal.related if i in visible],
                    }
                    for signal in signals[report.complaint_id]
                ],
            }
            for report, row in reversed(reports)
            if report.complaint_id in signals and report.complaint_id in visible
        ]

    async def _load(
        self, condition: ColumnElement[bool]
    ) -> list[tuple[LocationReport, Mapping[Any, Any]]]:
        statement = (
            select(
                _c.c.complaint_id,
                func.concat(_c.c.channel, ":", _c.c.channel_user_key).label("reporter"),
                _c.c.location,
                _c.c.administrative_unit_id,
                _c.c.category_code,
                _c.c.category_label,
                _c.c.status,
                _c.c.created_at,
                routed_department_expression().label("department"),
                _p.c.latitude,
                _p.c.longitude,
                _p.c.accuracy_m,
                _p.c.captured_at,
            )
            .outerjoin(_p, _p.c.complaint_id == _c.c.id)
            .where(condition)
            .order_by(_c.c.created_at, _c.c.complaint_id)
        )
        async with self._db.read_session():
            units = await self._hierarchy.list_units(active_only=False)
            async with self._db.session_scope() as (session, _):
                rows = (await session.execute(statement)).mappings().all()
        by_id = {unit.id: unit for unit in units}
        typed: dict[str, str | None] = {}

        def taluka(row: Mapping[Any, Any]) -> str | None:
            unit = by_id.get(row["administrative_unit_id"])
            if unit is not None:
                return _taluka_of(unit, by_id)
            place = str(row["location"])
            if place not in typed:
                area = infer_area(place, units)
                typed[place] = _taluka_of(area.unit, by_id) if area is not None else None
            return typed[place]

        return [
            (
                LocationReport(
                    complaint_id=row["complaint_id"],
                    reporter=row["reporter"],
                    location=row["location"],
                    area=taluka(row),
                    category_code=row["category_code"],
                    created_at=row["created_at"],
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                    accuracy_m=row["accuracy_m"],
                    captured_at=row["captured_at"],
                ),
                row,
            )
            for row in rows
        ]


def _taluka_of(
    unit: AdministrativeUnitRecord, by_id: Mapping[Any, AdministrativeUnitRecord]
) -> str | None:
    current: AdministrativeUnitRecord | None = unit
    for _ in range(8):
        if current is None:
            return None
        if current.unit_type in (
            AdministrativeUnitType.TALUKA,
            AdministrativeUnitType.URBAN_LOCAL_BODY,
        ):
            return current.name
        current = by_id.get(current.parent_id) if current.parent_id else None
    return None
