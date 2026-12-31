"""Background worker: agent jobs, notification retries, SLA refresh, and trace flush."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import sys
from collections.abc import Awaitable, Callable
from datetime import timedelta

from app.api.container import ServiceContainer, build_default_container
from app.core.config import get_settings
from app.core.errors import ServiceUnavailableError
from app.core.logging import APP_LOGGER_NAME, configure_logging
from app.embeddings.providers.base import EmbeddingProviderError
from app.infrastructure.observability import LangfuseCompatibleTracer
from app.models.phase8 import NotificationRecord, WorkerHeartbeatRecord
from app.services.citizen_reminders import CitizenReminders
from app.services.community_follows import FollowNotices

_worker_logger = logging.getLogger(f"{APP_LOGGER_NAME}.worker")


async def run_worker_iteration(container: ServiceContainer) -> dict[str, int]:
    """Execute one deterministic background sweep iteration (reusable in tests and daemon).

    Each step runs even when an earlier one failed; the failures are raised at the end.
    """
    failed: list[str] = []

    async def step(name: str, run: Callable[[], Awaitable[int]]) -> int:
        try:
            return await run()
        except Exception as exc:
            failed.append(name)
            _worker_logger.error(
                "Background worker step failed",
                extra={"context": {"step": name, "error_type": type(exc).__name__}},
            )
            return 0

    reminders = follow_notices = 0
    still_relevant = None
    if container.database_manager is not None and container.settings.notifications_enabled:
        scheduler = CitizenReminders(
            db=container.database_manager,
            clock=container.clock,
            cadence=timedelta(hours=container.settings.citizen_reminder_interval_hours),
            policy=container.policy_service,
            notifications=container.notification_service,
            audit=container.audit_sink,
        )
        reminders = await step("citizen_reminders", scheduler.sweep)
        follows = FollowNotices(
            db=container.database_manager,
            clock=container.clock,
            notifications=container.notification_service,
        )
        follow_notices = await step("follow_notices", follows.sweep)

        async def still_relevant(notice: NotificationRecord) -> bool:
            return await scheduler.still_relevant(notice) and await follows.still_relevant(notice)

    async def index_backlog() -> int:
        try:
            await container.duplicate_detection_service.index_backlog(actor_id="background_worker")
        except (EmbeddingProviderError, ServiceUnavailableError):
            _worker_logger.warning("Complaint embedding backfill deferred")
        return 0

    async def refresh_recommendations() -> int:
        return len(
            await container.prioritization_service.refresh_recommendations(
                actor_id="background_worker",
            )
        )

    retried = await step(
        "notification_retries",
        lambda: container.notification_service.retry_pending_notifications(
            limit=50,
            still_relevant=still_relevant,
        ),
    )
    if container.settings.duplicate_detection_enabled:
        await step("duplicate_index", index_backlog)
    escalated = await step("escalations", container.complaint_workflow_service.sweep_escalations)
    refreshed = await step("recommendations", refresh_recommendations)
    flushed_traces = 0
    if isinstance(container.observability_tracer, LangfuseCompatibleTracer):
        flushed_traces = await step("trace_export", container.observability_tracer.flush_async)
    if failed:
        raise RuntimeError(f"Worker steps failed: {', '.join(failed)}")
    container.ops_tracker.record_worker_heartbeat(status="healthy")
    snap = container.ops_tracker.snapshot()
    now = container.clock.now_utc()
    raw_iters = snap.get("worker_iterations", 1)
    prev_hb = await container.worker_heartbeat_repository.get_latest("default")
    prev_iters = prev_hb.iterations if prev_hb is not None else 0
    iters = max(prev_iters + 1, int(raw_iters) if isinstance(raw_iters, int) else 1)
    await container.worker_heartbeat_repository.upsert_heartbeat(
        WorkerHeartbeatRecord(
            worker_name="default",
            status="healthy",
            last_heartbeat=now,
            iterations=iters,
            notifications_retried=retried,
            recommendations_refreshed=refreshed,
            updated_at=now,
        )
    )
    return {
        "notifications_retried": retried,
        "recommendations_refreshed": refreshed,
        "traces_flushed": flushed_traces,
        "complaints_escalated": escalated,
        "citizen_reminders_queued": reminders,
        "follow_notices_queued": follow_notices,
    }


async def record_worker_error_heartbeat(container: ServiceContainer) -> None:
    """Persist degraded worker error heartbeat to PostgreSQL without crashing the loop."""
    now = container.clock.now_utc()
    container.ops_tracker.record_worker_heartbeat(status="error")
    try:
        prev_hb = await container.worker_heartbeat_repository.get_latest("default")
        prev_iters = prev_hb.iterations if prev_hb is not None else 0
        await container.worker_heartbeat_repository.upsert_heartbeat(
            WorkerHeartbeatRecord(
                worker_name="default",
                status="error",
                last_heartbeat=now,
                iterations=prev_iters + 1,
                notifications_retried=0,
                recommendations_refreshed=0,
                updated_at=now,
            )
        )
    except Exception as exc:  # pragma: no cover - defensive during DB outage
        _worker_logger.warning(
            "Failed persisting worker error heartbeat",
            extra={"context": {"error_type": type(exc).__name__}},
        )


async def run_agent_jobs_until(
    container: ServiceContainer,
    stop_event: asyncio.Event,
    *,
    poll_seconds: float = 5.0,
) -> None:
    """Run due agent jobs until stopped; a slow model never delays the heartbeat."""
    while not stop_event.is_set():
        try:
            counts = await container.post_submission_workflow.run_due()
            if any(counts.values()):
                _worker_logger.info("Agent jobs processed", extra={"context": counts})
        except Exception as exc:
            _worker_logger.error(
                "Agent job queue could not be processed",
                extra={"context": {"error_type": type(exc).__name__}},
            )
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=poll_seconds)


async def run_worker_loop(*, interval_seconds: float = 75.0) -> None:
    """Run supervised worker loop until SIGTERM/SIGINT graceful shutdown."""
    settings = get_settings()
    configure_logging(level=settings.log_level, log_format=settings.log_format)
    container = build_default_container(settings.for_background_process())
    if container.database_manager is not None:
        container.database_manager.initialize()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    _worker_logger.info("Started TakrarSetu background worker")
    agent_jobs = asyncio.create_task(run_agent_jobs_until(container, stop_event))
    try:
        while not stop_event.is_set():
            try:
                summary = await run_worker_iteration(container)
                _worker_logger.info("Completed background worker sweep", extra={"context": summary})
            except Exception as exc:
                await record_worker_error_heartbeat(container)
                _worker_logger.error(
                    "Background worker iteration failed",
                    extra={"context": {"error_type": type(exc).__name__}},
                )
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            except TimeoutError:
                continue
    finally:
        _worker_logger.info("Stopping TakrarSetu background worker gracefully")
        # A job cut off here is picked up again when its lease ends.
        agent_jobs.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await agent_jobs
        await container.aclose()


def main() -> int:
    """CLI entrypoint: python -m app.worker."""
    try:
        asyncio.run(run_worker_loop())
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
