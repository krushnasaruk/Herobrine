"""SQLAlchemy Core table definitions for TakrarSetu PostgreSQL persistence."""

from __future__ import annotations

from uuid import uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    UniqueConstraint,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID

PGVECTOR_EMBEDDING_DIMENSIONS = 384

NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

metadata = MetaData(naming_convention=NAMING_CONVENTION)

categories_table = Table(
    "categories",
    metadata,
    Column("code", String(64), primary_key=True),
    Column("label_en", String(120), nullable=False),
    Column("label_hi", String(120), nullable=False),
    Column("label_mr", String(120), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("sort_order", Integer, nullable=False, server_default=text("0")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("char_length(btrim(code)) >= 2", name="code_min_length"),
    CheckConstraint("char_length(btrim(label_en)) > 0", name="label_en_nonempty"),
    CheckConstraint("char_length(btrim(label_hi)) > 0", name="label_hi_nonempty"),
    CheckConstraint("char_length(btrim(label_mr)) > 0", name="label_mr_nonempty"),
)

complaints_table = Table(
    "complaints",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("complaint_id", String(16), nullable=False),
    Column("channel", String(32), nullable=False),
    Column("channel_user_key", String(128), nullable=False),
    Column("channel_identity_verified", Boolean, nullable=False, server_default=text("false")),
    Column("language", String(8), nullable=False),
    Column(
        "category_code",
        String(64),
        ForeignKey("categories.code", ondelete="RESTRICT"),
        nullable=False,
    ),
    Column("category_label", String(120), nullable=False),
    Column("description", Text, nullable=False),
    Column("location", String(255), nullable=False),
    Column("urgency", String(16), nullable=False),
    Column("status", String(32), nullable=False),
    Column("confirmed_by_submitter", Boolean, nullable=False),
    Column("submission_idempotency_key", String(128), nullable=True),
    Column("assigned_department_code", String(64), nullable=True),
    Column("assigned_officer_id", String(128), nullable=True),
    Column("assigned_at", DateTime(timezone=True), nullable=True),
    Column(
        "administrative_unit_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "administrative_units.id",
            name="fk_complaints_administrative_unit_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column(
        "assigned_office_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "offices.id",
            name="fk_complaints_assigned_office_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("routing_status", String(32), nullable=False, server_default=text("'pending_routing'")),
    Column("routing_failure_reason", Text, nullable=True),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("resolution_summary", Text, nullable=True),
    Column("resolution_proposed_by", String(128), nullable=True),
    Column("resolution_proposed_at", DateTime(timezone=True), nullable=True),
    Column("citizen_resolution_confirmed_at", DateTime(timezone=True), nullable=True),
    Column("dispute_count", Integer, nullable=False, server_default=text("0")),
    Column("last_disputed_at", DateTime(timezone=True), nullable=True),
    Column("last_dispute_reason", Text, nullable=True),
    Column("sentiment_label", String(32), nullable=True),
    Column("sentiment_confidence", Float, nullable=True),
    Column("sentiment_provider", String(64), nullable=True),
    Column("sentiment_analyzed_at", DateTime(timezone=True), nullable=True),
    # Shown to neighbours in the area feed, unless a policy decision marks it sensitive.
    Column("is_public", Boolean, nullable=False, server_default=text("false")),
    # The feed of a shared phone-call complaint, which has no administrative_unit_id.
    Column(
        "public_unit_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "administrative_units.id",
            name="fk_complaints_public_unit_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("ai_summary", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("complaint_id", name="uq_complaints_complaint_id"),
    CheckConstraint("confirmed_by_submitter IS TRUE", name="confirmed_true"),
    CheckConstraint(
        "channel IN ('telegram', 'whatsapp', 'web', 'api', 'voice')",
        name="valid_channel",
    ),
    CheckConstraint("language IN ('en', 'hi', 'mr')", name="valid_language"),
    CheckConstraint("urgency IN ('low', 'normal', 'high', 'urgent')", name="valid_urgency"),
    CheckConstraint(
        "status IN ("
        "'awaiting_review', 'under_review', 'clarification_requested', "
        "'resolution_proposed', 'resolved', 'reopened', 'closed'"
        ")",
        name="valid_status",
    ),
    CheckConstraint("dispute_count >= 0", name="dispute_count_nonneg"),
    CheckConstraint(
        "complaint_id ~ '^HF-[0-9]{4}-[23456789ABCDEFGHJKMNPQRSTUVWXYZ]{8}$'",
        name="valid_id_format",
    ),
    CheckConstraint("char_length(btrim(channel_user_key)) > 0", name="user_key_nonempty"),
    CheckConstraint("char_length(btrim(description)) > 0", name="description_nonempty"),
    CheckConstraint("char_length(btrim(location)) > 0", name="location_nonempty"),
)

Index(
    "ix_complaints_idempotency_unique",
    complaints_table.c.channel,
    complaints_table.c.channel_user_key,
    complaints_table.c.submission_idempotency_key,
    unique=True,
    postgresql_where=text("submission_idempotency_key IS NOT NULL"),
)
Index(
    "ix_complaints_channel_user_created",
    complaints_table.c.channel,
    complaints_table.c.channel_user_key,
    desc(complaints_table.c.created_at),
)
Index("ix_complaints_status", complaints_table.c.status)
Index("ix_complaints_created_at", complaints_table.c.created_at)
Index("ix_complaints_assigned_department", complaints_table.c.assigned_department_code)
Index(
    "ix_complaints_public_area",
    complaints_table.c.administrative_unit_id,
    complaints_table.c.created_at,
    postgresql_where=text("is_public"),
)

conversation_sessions_table = Table(
    "conversation_sessions",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("channel", String(32), nullable=False),
    Column("channel_user_key", String(128), nullable=False),
    Column("current_state", String(32), nullable=False),
    Column("selected_language", String(8), nullable=True),
    Column("draft_payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("submission_idempotency_key", String(128), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("channel", "channel_user_key", name="uq_conversation_sessions_channel_user"),
    CheckConstraint(
        "channel IN ('telegram', 'whatsapp', 'web', 'api', 'voice')",
        name="valid_channel",
    ),
    CheckConstraint(
        "current_state IN ("
        "'idle', 'language_selection', 'description', 'clarification', "
        "'category', 'location', 'urgency', 'confirmation', 'completed', 'cancelled'"
        ")",
        name="valid_state",
    ),
    CheckConstraint(
        "selected_language IS NULL OR selected_language IN ('en', 'hi', 'mr')",
        name="valid_language",
    ),
    CheckConstraint("char_length(btrim(channel_user_key)) > 0", name="user_key_nonempty"),
)

Index(
    "ix_conversation_sessions_expires_at",
    conversation_sessions_table.c.expires_at,
    postgresql_where=text("expires_at IS NOT NULL"),
)

audit_logs_table = Table(
    "audit_logs",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("actor_type", String(32), nullable=False),
    Column("actor_id", String(128), nullable=False),
    Column("action", String(128), nullable=False),
    Column("entity_type", String(64), nullable=False),
    Column("entity_id", String(64), nullable=True),
    Column("component_id", String(128), nullable=True),
    Column("reason", Text, nullable=True),
    Column("confidence", Float, nullable=True),
    Column("request_id", String(64), nullable=True),
    Column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "actor_type IN ('user', 'system', 'ai_system')",
        name="valid_actor_type",
    ),
    CheckConstraint("char_length(btrim(actor_id)) > 0", name="actor_id_nonempty"),
    CheckConstraint("char_length(btrim(action)) > 0", name="action_nonempty"),
    CheckConstraint(
        "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)",
        name="confidence_range",
    ),
    CheckConstraint(
        "actor_type <> 'ai_system' OR ("
        "component_id IS NOT NULL AND char_length(btrim(component_id)) > 0 "
        "AND reason IS NOT NULL AND char_length(btrim(reason)) > 0"
        ")",
        name="ai_system_invariants",
    ),
)

Index(
    "ix_audit_logs_entity",
    audit_logs_table.c.entity_type,
    audit_logs_table.c.entity_id,
    audit_logs_table.c.created_at,
)
Index("ix_audit_logs_created_at", audit_logs_table.c.created_at)

# --- Phase 4: Institutional Master Data & Deterministic Policy Tables ---

grievance_categories_table = Table(
    "grievance_categories",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("category_code", String(64), nullable=False),
    Column("category_name", String(160), nullable=False),
    Column("subcategory_code", String(64), nullable=True),
    Column("subcategory_name", String(160), nullable=True),
    Column("description", Text, nullable=False, server_default=text("''")),
    Column("is_sensitive", Boolean, nullable=False),
    Column("requires_identity_hiding", Boolean, nullable=False),
    Column("requires_human_review", Boolean, nullable=False),
    Column("auto_resolution_allowed", Boolean, nullable=False),
    Column("default_sla_days", Integer, nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("source_version", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("char_length(btrim(category_code)) >= 2", name="cat_code_min_length"),
    CheckConstraint("char_length(btrim(category_name)) > 0", name="cat_name_nonempty"),
    CheckConstraint(
        "(subcategory_code IS NULL AND subcategory_name IS NULL) OR "
        "(subcategory_code IS NOT NULL AND char_length(btrim(subcategory_code)) >= 2 "
        "AND subcategory_name IS NOT NULL AND char_length(btrim(subcategory_name)) > 0)",
        name="subcategory_pair_valid",
    ),
    CheckConstraint(
        "default_sla_days >= 1 AND default_sla_days <= 365",
        name="valid_sla_days",
    ),
    CheckConstraint(
        "(NOT is_sensitive) OR "
        "(requires_human_review IS TRUE AND auto_resolution_allowed IS FALSE)",
        name="sensitive_safety",
    ),
    CheckConstraint("char_length(btrim(source_version)) > 0", name="source_version_nonempty"),
)

Index(
    "ix_grievance_categories_code_subcode_unique",
    grievance_categories_table.c.category_code,
    text("COALESCE(subcategory_code, '')"),
    unique=True,
)
Index("ix_grievance_categories_active", grievance_categories_table.c.is_active)

departments_table = Table(
    "departments",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("department_code", String(64), nullable=False),
    Column("department_name", String(160), nullable=False),
    Column("description", Text, nullable=False, server_default=text("''")),
    Column("jurisdiction", String(128), nullable=False),
    Column("taluka", String(128), nullable=True),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("contact_channel_metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("mock_webhook_endpoint", String(255), nullable=True),
    Column("source_version", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("department_code", name="uq_departments_department_code"),
    CheckConstraint("char_length(btrim(department_code)) >= 2", name="dept_code_min_length"),
    CheckConstraint("char_length(btrim(department_name)) > 0", name="dept_name_nonempty"),
    CheckConstraint("char_length(btrim(jurisdiction)) > 0", name="jurisdiction_nonempty"),
    CheckConstraint("char_length(btrim(source_version)) > 0", name="source_version_nonempty"),
)

Index(
    "ix_departments_jurisdiction_taluka",
    departments_table.c.jurisdiction,
    departments_table.c.taluka,
)
Index("ix_departments_is_active", departments_table.c.is_active)

category_department_mappings_table = Table(
    "category_department_mappings",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "category_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "grievance_categories.id",
            name="fk_cat_dept_map_category_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column(
        "department_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "departments.id",
            name="fk_cat_dept_map_department_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column("default_assignee", String(160), nullable=True),
    Column("priority", Integer, nullable=False, server_default=text("100")),
    Column("is_primary", Boolean, nullable=False, server_default=text("false")),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("source_version", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("priority >= 1", name="valid_priority"),
    CheckConstraint("char_length(btrim(source_version)) > 0", name="source_version_nonempty"),
)

Index(
    "ix_cat_dept_map_active_unique",
    category_department_mappings_table.c.category_id,
    category_department_mappings_table.c.department_id,
    unique=True,
    postgresql_where=text("is_active IS TRUE"),
)
Index(
    "ix_cat_dept_map_single_primary",
    category_department_mappings_table.c.category_id,
    unique=True,
    postgresql_where=text("is_active IS TRUE AND is_primary IS TRUE"),
)
Index(
    "ix_cat_dept_map_lookup",
    category_department_mappings_table.c.category_id,
    category_department_mappings_table.c.is_active,
    category_department_mappings_table.c.is_primary,
    category_department_mappings_table.c.priority,
)

policy_versions_table = Table(
    "policy_versions",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("version", String(64), nullable=False),
    Column("configuration", JSONB, nullable=False),
    Column("effective_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", String(128), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("false")),
    UniqueConstraint("version", name="uq_policy_versions_version"),
    CheckConstraint("char_length(btrim(version)) > 0", name="version_nonempty"),
    CheckConstraint("char_length(btrim(created_by)) > 0", name="created_by_nonempty"),
)

Index(
    "ix_policy_versions_single_active",
    policy_versions_table.c.is_active,
    unique=True,
    postgresql_where=text("is_active IS TRUE"),
)

policy_decisions_table = Table(
    "policy_decisions",
    metadata,
    Column("decision_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("complaint_id", String(16), nullable=True),
    Column(
        "policy_version",
        String(64),
        ForeignKey(
            "policy_versions.version",
            name="fk_policy_decisions_policy_version",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column("category_code", String(64), nullable=True),
    Column("subcategory_code", String(64), nullable=True),
    Column("jurisdiction", String(128), nullable=True),
    Column("taluka", String(128), nullable=True),
    Column("confidence_input", Float, nullable=True),
    Column("confidence_threshold", Float, nullable=False),
    Column("sla_days", Integer, nullable=True),
    Column("department_candidates", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("selected_department", JSONB, nullable=True),
    Column("requires_human_review", Boolean, nullable=False),
    Column("identity_hiding_required", Boolean, nullable=False),
    Column("sensitive", Boolean, nullable=False),
    Column("auto_resolution_allowed", Boolean, nullable=False),
    Column("permitted_actions", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("blocked_actions", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("decision_reasons", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("protected_identity_preview", String(128), nullable=True),
    Column("requested_by_actor_id", String(128), nullable=False),
    Column("requested_by_actor_type", String(32), nullable=False),
    Column("requested_by_component_id", String(128), nullable=True),
    Column("evaluated_by_component", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    CheckConstraint(
        "confidence_input IS NULL OR (confidence_input >= 0.0 AND confidence_input <= 1.0)",
        name="confidence_range",
    ),
    CheckConstraint(
        "(NOT sensitive) OR (requires_human_review IS TRUE AND auto_resolution_allowed IS FALSE)",
        name="sensitive_guard",
    ),
    CheckConstraint(
        "NOT (permitted_actions ? 'auto_reject_complaint')",
        name="never_auto_reject",
    ),
    CheckConstraint("char_length(btrim(requested_by_actor_id)) > 0", name="actor_id_nonempty"),
    CheckConstraint("char_length(btrim(evaluated_by_component)) > 0", name="component_nonempty"),
)

Index("ix_policy_decisions_complaint_id", policy_decisions_table.c.complaint_id)
Index("ix_policy_decisions_policy_version", policy_decisions_table.c.policy_version)
Index("ix_policy_decisions_created_at", policy_decisions_table.c.created_at)

# --- Phase 6: Historical Intelligence, pgvector Embeddings & Incident Grouping ---

historical_imports_table = Table(
    "historical_imports",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("source_version", String(64), nullable=False),
    Column("source_type", String(64), nullable=False),
    Column("filename", String(255), nullable=True),
    Column("checksum_sha256", String(64), nullable=False),
    Column("total_rows", Integer, nullable=False),
    Column("inserted_rows", Integer, nullable=False),
    Column("updated_rows", Integer, nullable=False),
    Column("skipped_rows", Integer, nullable=False),
    Column("update_strategy", String(32), nullable=False),
    Column("imported_by", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("source_version", name="uq_historical_imports_source_version"),
    CheckConstraint("total_rows >= 0", name="total_rows_nonneg"),
    CheckConstraint("inserted_rows >= 0", name="inserted_rows_nonneg"),
    CheckConstraint("updated_rows >= 0", name="updated_rows_nonneg"),
    CheckConstraint("skipped_rows >= 0", name="skipped_rows_nonneg"),
    CheckConstraint(
        "update_strategy IN ('preserve_existing', 'overwrite')",
        name="valid_strategy",
    ),
)

historical_cases_table = Table(
    "historical_cases",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("historical_case_id", String(64), nullable=False),
    Column("category_code", String(64), nullable=False),
    Column("subcategory_code", String(64), nullable=True),
    Column("description", Text, nullable=False),
    Column("summary", String(500), nullable=False),
    Column("locality", String(160), nullable=True),
    Column("landmark", String(160), nullable=True),
    Column("jurisdiction", String(128), nullable=False),
    Column("taluka", String(128), nullable=True),
    Column("reported_at", DateTime(timezone=True), nullable=False),
    Column("resolved_at", DateTime(timezone=True), nullable=True),
    Column("resolution_status", String(32), nullable=False),
    Column("resolution_summary", Text, nullable=True),
    Column("department_code", String(64), nullable=True),
    Column("is_sensitive", Boolean, nullable=False, server_default=text("false")),
    Column("source_type", String(64), nullable=False),
    Column("is_synthetic", Boolean, nullable=False, server_default=text("true")),
    Column("source_version", String(64), nullable=False),
    Column("raw_record", JSONB, nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("historical_case_id", name="uq_historical_cases_case_id"),
    CheckConstraint("char_length(btrim(historical_case_id)) > 0", name="case_id_nonempty"),
    CheckConstraint(
        "resolution_status IN ('resolved', 'pending', 'closed')",
        name="valid_resolution_status",
    ),
    CheckConstraint(
        "resolved_at IS NULL OR resolved_at >= reported_at",
        name="resolved_after_reported",
    ),
)

Index(
    "ix_historical_cases_cat_jurisdiction",
    historical_cases_table.c.category_code,
    historical_cases_table.c.jurisdiction,
)
Index("ix_historical_cases_locality", historical_cases_table.c.locality)
Index("ix_historical_cases_reported_at", historical_cases_table.c.reported_at)
Index("ix_historical_cases_status", historical_cases_table.c.resolution_status)

historical_case_embeddings_table = Table(
    "historical_case_embeddings",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "historical_case_id",
        String(64),
        ForeignKey(
            "historical_cases.historical_case_id",
            name="fk_hist_emb_case_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("embedding", Vector(PGVECTOR_EMBEDDING_DIMENSIONS), nullable=False),
    Column("embedding_model", String(128), nullable=False),
    Column("embedding_dimensions", Integer, nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("historical_case_id", name="uq_hist_case_emb_case_id"),
    CheckConstraint(
        f"embedding_dimensions = {PGVECTOR_EMBEDDING_DIMENSIONS}",
        name="valid_dimensions",
    ),
)

Index(
    "ix_historical_case_embeddings_hnsw",
    historical_case_embeddings_table.c.embedding,
    postgresql_using="hnsw",
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

complaint_embeddings_table = Table(
    "complaint_embeddings",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_comp_emb_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("embedding", Vector(PGVECTOR_EMBEDDING_DIMENSIONS), nullable=False),
    Column("embedding_model", String(128), nullable=False),
    Column("embedding_dimensions", Integer, nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("complaint_id", name="uq_comp_emb_complaint_id"),
    CheckConstraint(
        f"embedding_dimensions = {PGVECTOR_EMBEDDING_DIMENSIONS}",
        name="valid_dimensions",
    ),
)

Index(
    "ix_complaint_embeddings_hnsw",
    complaint_embeddings_table.c.embedding,
    postgresql_using="hnsw",
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

incidents_table = Table(
    "incidents",
    metadata,
    Column("incident_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("incident_reference", String(32), nullable=False),
    Column("title", String(255), nullable=False),
    Column("category_code", String(64), nullable=False),
    Column("subcategory_code", String(64), nullable=True),
    Column("jurisdiction", String(128), nullable=False),
    Column("taluka", String(128), nullable=True),
    Column("locality", String(160), nullable=True),
    Column("status", String(32), nullable=False, server_default=text("'open'")),
    Column("first_reported_at", DateTime(timezone=True), nullable=False),
    Column("last_reported_at", DateTime(timezone=True), nullable=False),
    Column("complaint_count", Integer, nullable=False, server_default=text("0")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("incident_reference", name="uq_incidents_reference"),
    CheckConstraint(
        "status IN ('open', 'monitoring', 'resolved', 'closed')",
        name="valid_status",
    ),
    CheckConstraint("complaint_count >= 0", name="complaint_count_nonneg"),
    CheckConstraint(
        "last_reported_at >= first_reported_at",
        name="reported_window_valid",
    ),
)

Index(
    "ix_incidents_cat_jurisdiction", incidents_table.c.category_code, incidents_table.c.jurisdiction
)
Index("ix_incidents_status", incidents_table.c.status)
Index("ix_incidents_locality", incidents_table.c.locality)

incident_complaints_table = Table(
    "incident_complaints",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "incident_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "incidents.incident_id",
            name="fk_inc_comp_incident_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_inc_comp_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("relationship_type", String(32), nullable=False),
    Column("similarity_score", Float, nullable=True),
    Column("similarity_signals", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("linking_reason", Text, nullable=False),
    Column("linked_by_actor", String(128), nullable=False),
    Column("linked_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("incident_id", "complaint_id", name="uq_incident_complaints_pair"),
    CheckConstraint(
        "relationship_type IN ('primary', 'duplicate', 'related')",
        name="valid_relationship_type",
    ),
    CheckConstraint(
        "similarity_score IS NULL OR (similarity_score >= 0.0 AND similarity_score <= 1.0)",
        name="valid_similarity_score",
    ),
)

Index("ix_incident_complaints_complaint_id", incident_complaints_table.c.complaint_id)

duplicate_candidates_table = Table(
    "duplicate_candidates",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_dup_cand_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column(
        "candidate_complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_dup_cand_candidate_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column(
        "candidate_incident_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "incidents.incident_id",
            name="fk_dup_cand_incident_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("outcome", String(32), nullable=False),
    Column("candidate_score", Float, nullable=False),
    Column("signals", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("explanation", Text, nullable=False),
    Column("detected_by_actor", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint(
        "complaint_id",
        "candidate_complaint_id",
        name="uq_duplicate_candidates_pair",
    ),
    CheckConstraint(
        "complaint_id <> candidate_complaint_id",
        name="distinct_complaints",
    ),
    CheckConstraint(
        "outcome IN ("
        "'likely_duplicate', 'related_incident', 'similar_but_distinct', 'insufficient_evidence'"
        ")",
        name="valid_outcome",
    ),
    CheckConstraint(
        "candidate_score >= 0.0 AND candidate_score <= 1.0",
        name="valid_candidate_score",
    ),
)

Index("ix_duplicate_candidates_complaint_id", duplicate_candidates_table.c.complaint_id)

# --- Phase 7: Predictive SLA Intelligence, Proactive Recommendations & Model Registry ---

predictive_model_runs_table = Table(
    "predictive_model_runs",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("model_version", String(64), nullable=False),
    Column("model_family", String(64), nullable=False),
    Column("feature_schema_version", String(64), nullable=False),
    Column("training_dataset_version", String(64), nullable=False),
    Column("dataset_origin", String(32), nullable=False),
    Column("is_experimental", Boolean, nullable=False, server_default=text("true")),
    Column("artifact_path", String(255), nullable=True),
    Column("artifact_checksum_sha256", String(64), nullable=False),
    Column("train_sample_count", Integer, nullable=False),
    Column("validation_sample_count", Integer, nullable=False),
    Column("test_sample_count", Integer, nullable=False),
    Column("metrics", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("training_config", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("is_active", Boolean, nullable=False, server_default=text("false")),
    Column("trained_by", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("model_version", name="uq_predictive_model_runs_version"),
    CheckConstraint("char_length(btrim(model_version)) > 0", name="version_nonempty"),
    CheckConstraint("char_length(btrim(model_family)) > 0", name="family_nonempty"),
    CheckConstraint(
        "dataset_origin IN ('synthetic', 'institutional', 'mixed')",
        name="valid_dataset_origin",
    ),
    CheckConstraint("train_sample_count >= 0", name="train_count_nonneg"),
    CheckConstraint("validation_sample_count >= 0", name="val_count_nonneg"),
    CheckConstraint("test_sample_count >= 0", name="test_count_nonneg"),
)

Index(
    "ix_predictive_model_runs_single_active",
    predictive_model_runs_table.c.is_active,
    unique=True,
    postgresql_where=text("is_active IS TRUE"),
)

complaint_sla_predictions_table = Table(
    "complaint_sla_predictions",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_comp_sla_pred_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("model_version", String(64), nullable=False),
    Column("feature_schema_version", String(64), nullable=False),
    Column("prediction_status", String(32), nullable=False),
    Column("is_experimental", Boolean, nullable=False, server_default=text("true")),
    Column("is_already_overdue", Boolean, nullable=False, server_default=text("false")),
    Column("predicted_resolution_days", Float, nullable=True),
    Column("sla_target_days", Float, nullable=True),
    Column("sla_breach_probability", Float, nullable=True),
    Column("resolution_within_sla_probability", Float, nullable=True),
    Column("estimated_delay_days", Float, nullable=True),
    Column("estimated_delay_range_min_days", Float, nullable=True),
    Column("estimated_delay_range_max_days", Float, nullable=True),
    Column("risk_level", String(32), nullable=False),
    Column("contributing_factors", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("feature_snapshot", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("insufficient_data_reason", Text, nullable=True),
    Column("requested_by_actor_id", String(128), nullable=False),
    Column("prediction_timestamp", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "prediction_status IN ('completed', 'insufficient_data', 'unavailable')",
        name="valid_prediction_status",
    ),
    CheckConstraint(
        "predicted_resolution_days IS NULL OR predicted_resolution_days >= 0.0",
        name="valid_pred_days",
    ),
    CheckConstraint("sla_target_days IS NULL OR sla_target_days > 0.0", name="valid_sla_target"),
    CheckConstraint(
        "sla_breach_probability IS NULL OR "
        "(sla_breach_probability >= 0.0 AND sla_breach_probability <= 1.0)",
        name="valid_breach_prob",
    ),
    CheckConstraint(
        "resolution_within_sla_probability IS NULL OR "
        "(resolution_within_sla_probability >= 0.0 AND resolution_within_sla_probability <= 1.0)",
        name="valid_within_sla_prob",
    ),
    CheckConstraint(
        "estimated_delay_days IS NULL OR estimated_delay_days >= 0.0",
        name="valid_delay_days",
    ),
    CheckConstraint(
        "risk_level IN ('low', 'moderate', 'high', 'critical', 'insufficient_evidence')",
        name="valid_risk_level",
    ),
)

Index(
    "ix_complaint_sla_predictions_comp_time",
    complaint_sla_predictions_table.c.complaint_id,
    desc(complaint_sla_predictions_table.c.prediction_timestamp),
)
Index("ix_complaint_sla_predictions_risk", complaint_sla_predictions_table.c.risk_level)

proactive_recommendations_table = Table(
    "proactive_recommendations",
    metadata,
    Column("recommendation_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("recommendation_type", String(48), nullable=False),
    Column("target_type", String(32), nullable=False),
    Column("target_id", String(128), nullable=False),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_proactive_rec_complaint_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("department_code", String(64), nullable=True),
    Column(
        "incident_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "incidents.incident_id",
            name="fk_proactive_rec_incident_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("risk_level", String(32), nullable=False),
    Column("title", String(240), nullable=False),
    Column("reason", Text, nullable=False),
    Column("supporting_evidence", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("requires_human_authorization", Boolean, nullable=False, server_default=text("true")),
    Column("status", String(32), nullable=False, server_default=text("'pending_review'")),
    Column("reviewed_by_actor_id", String(128), nullable=True),
    Column("review_notes", Text, nullable=True),
    Column("reviewed_at", DateTime(timezone=True), nullable=True),
    Column("source_component", String(128), nullable=False),
    Column("model_version", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "recommendation_type IN ("
        "'priority_review', 'supervisor_notification', 'department_workload_review', "
        "'incident_investigation', 'human_follow_up', 'sla_risk_monitoring'"
        ")",
        name="valid_rec_type",
    ),
    CheckConstraint(
        "target_type IN ('complaint', 'department', 'incident', 'locality')",
        name="valid_target_type",
    ),
    CheckConstraint(
        "risk_level IN ('low', 'moderate', 'high', 'critical', 'insufficient_evidence')",
        name="valid_rec_risk_level",
    ),
    CheckConstraint("char_length(btrim(reason)) > 0", name="reason_nonempty"),
    CheckConstraint("requires_human_authorization IS TRUE", name="human_auth_required"),
    CheckConstraint(
        "status IN ('pending_review', 'approved', 'rejected', 'dismissed')",
        name="valid_rec_status",
    ),
)

Index(
    "ix_proactive_recommendations_status_risk",
    proactive_recommendations_table.c.status,
    proactive_recommendations_table.c.risk_level,
)
Index(
    "ix_proactive_recommendations_target",
    proactive_recommendations_table.c.target_type,
    proactive_recommendations_table.c.target_id,
)
Index(
    "ix_proactive_recommendations_complaint_id",
    proactive_recommendations_table.c.complaint_id,
)

# --- Phase 8: Communications, Webhook Idempotency, Notifications & Preferences ---

complaint_communications_table = Table(
    "complaint_communications",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_comp_comm_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("entry_type", String(48), nullable=False),
    Column("visibility", String(32), nullable=False),
    Column("author_actor_type", String(32), nullable=False),
    Column("author_actor_id", String(128), nullable=False),
    Column("body", Text, nullable=False),
    Column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "entry_type IN ("
        "'internal_note', 'clarification_request', 'clarification_response', "
        "'resolution_proposal', 'resolution_dispute', 'escalation_note'"
        ")",
        name="valid_entry_type",
    ),
    CheckConstraint(
        "visibility IN ('staff_only', 'citizen_visible')",
        name="valid_visibility",
    ),
    CheckConstraint(
        "entry_type NOT IN ('internal_note', 'escalation_note') OR visibility = 'staff_only'",
        name="internal_notes_staff_only",
    ),
    CheckConstraint(
        "author_actor_type IN ('user', 'system', 'ai_system')",
        name="valid_actor_type",
    ),
    CheckConstraint("char_length(btrim(author_actor_id)) > 0", name="actor_id_nonempty"),
    CheckConstraint("char_length(btrim(body)) > 0", name="body_nonempty"),
)

Index(
    "ix_complaint_communications_comp_time",
    complaint_communications_table.c.complaint_id,
    complaint_communications_table.c.created_at,
)

webhook_events_table = Table(
    "webhook_events",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("channel", String(32), nullable=False),
    Column("external_message_id", String(160), nullable=False),
    Column("event_kind", String(32), nullable=False),
    Column("channel_user_key_masked", String(128), nullable=False),
    Column("payload_hash", String(64), nullable=False),
    Column("processing_status", String(32), nullable=False),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_webhook_events_complaint_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("error_code", String(64), nullable=True),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("processed_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint(
        "channel",
        "external_message_id",
        "event_kind",
        name="uq_webhook_events_dedupe",
    ),
    CheckConstraint(
        "channel IN ('telegram', 'whatsapp', 'web', 'api', 'voice')",
        name="valid_channel",
    ),
    CheckConstraint(
        "event_kind IN ('inbound_message', 'delivery_status', 'webhook_callback')",
        name="valid_event_kind",
    ),
    CheckConstraint(
        "processing_status IN ('received', 'processed', 'failed', 'duplicate')",
        name="valid_processing_status",
    ),
    CheckConstraint("char_length(btrim(external_message_id)) > 0", name="ext_msg_id_nonempty"),
)

Index(
    "ix_webhook_events_status_received",
    webhook_events_table.c.processing_status,
    webhook_events_table.c.received_at,
)

notifications_table = Table(
    "notifications",
    metadata,
    Column("notification_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_notifications_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=True,
    ),
    Column("recipient_channel", String(32), nullable=False),
    Column("recipient_user_ref", String(128), nullable=False),
    Column("event_type", String(48), nullable=False),
    Column("template_key", String(64), nullable=False),
    Column("language", String(8), nullable=False),
    Column("subject", String(240), nullable=False),
    Column("body", Text, nullable=False),
    Column("is_sensitive_redacted", Boolean, nullable=False, server_default=text("false")),
    Column("delivery_status", String(32), nullable=False, server_default=text("'pending'")),
    Column("attempt_count", Integer, nullable=False, server_default=text("0")),
    Column("max_attempts", Integer, nullable=False, server_default=text("3")),
    Column("idempotency_key", String(160), nullable=True),
    Column("provider_message_id", String(160), nullable=True),
    Column("last_error_code", String(64), nullable=True),
    Column("last_error_detail", Text, nullable=True),
    Column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("read_at", DateTime(timezone=True), nullable=True),
    Column("sent_at", DateTime(timezone=True), nullable=True),
    Column("next_retry_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "recipient_channel IN ('in_app', 'telegram', 'whatsapp', 'email', 'sms')",
        name="valid_recipient_channel",
    ),
    CheckConstraint(
        "event_type IN ("
        "'complaint_registered', 'complaint_assigned', 'status_changed', "
        "'clarification_requested', 'clarification_received', 'sla_warning', "
        "'escalation', 'resolution_proposed', 'resolution_confirmed', "
        "'resolution_disputed', 'complaint_reopened'"
        ")",
        name="valid_event_type",
    ),
    CheckConstraint("language IN ('en', 'hi', 'mr')", name="valid_language"),
    CheckConstraint(
        "delivery_status IN ('pending', 'sent', 'delivered', 'failed', 'skipped', 'read')",
        name="valid_delivery_status",
    ),
    CheckConstraint("attempt_count >= 0", name="attempt_nonneg"),
    CheckConstraint("max_attempts >= 1", name="max_attempts_pos"),
    CheckConstraint("char_length(btrim(body)) > 0", name="body_nonempty"),
)

Index(
    "ix_notifications_recipient_created",
    notifications_table.c.recipient_channel,
    notifications_table.c.recipient_user_ref,
    desc(notifications_table.c.created_at),
)
Index(
    "ix_notifications_provider_msg_id",
    notifications_table.c.provider_message_id,
)
Index(
    "ix_notifications_idempotency_unique",
    notifications_table.c.recipient_channel,
    notifications_table.c.recipient_user_ref,
    notifications_table.c.idempotency_key,
    unique=True,
    postgresql_where=text("idempotency_key IS NOT NULL"),
)
Index(
    "ix_notifications_retry_due",
    notifications_table.c.delivery_status,
    notifications_table.c.next_retry_at,
)

notification_preferences_table = Table(
    "notification_preferences",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("channel", String(32), nullable=False),
    Column("user_ref", String(128), nullable=False),
    Column("preferred_language", String(8), nullable=False, server_default=text("'en'")),
    Column("in_app_enabled", Boolean, nullable=False, server_default=text("true")),
    Column("telegram_enabled", Boolean, nullable=False, server_default=text("true")),
    Column("whatsapp_enabled", Boolean, nullable=False, server_default=text("true")),
    Column("email_enabled", Boolean, nullable=False, server_default=text("false")),
    Column("sms_enabled", Boolean, nullable=False, server_default=text("false")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("channel", "user_ref", name="uq_notification_prefs_channel_user"),
    CheckConstraint(
        "channel IN ('telegram', 'whatsapp', 'web', 'api', 'voice')",
        name="valid_channel",
    ),
    CheckConstraint("preferred_language IN ('en', 'hi', 'mr')", name="valid_language"),
    CheckConstraint("char_length(btrim(user_ref)) > 0", name="user_ref_nonempty"),
)

# --- Phase 9: Citizen Ownership Verification Challenges & Durable Worker Heartbeats ---

citizen_verification_challenges_table = Table(
    "citizen_verification_challenges",
    metadata,
    Column("challenge_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_citizen_challenges_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("originating_channel", String(32), nullable=False),
    Column("channel_user_ref", String(128), nullable=False),
    Column("code_hash", String(128), nullable=False),
    Column("attempt_count", Integer, nullable=False, server_default=text("0")),
    Column("max_attempts", Integer, nullable=False, server_default=text("5")),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("consumed_at", DateTime(timezone=True), nullable=True),
    Column("invalidated_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "originating_channel IN ('telegram', 'whatsapp', 'web', 'api', 'voice')",
        name="valid_channel",
    ),
    CheckConstraint("char_length(btrim(channel_user_ref)) > 0", name="user_ref_nonempty"),
    CheckConstraint("char_length(btrim(code_hash)) >= 32", name="code_hash_len"),
    CheckConstraint("attempt_count >= 0", name="attempt_nonneg"),
    CheckConstraint("max_attempts >= 1", name="max_attempts_pos"),
)

Index(
    "ix_citizen_challenges_lookup",
    citizen_verification_challenges_table.c.complaint_id,
    citizen_verification_challenges_table.c.originating_channel,
    citizen_verification_challenges_table.c.channel_user_ref,
    desc(citizen_verification_challenges_table.c.created_at),
)

worker_heartbeats_table = Table(
    "worker_heartbeats",
    metadata,
    Column("worker_name", String(64), primary_key=True),
    Column("status", String(32), nullable=False),
    Column("last_heartbeat", DateTime(timezone=True), nullable=False),
    Column("iterations", Integer, nullable=False, server_default=text("0")),
    Column("notifications_retried", Integer, nullable=False, server_default=text("0")),
    Column("recommendations_refreshed", Integer, nullable=False, server_default=text("0")),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("char_length(btrim(worker_name)) > 0", name="worker_name_nonempty"),
    CheckConstraint("iterations >= 0", name="iterations_nonneg"),
)

# --- Phase 10: AI Operations & Neural Network Observatory Execution Traces ---

ai_execution_traces_table = Table(
    "ai_execution_traces",
    metadata,
    Column("event_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("execution_id", String(64), nullable=False),
    Column("correlation_id", String(64), nullable=True),
    Column("complaint_id", String(16), nullable=True),
    Column("span_id", String(64), nullable=True),
    Column("parent_span_id", String(64), nullable=True),
    Column("component_id", String(64), nullable=False),
    Column("component_type", String(32), nullable=False),
    Column("event_type", String(64), nullable=False),
    Column("status", String(24), nullable=False),
    Column("provider_name", String(64), nullable=True),
    Column("model_name", String(128), nullable=True),
    Column("latency_ms", Float, nullable=True),
    Column("prompt_tokens", Integer, nullable=True),
    Column("completion_tokens", Integer, nullable=True),
    Column("total_tokens", Integer, nullable=True),
    Column("input_summary", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("output_summary", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("error_code", String(64), nullable=True),
    Column("error_detail", String(255), nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("char_length(btrim(execution_id)) > 0", name="exec_id_nonempty"),
    CheckConstraint("char_length(btrim(component_id)) > 0", name="comp_id_nonempty"),
    CheckConstraint(
        "status IN ('running', 'completed', 'failed', 'skipped', 'awaiting_human')",
        name="valid_exec_status",
    ),
)

Index(
    "ix_ai_exec_traces_execution_id",
    ai_execution_traces_table.c.execution_id,
    ai_execution_traces_table.c.started_at,
)
Index(
    "ix_ai_exec_traces_complaint_id",
    ai_execution_traces_table.c.complaint_id,
    desc(ai_execution_traces_table.c.created_at),
)
Index(
    "ix_ai_exec_traces_created_at",
    desc(ai_execution_traces_table.c.created_at),
)

# --- Phase 11: Outbound Department Webhook Deliveries ---

department_webhook_deliveries_table = Table(
    "department_webhook_deliveries",
    metadata,
    Column("delivery_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("complaint_id", String(16), nullable=False),
    Column("department_code", String(64), nullable=False),
    Column("event_type", String(64), nullable=False),
    Column("endpoint_url", String(255), nullable=False),
    Column("delivery_status", String(24), nullable=False),
    Column("attempt_count", Integer, nullable=False, server_default=text("0")),
    Column("max_attempts", Integer, nullable=False, server_default=text("3")),
    Column("next_retry_at", DateTime(timezone=True), nullable=True),
    Column("http_status", Integer, nullable=True),
    Column("error_code", String(64), nullable=True),
    Column("idempotency_key", String(160), nullable=False),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("delivered_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("idempotency_key", name="uq_dept_wh_deliveries_idempotency"),
    CheckConstraint("attempt_count >= 0", name="dept_wh_attempt_nonneg"),
    CheckConstraint("max_attempts >= 1", name="dept_wh_max_attempts_pos"),
    CheckConstraint(
        "delivery_status IN ('pending', 'delivered', 'failed', 'retry_scheduled')",
        name="dept_wh_valid_status",
    ),
)

Index(
    "ix_dept_wh_deliveries_complaint",
    department_webhook_deliveries_table.c.complaint_id,
    desc(department_webhook_deliveries_table.c.created_at),
)
Index(
    "ix_dept_wh_deliveries_retry",
    department_webhook_deliveries_table.c.delivery_status,
    department_webhook_deliveries_table.c.next_retry_at,
)

# --- Phase 12: Officer Directory & Complaint Assignment History ---

department_officers_table = Table(
    "department_officers",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("officer_id", String(128), nullable=False),
    Column("display_name", String(160), nullable=False),
    Column(
        "department_code",
        String(64),
        ForeignKey(
            "departments.department_code",
            name="fk_dept_officers_department_code",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column("jurisdiction", String(128), nullable=True),
    Column("taluka", String(128), nullable=True),
    Column(
        "category_specializations",
        JSONB,
        nullable=False,
        server_default=text("'[]'::jsonb"),
    ),
    Column("is_supervisor", Boolean, nullable=False, server_default=text("false")),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("is_available", Boolean, nullable=False, server_default=text("true")),
    Column("max_active_workload", Integer, nullable=False, server_default=text("10")),
    Column("source_version", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("officer_id", name="uq_department_officers_officer_id"),
    CheckConstraint("char_length(btrim(officer_id)) >= 2", name="officer_id_min_length"),
    CheckConstraint("char_length(btrim(display_name)) > 0", name="display_name_nonempty"),
    CheckConstraint(
        "max_active_workload >= 1 AND max_active_workload <= 500",
        name="valid_max_workload",
    ),
    CheckConstraint("char_length(btrim(source_version)) > 0", name="officer_source_version"),
)

Index(
    "ix_dept_officers_dept_active",
    department_officers_table.c.department_code,
    department_officers_table.c.is_active,
    department_officers_table.c.is_available,
)

complaint_assignments_table = Table(
    "complaint_assignments",
    metadata,
    Column("assignment_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_complaint_assignments_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("previous_department_code", String(64), nullable=True),
    Column("new_department_code", String(64), nullable=True),
    Column("previous_officer_id", String(128), nullable=True),
    Column("new_officer_id", String(128), nullable=True),
    Column("assignment_source", String(40), nullable=False),
    Column("routing_status", String(32), nullable=False),
    Column("reason", Text, nullable=False),
    Column("internal_remark", Text, nullable=True),
    Column("actor_type", String(32), nullable=False),
    Column("actor_id", String(128), nullable=False),
    Column("policy_decision_id", PGUUID(as_uuid=True), nullable=True),
    Column("idempotency_key", String(160), nullable=True),
    Column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "assignment_source IN ("
        "'automatic_policy', 'automatic_reclassification', 'manual_supervisor', "
        "'manual_officer', 'unassigned_fallback', 'officer_unassigned'"
        ")",
        name="valid_assignment_source",
    ),
    CheckConstraint(
        "routing_status IN ('pending_routing', 'awaiting_officer', 'assigned')",
        name="valid_assignment_routing_status",
    ),
    CheckConstraint("actor_type IN ('user', 'system', 'ai_system')", name="assign_actor_type"),
    CheckConstraint("char_length(btrim(reason)) > 0", name="assign_reason_nonempty"),
)

Index(
    "ix_complaint_assignments_complaint_created",
    complaint_assignments_table.c.complaint_id,
    desc(complaint_assignments_table.c.created_at),
)
Index(
    "ix_complaint_assignments_new_officer",
    complaint_assignments_table.c.new_officer_id,
    desc(complaint_assignments_table.c.created_at),
)
Index(
    "ix_complaint_assignments_idempotency",
    complaint_assignments_table.c.idempotency_key,
    unique=True,
    postgresql_where=text("idempotency_key IS NOT NULL"),
)

work_orders_table = Table(
    "work_orders",
    metadata,
    Column("work_order_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("work_order_ref", String(32), nullable=False),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_work_orders_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column(
        "incident_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "incidents.incident_id",
            name="fk_work_order_incident",
        ),
    ),
    Column("due_at", DateTime(timezone=True)),
    Column("mandatory", Boolean, nullable=False, server_default=text("false")),
    Column("requires_evidence", Boolean, nullable=False, server_default=text("false")),
    Column("transfer_frozen", Boolean, nullable=False, server_default=text("false")),
    Column("department_code", String(64), nullable=False),
    Column("assigned_officer_id", String(128), nullable=True),
    Column("title", String(255), nullable=False),
    Column("instructions", Text, nullable=False),
    Column("status", String(32), nullable=False, server_default=text("'dispatched'")),
    Column("priority", String(16), nullable=False, server_default=text("'normal'")),
    Column("created_by", String(128), nullable=False),
    Column("is_mock_dispatch", Boolean, nullable=False, server_default=text("true")),
    Column("request_digest", String(64), nullable=True),
    Column("idempotency_key", String(160), nullable=True),
    Column("dispatched_at", DateTime(timezone=True), nullable=True),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("work_order_ref", name="uq_work_orders_ref"),
    CheckConstraint(
        "status IN ('created', 'dispatched', 'in_progress', 'completed', 'cancelled')",
        name="valid_work_order_status",
    ),
    CheckConstraint(
        "priority IN ('low', 'normal', 'high', 'urgent')",
        name="valid_work_order_priority",
    ),
    CheckConstraint("char_length(btrim(title)) > 0", name="wo_title_nonempty"),
    CheckConstraint("char_length(btrim(instructions)) > 0", name="wo_instructions_nonempty"),
)

Index(
    "ix_work_orders_complaint_created",
    work_orders_table.c.complaint_id,
    desc(work_orders_table.c.created_at),
)
Index(
    "ix_work_orders_dept_status",
    work_orders_table.c.department_code,
    work_orders_table.c.status,
    desc(work_orders_table.c.created_at),
)
Index(
    "ix_work_orders_idempotency",
    work_orders_table.c.idempotency_key,
    unique=True,
    postgresql_where=text("idempotency_key IS NOT NULL"),
)

# --- Administrative Hierarchy & Service Offices (Phase 1 New Features) ---

administrative_units_table = Table(
    "administrative_units",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("unit_code", String(64), nullable=False),
    Column("name", String(160), nullable=False),
    Column("unit_type", String(32), nullable=False),
    Column(
        "parent_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "administrative_units.id",
            name="fk_admin_units_parent_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    ),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("is_synthetic", Boolean, nullable=False, server_default=text("false")),
    Column("source_version", String(64), nullable=False),
    Column("metadata", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("unit_code", name="uq_administrative_units_unit_code"),
    CheckConstraint("char_length(btrim(unit_code)) >= 2", name="unit_code_min_length"),
    CheckConstraint("char_length(btrim(name)) > 0", name="name_nonempty"),
    CheckConstraint(
        "unit_type IN ("
        "'district', 'taluka', 'gram_panchayat', 'village', "
        "'urban_local_body', 'municipal_zone', 'ward'"
        ")",
        name="valid_unit_type",
    ),
    CheckConstraint("parent_id IS NULL OR parent_id <> id", name="no_self_parent"),
    CheckConstraint(
        "unit_type <> 'district' OR parent_id IS NULL",
        name="district_is_root",
    ),
    CheckConstraint("char_length(btrim(source_version)) > 0", name="source_version_nonempty"),
)

Index("ix_administrative_units_parent_id", administrative_units_table.c.parent_id)
Index(
    "ix_administrative_units_type_active",
    administrative_units_table.c.unit_type,
    administrative_units_table.c.is_active,
)

offices_table = Table(
    "offices",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("office_code", String(64), nullable=False),
    Column("office_name", String(180), nullable=False),
    Column("office_type", String(48), nullable=False),
    Column(
        "administrative_unit_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "administrative_units.id",
            name="fk_offices_admin_unit_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column(
        "department_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "departments.id",
            name="fk_offices_department_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    ),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("is_synthetic", Boolean, nullable=False, server_default=text("false")),
    Column("source_version", String(64), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("office_code", name="uq_offices_office_code"),
    CheckConstraint("char_length(btrim(office_code)) >= 2", name="office_code_min_length"),
    CheckConstraint("char_length(btrim(office_name)) > 0", name="office_name_nonempty"),
    CheckConstraint(
        "office_type IN ("
        "'collectorate', 'zilla_parishad', 'bdo_office', 'gram_panchayat_office', "
        "'ulb_hq', 'municipal_zone_office', 'municipal_dept_office', "
        "'district_dept_office', 'system_office'"
        ")",
        name="valid_office_type",
    ),
    CheckConstraint("char_length(btrim(source_version)) > 0", name="source_version_nonempty"),
)

Index("ix_offices_admin_unit", offices_table.c.administrative_unit_id)
Index("ix_offices_department_id", offices_table.c.department_id)
Index(
    "ix_offices_type_active",
    offices_table.c.office_type,
    offices_table.c.is_active,
)

user_assignments_table = Table(
    "user_assignments",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("user_actor_id", String(128), nullable=False),
    Column("canonical_role", String(32), nullable=False),
    Column("designation", String(120), nullable=True),
    Column(
        "office_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "offices.id",
            name="fk_user_assignments_office_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column(
        "jurisdiction_unit_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "administrative_units.id",
            name="fk_user_assignments_jurisdiction_unit_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    ),
    Column("is_primary", Boolean, nullable=False, server_default=text("false")),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("effective_from", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("effective_to", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("char_length(btrim(user_actor_id)) > 0", name="actor_id_nonempty"),
    CheckConstraint(
        "canonical_role IN ('local_officer', 'local_supervisor', 'authority_head', 'collector')",
        name="valid_assignable_role",
    ),
    CheckConstraint(
        "effective_to IS NULL OR effective_to >= effective_from",
        name="effective_window_valid",
    ),
)

Index(
    "ix_user_assignments_single_primary",
    user_assignments_table.c.user_actor_id,
    unique=True,
    postgresql_where=text("is_active IS TRUE AND is_primary IS TRUE"),
)
Index(
    "ix_user_assignments_active_pair",
    user_assignments_table.c.user_actor_id,
    user_assignments_table.c.office_id,
    user_assignments_table.c.canonical_role,
    unique=True,
    postgresql_where=text("is_active IS TRUE"),
)
Index(
    "ix_user_assignments_office_active",
    user_assignments_table.c.office_id,
    user_assignments_table.c.is_active,
)
Index(
    "ix_user_assignments_unit_active",
    user_assignments_table.c.jurisdiction_unit_id,
    user_assignments_table.c.is_active,
)

complaint_feedback_table = Table(
    "complaint_feedback",
    metadata,
    Column("feedback_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_complaint_feedback_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("citizen_user_ref", String(128), nullable=False),
    Column("rating", Integer, nullable=False),
    Column("comment", Text, nullable=True),
    Column("reason_tags", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("low_rating_signal", Boolean, nullable=False, server_default=text("false")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("complaint_id", name="uq_complaint_feedback_complaint_id"),
    CheckConstraint("rating >= 1 AND rating <= 5", name="rating"),
)

realtime_events_table = Table(
    "realtime_events",
    metadata,
    Column("seq", BigInteger, primary_key=True, autoincrement=True),
    Column("event_id", String(64), nullable=False),
    Column("event_type", String(64), nullable=False),
    Column("complaint_id", String(16), nullable=True),
    Column("department_code", String(64), nullable=True),
    Column("originating_channel", String(32), nullable=True),
    Column("incident_id", String(64), nullable=True),
    Column("target_roles", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("target_actor_ids", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("payload", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("event_id", name="uq_realtime_events_event_id"),
)

Index("ix_realtime_events_created_at", realtime_events_table.c.created_at)

# Citizens sign in through Firebase. Rows with a phone, email or google_sub are from before that.
citizen_accounts_table = Table(
    "citizen_accounts",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("phone", String(16), nullable=True),
    Column("email", String(254), nullable=True),
    Column("password_hash", String(255), nullable=True),
    Column("google_sub", String(255), nullable=True),
    Column("firebase_uid", String(128), nullable=True),
    # Given at sign-up and not verified. Written like the channel_user_key of a phone call.
    Column("contact_phone", String(16), nullable=True),
    Column(
        "home_unit_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "administrative_units.id",
            name="fk_citizen_accounts_home_unit_id",
            ondelete="SET NULL",
        ),
        nullable=True,
    ),
    Column("failed_logins", Integer, nullable=False, server_default=text("0")),
    Column("locked_until", DateTime(timezone=True), nullable=True),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("phone", name="uq_citizen_accounts_phone"),
    UniqueConstraint("email", name="uq_citizen_accounts_email"),
    UniqueConstraint("google_sub", name="uq_citizen_accounts_google_sub"),
    UniqueConstraint("firebase_uid", name="uq_citizen_accounts_firebase_uid"),
    CheckConstraint("email = lower(email)", name="lowercase_email"),
    CheckConstraint(
        "(phone IS NOT NULL OR email IS NOT NULL) = (password_hash IS NOT NULL)",
        name="login_with_password",
    ),
    CheckConstraint(
        "phone IS NOT NULL OR email IS NOT NULL OR google_sub IS NOT NULL "
        "OR firebase_uid IS NOT NULL",
        name="has_sign_in_method",
    ),
    CheckConstraint("phone ~ '^\\+91[6-9][0-9]{9}$'", name="valid_phone"),
    CheckConstraint("contact_phone ~ '^91[6-9][0-9]{9}$'", name="valid_contact_phone"),
)

# People who sign in as staff. What they may see comes from their row in user_assignments, where
# user_actor_id is the username. Firebase keeps the passwords.
staff_accounts_table = Table(
    "staff_accounts",
    metadata,
    Column("username", String(32), primary_key=True),
    Column("display_name", String(120), nullable=False),
    Column("canonical_role", String(32), nullable=False),
    Column("must_change_password", Boolean, nullable=False, server_default=text("true")),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    Column("created_by", String(128), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("username ~ '^[a-z][a-z0-9._]{2,31}$'", name="valid_username"),
    CheckConstraint("char_length(btrim(display_name)) > 0", name="display_name_nonempty"),
    CheckConstraint(
        "canonical_role IN ('local_officer', 'local_supervisor', 'authority_head', 'collector')",
        name="valid_staff_role",
    ),
)

complaint_votes_table = Table(
    "complaint_votes",
    metadata,
    Column(
        "complaint_id",
        PGUUID(as_uuid=True),
        ForeignKey("complaints.id", name="fk_complaint_votes_complaint_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "citizen_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "citizen_accounts.id", name="fk_complaint_votes_citizen_id", ondelete="CASCADE"
        ),
        primary_key=True,
    ),
    Column("value", SmallInteger, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("value IN (-1, 1)", name="valid_value"),
)

# shortcut: photos live in PostgreSQL, move them to object storage when the table passes a few GB.
complaint_photos_table = Table(
    "complaint_photos",
    metadata,
    Column(
        "complaint_id",
        PGUUID(as_uuid=True),
        ForeignKey("complaints.id", name="fk_complaint_photos_complaint_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("image", LargeBinary, nullable=False),
    Column("latitude", Float, nullable=False),
    Column("longitude", Float, nullable=False),
    Column("accuracy_m", Float, nullable=False),
    Column("captured_at", DateTime(timezone=True), nullable=False),
    Column("received_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("hidden_at", DateTime(timezone=True), nullable=True),
    Column("hidden_by", String(128), nullable=True),
    CheckConstraint("latitude BETWEEN -90 AND 90", name="valid_latitude"),
    CheckConstraint("longitude BETWEEN -180 AND 180", name="valid_longitude"),
    CheckConstraint("accuracy_m >= 0", name="valid_accuracy"),
)

complaint_completion_photos_table = Table(
    "complaint_completion_photos",
    metadata,
    Column(
        "complaint_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "complaints.id",
            name="fk_complaint_completion_photos_complaint_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column("image", LargeBinary, nullable=False),
    Column("review_id", PGUUID(as_uuid=True), nullable=True),
    Column("published_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("hidden_at", DateTime(timezone=True), nullable=True),
    Column("hidden_by", String(128), nullable=True),
    CheckConstraint("octet_length(image) BETWEEN 1 AND 5242880", name="image_size"),
)

complaint_photo_flags_table = Table(
    "complaint_photo_flags",
    metadata,
    Column(
        "complaint_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "complaints.id", name="fk_complaint_photo_flags_complaint_id", ondelete="CASCADE"
        ),
        primary_key=True,
    ),
    Column(
        "citizen_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "citizen_accounts.id",
            name="fk_complaint_photo_flags_citizen_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

complaint_fix_checks_table = Table(
    "complaint_fix_checks",
    metadata,
    Column(
        "complaint_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "complaints.id",
            name="fk_complaint_fix_checks_complaint_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column(
        "citizen_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "citizen_accounts.id",
            name="fk_complaint_fix_checks_citizen_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column("is_fixed", Boolean, nullable=False),
    # An answer counts only for the fix that was proposed before it.
    Column("answered_at", DateTime(timezone=True), nullable=False),
)

complaint_execution_evidence_table = Table(
    "complaint_execution_evidence",
    metadata,
    Column(
        "complaint_id",
        String(16),
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("evidence_id", PGUUID(as_uuid=True), primary_key=True),
    Column("filename", String(160), nullable=False),
    Column("media_type", String(32), nullable=False),
    Column("uploaded_by", String(128), nullable=False),
    Column("uploaded_at", DateTime(timezone=True), nullable=False),
    Column("role", String(32), nullable=False, server_default="general"),
    Column("verification", JSONB),
    Column("content", LargeBinary, nullable=False),
    CheckConstraint("octet_length(content) BETWEEN 1 AND 5242880", name="content_size"),
    CheckConstraint(
        "media_type IN ('image/jpeg', 'image/png', 'application/pdf')",
        name="media_type",
    ),
)

complaint_resolution_reviews_table = Table(
    "complaint_resolution_reviews",
    metadata,
    Column("sequence", BigInteger, Identity(), primary_key=True),
    Column(
        "complaint_id",
        String(16),
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("review_id", PGUUID(as_uuid=True), nullable=False),
    Column("submitted_by", String(128), nullable=False),
    Column("resolution_summary", Text, nullable=False),
    Column("evidence_ids", ARRAY(PGUUID(as_uuid=True)), nullable=False),
    Column("submitted_at", DateTime(timezone=True), nullable=False),
    Column("complaint_updated_at", DateTime(timezone=True), nullable=False),
    Column("policy_version", String(64)),
    Column("assessment", JSONB),
    Column("decision", String(24)),
    Column("reviewed_by", String(128)),
    Column("remarks", Text),
    Column("reviewed_at", DateTime(timezone=True)),
    UniqueConstraint("complaint_id", "review_id"),
    CheckConstraint("cardinality(evidence_ids) > 0", name="evidence_present"),
    CheckConstraint(
        "(decision IS NULL AND reviewed_by IS NULL AND remarks IS NULL AND reviewed_at IS NULL) OR "
        "(decision IS NOT NULL AND decision IN ('approved', 'changes_requested') "
        "AND reviewed_by IS NOT NULL AND reviewed_by <> submitted_by "
        "AND remarks IS NOT NULL AND reviewed_at IS NOT NULL)",
        name="review_decision",
    ),
)
Index(
    "ix_complaint_resolution_reviews_latest",
    complaint_resolution_reviews_table.c.complaint_id,
    complaint_resolution_reviews_table.c.sequence,
)
Index(
    "uq_complaint_resolution_reviews_pending",
    complaint_resolution_reviews_table.c.complaint_id,
    unique=True,
    postgresql_where=complaint_resolution_reviews_table.c.decision.is_(None),
)


complaint_runtime_policies_table = Table(
    "complaint_runtime_policies",
    metadata,
    Column(
        "complaint_id",
        String(16),
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("policy_version", String(64), ForeignKey("policy_versions.version"), primary_key=True),
    Column("effective", JSONB, nullable=False),
    Column("answers", JSONB, nullable=False),
    Column("applied_at", DateTime(timezone=True), nullable=False),
)


work_order_dependencies_table = Table(
    "work_order_dependencies",
    metadata,
    Column(
        "task_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "work_orders.work_order_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    ),
    Column(
        "prerequisite_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "work_orders.work_order_id",
        ),
        primary_key=True,
    ),
    CheckConstraint("task_id <> prerequisite_id", name="distinct_tasks"),
)

work_order_events_table = Table(
    "work_order_events",
    metadata,
    Column("id", BigInteger, Identity(), primary_key=True),
    Column(
        "task_id",
        PGUUID(as_uuid=True),
        ForeignKey(
            "work_orders.work_order_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    ),
    Column("action", String(32), nullable=False),
    Column("actor_id", String(128), nullable=False),
    Column("reason", Text, nullable=False),
    Column("previous_department", String(64)),
    Column("new_department", String(64)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)
Index("ix_work_order_event_task", work_order_events_table.c.task_id, work_order_events_table.c.id)


complaint_escalations_table = Table(
    "complaint_escalations",
    metadata,
    Column("sequence", BigInteger, Identity(), primary_key=True),
    Column(
        "complaint_id",
        String(16),
        ForeignKey("complaints.complaint_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("trigger_key", String(160), nullable=False),
    Column("trigger_reason", String(32), nullable=False),
    Column("level", Integer, nullable=False),
    Column("previous_owner", String(128)),
    Column("owner_id", String(128)),
    Column("original_due_at", DateTime(timezone=True), nullable=False),
    Column("previous_due_at", DateTime(timezone=True), nullable=False),
    Column("due_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("notification_state", String(16), nullable=False, server_default="pending"),
    UniqueConstraint("complaint_id", "trigger_key"),
    CheckConstraint("level BETWEEN 1 AND 3", name="valid_level"),
)
Index(
    "ix_complaint_escalation_history",
    complaint_escalations_table.c.complaint_id,
    complaint_escalations_table.c.sequence,
)


verified_whatsapp_drafts_table = Table(
    "verified_whatsapp_drafts",
    metadata,
    Column("draft_key", String(128), primary_key=True),
    Column("channel_user_ref", String(128), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("redeemed_at", DateTime(timezone=True)),
    Column("grant_hash", String(64), unique=True),
    Column("grant_expires_at", DateTime(timezone=True)),
    Column("description", Text, nullable=False),
    Column("attachments", JSONB, nullable=False, server_default=text("'{}'")),
    Column("complaint_id", String(16), ForeignKey("complaints.complaint_id")),
)


incident_community_interactions_table = Table(
    "incident_community_interactions",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True),
    Column(
        "incident_id",
        PGUUID(as_uuid=True),
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
    ),
    Column("participant", String(64), nullable=False),
    Column("kind", String(20), nullable=False),
    Column("operation_key", String(64), nullable=False),
    Column("content", Text),
    Column("state", String(16), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    # Private: where to send notices. Exists only while the citizen follows the incident.
    Column("recipient_ref", String(128)),
    Column("notified_status", String(32)),
    # Metadata-free JPEG, deleted as soon as a moderator rejects it.
    Column("photo", LargeBinary),
    UniqueConstraint("incident_id", "participant", "kind", "operation_key"),
    CheckConstraint(
        "kind IN ('vote', 'confirm', 'comment', 'flag', 'follow', 'photo')", name="valid_kind"
    ),
    CheckConstraint("state IN ('active','pending','removed')", name="valid_state"),
    CheckConstraint(
        "recipient_ref IS NULL OR (kind = 'follow' AND state = 'active')",
        name="recipient_only_while_following",
    ),
    CheckConstraint(
        "(photo IS NOT NULL) = (kind = 'photo' AND state <> 'removed')",
        name="photo_only_until_removed",
    ),
)
Index(
    "ix_community_incident",
    incident_community_interactions_table.c.incident_id,
    incident_community_interactions_table.c.kind,
)

# --- Agent runtime: durable post-submission jobs and staged re-embedding ---

agent_jobs_table = Table(
    "agent_jobs",
    metadata,
    Column("job_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("job_type", String(64), nullable=False),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id", name="fk_agent_jobs_complaint_id", ondelete="CASCADE"
        ),
        nullable=False,
    ),
    Column("idempotency_key", String(160), nullable=False),
    Column("status", String(16), nullable=False, server_default=text("'pending'")),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("max_attempts", Integer, nullable=False, server_default=text("5")),
    Column("run_after", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("lease_token", PGUUID(as_uuid=True), nullable=True),
    Column("lease_expires_at", DateTime(timezone=True), nullable=True),
    Column("checkpoint", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("correlation_id", String(64), nullable=True),
    Column("last_error_code", String(64), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("completed_at", DateTime(timezone=True), nullable=True),
    UniqueConstraint("idempotency_key", name="uq_agent_jobs_idempotency_key"),
    CheckConstraint(
        "status IN ('pending', 'running', 'succeeded', 'failed')", name="valid_agent_job_status"
    ),
    CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="valid_agent_job_attempts"),
)

Index("ix_agent_jobs_due", agent_jobs_table.c.status, agent_jobs_table.c.run_after)
Index("ix_agent_jobs_complaint", agent_jobs_table.c.complaint_id)

embedding_staging_table = Table(
    "embedding_staging",
    metadata,
    Column("id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column("target_kind", String(16), nullable=False),
    Column("target_id", String(64), nullable=False),
    Column("embedding", Vector(PGVECTOR_EMBEDDING_DIMENSIONS), nullable=False),
    Column("embedding_model", String(128), nullable=False),
    Column("embedding_dimensions", Integer, nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint(
        "target_kind", "target_id", "embedding_model", name="uq_embedding_staging_target_model"
    ),
    CheckConstraint(
        "target_kind IN ('historical', 'complaint')", name="valid_staging_target_kind"
    ),
    CheckConstraint(
        f"embedding_dimensions = {PGVECTOR_EMBEDDING_DIMENSIONS}", name="valid_staging_dimensions"
    ),
)

complaint_incident_proofs_table = Table(
    "complaint_incident_proofs",
    metadata,
    Column("proof_id", PGUUID(as_uuid=True), primary_key=True, default=uuid4),
    Column(
        "complaint_id",
        String(16),
        ForeignKey(
            "complaints.complaint_id",
            name="fk_incident_proofs_complaint_id",
            ondelete="CASCADE",
        ),
        nullable=True,
    ),
    Column("draft_session_key", String(160), nullable=True),
    Column("originating_channel", String(32), nullable=False),
    Column("uploader_ref", String(128), nullable=False),
    Column("external_file_id", String(255), nullable=True),
    Column("media_kind", String(16), nullable=False),
    Column("filename", String(160), nullable=False),
    Column("media_type", String(64), nullable=False),
    Column("byte_count", Integer, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("caption", Text, nullable=True),
    Column("decode_status", String(32), nullable=False, server_default="pending"),
    Column("decoded_analysis", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("preview_jpeg", LargeBinary, nullable=True),
    Column("content", LargeBinary, nullable=False),
    Column("uploaded_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("decoded_at", DateTime(timezone=True), nullable=True),
    CheckConstraint(
        "complaint_id IS NOT NULL OR draft_session_key IS NOT NULL",
        name="owner_anchor",
    ),
    CheckConstraint(
        "media_kind IN ('photo', 'video', 'audio')",
        name="media_kind",
    ),
    CheckConstraint(
        "decode_status IN ('pending', 'decoded', 'partial', 'failed')",
        name="decode_status",
    ),
    CheckConstraint(
        "octet_length(content) BETWEEN 1 AND 15728640",
        name="content_size",
    ),
)
Index(
    "ix_incident_proofs_complaint_uploaded",
    complaint_incident_proofs_table.c.complaint_id,
    complaint_incident_proofs_table.c.uploaded_at,
)
Index(
    "ix_incident_proofs_draft_key",
    complaint_incident_proofs_table.c.draft_session_key,
    complaint_incident_proofs_table.c.uploaded_at,
)
