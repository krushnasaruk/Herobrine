"""Find the stored administrative area that a citizen's own words about the place name.

The result is a reading of free text, never a verified jurisdiction. Callers use it to group
cases and to find a responsible officer; it must not widen or narrow anyone's access.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.models.hierarchy import AdministrativeUnitRecord, AdministrativeUnitType

_TALUKA_SUFFIX = " taluka"
_DISTRICT_SUFFIX = " district"
_LOCAL_TYPES = {
    AdministrativeUnitType.VILLAGE,
    AdministrativeUnitType.GRAM_PANCHAYAT,
    AdministrativeUnitType.WARD,
    AdministrativeUnitType.MUNICIPAL_ZONE,
}


@dataclass(frozen=True, slots=True)
class InferredArea:
    """One unambiguous area named in the text."""

    unit: AdministrativeUnitRecord
    # The words left when the area's own name is removed; they tell two places in it apart.
    place_words: tuple[str, ...]


def _words(text: str) -> tuple[str, ...]:
    """Split on everything that is not a letter, digit or combining sign (Marathi vowels)."""
    cleaned = "".join(
        char if unicodedata.category(char)[0] in "LMN" else " "
        for char in unicodedata.normalize("NFC", text).casefold()
    )
    return tuple(cleaned.split())


def _contains(words: Sequence[str], name: Sequence[str]) -> bool:
    size = len(name)
    return bool(size) and any(
        tuple(words[start : start + size]) == tuple(name) for start in range(len(words) - size + 1)
    )


def _names(unit: AdministrativeUnitRecord) -> Iterable[tuple[str, ...]]:
    name = unit.name.strip().casefold()
    yield _words(name.removesuffix(_TALUKA_SUFFIX).removesuffix(_DISTRICT_SUFFIX))
    aliases = unit.metadata.get("aliases")
    if isinstance(aliases, list):
        yield from (_words(alias) for alias in aliases if isinstance(alias, str))


def infer_area(location: str, units: Sequence[AdministrativeUnitRecord]) -> InferredArea | None:
    """Return the single area the text names, or None when it names none or several."""
    words = _words(location)
    if not words:
        return None
    matched = {
        unit.id: (unit, name)
        for unit in units
        if unit.is_active
        for name in _names(unit)
        if _contains(words, name)
    }
    districts = {
        name
        for unit in units
        if unit.unit_type is AdministrativeUnitType.DISTRICT
        for name in _names(unit)
    }
    talukas = [
        (unit, name)
        for unit, name in matched.values()
        if unit.unit_type is AdministrativeUnitType.TALUKA
    ]
    # "Loha, Nanded" names the district as well, so the other taluka is the meant one.
    specific = [item for item in talukas if item[1] not in districts] or talukas
    if len(specific) > 1:
        return None
    local = [item for item in matched.values() if item[0].unit_type in _LOCAL_TYPES]
    chosen: tuple[AdministrativeUnitRecord, tuple[str, ...]] | None = None
    if specific:
        taluka, taluka_name = specific[0]
        inside = [item for item in local if item[0].parent_id == taluka.id]
        if not inside and taluka_name in districts:
            inside = local
        chosen = inside[0] if len(inside) == 1 else specific[0]
    elif len(local) == 1 and any(
        _words(part) == local[0][1] for part in location.replace(";", ",").split(",")
    ):
        # Without a taluka, a short village name may be an ordinary word or a person's name.
        chosen = local[0]
    if chosen is None:
        return None
    unit, _ = chosen
    known = {word for _, matched_name in (*talukas, chosen) for word in matched_name}
    rest = tuple(sorted({word for word in words if word not in known} - {"taluka", "district"}))
    return InferredArea(unit=unit, place_words=rest)
