"""The Nanded map exposes aggregate counts only to its assigned Collector."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, update

from app.database.tables import administrative_units_table, offices_table, user_assignments_table
from app.models.enums import CanonicalRole, Role
from tests.integration.test_execution_review_postgres import _headers
from tests.integration.test_execution_review_postgres import execution_client as _execution_client

execution_client = _execution_client
pytestmark = pytest.mark.integration
_MAP = "/api/v1/collector/nanded/complaint-map"
_IMAGE = "/api/v1/collector/nanded/tehsil-map.jpg"


def test_nanded_collector_map_counts_and_scope(execution_client: TestClient) -> None:
    client = execution_client
    db = client.app.state.container.database_manager
    nanded, loha, village, elsewhere, other_taluka, office = [uuid4() for _ in range(6)]
    collector = _headers("collector-test", CanonicalRole.COLLECTOR)
    citizen = _headers("reporter-test", Role.STUDENT)

    async def seed() -> None:
        async with db.session_scope() as (session, _):
            for uid, code, name, kind, parent in (
                (nanded, "dist-nanded", "Nanded District", "district", None),
                (loha, "tal-loha", "Loha Taluka", "taluka", nanded),
                (village, "loha-village", "Demo Village", "village", loha),
                (elsewhere, "dist-elsewhere", "Other District", "district", None),
                (other_taluka, "tal-elsewhere", "Other Taluka", "taluka", elsewhere),
            ):
                await session.execute(
                    insert(administrative_units_table).values(
                        id=uid, unit_code=code, name=name, unit_type=kind,
                        parent_id=parent, source_version="test",
                    )
                )
            await session.execute(
                insert(offices_table).values(
                    id=office, office_code="test-collectorate", office_name="Test Collectorate",
                    office_type="collectorate", administrative_unit_id=nanded,
                    source_version="test",
                )
            )
            await session.execute(
                insert(user_assignments_table).values(
                    user_actor_id="collector-test", canonical_role="collector",
                    office_id=office, jurisdiction_unit_id=nanded,
                )
            )

    assert client.portal is not None
    client.portal.call(seed)
    for path in (_MAP, _IMAGE):
        assert client.get(path).status_code == 401
        for headers in (
            citizen, _headers("admin-test", Role.ADMIN),
            _headers("officer-test", Role.OFFICER),
            _headers("supervisor-test", Role.SUPERVISOR),
            _headers("unassigned", CanonicalRole.COLLECTOR),
        ):
            assert client.get(path, headers=headers).status_code == 403
    assert client.get("/api/v1/auth/context", headers=collector).json()["role"] == "collector"
    assert client.get(_MAP, headers=collector).json() == {"counts": {}, "without_taluka": 0}

    for unit_id, location in (
        (village, "Demo Village"),
        (None, "Loha, Nanded"),
        (nanded, "Nanded District"),
        (other_taluka, "Loha"),  # Confirmed geography takes precedence over free text.
    ):
        payload = {
            "originating_channel": "web", "channel_user_ref": "reporter-test",
            "language": "en", "category_code": "hostel_dining", "urgency": "normal",
            "description": "A synthetic report about damaged public infrastructure.",
            "location": location, "confirmed_by_submitter": True,
        }
        response = client.post("/api/v1/complaints", headers=citizen, json={
            **payload, "administrative_unit_id": str(unit_id) if unit_id else None,
        })
        assert response.status_code == 201, response.text

    result = client.get(_MAP, headers=collector)
    assert result.json() == {"counts": {"tal-loha": 2}, "without_taluka": 1}
    assert result.headers["cache-control"] == "private, no-store"
    image = client.get(_IMAGE, headers=collector)
    assert image.status_code == 200
    assert image.content.startswith(b"\xff\xd8\xff")
    assert image.headers["cache-control"] == "private, no-store"

    async def revoke() -> None:
        async with db.session_scope() as (session, _):
            await session.execute(update(user_assignments_table).values(is_active=False))

    client.portal.call(revoke)
    assert client.get(_MAP, headers=collector).status_code == 403
    assert client.get(_IMAGE, headers=collector).status_code == 403
