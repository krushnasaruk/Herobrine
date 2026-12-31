"""Configurable non-authoritative sentiment analysis and priority signal extraction."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.interfaces.clock import Clock
from app.models.enums import SentimentLabel, UrgencyLevel


@dataclass(frozen=True, slots=True)
class SentimentAnalysisResult:
    """Advisory sentiment classification metadata (staff-only, never overrides policy)."""

    label: SentimentLabel
    confidence: float
    provider: str
    analyzed_at: datetime


class PriorityBreakdown(BaseModel):
    """Explainable priority score combining severity, urgency, sentiment, and population."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    priority_score: float
    urgency_score: float
    severity_score: float
    sentiment_score: float
    affected_population_score: float
    estimated_affected_people: int
    explanation: str


_POPULATION_HIGH_TERMS: tuple[str, ...] = (
    "entire ward",
    "whole ward",
    "village",
    "colony",
    "locality",
    "hundreds",
    "thousands",
    "school",
    "hospital",
    "market",
    "chowk",
    "वार्ड",
    "गाव",
    "वस्ती",
    "शेकडो",
    "हजारो",
    "संपूर्ण",
    "मोहल्ला",
)
_NUMBER_PEOPLE_RE = re.compile(
    r"\b(\d{2,5})\s*(?:people|residents|families|citizens|students|patients|लोक|परिवार|नागरिक)\b",
    re.IGNORECASE,
)


def estimate_affected_population(text: str) -> int:
    """Estimate affected population count from grievance description cues."""
    match = _NUMBER_PEOPLE_RE.search(text)
    if match:
        return max(1, min(10000, int(match.group(1))))
    lowered = text.lower()
    if any(term in lowered for term in _POPULATION_HIGH_TERMS):
        return 150
    return 1


def compute_priority_breakdown(
    *,
    urgency: UrgencyLevel,
    sentiment: SentimentLabel | None,
    text: str,
    is_sensitive: bool = False,
) -> PriorityBreakdown:
    """Compute priority from severity, urgency, sentiment, and affected population."""
    urgency_map = {
        UrgencyLevel.URGENT: 0.35,
        UrgencyLevel.HIGH: 0.25,
        UrgencyLevel.NORMAL: 0.12,
        UrgencyLevel.LOW: 0.05,
    }
    urgency_score = urgency_map.get(urgency, 0.12)

    sentiment_map = {
        SentimentLabel.URGENT_DISTRESSED: 0.15,
        SentimentLabel.NEGATIVE: 0.08,
        SentimentLabel.NEUTRAL: 0.03,
        SentimentLabel.POSITIVE: 0.0,
    }
    sentiment_score = sentiment_map.get(sentiment, 0.03) if sentiment is not None else 0.03

    lowered = text.lower()
    severe_cues = sum(
        1
        for kw in (
            "unsafe",
            "danger",
            "fire",
            "collapse",
            "flood",
            "contamination",
            "sewage",
            "electrocution",
            "assault",
            "threat",
            "धोका",
            "खतरा",
            "असुरक्षित",
        )
        if kw in lowered
    )
    severity_score = min(0.30, (0.15 if is_sensitive else 0.05) + 0.06 * severe_cues)

    affected = estimate_affected_population(text)
    if affected >= 500:
        pop_score = 0.20
    elif affected >= 100:
        pop_score = 0.14
    elif affected >= 10:
        pop_score = 0.08
    else:
        pop_score = 0.02

    total = round(min(1.0, urgency_score + severity_score + sentiment_score + pop_score), 3)
    explanation = (
        f"Priority {total:.2f}: urgency={urgency.value} ({urgency_score:.2f}), "
        f"severity={severity_score:.2f}, "
        f"sentiment={sentiment.value if sentiment else 'neutral'} ({sentiment_score:.2f}), "
        f"est_affected={affected} ({pop_score:.2f})."
    )
    return PriorityBreakdown(
        priority_score=total,
        urgency_score=urgency_score,
        severity_score=severity_score,
        sentiment_score=sentiment_score,
        affected_population_score=pop_score,
        estimated_affected_people=affected,
        explanation=explanation,
    )


class SentimentAnalyzer:
    """Lightweight multilingual sentiment classifier supporting EN/HI/MR cues."""

    _URGENT_KEYWORDS: ClassVar[tuple[str, ...]] = (
        "emergency",
        "urgent",
        "immediately",
        "harassment",
        "assault",
        "threat",
        "unsafe",
        "danger",
        "fire",
        "shock",
        "short circuit",
        "bleeding",
        "injury",
        "critical",
        "bullying",
        "आपात",
        "खतरा",
        "धमकी",
        "असुरक्षित",
        "तात्काळ",
        "धोका",
    )

    _NEGATIVE_KEYWORDS: ClassVar[tuple[str, ...]] = (
        "broken",
        "leak",
        "leaking",
        "not working",
        "failed",
        "failing",
        "problem",
        "issue",
        "dirty",
        "delay",
        "delayed",
        "missing",
        "poor",
        "bad",
        "outage",
        "no water",
        "no electricity",
        "damaged",
        "unclean",
        "complaint",
        "नहीं आ रहा",
        "खराब",
        "बंद",
        "समस्या",
        "त्रास",
        "नाहीये",
        "बंद आहे",
    )

    _POSITIVE_KEYWORDS: ClassVar[tuple[str, ...]] = (
        "thank",
        "thanks",
        "appreciate",
        "helpful",
        "resolved",
        "great",
        "good",
        "satisfied",
        "धन्यवाद",
        "आभार",
    )

    def __init__(self, *, settings: Settings, clock: Clock) -> None:
        self._settings = settings
        self._clock = clock

    def analyze(self, text: str) -> SentimentAnalysisResult | None:
        """Classify grievance text into SentimentLabel with calibrated confidence."""
        if not self._settings.sentiment_enabled:
            return None
        cleaned = text.strip().lower()
        now = self._clock.now_utc()
        provider = self._settings.sentiment_provider or "heuristic_multilingual"
        if not cleaned:
            return SentimentAnalysisResult(
                label=SentimentLabel.NEUTRAL,
                confidence=0.5,
                provider=provider,
                analyzed_at=now,
            )

        urgent_hits = sum(1 for kw in self._URGENT_KEYWORDS if kw in cleaned)
        if urgent_hits > 0:
            conf = min(0.95, 0.78 + 0.05 * urgent_hits)
            return SentimentAnalysisResult(
                label=SentimentLabel.URGENT_DISTRESSED,
                confidence=round(conf, 2),
                provider=provider,
                analyzed_at=now,
            )

        neg_hits = sum(1 for kw in self._NEGATIVE_KEYWORDS if kw in cleaned)
        pos_hits = sum(1 for kw in self._POSITIVE_KEYWORDS if kw in cleaned)

        if neg_hits > pos_hits:
            conf = min(0.92, 0.70 + 0.05 * neg_hits)
            return SentimentAnalysisResult(
                label=SentimentLabel.NEGATIVE,
                confidence=round(conf, 2),
                provider=provider,
                analyzed_at=now,
            )
        if pos_hits > neg_hits:
            conf = min(0.90, 0.70 + 0.05 * pos_hits)
            return SentimentAnalysisResult(
                label=SentimentLabel.POSITIVE,
                confidence=round(conf, 2),
                provider=provider,
                analyzed_at=now,
            )

        return SentimentAnalysisResult(
            label=SentimentLabel.NEUTRAL,
            confidence=0.55,
            provider=provider,
            analyzed_at=now,
        )
