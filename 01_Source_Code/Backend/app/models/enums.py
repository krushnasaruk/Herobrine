"""Canonical enumerations shared across channels, services, and persistence."""

from __future__ import annotations

from enum import StrEnum


class Environment(StrEnum):
    """Runtime environment classification."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Language(StrEnum):
    """Supported grievance intake and notification languages."""

    EN = "en"
    HI = "hi"
    MR = "mr"


class Channel(StrEnum):
    """Normalized intake and viewing channels sharing one backend."""

    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"
    WEB = "web"
    API = "api"
    VOICE = "voice"


class Role(StrEnum):
    """Legacy role-based access control roles kept intact for compatibility."""

    STUDENT = "student"
    OFFICER = "officer"
    SUPERVISOR = "supervisor"
    ADMIN = "admin"
    AI_SYSTEM = "ai_system"


class CanonicalRole(StrEnum):
    """Canonical six-tier human role taxonomy for TakrarSetu."""

    CITIZEN = "citizen"
    LOCAL_OFFICER = "local_officer"
    LOCAL_SUPERVISOR = "local_supervisor"
    AUTHORITY_HEAD = "authority_head"
    COLLECTOR = "collector"
    SYSTEM_ADMIN = "system_admin"


HUMAN_CANONICAL_ROLES: frozenset[CanonicalRole] = frozenset(CanonicalRole)

# Every role a person signs in with. The two senior roles have no legacy name.
SIGNED_IN_ROLES: tuple[Role | CanonicalRole, ...] = (
    Role.STUDENT,
    Role.OFFICER,
    Role.SUPERVISOR,
    Role.ADMIN,
    CanonicalRole.AUTHORITY_HEAD,
    CanonicalRole.COLLECTOR,
)

LEGACY_TO_CANONICAL_ROLE: dict[Role, CanonicalRole] = {
    Role.STUDENT: CanonicalRole.CITIZEN,
    Role.OFFICER: CanonicalRole.LOCAL_OFFICER,
    Role.SUPERVISOR: CanonicalRole.LOCAL_SUPERVISOR,
    Role.ADMIN: CanonicalRole.SYSTEM_ADMIN,
}

CANONICAL_TO_LEGACY_ROLE: dict[CanonicalRole, Role] = {
    CanonicalRole.CITIZEN: Role.STUDENT,
    CanonicalRole.LOCAL_OFFICER: Role.OFFICER,
    CanonicalRole.LOCAL_SUPERVISOR: Role.SUPERVISOR,
    CanonicalRole.SYSTEM_ADMIN: Role.ADMIN,
}


def normalize_role(value: Role | CanonicalRole | str) -> CanonicalRole:
    """Normalize a legacy or canonical human role value to CanonicalRole.

    Raises ValueError for unknown, empty, or non-human (e.g. ai_system) values.
    """
    if isinstance(value, CanonicalRole):
        return value
    if isinstance(value, Role):
        mapped = LEGACY_TO_CANONICAL_ROLE.get(value)
        if mapped is None:
            raise ValueError(f"Role '{value.value}' is not a human canonical role.")
        return mapped
    if not isinstance(value, str):
        raise ValueError(f"Invalid role type: {type(value).__name__}.")
    cleaned = value.strip().lower()
    if not cleaned:
        raise ValueError("Role value must not be empty.")
    try:
        return CanonicalRole(cleaned)
    except ValueError:
        pass
    try:
        legacy = Role(cleaned)
    except ValueError as exc:
        raise ValueError(f"Unknown or invalid role '{value}'.") from exc
    mapped = LEGACY_TO_CANONICAL_ROLE.get(legacy)
    if mapped is None:
        raise ValueError(f"Role '{legacy.value}' is not a human canonical role.")
    return mapped


def to_legacy_role_value(value: Role | CanonicalRole | str) -> Role | None:
    """Return the corresponding legacy Role for transitional checks, or None if unmapped.

    New canonical roles without a legacy equivalent (authority_head, collector)
    intentionally return None so existing permission checks fail closed.
    """
    try:
        canonical = normalize_role(value)
    except ValueError:
        return None
    return CANONICAL_TO_LEGACY_ROLE.get(canonical)


class ActorType(StrEnum):
    """Entity type recorded in immutable audit entries."""

    USER = "user"
    SYSTEM = "system"
    AI_SYSTEM = "ai_system"


class HealthStatus(StrEnum):
    """Standardized health and readiness probe status."""

    OK = "ok"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class UrgencyLevel(StrEnum):
    """Student-selected urgency preference (not an automatic policy decision)."""

    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class ComplaintStatus(StrEnum):
    """Lifecycle status of a submitted grievance."""

    AWAITING_REVIEW = "awaiting_review"
    UNDER_REVIEW = "under_review"
    CLARIFICATION_REQUESTED = "clarification_requested"
    RESOLUTION_PROPOSED = "resolution_proposed"
    RESOLVED = "resolved"
    REOPENED = "reopened"
    CLOSED = "closed"


class NotificationChannel(StrEnum):
    """Supported notification delivery channels."""

    IN_APP = "in_app"
    TELEGRAM = "telegram"
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    SMS = "sms"


class NotificationEventType(StrEnum):
    """Standardized grievance lifecycle events triggering notifications."""

    COMPLAINT_REGISTERED = "complaint_registered"
    COMPLAINT_ASSIGNED = "complaint_assigned"
    STATUS_CHANGED = "status_changed"
    CLARIFICATION_REQUESTED = "clarification_requested"
    CLARIFICATION_RECEIVED = "clarification_received"
    SLA_WARNING = "sla_warning"
    ESCALATION = "escalation"
    RESOLUTION_PROPOSED = "resolution_proposed"
    RESOLUTION_CONFIRMED = "resolution_confirmed"
    RESOLUTION_DISPUTED = "resolution_disputed"
    COMPLAINT_REOPENED = "complaint_reopened"


class NotificationDeliveryStatus(StrEnum):
    """Notification delivery status tracking across channels."""

    PENDING = "pending"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    SKIPPED = "skipped"
    READ = "read"


class CommunicationEntryType(StrEnum):
    """Types of officer/citizen communication entries attached to a grievance."""

    INTERNAL_NOTE = "internal_note"
    CLARIFICATION_REQUEST = "clarification_request"
    CLARIFICATION_RESPONSE = "clarification_response"
    RESOLUTION_PROPOSAL = "resolution_proposal"
    RESOLUTION_DISPUTE = "resolution_dispute"
    ESCALATION_NOTE = "escalation_note"


class CommunicationVisibility(StrEnum):
    """Strict visibility boundary separating internal staff notes from citizen view."""

    STAFF_ONLY = "staff_only"
    CITIZEN_VISIBLE = "citizen_visible"


class WebhookProcessingStatus(StrEnum):
    """Audit/idempotency status for processed inbound channel webhooks."""

    RECEIVED = "received"
    PROCESSED = "processed"
    FAILED = "failed"
    DUPLICATE = "duplicate"


class SentimentLabel(StrEnum):
    """Advisory citizen sentiment classification for triage prioritization."""

    URGENT_DISTRESSED = "urgent_distressed"
    NEGATIVE = "negative"
    NEUTRAL = "neutral"
    POSITIVE = "positive"


class AssignmentSource(StrEnum):
    """Origin of a complaint assignment or reassignment decision."""

    AUTOMATIC_POLICY = "automatic_policy"
    AUTOMATIC_RECLASSIFICATION = "automatic_reclassification"
    MANUAL_SUPERVISOR = "manual_supervisor"
    MANUAL_OFFICER = "manual_officer"
    UNASSIGNED_FALLBACK = "unassigned_fallback"
    OFFICER_UNASSIGNED = "officer_unassigned"


class RoutingStatus(StrEnum):
    """Lifecycle state of deterministic department/officer routing."""

    PENDING_ROUTING = "pending_routing"
    AWAITING_OFFICER = "awaiting_officer"
    ASSIGNED = "assigned"
