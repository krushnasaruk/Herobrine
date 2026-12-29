"""Verified WhatsApp ownership grants and their private draft evidence."""

from __future__ import annotations

import base64
import re
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import RowMapping, case, select, update
from sqlalchemy.dialects.postgresql import insert

from app.core.errors import AuthenticationError, ConflictError, ValidationAppError
from app.database.engine import DatabaseManager
from app.database.tables import verified_whatsapp_drafts_table as drafts
from app.infrastructure.postgres_execution_repository import PostgreSQLExecutionRepository
from app.interfaces.clock import Clock
from app.models.enums import Channel, Language, UrgencyLevel
from app.models.execution import EvidenceItem
from app.policy.runtime import PolicyAnswer
from app.schemas.complaint import ComplaintCreateRequest
from app.services.complaint_service import ComplaintService
from app.services.evidence_assessment import fingerprint


class VerifiedDraftConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category_code: str = Field(min_length=2, max_length=64)
    location: str = Field(min_length=2, max_length=500)
    administrative_unit_id: UUID | None = None
    language: Language = Language.EN
    urgency: UrgencyLevel = UrgencyLevel.NORMAL
    answers: dict[str, PolicyAnswer] = Field(default_factory=dict, max_length=16)
    confirmed: bool


class VerifiedWhatsAppDrafts:
    def __init__(self, db: DatabaseManager, clock: Clock, complaints: ComplaintService) -> None:
        self._db = db
        self._clock = clock
        self._complaints = complaints
        self._evidence = PostgreSQLExecutionRepository(db)

    @staticmethod
    def _hash(token: str) -> str:
        return sha256(token.encode()).hexdigest()

    async def issue(
        self, *, draft_key: str | None, user_ref: str, description: str, replace: bool = False
    ) -> str | None:
        """Called only by the verified inbound webhook after replay checks."""
        now = self._clock.now_utc()
        token = token_urlsafe(32)
        fresh = {
            "token_hash": self._hash(token),
            "expires_at": now + timedelta(seconds=60),
            "redeemed_at": None,
            "grant_hash": None,
            "grant_expires_at": None,
        }
        async with self._db.session_scope() as (session, _):
            if replace:
                # Conversation expiry must not discard a signed sender's unsubmitted draft.
                pending = (
                    select(drafts.c.draft_key)
                    .where(drafts.c.channel_user_ref == user_ref, drafts.c.complaint_id.is_(None))
                    .order_by(
                        case((drafts.c.draft_key == draft_key, 0), else_=1),
                        drafts.c.expires_at.desc(),
                        drafts.c.draft_key,
                    )
                    .limit(1)
                    .scalar_subquery()
                )
                replacement = (
                    update(drafts)
                    .where(
                        drafts.c.draft_key == pending,
                        drafts.c.channel_user_ref == user_ref,
                        drafts.c.complaint_id.is_(None),
                    )
                    .values(**fresh)
                    .returning(drafts.c.draft_key)
                )
                return token if await session.scalar(replacement) else None
            if draft_key is None:
                return None
            query = insert(drafts).values(
                draft_key=draft_key,
                channel_user_ref=user_ref,
                description=description,
                attachments={},
                **fresh,
            )
            query = query.on_conflict_do_nothing(index_elements=[drafts.c.draft_key])
            return token if await session.scalar(query.returning(drafts.c.draft_key)) else None

    async def redeem(self, token: str) -> tuple[str, str, str]:
        now = self._clock.now_utc()
        grant = token_urlsafe(32)
        async with self._db.session_scope() as (session, _):
            updated = (
                await session.execute(
                    update(drafts)
                    .where(
                        drafts.c.token_hash == self._hash(token),
                        drafts.c.expires_at > now,
                        drafts.c.redeemed_at.is_(None),
                        drafts.c.complaint_id.is_(None),
                    )
                    .values(
                        redeemed_at=now,
                        grant_hash=self._hash(grant),
                        grant_expires_at=now + timedelta(minutes=30),
                    )
                    .returning(drafts.c.description, drafts.c.draft_key)
                )
            ).one_or_none()
            if updated is None:
                raise AuthenticationError("This link expired or has already been used.")
            return grant, str(updated.description), self._hash(str(updated.draft_key))

    async def _grant(self, token: str, *, lock: bool = False) -> RowMapping:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise AuthenticationError("Use a valid evidence session.")
        query = select(drafts).where(
            drafts.c.grant_hash == self._hash(token),
            drafts.c.grant_expires_at > self._clock.now_utc(),
        )
        if lock:
            query = query.with_for_update()
        async with self._db.session_scope() as (session, _):
            row = (await session.execute(query)).mappings().one_or_none()
        if row is None:
            raise AuthenticationError("The evidence session expired or was replaced.")
        return row

    async def verified_user(self, token: str) -> str:
        return str((await self._grant(token))["channel_user_ref"])

    async def inspect(self, token: str) -> dict[str, Any]:
        row = await self._grant(token)
        return {
            "description": row["description"],
            "files": len(row["attachments"]),
            "complaint_id": row["complaint_id"],
        }

    async def upload(self, token: str, evidence_id: UUID, media_type: str, content: bytes) -> None:
        if media_type not in {"image/jpeg", "image/png"}:
            raise ValidationAppError("Choose a JPEG or PNG photo.")
        verified = fingerprint(content, media_type)
        async with self._db.transaction():
            draft = await self._grant(token, lock=True)
            data = dict(draft["attachments"])
            previous = data.get(str(evidence_id))
            if previous is not None:
                if previous.get("fingerprint", {}).get("sha256") != verified.sha256:
                    raise ConflictError("The evidence key is already used.")
                return
            if draft["complaint_id"] or len(data) >= 3:
                raise ConflictError("The draft is complete or has reached its evidence limit.")
            data[str(evidence_id)] = {
                "content": base64.b64encode(content).decode(),
                "fingerprint": verified.model_dump(mode="json"),
                "type": media_type,
            }
            async with self._db.session_scope() as (session, _):
                await session.execute(
                    update(drafts)
                    .where(
                        drafts.c.draft_key == draft["draft_key"],
                    )
                    .values(attachments=data)
                )

    async def confirm(self, token: str, payload: VerifiedDraftConfirmation) -> tuple[str, str]:
        if not payload.confirmed:
            raise ValidationAppError("Read and confirm the draft before submitting it.")
        async with self._db.transaction():
            draft = await self._grant(token, lock=True)
            user_ref = str(draft["channel_user_ref"])
            if draft["complaint_id"]:
                return str(draft["complaint_id"]), user_ref
            record = await self._complaints.create_complaint(
                ComplaintCreateRequest(
                    originating_channel=Channel.WHATSAPP,
                    channel_user_ref=user_ref,
                    category_code=payload.category_code,
                    location=payload.location,
                    administrative_unit_id=payload.administrative_unit_id,
                    language=payload.language,
                    urgency=payload.urgency,
                    confirmed_by_submitter=True,
                    description=draft["description"],
                    idempotency_key=draft["draft_key"],
                    policy_answers=payload.answers,
                ),
                verified_whatsapp=True,
            )
            for key, photo in draft["attachments"].items():
                data = base64.b64decode(photo["content"])
                attachment = EvidenceItem.model_validate(
                    {
                        "evidence_id": key,
                        "filename": "complaint-photo.jpg"
                        if photo["type"] == "image/jpeg"
                        else "complaint-photo.png",
                        "media_type": photo["type"],
                        "byte_count": len(data),
                        "uploaded_at": self._clock.now_utc(),
                        "role": "complaint_original",
                        "verification": {**photo["fingerprint"], "provenance": "verified_whatsapp"},
                    }
                )
                await self._evidence.save_evidence(record.complaint_id, attachment, data, user_ref)
            async with self._db.session_scope() as (session, _):
                await session.execute(
                    update(drafts)
                    .where(
                        drafts.c.draft_key == draft["draft_key"],
                    )
                    .values(complaint_id=record.complaint_id, attachments={})
                )
            return record.complaint_id, user_ref
