"""Operational health, provider readiness, and failure-monitoring endpoint."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.api.dependencies import get_container, require_roles
from app.core.errors import AuthorizationError
from app.core.security import ActorContext
from app.models.enums import Role
from app.schemas.phase8 import OperationalStatusResponse, SetupStep, WhatsAppSetupResponse

router = APIRouter(prefix="/ops", tags=["operations"])


@router.get("/status", response_model=OperationalStatusResponse)
async def get_operational_status(
    request: Request,
    actor: Annotated[
        ActorContext,
        Depends(require_roles(Role.SUPERVISOR, Role.ADMIN)),
    ],
) -> OperationalStatusResponse:
    """Return operational diagnostics for supervisors and admins without exposing secrets."""
    if (
        actor.role != Role.ADMIN
        and actor.department_code is not None
        and "ops:read" not in actor.scopes
    ):
        raise AuthorizationError(
            "Department-scoped accounts are not permitted to access global operational telemetry."
        )
    container = get_container(request)
    settings = container.settings
    db_health = await container.database_probe.check_health()
    if container.database_manager is not None:
        async with container.database_manager.read_session():
            failed_notifs = await container.notification_repository.count_failed()
            failed_webhooks = await container.webhook_event_repository.count_failed()
            telemetry = container.ops_tracker.snapshot()
            persisted_hb = await container.worker_heartbeat_repository.get_latest("default")
    else:
        failed_notifs = await container.notification_repository.count_failed()
        failed_webhooks = await container.webhook_event_repository.count_failed()
        telemetry = container.ops_tracker.snapshot()
        persisted_hb = await container.worker_heartbeat_repository.get_latest("default")
    if persisted_hb is not None:
        age_seconds = max(
            0.0,
            (container.clock.now_utc() - persisted_hb.last_heartbeat).total_seconds(),
        )
        is_stale = persisted_hb.status in {"healthy", "ok"} and age_seconds > 120.0
        telemetry["worker_status"] = "stale" if is_stale else persisted_hb.status
        telemetry["worker_stale"] = is_stale
        telemetry["worker_heartbeat_age_seconds"] = round(age_seconds, 2)
        telemetry["worker_last_heartbeat"] = persisted_hb.last_heartbeat.isoformat()
        telemetry["worker_iterations"] = persisted_hb.iterations

    return OperationalStatusResponse(
        environment=settings.environment.value,
        database_status=db_health.status.value,
        database_backend=db_health.backend,
        ai_provider=settings.ai_provider,
        embedding_provider=settings.embedding_provider,
        telegram_configured=settings.is_telegram_configured,
        whatsapp_provider=settings.whatsapp_provider,
        whatsapp_configured=settings.is_whatsapp_configured,
        voice_provider=settings.voice_provider,
        voice_configured=settings.is_voice_configured,
        sms_configured=settings.is_sms_configured,
        langfuse_enabled=settings.langfuse_enabled,
        langfuse_configured=settings.is_langfuse_configured,
        notifications_enabled=settings.notifications_enabled,
        rate_limit_enabled=settings.rate_limit_enabled,
        failed_notifications_persisted=failed_notifs,
        failed_webhooks_persisted=failed_webhooks,
        telemetry=telemetry,
        readiness_warnings=list(settings.evaluate_production_readiness()),
        checked_at=container.clock.now_utc(),
    )


@router.get("/whatsapp-setup", response_model=WhatsAppSetupResponse)
async def get_whatsapp_setup(
    request: Request,
    _actor: Annotated[ActorContext, Depends(require_roles(Role.ADMIN))],
) -> WhatsAppSetupResponse:
    """List what is still missing for WhatsApp, by setting name only."""
    settings = get_container(request).settings
    api_setup = "Meta app, WhatsApp, API setup"
    steps = [
        SetupStep(
            setting="WHATSAPP_PROVIDER=cloud_api",
            done=settings.whatsapp_enabled and settings.whatsapp_provider == "cloud_api",
            where="Backend/.env, after the other values are set",
        ),
        SetupStep(
            setting="WHATSAPP_ACCESS_TOKEN",
            done=settings.whatsapp_access_token is not None,
            where=api_setup,
        ),
        SetupStep(
            setting="WHATSAPP_PHONE_NUMBER_ID",
            done=bool(settings.whatsapp_phone_number_id),
            where=api_setup,
        ),
        SetupStep(
            setting="WHATSAPP_APP_SECRET",
            done=settings.whatsapp_app_secret is not None,
            where="Meta app, App settings, Basic",
        ),
        SetupStep(
            setting="WHATSAPP_VERIFY_TOKEN",
            done=settings.whatsapp_verify_token is not None,
            where="Any long random text; type the same one in Meta, WhatsApp, Configuration",
        ),
    ]
    return WhatsAppSetupResponse(
        ready=all(step.done for step in steps),
        webhook_path=f"{settings.api_v1_prefix}/channels/whatsapp/webhook",
        steps=steps,
    )
