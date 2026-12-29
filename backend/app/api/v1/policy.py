"""Versioned deterministic policy evaluation and decision-history endpoints."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel

from app.api.dependencies import (
    get_complaint_workflow_service,
    get_container,
    get_policy_service,
    require_roles,
)
from app.core.errors import AuthorizationError, ValidationAppError
from app.core.logging import request_id_var
from app.core.security import ActorContext, mask_identifier
from app.models.enums import ActorType, Role
from app.models.hierarchy import AdministrativeUnitType
from app.policy.models import PolicyEvaluationInput
from app.policy.runtime import PolicyBundleInput, RuntimeField
from app.schemas.policy import (
    PolicyDecisionResponse,
    PolicyEvaluateRequest,
    PolicyVersionCreateRequest,
    PolicyVersionListResponse,
    PolicyVersionResponse,
)
from app.services.complaint_workflow_service import ComplaintWorkflowService
from app.services.policy_service import PolicyService

router = APIRouter(prefix="/policy", tags=["policy"])


class PolicyBundleResult(BaseModel):
    version: str
    digest: str | None = None
    department_count: int = 0
    category_count: int = 0
    local_rule_count: int = 0
    field_count: int = 0
    active: bool = False
    reconciled_cases: int = 0


@router.get("/bundles/active", response_model=PolicyBundleResult)
async def active_bundle(
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
) -> PolicyBundleResult:
    bundle = await get_container(request).policy_service.runtime_bundle()
    if bundle is None:
        return PolicyBundleResult(version="V1", active=True)
    return PolicyBundleResult(
        version=bundle.version,
        digest=bundle.digest,
        active=True,
        department_count=len(bundle.departments),
        category_count=len(bundle.categories),
        local_rule_count=sum(map(len, bundle.local_rules.values())),
        field_count=len(bundle.fields),
    )


@router.post("/bundles", response_model=PolicyBundleResult)
async def apply_bundle(
    payload: PolicyBundleInput,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
) -> PolicyBundleResult:
    container = get_container(request)
    bundle, active, count = await container.policy_service.apply_runtime_bundle(
        payload,
        master=container.master_data_service,
        complaints=container.complaint_repository,
        routing=container.routing_service,
        actor_id=actor.actor_id,
        work_orders=getattr(container, "work_order_workflow", None),
    )
    if active:
        await container.realtime_broker.publish(
            event_type="policy.bundle_activated",
            target_roles=(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.STUDENT),
            payload={
                "version": bundle.version,
                "digest": bundle.digest,
                "reconciled_cases": count,
                "department_count": len(bundle.departments),
                "category_count": len(bundle.categories),
                "local_rule_count": sum(map(len, bundle.local_rules.values())),
                "field_count": len(bundle.fields),
            },
        )
    return PolicyBundleResult(
        version=bundle.version,
        digest=bundle.digest,
        active=active,
        reconciled_cases=count,
        department_count=len(bundle.departments),
        category_count=len(bundle.categories),
        local_rule_count=sum(map(len, bundle.local_rules.values())),
        field_count=len(bundle.fields),
    )


class PublicTaluka(BaseModel):
    id: UUID
    name: str


@router.get("/public-talukas")
async def policy_public_talukas(request: Request) -> dict[str, list[PublicTaluka]]:
    units = await get_container(request).hierarchy_repository.list_units(
        unit_type=AdministrativeUnitType.TALUKA, active_only=True,
    )
    return {"items": [PublicTaluka(id=unit.id, name=unit.name) for unit in units]}


@router.get("/questions/{category_code}", response_model=tuple[RuntimeField, ...])
async def policy_questions(category_code: str, request: Request) -> tuple[RuntimeField, ...]:
    return await get_container(request).policy_service.runtime_fields(category_code)


@router.post("/evaluate", response_model=PolicyDecisionResponse)
async def evaluate_policy(
    payload: PolicyEvaluateRequest,
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN, Role.AI_SYSTEM)),
    ],
    policy_service: Annotated[PolicyService, Depends(get_policy_service)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> PolicyDecisionResponse:
    """Deterministically evaluate policy rules and record an immutable audit trail."""
    if payload.complaint_id is not None:
        if actor.role not in {Role.SUPERVISOR, Role.ADMIN}:
            raise AuthorizationError("Only supervisors and administrators can inspect case policy.")
        record = await workflow_service.enforce_complaint_department_scope(
            actor, payload.complaint_id
        )
        recorded = await policy_service.case_decision(record.complaint_id)
        supplied = (
            (payload.category_code, record.category_code),
            (payload.subcategory_code, recorded.subcategory_code),
            (payload.jurisdiction, recorded.jurisdiction),
            (payload.taluka, recorded.taluka),
        )
        if any(
            value is not None and value.strip().casefold() != (expected or "").strip().casefold()
            for value, expected in supplied
        ) or (
            payload.classification_confidence is not None
            and payload.classification_confidence != recorded.confidence_input
        ):
            raise ValidationAppError(
                "The request does not match the recorded case facts.",
                code="policy_case_facts_mismatch",
            )
        return PolicyDecisionResponse.from_decision(recorded).model_copy(
            update={"requested_by_actor_id": mask_identifier(recorded.requested_by_actor_id)}
        )
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    req_actor_type = ActorType.AI_SYSTEM if actor.role == Role.AI_SYSTEM else ActorType.USER
    comp_id = (
        payload.requesting_component_id or actor.actor_id
        if actor.role == Role.AI_SYSTEM
        else payload.requesting_component_id
    )
    decision = await policy_service.evaluate(
        PolicyEvaluationInput(
            complaint_id=payload.complaint_id,
            category_code=payload.category_code,
            subcategory_code=payload.subcategory_code,
            jurisdiction=payload.jurisdiction,
            taluka=payload.taluka,
            classification_confidence=payload.classification_confidence,
            requested_by_actor_id=actor.actor_id,
            requested_by_actor_type=req_actor_type,
            requested_by_component_id=comp_id,
        ),
        request_id=req_id,
    )
    resp = PolicyDecisionResponse.from_decision(decision)
    if decision.identity_hiding_required or actor.is_confidential_masked:
        return resp.model_copy(
            update={"requested_by_actor_id": mask_identifier(resp.requested_by_actor_id)}
        )
    return resp


@router.get("/decisions/{decision_id}", response_model=PolicyDecisionResponse)
async def get_policy_decision(
    decision_id: UUID,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    policy_service: Annotated[PolicyService, Depends(get_policy_service)],
    workflow_service: Annotated[ComplaintWorkflowService, Depends(get_complaint_workflow_service)],
) -> PolicyDecisionResponse:
    """Retrieve a historical immutable policy decision without exposing protected identity."""
    decision = await policy_service.get_decision(decision_id)
    if decision.complaint_id is not None and actor.department_code:
        await workflow_service.enforce_complaint_department_scope(actor, decision.complaint_id)
    resp = PolicyDecisionResponse.from_decision(decision)
    if decision.identity_hiding_required or actor.is_confidential_masked:
        return resp.model_copy(
            update={"requested_by_actor_id": mask_identifier(resp.requested_by_actor_id)}
        )
    return resp


@router.get("/versions", response_model=PolicyVersionListResponse)
async def list_policy_versions(
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.OFFICER, Role.SUPERVISOR, Role.ADMIN)),
    ],
    policy_service: Annotated[PolicyService, Depends(get_policy_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PolicyVersionListResponse:
    """List policy configuration versions ordered newest first."""
    _ = actor
    rows, has_more = await policy_service.list_versions(limit=limit, offset=offset)
    return PolicyVersionListResponse(
        items=[PolicyVersionResponse.from_record(item) for item in rows],
        limit=limit,
        offset=offset,
        has_more=has_more,
    )


@router.post(
    "/versions",
    response_model=PolicyVersionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_policy_version(
    payload: PolicyVersionCreateRequest,
    request: Request,
    actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
    policy_service: Annotated[PolicyService, Depends(get_policy_service)],
) -> PolicyVersionResponse:
    """Register a new traceable policy configuration version (Admin only)."""
    req_id = getattr(request.state, "request_id", None) or request_id_var.get()
    record = await policy_service.create_version(
        version=payload.version,
        confidence_threshold=payload.confidence_threshold,
        default_human_review=payload.default_human_review,
        activate=payload.activate,
        created_by=actor.actor_id,
        request_id=req_id,
    )
    return PolicyVersionResponse.from_record(record)
