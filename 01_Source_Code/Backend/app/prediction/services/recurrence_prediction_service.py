"""Recurrence detection, trend intelligence, incident risk, and workload analytics service."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.core.security import redact_contact_details
from app.database.engine import NoOpTransactionManager, TransactionManager
from app.interfaces.clock import Clock
from app.interfaces.hierarchy import HierarchyRepository
from app.interfaces.historical import HistoricalRepository
from app.interfaces.master_data import MasterDataRepository
from app.interfaces.prediction import PredictionRepository
from app.models.complaint import ComplaintRecord
from app.models.enums import ComplaintStatus
from app.models.hierarchy import AdministrativeUnitType
from app.models.historical import IncidentRecord, ResolutionStatus
from app.models.prediction import (
    DepartmentWorkloadMetrics,
    NearbyEpisode,
    RecurrenceEpisode,
    RecurrenceEvidence,
    RecurrenceTrendItem,
    RiskLevel,
)
from app.prediction.features.extractor import SYNTHETIC_CATEGORY_DEPARTMENT, resolve_sla_target_days
from app.services.area_inference import infer_area


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _repair_verified_at(case: ComplaintRecord) -> datetime | None:
    """When the citizen confirmed the repair, unless it was disputed or proposed again since."""
    confirmed = case.citizen_resolution_confirmed_at
    if (
        case.status not in {ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}
        or confirmed is None
        or case.resolution_proposed_at is None
        or confirmed < case.resolution_proposed_at
        or (case.last_disputed_at is not None and confirmed <= case.last_disputed_at)
    ):
        return None
    return _ensure_utc(confirmed)


class IncidentRiskAssessment(BaseModel):
    """Advisory incident risk summary combining complaint cluster volume and SLA state."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    incident_id: UUID
    incident_reference: str
    title: str
    category_code: str
    locality: str | None = None
    jurisdiction: str
    status: str
    linked_complaint_count: int = Field(ge=0)
    recent_24h_count: int = Field(ge=0)
    recent_7d_count: int = Field(ge=0)
    overdue_linked_complaints: int = Field(ge=0)
    sensitive_case_involved: bool = False
    spike_detected: bool
    recurrence_risk: RiskLevel
    supporting_evidence: dict[str, Any] = Field(default_factory=dict)
    summary: str
    evaluated_at: datetime


class TrendIntelligenceReport(BaseModel):
    """Explainable recurrence and trend intelligence briefing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: datetime
    window_days: int
    total_recent_observations: int = Field(ge=0)
    total_previous_observations: int = Field(ge=0)
    sufficient_data: bool
    trends: tuple[RecurrenceTrendItem, ...] = ()
    limitations: tuple[str, ...] = ()


class DepartmentAnalyticsReport(BaseModel):
    """Department workload report preserving explicit sample-size sufficiency rules."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    generated_at: datetime
    window_days: int
    minimum_ranking_sample_size: int
    departments: tuple[DepartmentWorkloadMetrics, ...] = ()
    note: str


class RecurrencePredictionService:
    """Identifies locality/category recurrence trends, incident risk, and department workload."""

    def __init__(
        self,
        *,
        prediction_repo: PredictionRepository,
        historical_repo: HistoricalRepository,
        clock: Clock,
        settings: Settings,
        master_repo: MasterDataRepository | None = None,
        transaction_manager: TransactionManager | None = None,
        hierarchy_repo: HierarchyRepository | None = None,
    ) -> None:
        self._pred_repo = prediction_repo
        self._hist_repo = historical_repo
        self._hierarchy = hierarchy_repo
        self._master_repo = master_repo
        self._clock = clock
        self._settings = settings
        self._tx = (
            transaction_manager if transaction_manager is not None else NoOpTransactionManager()
        )

    @staticmethod
    def _normalize_locality(raw: str | None) -> str | None:
        if not raw:
            return None
        cleaned = " ".join(raw.strip().split())
        if not cleaned or cleaned.lower() in {"campus", "unknown", "unspecified", "na", "n/a"}:
            return None
        return cleaned

    async def _list_hist_summaries(self, *, limit: int = 5000) -> Sequence[Any]:
        loader = getattr(self._pred_repo, "list_historical_summaries", None)
        if loader is not None:
            return cast(Sequence[Any], await loader(limit=limit))
        return await self._pred_repo.list_all_historical_cases(limit=limit)

    async def _batch_policy_contexts(self, complaint_ids: Sequence[str]) -> dict[str, Any]:
        batch_fn = getattr(self._pred_repo, "list_complaint_policy_contexts", None)
        if batch_fn is not None:
            return cast(dict[str, Any], await batch_fn(complaint_ids))
        out: dict[str, Any] = {}
        for cid in complaint_ids:
            ctx = await self._pred_repo.get_complaint_policy_context(cid)
            if ctx is not None:
                out[cid] = ctx
        return out

    async def _incidents_by_complaint(
        self, complaints: Sequence[ComplaintRecord]
    ) -> dict[str, tuple[IncidentRecord, ...]]:
        loader = getattr(self._hist_repo, "list_incidents_for_complaints", None)
        if loader is not None:
            return cast(
                dict[str, tuple[IncidentRecord, ...]],
                await loader([case.complaint_id for case in complaints]),
            )
        return {
            case.complaint_id: tuple(
                await self._hist_repo.list_incidents_for_complaint(case.complaint_id)
            )
            for case in complaints
        }

    async def analyze_trends(
        self,
        *,
        window_days: int | None = None,
        min_samples: int = 3,
        department_code: str | None = None,
    ) -> TrendIntelligenceReport:
        """Analyze recent vs prior windows across historical + active complaints conservatively."""
        now = self._clock.now_utc()
        win = window_days or self._settings.prediction_trend_window_days
        recent_start = now - timedelta(days=win)
        prev_start = now - timedelta(days=win * 2)

        async with self._tx.read_session():
            complaints = await self._pred_repo.list_all_complaints(limit=2000)
            hist_cases = await self._list_hist_summaries(limit=5000)
            if department_code is not None:
                dept_norm = department_code.strip().lower()
                hist_cases = tuple(
                    h
                    for h in hist_cases
                    if (
                        h.department_code.strip().lower()
                        if h.department_code
                        else SYNTHETIC_CATEGORY_DEPARTMENT.get(h.category_code.lower(), "")
                    )
                    == dept_norm
                )
                need_ctx_ids = [
                    c.complaint_id for c in complaints if not c.assigned_department_code
                ]
                policy_ctx_map = (
                    await self._batch_policy_contexts(need_ctx_ids) if need_ctx_ids else {}
                )
                scoped_complaints = []
                for c in complaints:
                    c_dept = (
                        c.assigned_department_code.strip().lower()
                        if c.assigned_department_code
                        else None
                    )
                    if c_dept is None:
                        p_ctx = policy_ctx_map.get(c.complaint_id)
                        c_dept = (
                            p_ctx.department_code.strip().lower()
                            if p_ctx and p_ctx.department_code
                            else SYNTHETIC_CATEGORY_DEPARTMENT.get(c.category_code.lower())
                        )
                    if c_dept == dept_norm:
                        scoped_complaints.append(c)
                complaints = tuple(scoped_complaints)

        by_complaint = await self._incidents_by_complaint(complaints)
        # Nothing updates the stored incident status, so its reports say whether it was repaired.
        unrepaired = {
            item.incident_id
            for case in complaints
            if _repair_verified_at(case) is None
            for item in by_complaint.get(case.complaint_id, ())
        }
        units = (
            await self._hierarchy.list_units(active_only=True)
            if self._hierarchy is not None
            else ()
        )
        area_names: dict[UUID, str] = {unit.id: unit.name for unit in units}
        unit_by_alias: dict[str, UUID] = {}
        ambiguous_aliases: set[str] = set()
        for unit in units:
            for raw_alias in (unit.name, unit.unit_code):
                norm_alias = " ".join(raw_alias.strip().split()).casefold()
                if not norm_alias:
                    continue
                existing_id = unit_by_alias.get(norm_alias)
                if existing_id is not None and existing_id != unit.id:
                    ambiguous_aliases.add(norm_alias)
                else:
                    unit_by_alias[norm_alias] = unit.id
        for alias in ambiguous_aliases:
            unit_by_alias.pop(alias, None)

        # Most citizens only write where it is. Protected cases keep their place private.
        inferred = {
            case.complaint_id: area
            for case in complaints
            if case.administrative_unit_id is None
            and (area := infer_area(case.location, units)) is not None
        }
        if inferred:
            async with self._tx.read_session():
                contexts = await self._batch_policy_contexts(list(inferred))
            inferred = {
                case_id: area
                for case_id, area in inferred.items()
                if (context := contexts.get(case_id)) is None or not context.sensitive
            }

        # Track (category_code, area_id) and category aggregates cleanly.
        recent_loc: Counter[tuple[str, str]] = Counter()
        prev_loc: Counter[tuple[str, str]] = Counter()
        resolved_loc_dates: dict[tuple[str, str], datetime] = {}
        post_res_repeats: Counter[tuple[str, str]] = Counter()
        juris_by_loc: dict[tuple[str, str], str] = {}
        area_labels: dict[tuple[str, str], str] = {}

        recent_reports: Counter[tuple[str, str]] = Counter()
        prior_reports: Counter[tuple[str, str]] = Counter()
        evidence_ids: dict[tuple[str, str], list[str]] = {}
        repaired_first: dict[tuple[str, str], str] = {}
        members: dict[str, list[str]] = defaultdict(list)
        reported: list[tuple[str, datetime]] = []
        places: dict[str, str] = {}
        shown_as: dict[str, str] = {}
        events: dict[str, tuple[str, str | None, str | None, datetime, datetime | None]] = {}

        def observe(
            identifier: str,
            category: str,
            area_id: str | None,
            area_label: str | None,
            jurisdiction: str | None,
            reported_at: datetime,
            resolved_at: datetime | None,
            case_id: str,
        ) -> None:
            if area_id is not None and area_label:
                area_labels.setdefault((category, area_id), area_label)
                places.setdefault(identifier, area_label)
            members[identifier].append(case_id)
            reported.append((identifier, reported_at))
            prior = events.get(identifier)
            if prior:
                repair_dates = [date for date in (prior[4], resolved_at) if date is not None]
                resolved_at = max(repair_dates, default=None)
                if prior[3] <= reported_at:
                    category, area_id, jurisdiction, reported_at = prior[:4]
            events[identifier] = (category, area_id, jurisdiction, reported_at, resolved_at)

        for history in hist_cases:
            if history.is_sensitive:
                continue
            history_reported = _ensure_utc(history.reported_at)
            locality = self._normalize_locality(history.locality)
            area_id: str | None = None
            area_label: str | None = None
            if locality is not None:
                matched_unit_id = unit_by_alias.get(locality.casefold())
                if matched_unit_id is not None:
                    area_id = f"unit:{matched_unit_id}"
                    area_label = area_names[matched_unit_id]
                else:
                    area_id = f"locality:{locality.casefold()}"
                    area_label = locality
            resolved = history.resolution_status in {
                ResolutionStatus.RESOLVED,
                ResolutionStatus.CLOSED,
            }
            history_ref = str(getattr(history, "historical_case_id", history_reported))
            shown_as[f"history:{history_ref}"] = history_ref
            observe(
                f"history:{history_ref}",
                history.category_code.lower(),
                area_id,
                area_label,
                history.jurisdiction,
                history_reported,
                _ensure_utc(history.resolved_at) if resolved and history.resolved_at else None,
                history_ref,
            )

        for case in complaints:
            linked = by_complaint.get(case.complaint_id, ())
            incident = min(linked, key=lambda item: str(item.incident_id)) if linked else None
            identifier = f"incident:{incident.incident_id}" if incident else case.complaint_id
            case_area_id: str | None = None
            case_area_label: str | None = None
            if case.administrative_unit_id and case.administrative_unit_id in area_names:
                case_area_id = f"unit:{case.administrative_unit_id}"
                case_area_label = area_names[case.administrative_unit_id]
            elif (area := inferred.get(case.complaint_id)) is not None:
                case_area_id = f"unit:{area.unit.id}"
                case_area_label = area.unit.name
                if area.unit.unit_type is AdministrativeUnitType.TALUKA and area.place_words:
                    # A whole taluka is too wide: two streets in it are not one hotspot.
                    case_area_id += f":{' '.join(area.place_words)}"
                    case_area_label = redact_contact_details(case.location)[:120]
            if incident is not None:
                shown_as[identifier] = incident.incident_reference
            repaired = incident is None or incident.incident_id not in unrepaired
            observe(
                identifier,
                case.category_code.lower(),
                case_area_id,
                case_area_label,
                incident.jurisdiction if incident else None,
                _ensure_utc(case.created_at),
                _repair_verified_at(case) if repaired else None,
                case.complaint_id,
            )

        for identifier, reported_at in reported:
            episode_category, episode_area = events[identifier][:2]
            if episode_area is None:
                continue
            if reported_at >= recent_start:
                recent_reports[episode_category, episode_area] += 1
            elif reported_at >= prev_start:
                prior_reports[episode_category, episode_area] += 1

        total_recent = 0
        total_prev = 0
        for identifier, (cat, loc, juris, rep_dt, resolved_at) in sorted(
            events.items(),
            key=lambda item: (item[1][3], item[0]),
        ):
            key = (cat, loc) if loc else None
            if rep_dt >= recent_start:
                total_recent += 1
                if key is not None:
                    recent_loc[key] += 1
                    previous_repair = resolved_loc_dates.get(key)
                    if previous_repair is not None and rep_dt > previous_repair:
                        post_res_repeats[key] += 1
                    evidence_ids.setdefault(key, []).append(identifier)
            elif rep_dt >= prev_start:
                total_prev += 1
                if key is not None:
                    prev_loc[key] += 1
                    evidence_ids.setdefault(key, []).append(identifier)
            if key is not None and juris:
                juris_by_loc[key] = juris
            if key is not None and resolved_at is not None:
                previous = resolved_loc_dates.get(key)
                if previous is None or resolved_at < previous:
                    resolved_loc_dates[key] = resolved_at
                    repaired_first[key] = identifier

        limitations: list[str] = [
            "Statistical trend summaries describe observed volumes and never prove root cause."
        ]
        if any(h.is_synthetic for h in hist_cases):
            limitations.append(
                "Trend baseline includes synthetic Phase 6/7 benchmark records (is_synthetic=true)."
            )

        keys = set(recent_loc.keys()) | set(prev_loc.keys())
        trend_items: list[RecurrenceTrendItem] = []

        # A problem that came back after a repair matters more than a busy week.
        for key in sorted(
            keys,
            key=lambda k: (not post_res_repeats[k], -(recent_loc[k] + post_res_repeats[k]), k),
        ):
            cat, area_id = key
            loc = area_labels.get(key, area_id)
            r_cnt = recent_loc[key]
            p_cnt = prev_loc[key]
            rep_cnt = post_res_repeats[key]
            if r_cnt + p_cnt == 0:
                continue

            sufficient = (r_cnt + p_cnt) >= min_samples
            growth: float | None = None
            if sufficient:
                growth = round(r_cnt / max(1, p_cnt), 2)

            cited = evidence_ids.get(key, [])
            repair = repaired_first.get(key)
            if rep_cnt > 0 and repair is not None and repair not in cited:
                # The repaired incident is half of the pattern, however long ago it was.
                cited = [repair, *cited]
            cited = cited[:12]

            item_lims: list[str] = []
            if rep_cnt > 0:
                item_lims.append(
                    "Reports after a repair suggest a recurring problem. They do not prove the "
                    "cause, and the places may differ slightly. An officer should inspect first."
                )
            if not sufficient:
                item_lims.append(
                    f"Insufficient samples ({r_cnt + p_cnt} < {min_samples}); direction omitted."
                )
                summary = (
                    f"Insufficient evidence for trend assessment in '{loc}' ({cat}): "
                    f"only {r_cnt} recent and {p_cnt} prior observation(s)."
                )
                if rep_cnt > 0:
                    summary = (
                        f"{summary} A separate episode was reported after an earlier "
                        "verified resolution."
                    )
            elif rep_cnt > 0:
                summary = (
                    f"Recurring post-resolution reports detected for '{cat}' in '{loc}': "
                    f"{r_cnt} recent case(s) vs {p_cnt} in prior {win}d window "
                    f"({rep_cnt} after earlier resolution)."
                )
            elif growth is not None and growth >= 1.5 and r_cnt >= min_samples:
                summary = (
                    f"Rising volume of '{cat}' grievances in '{loc}': "
                    f"{r_cnt} recent case(s) vs {p_cnt} in prior {win}d ({growth:.2f}x)."
                )
            else:
                summary = f"Observed {r_cnt} recent vs {p_cnt} prior '{cat}' report(s) in '{loc}'."

            trend_items.append(
                RecurrenceTrendItem(
                    trend_type=(
                        "post_resolution_recurrence"
                        if rep_cnt > 0
                        else ("rising_locality_cluster" if (growth or 0.0) >= 1.5 else "baseline")
                    ),
                    subject_key=f"{cat}::{area_id}",
                    category_code=cat,
                    locality=loc,
                    jurisdiction=juris_by_loc.get(key),
                    window_days=win,
                    recent_count=recent_reports[key],
                    previous_count=prior_reports[key],
                    post_resolution_repeat_count=rep_cnt,
                    recent_report_count=recent_reports[key],
                    previous_report_count=prior_reports[key],
                    recent_episode_count=r_cnt,
                    previous_episode_count=p_cnt,
                    episode_references=tuple(cited),
                    episodes=tuple(
                        RecurrenceEpisode(
                            reference=shown_as.get(identifier, identifier),
                            case_ids=tuple(members[identifier][:12]),
                            report_count=len(members[identifier]),
                            place=places.get(identifier),
                            reported_at=events[identifier][3],
                            repaired_at=events[identifier][4],
                        )
                        for identifier in cited
                    ),
                    preventive_inspection=(
                        "Ask an officer to inspect the recurring asset and verify possible causes."
                        if rep_cnt > 0
                        else None
                    ),
                    growth_ratio=growth,
                    sufficient_evidence=sufficient,
                    summary=summary,
                    limitations=tuple(item_lims),
                )
            )

        sufficient_overall = (total_recent + total_prev) >= min_samples
        if not sufficient_overall:
            limitations.append(
                f"Insufficient aggregate records in last {win * 2} days for reliable trend check."
            )

        return TrendIntelligenceReport(
            generated_at=now,
            window_days=win,
            total_recent_observations=total_recent,
            total_previous_observations=total_prev,
            sufficient_data=sufficient_overall,
            trends=tuple(trend_items[:40]),
            limitations=tuple(limitations),
        )

    async def analyze_departments(
        self,
        *,
        window_days: int | None = None,
        department_code: str | None = None,
    ) -> DepartmentAnalyticsReport:
        """Compute department open/pending/overdue load, SLA durations, and sample sufficiency."""
        now = self._clock.now_utc()
        win = window_days or self._settings.prediction_trend_window_days
        min_dept_samples = self._settings.prediction_min_department_samples

        async with self._tx.read_session():
            complaints = await self._pred_repo.list_all_complaints(limit=2000)
            hist_cases = await self._list_hist_summaries(limit=5000)
            incidents = await self._pred_repo.list_all_incidents(limit=1000)
            policy_ctx_map = (
                await self._batch_policy_contexts([c.complaint_id for c in complaints])
                if complaints
                else {}
            )

            dept_names: dict[str, str] = {}
            if self._master_repo is not None:
                for d in await self._master_repo.list_departments(
                    active_only=False, limit=500, offset=0
                ):
                    dept_names[d.department_code] = d.department_name

        known_depts: set[str] = set(dept_names.keys())
        for h in hist_cases:
            if h.department_code:
                known_depts.add(h.department_code.strip().lower())

        open_by_dept: Counter[str] = Counter()
        pending_by_dept: Counter[str] = Counter()
        overdue_by_dept: Counter[str] = Counter()
        cat_dist_by_dept: dict[str, Counter[str]] = defaultdict(Counter)
        hist_total_by_dept: Counter[str] = Counter()
        hist_durations_by_dept: dict[str, list[float]] = defaultdict(list)
        hist_breaches_by_dept: Counter[str] = Counter()
        inc_count_by_dept: Counter[str] = Counter()

        # Attribute historical cases cleanly.
        for h in hist_cases:
            dcode = (
                h.department_code.strip().lower()
                if h.department_code
                else SYNTHETIC_CATEGORY_DEPARTMENT.get(h.category_code.lower(), "unassigned")
            )
            known_depts.add(dcode)
            hist_total_by_dept[dcode] += 1
            cat_dist_by_dept[dcode][h.category_code.lower()] += 1
            if h.resolution_status == ResolutionStatus.PENDING:
                pending_by_dept[dcode] += 1
            elif h.resolved_at is not None:
                dur = max(
                    0.0,
                    (_ensure_utc(h.resolved_at) - _ensure_utc(h.reported_at)).total_seconds()
                    / 86400.0,
                )
                hist_durations_by_dept[dcode].append(dur)
                sla_days = resolve_sla_target_days(
                    h.category_code,
                    fallback_sla_days=float(self._settings.prediction_default_sla_days),
                )
                if dur > sla_days:
                    hist_breaches_by_dept[dcode] += 1

        # Attribute active submitted complaints using policy selection or category fallback.
        for comp in complaints:
            policy_ctx = policy_ctx_map.get(comp.complaint_id)
            dcode = (
                policy_ctx.department_code.strip().lower()
                if policy_ctx and policy_ctx.department_code
                else SYNTHETIC_CATEGORY_DEPARTMENT.get(comp.category_code.lower(), "unassigned")
            )
            known_depts.add(dcode)
            cat_dist_by_dept[dcode][comp.category_code.lower()] += 1
            is_open = comp.status in {
                ComplaintStatus.AWAITING_REVIEW,
                ComplaintStatus.UNDER_REVIEW,
            }
            if is_open:
                open_by_dept[dcode] += 1
                if comp.status == ComplaintStatus.AWAITING_REVIEW:
                    pending_by_dept[dcode] += 1
                sla_days = resolve_sla_target_days(
                    comp.category_code,
                    configured_sla_days=policy_ctx.sla_days if policy_ctx else None,
                    fallback_sla_days=float(self._settings.prediction_default_sla_days),
                )
                elapsed = (
                    _ensure_utc(now) - _ensure_utc(comp.created_at)
                ).total_seconds() / 86400.0
                if elapsed > sla_days:
                    overdue_by_dept[dcode] += 1

        for inc in incidents:
            dcode = SYNTHETIC_CATEGORY_DEPARTMENT.get(inc.category_code.lower(), "unassigned")
            inc_count_by_dept[dcode] += 1

        results: list[DepartmentWorkloadMetrics] = []
        for dcode in sorted(known_depts):
            durs = hist_durations_by_dept.get(dcode, [])
            resolved_n = len(durs)
            ranking_ok = resolved_n >= min_dept_samples
            avg_d = round(statistics.fmean(durs), 2) if durs else None
            med_d = round(statistics.median(durs), 2) if durs else None
            breach_rate = (
                round(hist_breaches_by_dept[dcode] / resolved_n, 4) if resolved_n else None
            )

            open_n = open_by_dept[dcode]
            overdue_n = overdue_by_dept[dcode]
            if not ranking_ok and overdue_n == 0 and open_n == 0:
                risk = RiskLevel.INSUFFICIENT_EVIDENCE
                note = (
                    f"Insufficient resolved history ({resolved_n} < {min_dept_samples}); "
                    "department excluded from comparative ranking."
                )
            elif not ranking_ok:
                risk = RiskLevel.MODERATE if overdue_n > 0 else RiskLevel.INSUFFICIENT_EVIDENCE
                note = (
                    f"Active queue observed ({open_n} open), but resolved sample size "
                    f"({resolved_n} < {min_dept_samples}) is insufficient for reliable ranking."
                )
            elif (
                overdue_n > 0
                or open_n >= self._settings.prediction_department_backlog_alert_count
                or (breach_rate is not None and breach_rate >= 0.60)
            ):
                risk = (
                    RiskLevel.CRITICAL
                    if (overdue_n >= 3 or (breach_rate or 0.0) >= 0.75)
                    else RiskLevel.HIGH
                )
                note = f"Evaluated across {resolved_n} resolved historical records."
            elif (
                breach_rate is not None
                and breach_rate >= self._settings.sla_risk_moderate_threshold
            ):
                risk = RiskLevel.MODERATE
                note = f"Evaluated across {resolved_n} resolved historical records."
            else:
                risk = RiskLevel.LOW
                note = f"Evaluated across {resolved_n} resolved historical records."

            results.append(
                DepartmentWorkloadMetrics(
                    department_code=dcode,
                    department_name=dept_names.get(dcode),
                    window_days=win,
                    open_complaints=open_n,
                    pending_complaints=pending_by_dept[dcode],
                    overdue_complaints=overdue_n,
                    historical_total_cases=hist_total_by_dept[dcode],
                    historical_resolved_sample_size=resolved_n,
                    average_resolution_days=avg_d,
                    median_resolution_days=med_d,
                    sla_breach_rate=breach_rate,
                    predicted_workload_risk=risk,
                    ranking_eligible=ranking_ok,
                    sample_sufficiency_note=note,
                    category_distribution=dict(cat_dist_by_dept[dcode]),
                    incident_concentration_count=inc_count_by_dept[dcode],
                )
            )

        # Rank eligible burdened departments first; push ineligible departments to tail fairly.
        results.sort(
            key=lambda d: (
                not d.ranking_eligible,
                -d.overdue_complaints,
                -d.open_complaints,
                d.department_code,
            )
        )
        if department_code is not None:
            dept_norm = department_code.strip().lower()
            results = [d for d in results if d.department_code.lower() == dept_norm]
        return DepartmentAnalyticsReport(
            generated_at=now,
            window_days=win,
            minimum_ranking_sample_size=min_dept_samples,
            departments=tuple(results),
            note=(
                "Departments with fewer than minimum_ranking_sample_size resolved records "
                "carry ranking_eligible=false so sparse queues are not penalized unfairly."
            ),
        )

    async def explain_recurrence(
        self, incident_id: UUID, *, department_code: str | None = None
    ) -> RecurrenceEvidence:
        """Compare an incident with others of its category in the same confirmed area.

        Bounded by area and by twice the trend window. Protected cases are never listed.
        """
        window_days = self._settings.prediction_trend_window_days * 2
        async with self._tx.read_session():
            incident = await self._hist_repo.get_incident(incident_id)
            if incident is None:
                raise NotFoundError(f"Incident '{incident_id}' was not found.")
            members = [
                case for _, case in await self._hist_repo.list_incident_complaints(incident_id)
            ]
            areas = {c.administrative_unit_id for c in members if c.administrative_unit_id}
            if not areas:
                return RecurrenceEvidence(
                    window_days=window_days,
                    uncertainty=(
                        "No complaint in this incident has a confirmed area, "
                        "so it was not compared with other cases.",
                    ),
                )
            member_ids = {case.complaint_id for case in members}
            earliest = self._clock.now_utc() - timedelta(days=window_days)
            nearby = [
                case
                for case in await self._pred_repo.list_all_complaints(limit=2000)
                if case.complaint_id not in member_ids
                and case.category_code.lower() == incident.category_code.lower()
                and case.administrative_unit_id in areas
                and _ensure_utc(case.created_at) >= earliest
            ]
            contexts = await self._batch_policy_contexts([c.complaint_id for c in nearby])
            linked = await self._incidents_by_complaint(nearby)
            units = await self._hierarchy.list_units(active_only=True) if self._hierarchy else ()

        scope = department_code.strip().lower() if department_code else None
        grouped: dict[str, list[ComplaintRecord]] = defaultdict(list)
        for case in nearby:
            context = contexts.get(case.complaint_id)
            # Without a policy decision nobody has checked whether the case is protected.
            if context is None or context.sensitive:
                continue
            owner = case.assigned_department_code or context.department_code or ""
            if scope is not None and owner.strip().lower() != scope:
                continue
            incidents = linked.get(case.complaint_id, ())
            key = incidents[0].incident_reference if incidents else case.complaint_id
            grouped[key].append(case)

        episodes = []
        for reference, cases in grouped.items():
            repairs = [_repair_verified_at(case) for case in cases]
            verified = [date for date in repairs if date is not None]
            episodes.append(
                NearbyEpisode(
                    reference=reference,
                    complaint_ids=tuple(sorted(case.complaint_id for case in cases)[:5]),
                    first_reported_at=min(_ensure_utc(case.created_at) for case in cases),
                    repair_verified_at=max(verified) if len(verified) == len(cases) else None,
                )
            )
        episodes.sort(key=lambda item: item.first_reported_at, reverse=True)

        started = _ensure_utc(incident.first_reported_at)
        repaired_before = [
            item
            for item in episodes
            if item.repair_verified_at is not None and item.repair_verified_at < started
        ]
        unverified = [item for item in episodes if item.repair_verified_at is None]
        hypotheses: list[str] = []
        if repaired_before:
            hypotheses.append(
                f"The cause may remain after {len(repaired_before)} repair(s) that citizens "
                "confirmed before this incident was reported."
            )
        if unverified:
            hypotheses.append(
                f"{len(unverified)} other case(s) without a confirmed repair may be the same "
                "problem reported separately."
            )
        uncertainty = [
            "The same category and area do not prove a shared cause. An officer must inspect.",
        ]
        if not episodes:
            uncertainty.append("No comparable case was found, so there is no sign of a repeat yet.")
        else:
            uncertainty.append(
                "The area is an administrative unit that can hold many separate sites."
            )
        if len(episodes) > 10:
            uncertainty.append(f"Only the 10 newest of {len(episodes)} cases are listed.")
        return RecurrenceEvidence(
            window_days=window_days,
            areas=tuple(sorted(unit.name for unit in units if unit.id in areas)),
            episodes=tuple(episodes[:10]),
            inspection_supported=bool(repaired_before),
            hypotheses=tuple(hypotheses),
            uncertainty=tuple(uncertainty),
        )

    async def evaluate_incident_risk(self, incident_id: UUID) -> IncidentRiskAssessment:
        """Compute recurrence/volume/SLA risk assessment for a grouped incident."""
        async with self._tx.read_session():
            incident = await self._hist_repo.get_incident(incident_id)
            if incident is None:
                raise NotFoundError(f"Incident '{incident_id}' was not found.")

            now = self._clock.now_utc()
            members = await self._hist_repo.list_incident_complaints(incident_id)
            policy_ctx_map = (
                await self._batch_policy_contexts([c.complaint_id for _, c in members])
                if members
                else {}
            )
        recent_24h = 0
        recent_7d = 0
        overdue_cnt = 0
        sensitive_flag = False
        sla_days = resolve_sla_target_days(
            incident.category_code,
            fallback_sla_days=float(self._settings.prediction_default_sla_days),
        )

        for _, comp in members:
            rep = _ensure_utc(comp.created_at)
            age_h = (now - rep).total_seconds() / 3600.0
            if age_h <= 24.0:
                recent_24h += 1
            if age_h <= 168.0:
                recent_7d += 1
            is_open = comp.status in {
                ComplaintStatus.AWAITING_REVIEW,
                ComplaintStatus.UNDER_REVIEW,
            }
            if is_open and (age_h / 24.0) > sla_days:
                overdue_cnt += 1
            policy_ctx = policy_ctx_map.get(comp.complaint_id)
            if policy_ctx and policy_ctx.sensitive:
                sensitive_flag = True

        spike = incident.complaint_count >= self._settings.prediction_incident_spike_threshold or (
            recent_24h >= self._settings.prediction_incident_spike_threshold
        )
        if (
            overdue_cnt > 0
            or incident.complaint_count >= self._settings.prediction_incident_spike_threshold + 2
        ):
            risk = RiskLevel.CRITICAL
        elif spike or sensitive_flag:
            risk = RiskLevel.HIGH
        elif incident.complaint_count >= 2:
            risk = RiskLevel.MODERATE
        else:
            risk = RiskLevel.LOW

        summary = (
            f"Incident {incident.incident_reference} ({incident.category_code}) encompasses "
            f"{incident.complaint_count} linked complaint(s) "
            f"({recent_24h} in last 24h, {overdue_cnt} already overdue)."
        )
        return IncidentRiskAssessment(
            incident_id=incident.incident_id,
            incident_reference=incident.incident_reference,
            title=incident.title,
            category_code=incident.category_code,
            locality=incident.locality,
            jurisdiction=incident.jurisdiction,
            status=incident.status.value,
            linked_complaint_count=incident.complaint_count,
            recent_24h_count=recent_24h,
            recent_7d_count=recent_7d,
            overdue_linked_complaints=overdue_cnt,
            sensitive_case_involved=sensitive_flag,
            spike_detected=spike,
            recurrence_risk=risk,
            supporting_evidence={
                "spike_threshold": self._settings.prediction_incident_spike_threshold,
                "sla_target_days": sla_days,
                "linked_count": incident.complaint_count,
                "recent_24h_count": recent_24h,
                "overdue_linked_complaints": overdue_cnt,
            },
            summary=summary,
            evaluated_at=now,
        )
