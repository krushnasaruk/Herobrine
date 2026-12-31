"""Find the stored administrative area that a citizen's own words about the place name.

The result is a reading of free text, never a verified jurisdiction. Callers use it to group
cases and to find a responsible officer; it must not widen or narrow anyone's access.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.master_data.place_spellings import PLACE_SPELLINGS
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


_SPELLINGS = {name.casefold(): spellings for name, spellings in PLACE_SPELLINGS.items()}
# People and speech-to-text differ on these: nukta, long or short i and u, and "न्" or "ं".
_LONG_VOWELS = str.maketrans({"ी": "ि", "ू": "ु", "ँ": "ं", "\u093c": None})
_NASAL = re.compile("[ङञणनम]्(?=[क-ह])")
# Marathi joins the ending to the name: "भोकरमध्ये" is "in Bhokar". The list is closed, so the
# surname "नांदेडकर" is not a place.
_ENDINGS = (
    *("त", "तील", "मध्ये", "मधे", "मधील", "मधल्या", "ला", "चा", "ची", "चे", "च्या"),
    *("हून", "पासून", "पर्यंत", "येथे", "येथील", "जवळ", "जवळील", "कडे"),
)


def _words(text: str) -> tuple[str, ...]:
    """Split on everything that is not a letter, digit or combining sign (Marathi vowels)."""
    joined = text.replace("\u200c", "").replace("\u200d", "")
    cleaned = "".join(
        char if unicodedata.category(char)[0] in "LMN" else " "
        for char in unicodedata.normalize("NFC", joined).casefold()
    )
    return tuple(cleaned.split())


def _fold(word: str) -> str:
    """Give the different Devanagari spellings of one word the same form."""
    return _NASAL.sub("ं", word.translate(_LONG_VOWELS))


# "भोकरात" and "भोकराजवळ" put a long a before the ending.
_FOLDED_ENDINGS = frozenset(_fold(a + ending) for ending in _ENDINGS for a in ("", "ा"))


@lru_cache(maxsize=4096)
def _folded_words(text: str) -> tuple[str, ...]:
    return tuple(_fold(word) for word in _words(text))


def _is_name(words: Sequence[str], name: Sequence[str]) -> bool:
    """Compare folded words with a folded name whose last word may carry a Marathi ending."""
    if not name or len(words) != len(name) or tuple(words[:-1]) != tuple(name[:-1]):
        return False
    said, last = words[-1], name[-1]
    return said == last or (
        not last.isascii() and said.startswith(last) and said[len(last) :] in _FOLDED_ENDINGS
    )


def _names(unit: AdministrativeUnitRecord) -> Iterable[tuple[str, ...]]:
    name = unit.name.strip().casefold()
    base = name.removesuffix(_TALUKA_SUFFIX).removesuffix(_DISTRICT_SUFFIX)
    yield _folded_words(base)
    yield from map(_folded_words, _SPELLINGS.get(base, ()))
    aliases = unit.metadata.get("aliases")
    if isinstance(aliases, list):
        yield from (_folded_words(alias) for alias in aliases if isinstance(alias, str))


@dataclass(frozen=True, slots=True)
class _Match:
    unit: AdministrativeUnitRecord
    names: frozenset[tuple[str, ...]]
    # The citizen's own words that named the unit.
    said: frozenset[str]


def _match(
    unit: AdministrativeUnitRecord, words: Sequence[str], folded: Sequence[str]
) -> _Match | None:
    names: set[tuple[str, ...]] = set()
    said: set[str] = set()
    for name in _names(unit):
        for start in range(len(folded) - len(name) + 1):
            end = start + len(name)
            if _is_name(folded[start:end], name):
                names.add(name)
                said.update(words[start:end])
    return _Match(unit, frozenset(names), frozenset(said)) if names else None


def infer_area(location: str, units: Sequence[AdministrativeUnitRecord]) -> InferredArea | None:
    """Return the single area the text names, or None when it names none or several."""
    words = _words(location)
    if not words:
        return None
    folded = tuple(_fold(word) for word in words)
    matched = [match for unit in units if unit.is_active and (match := _match(unit, words, folded))]
    districts = {
        name
        for unit in units
        if unit.unit_type is AdministrativeUnitType.DISTRICT
        for name in _names(unit)
    }
    talukas = [item for item in matched if item.unit.unit_type is AdministrativeUnitType.TALUKA]
    # "Loha, Nanded" names the district as well, so the other taluka is the meant one.
    specific = [item for item in talukas if not item.names & districts] or talukas
    if len(specific) > 1:
        return None
    local = [item for item in matched if item.unit.unit_type in _LOCAL_TYPES]
    chosen: _Match | None = None
    if specific:
        taluka = specific[0]
        inside = [item for item in local if item.unit.parent_id == taluka.unit.id]
        if not inside and taluka.names & districts:
            inside = local
        chosen = inside[0] if len(inside) == 1 else taluka
    elif len(local) == 1 and any(
        _is_name(_folded_words(part), name)
        for part in location.replace(";", ",").split(",")
        for name in local[0].names
    ):
        # Without a taluka, a short village name may be an ordinary word or a person's name.
        chosen = local[0]
    if chosen is None:
        return None
    known = {word for item in (*talukas, chosen) for word in item.said}
    rest = tuple(sorted({word for word in words if word not in known} - {"taluka", "district"}))
    return InferredArea(unit=chosen.unit, place_words=rest)
