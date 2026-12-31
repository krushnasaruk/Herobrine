"""PostgreSQL integration tests for civic community auth, moderation, and sibling privacy."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.security import create_signed_token
from app.database.tables import (
    administrative_units_table,
    audit_logs_table,
    complaints_table,
    grievance_categories_table,
    incident_community_interactions_table,
    incident_complaints_table,
    incidents_table,
    notifications_table,
    policy_decisions_table,
    policy_versions_table,
)
from app.models.enums import Role
from app.services.community_follows import FollowNotices
from app.worker import run_worker_iteration
from tests.integration.test_execution_review_postgres import _TEST_SIGNING_SECRET, _headers
from tests.integration.test_execution_review_postgres import execution_client as execution_client


def _community_headers(user_ref: str) -> dict[str, str]:
    token = create_signed_token(
        actor_id=f"verified-whatsapp:{user_ref}",
        role=Role.STUDENT,
        signing_secret=_TEST_SIGNING_SECRET,
        channel="whatsapp",
        scopes=("community:participate",),
    )
    return {"Authorization": f"Bearer {token}"}


_DEPARTMENT = {
    "department_code": "d001",
    "department_name": "Synthetic Works",
    "jurisdiction": "Nanded",
    "priority": 1,
    "is_primary": True,
}


def _policy_decision_row(
    *,
    complaint_id: str,
    category_code: str,
    sensitive: bool,
    now: datetime,
) -> dict[str, object]:
    return {
        "decision_id": uuid4(),
        "complaint_id": complaint_id,
        "policy_version": "V1",
        "category_code": category_code,
        "confidence_input": 0.9,
        "confidence_threshold": 0.8,
        "sla_days": 5,
        "department_candidates": [_DEPARTMENT],
        "selected_department": _DEPARTMENT,
        "requires_human_review": sensitive,
        "identity_hiding_required": sensitive,
        "sensitive": sensitive,
        "auto_resolution_allowed": False,
        "permitted_actions": ["request_human_review"] if sensitive else ["route_to_department"],
        "blocked_actions": ["auto_reject_complaint"],
        "decision_reasons": ["sensitive_category"] if sensitive else ["routine_category"],
        "requested_by_actor_id": "com01-seed",
        "requested_by_actor_type": "user",
        "evaluated_by_component": "deterministic_policy_engine",
        "created_at": now,
    }


def test_community_feed_interactions_moderation_and_sibling_privacy(
    execution_client: TestClient,
) -> None:
    """Verify real /community/feed contract, uniqueness, moderation, audit, and privacy."""
    client = execution_client
    db = client.app.state.container.database_manager
    portal = client.portal
    assert db is not None and portal is not None

    now = datetime.now(UTC)
    unit_id = uuid4()
    inc_public = uuid4()
    inc_protected = uuid4()
    cid_pub = "HF-2026-22334455"
    cid_mix_ok = "HF-2026-22334466"
    cid_mix_sens = "HF-2026-22334477"
    reporter_ref = f"wa:{cid_pub}"
    other_ref = "wa:independent-citizen-1"

    async def seed() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                pg_insert(policy_versions_table)
                .values(
                    id=uuid4(),
                    version="V1",
                    configuration={
                        "confidence_threshold": 0.8,
                        "default_human_review": False,
                        "never_auto_reject": True,
                        "sensitive_requires_human_review": True,
                    },
                    effective_at=now,
                    created_at=now,
                    created_by="com01-seed",
                    # The app already activated its own version, and only one may be active.
                    is_active=False,
                )
                .on_conflict_do_nothing(index_elements=["version"])
            )
            await session.execute(
                insert(administrative_units_table).values(
                    id=unit_id,
                    unit_code="com01_taluka",
                    name="COM01 Taluka",
                    unit_type="taluka",
                    is_active=True,
                    is_synthetic=True,
                    source_version="com01",
                    created_at=now,
                    updated_at=now,
                )
            )
            await session.execute(
                pg_insert(grievance_categories_table)
                .values(
                    id=uuid4(),
                    category_code="hostel_dining",
                    category_name="Hostel & Dining",
                    is_sensitive=False,
                    requires_identity_hiding=False,
                    requires_human_review=False,
                    auto_resolution_allowed=False,
                    default_sla_days=5,
                    is_active=True,
                    source_version="com01",
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing()
            )
            for inc_id, ref in (
                (inc_public, "INC-COM01-PUB"),
                (inc_protected, "INC-COM01-SENS"),
            ):
                await session.execute(
                    insert(incidents_table).values(
                        incident_id=inc_id,
                        incident_reference=ref,
                        title=f"Synthetic {ref}",
                        category_code="hostel_dining",
                        jurisdiction="Nanded",
                        status="open",
                        first_reported_at=now,
                        last_reported_at=now,
                        complaint_count=1,
                        created_at=now,
                        updated_at=now,
                    )
                )
            for cid, inc_id, sens in (
                (cid_pub, inc_public, False),
                (cid_mix_ok, inc_protected, False),
                (cid_mix_sens, inc_protected, True),
            ):
                await session.execute(
                    insert(complaints_table).values(
                        id=uuid4(),
                        complaint_id=cid,
                        channel="whatsapp",
                        channel_user_key=f"wa:{cid}",
                        channel_identity_verified=True,
                        language="en",
                        category_code="hostel_dining",
                        category_label="Hostel & Dining",
                        description=f"Synthetic case {cid}",
                        location="COM01 Area",
                        administrative_unit_id=unit_id,
                        urgency="normal",
                        status="under_review",
                        confirmed_by_submitter=True,
                        created_at=now,
                        updated_at=now,
                    )
                )
                await session.execute(
                    insert(incident_complaints_table).values(
                        id=uuid4(),
                        incident_id=inc_id,
                        complaint_id=cid,
                        relationship_type="primary",
                        linking_reason="synthetic",
                        linked_by_actor="admin",
                        linked_at=now,
                    )
                )
                await session.execute(
                    insert(policy_decisions_table).values(
                        _policy_decision_row(
                            complaint_id=cid,
                            category_code="hostel_dining",
                            sensitive=sens,
                            now=now,
                        )
                    )
                )

    portal.call(seed)

    # Real public feed endpoint excludes any incident with a sensitive sibling.
    feed = client.get("/api/v1/community/feed")
    assert feed.status_code == 200, feed.text
    rows = feed.json()
    refs = {row["reference"] for row in rows}
    assert "INC-COM01-PUB" in refs
    assert "INC-COM01-SENS" not in refs

    # Anonymous user and ordinary non-WhatsApp citizen token cannot interact.
    interact_url = f"/api/v1/community/incidents/{inc_public}/interactions"
    assert client.post(interact_url, json={"kind": "vote", "active": True}).status_code == 403
    plain_citizen = _headers("com01-plain", Role.STUDENT)
    assert (
        client.post(
            interact_url, headers=plain_citizen, json={"kind": "vote", "active": True}
        ).status_code
        == 403
    )

    # Duplicate concurrent votes by the same citizen count as exactly 1.
    voter_headers = _community_headers(other_ref)
    with ThreadPoolExecutor(max_workers=2) as pool:
        vote_results = list(
            pool.map(
                lambda _: client.post(
                    interact_url, headers=voter_headers, json={"kind": "vote", "active": True}
                ),
                range(2),
            )
        )
    assert all(r.status_code == 200 for r in vote_results), [r.text for r in vote_results]

    # Original reporter cannot independently confirm their own incident.
    reporter_headers = _community_headers(reporter_ref)
    self_confirm = client.post(
        interact_url, headers=reporter_headers, json={"kind": "confirm", "active": True}
    )
    assert self_confirm.status_code == 403, self_confirm.text

    # Independent citizen confirmation retries remain idempotent (count == 1).
    for _ in range(2):
        res = client.post(
            interact_url, headers=voter_headers, json={"kind": "confirm", "active": True}
        )
        assert res.status_code == 200, res.text

    # Follow and unfollow persist cleanly.
    assert (
        client.post(
            interact_url, headers=voter_headers, json={"kind": "follow", "active": True}
        ).status_code
        == 200
    )
    assert (
        client.post(
            interact_url, headers=voter_headers, json={"kind": "follow", "active": False}
        ).status_code
        == 200
    )

    # Feed shows exact unique counts and popularity never closes the underlying complaint.
    after_votes = client.get("/api/v1/community/feed")
    assert after_votes.status_code == 200, after_votes.text
    pub_row = next(r for r in after_votes.json() if r["reference"] == "INC-COM01-PUB")
    assert pub_row["votes"] == 1
    assert pub_row["confirmations"] == 1
    assert pub_row["status"] == "open"

    # Comments enter pending moderation and are hidden from public view until approved.
    op_approve = str(uuid4())
    op_hide = str(uuid4())
    c1 = client.post(
        interact_url,
        headers=voter_headers,
        json={
            "kind": "comment",
            "text": "Water leak confirmed near main gate.",
            "operation_id": op_approve,
        },
    )
    c2 = client.post(
        interact_url,
        headers=voter_headers,
        json={
            "kind": "comment",
            "text": "Spam message with link https://example.invalid",
            "operation_id": op_hide,
        },
    )
    assert c1.status_code == 200 and c1.json()["state"] == "pending"
    assert c2.status_code == 200 and c2.json()["state"] == "pending"

    comments_url = f"/api/v1/community/incidents/{inc_public}/comments"
    assert client.get(comments_url).json() == []

    # Citizens and officers cannot access moderation queue.
    assert client.get("/api/v1/community/moderation", headers=plain_citizen).status_code == 403
    assert client.get("/api/v1/community/moderation", headers=voter_headers).status_code == 403

    # Admin approves comment 1 and hides comment 2; decisions are audited.
    admin = _headers("com01-admin", Role.ADMIN)
    pending = client.get("/api/v1/community/moderation", headers=admin)
    assert pending.status_code == 200, pending.text
    items = pending.json()
    assert len(items) == 2

    approve_item = next(i for i in items if "main gate" in (i["text"] or ""))
    hide_item = next(i for i in items if "Spam" in (i["text"] or ""))
    assert (
        client.patch(
            f"/api/v1/community/moderation/{approve_item['id']}",
            headers=admin,
            json={"decision": "approve", "reason": "public_safe"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/community/moderation/{hide_item['id']}",
            headers=admin,
            json={"decision": "hide", "reason": "spam"},
        ).status_code
        == 200
    )

    published = client.get(comments_url)
    assert published.status_code == 200, published.text
    pub_comments = published.json()
    assert len(pub_comments) == 1
    assert "main gate" in pub_comments[0]["text"]
    assert "Spam" not in published.text

    # Original complaint remains intact and open, follow is removed, and moderation is audited.
    async def verify_db_state() -> tuple[str, str | None, int]:
        async with db.session_scope() as (session, _):
            comp_status = await session.scalar(
                select(complaints_table.c.status).where(complaints_table.c.complaint_id == cid_pub)
            )
            follow_state = await session.scalar(
                select(incident_community_interactions_table.c.state).where(
                    incident_community_interactions_table.c.incident_id == inc_public,
                    incident_community_interactions_table.c.kind == "follow",
                )
            )
            mod_audits = (
                await session.execute(
                    select(audit_logs_table.c.id).where(
                        audit_logs_table.c.action == "community_moderation_decided"
                    )
                )
            ).all()
            return str(comp_status), follow_state, len(mod_audits)

    comp_status, follow_state, mod_audit_count = portal.call(verify_db_state)
    assert comp_status == "under_review"
    assert follow_state == "removed"
    assert mod_audit_count == 2

    # COM-03: Public safe timeline returns structured events for eligible incident, 404 protected.
    tl_ok = client.get(f"/api/v1/community/incidents/{inc_public}/timeline")
    assert tl_ok.status_code == 200, tl_ok.text
    tl_kinds = {ev["kind"] for ev in tl_ok.json()}
    assert "incident_reported" in tl_kinds
    assert "comment_approved" in tl_kinds
    assert "main gate" not in tl_ok.text
    assert client.get(f"/api/v1/community/incidents/{inc_protected}/timeline").status_code == 404

    # COM-04: /my-follows requires verified session and honors unfollow immediately.
    assert client.get("/api/v1/community/my-follows").status_code == 403
    my_follows_after_unfollow = client.get("/api/v1/community/my-follows", headers=voter_headers)
    assert my_follows_after_unfollow.status_code == 200, my_follows_after_unfollow.text
    assert my_follows_after_unfollow.json() == []
    assert (
        client.post(
            interact_url, headers=voter_headers, json={"kind": "follow", "active": True}
        ).status_code
        == 200
    )
    my_follows_active = client.get("/api/v1/community/my-follows", headers=voter_headers)
    assert my_follows_active.status_code == 200, my_follows_active.text
    assert [row["reference"] for row in my_follows_active.json()] == ["INC-COM01-PUB"]
    assert my_follows_active.json()[0]["my_complaints"] == []

    # Only the reporter sees the link to their own complaint.
    client.post(interact_url, headers=reporter_headers, json={"kind": "follow"})
    own = client.get("/api/v1/community/my-follows", headers=reporter_headers)
    assert own.json()[0]["my_complaints"] == [cid_pub]

    # COM-04: followers hear about a change once; unfollowing also stops a queued message.
    container = client.app.state.container
    follows = FollowNotices(
        db=db, clock=container.clock, notifications=container.notification_service
    )

    async def set_status(status: str) -> None:
        async with db.session_scope() as (session, _):
            await session.execute(
                update(complaints_table)
                .where(complaints_table.c.complaint_id == cid_pub)
                .values(status=status)
            )

    async def notices(user_ref: str) -> list[tuple[str, str]]:
        async with db.session_scope() as (session, _):
            rows = await session.execute(
                select(notifications_table.c.delivery_status, notifications_table.c.body)
                .where(
                    notifications_table.c.recipient_user_ref == user_ref,
                    notifications_table.c.recipient_channel == "whatsapp",
                    notifications_table.c.idempotency_key.startswith("community-follow:"),
                )
                .order_by(notifications_table.c.created_at)
            )
            return [(row.delivery_status, row.body) for row in rows]

    assert portal.call(follows.sweep) == 0
    portal.call(set_status, "resolved")
    assert client.get("/api/v1/community/feed?view=resolved").json()[0]["status"] == "resolved"
    assert portal.call(follows.sweep) == 2
    assert portal.call(follows.sweep) == 0
    client.post(interact_url, headers=voter_headers, json={"kind": "follow", "active": False})
    portal.call(run_worker_iteration, container)
    [(stopped, _)] = portal.call(notices, other_ref)
    [(delivered, body)] = portal.call(notices, reporter_ref)
    assert (stopped, delivered) == ("skipped", "sent")
    assert "INC-COM01-PUB" in body and cid_pub not in body
    portal.call(set_status, "under_review")
    portal.call(run_worker_iteration, container)
    assert len(portal.call(notices, other_ref)) == 1
    assert [state for state, _ in portal.call(notices, reporter_ref)] == ["sent", "sent"]

    # COM-03: a photo loses its metadata, stays private until approved, and can be taken down.
    raw = BytesIO()
    exif = Image.Exif()
    exif[0x010F] = "PRIVATE-CAMERA"
    Image.new("RGB", (64, 48), "green").save(raw, format="JPEG", exif=exif)
    photos_url = f"/api/v1/community/incidents/{inc_public}/photos"

    def send_photo(headers: dict[str, str], key: str, url: str = photos_url) -> int:
        return client.post(
            url,
            headers=headers,
            data={"operation_id": key},
            files={"photo": ("a.jpg", raw.getvalue(), "image/jpeg")},
        ).status_code

    first_key = str(uuid4())
    assert send_photo({}, first_key) == 403
    hidden_incident = f"/api/v1/community/incidents/{inc_protected}/photos"
    assert send_photo(voter_headers, first_key, hidden_incident) == 404
    keys = [first_key, first_key, str(uuid4()), str(uuid4()), str(uuid4())]
    assert [send_photo(voter_headers, key) for key in keys] == [200, 200, 200, 200, 409]
    assert client.get(photos_url).json() == []

    queue = client.get("/api/v1/community/moderation", headers=admin).json()
    approve_id, reject_id, waiting_id = [item["id"] for item in queue if item["kind"] == "photo"]
    preview = f"/api/v1/community/moderation/{approve_id}/photo"
    assert client.get(preview, headers=voter_headers).status_code == 403
    assert client.get(preview, headers=admin).status_code == 200

    def decide(item: str, decision: str) -> int:
        return client.patch(
            f"/api/v1/community/moderation/{item}",
            headers=admin,
            json={"decision": decision, "reason": "public_safe"},
        ).status_code

    assert (decide(approve_id, "approve"), decide(reject_id, "hide")) == (200, 200)
    assert [row["id"] for row in client.get(photos_url).json()] == [approve_id]
    public = client.get(f"/api/v1/community/photos/{approve_id}")
    assert public.headers["cache-control"] == "no-store"
    assert public.content.startswith(b"\xff\xd8") and b"PRIVATE-CAMERA" not in public.content
    for private in (reject_id, waiting_id):
        assert client.get(f"/api/v1/community/photos/{private}").status_code == 404
    timeline = client.get(f"/api/v1/community/incidents/{inc_public}/timeline").json()
    assert "photo_approved" in {event["kind"] for event in timeline}

    async def stored_photo(item: str) -> bytes | None:
        table = incident_community_interactions_table
        async with db.session_scope() as (session, _):
            return await session.scalar(select(table.c.photo).where(table.c.id == item))

    assert portal.call(stored_photo, reject_id) is None
    assert decide(approve_id, "hide") == 200
    assert client.get(f"/api/v1/community/photos/{approve_id}").status_code == 404
