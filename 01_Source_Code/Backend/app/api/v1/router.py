"""Router aggregator for /api/v1 endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.ai import router as ai_router
from app.api.v1.auth import router as auth_router
from app.api.v1.citizen_community import router as citizen_community_router
from app.api.v1.community import router as community_router
from app.api.v1.complaints import router as complaints_router
from app.api.v1.district import router as district_router
from app.api.v1.execution import router as execution_router
from app.api.v1.health import router as health_router
from app.api.v1.hierarchy import router as hierarchy_router
from app.api.v1.historical import (
    admin_embeddings_router,
    admin_historical_router,
    historical_router,
)
from app.api.v1.hotspots import router as hotspots_router
from app.api.v1.incident_proofs import router as incident_proofs_router
from app.api.v1.incidents import router as incidents_router
from app.api.v1.live_rules import router as live_rules_router
from app.api.v1.master_data import (
    admin_master_data_router,
    categories_router,
    departments_router,
)
from app.api.v1.meta import router as meta_router
from app.api.v1.new_features import router as new_features_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.observability import router as observability_router
from app.api.v1.ops import router as ops_router
from app.api.v1.policy import router as policy_router
from app.api.v1.prediction import analytics_router, recommendations_router
from app.api.v1.realtime import router as realtime_router
from app.api.v1.staff_accounts import router as staff_accounts_router
from app.api.v1.verified_whatsapp import router as verified_whatsapp_router
from app.api.v1.web_intake import router as web_intake_router
from app.api.v1.work_orders_webhooks import router as work_orders_router
from app.api.v1.workflows import citizen_router, staff_router
from app.channels.telegram.router import build_telegram_webhook_router
from app.channels.voice.router import build_voice_webhook_router
from app.channels.whatsapp.router import build_whatsapp_webhook_router

router = APIRouter()
router.include_router(health_router)
router.include_router(meta_router)
router.include_router(auth_router)
router.include_router(ai_router)
router.include_router(complaints_router)
router.include_router(community_router)
router.include_router(staff_router)
router.include_router(execution_router)
router.include_router(citizen_router)
router.include_router(citizen_community_router)
router.include_router(categories_router)
router.include_router(departments_router)
router.include_router(hierarchy_router)
router.include_router(district_router)
router.include_router(staff_accounts_router)
router.include_router(admin_master_data_router)
router.include_router(live_rules_router)
router.include_router(policy_router)
router.include_router(admin_historical_router)
router.include_router(admin_embeddings_router)
router.include_router(historical_router)
router.include_router(incident_proofs_router)
router.include_router(incidents_router)
router.include_router(analytics_router)
router.include_router(recommendations_router)
router.include_router(notifications_router)
router.include_router(realtime_router)
router.include_router(web_intake_router)
router.include_router(verified_whatsapp_router)
router.include_router(work_orders_router)
router.include_router(hotspots_router)
router.include_router(new_features_router)
router.include_router(ops_router)
router.include_router(observability_router)
router.include_router(build_telegram_webhook_router())
router.include_router(build_whatsapp_webhook_router())
router.include_router(build_voice_webhook_router())
