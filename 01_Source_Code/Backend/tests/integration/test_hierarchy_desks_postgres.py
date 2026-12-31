"""What each level of the hierarchy can see and do, on real PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.models.enums import Role
from app.models.prediction import (
    ProactiveRecommendationRecord,
    RecommendationTargetType,
    RecommendationType,
    RiskLevel,
)
from tests.agent_scenario import submit
from tests.integration.test_community_postgres import Api, jpeg
from tests.integration.test_community_postgres import pg_uri as pg_uri
from tests.integration.test_district_and_google_postgres import (
    COLLECTOR,
    COLLECTOR_LOGIN,
    SENIOR_LOGIN,
    SENIOR_OFFICER,
    _get,
    district,
)
from tests.integration.test_runtime_policy_postgres import synthetic_bundle

pytestmark = pytest.mark.integration

SUPERVISOR = "DEMO-SUPERVISOR-ALL"
OFFICER = "DEMO-OFFICER-D001"


async def _miss_deadline(api: Api, case: str) -> None:
    """Put the current deadline into the past and let the real worker step run."""
    await api.sql(
        "UPDATE complaint_escalations SET due_at = now() - interval '1 minute' "
        "WHERE complaint_id = :id AND due_at IS NOT NULL",
        id=case,
    )
    rows = await api.sql(
        "SELECT due_at FROM complaint_escalations WHERE complaint_id = :id "
        "ORDER BY sequence DESC LIMIT 1",
        id=case,
    )
    escalation = api.container.complaint_workflow_service._escalation
    assert escalation is not None
    if rows:
        key = f"due:{rows[0][0].isoformat()}"
        assert await escalation.advance(case, "deadline_missed", key)
    else:
        assert await escalation.advance(case, "citizen_dispute", "test:first")


async def _owner(api: Api, case: str) -> str | None:
    rows = await api.sql(
        "SELECT assigned_officer_id FROM complaints WHERE complaint_id = :id", id=case
    )
    return rows[0][0]


def _ids(rows: list[dict[str, Any]]) -> set[str]:
    return {row["complaint_id"] for row in rows}


async def _call(api: Api, path: str, headers: dict[str, str], body: Any = None) -> Any:
    return await api.http.post(f"/api/v1{path}", headers=headers, json=body or {})


async def _rules(api: Api, case: str) -> None:
    """Load rules with deadlines. The first load also covers the cases that already exist."""
    admin = api.staff(None, Role.ADMIN, "ADMIN-RULES")
    loaded = await _call(api, "/policy/bundles", admin, synthetic_bundle("V2"))
    assert loaded.is_success, loaded.text
    assert await api.container.policy_service.case_runtime(case) is not None


async def test_a_late_case_climbs_and_every_level_can_act(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        supervisor = api.staff(None, Role.SUPERVISOR, SUPERVISOR)
        case = await api.reported(await api.citizen("tal-loha"))
        await _rules(api, case)
        given = {"department_code": "d001", "officer_id": OFFICER, "reason": "Please repair it."}
        assert (await _call(api, f"/complaints/{case}/assign", supervisor, given)).is_success

        # The supervisor sees the officer and the work below.
        team = await _get(api, "/staff/team", supervisor)
        officer = next(p for p in team["people"] if p["actor_id"] == OFFICER)
        assert officer["open"] >= 1 and officer["role"] == "local_officer"
        assert {p["role"] for p in team["people"]} == {"local_officer"}

        # First missed deadline: the supervisor of the place.
        await _miss_deadline(api, case)
        assert await _owner(api, case) == SUPERVISOR
        assert case in _ids((await _get(api, "/staff/team", supervisor))["came_up"])

        # Second: the authority head, who also sees the supervisors.
        await _miss_deadline(api, case)
        assert await _owner(api, case) == SENIOR_OFFICER
        head = await _get(api, "/staff/team", SENIOR_LOGIN)
        assert case in _ids(head["came_up"]) and case not in _ids(head["help_queue"])
        assert {"local_officer", "local_supervisor"} <= {p["role"] for p in head["people"]}

        # Third: the human-help queue, owned by nobody. The collector only watches it.
        await _miss_deadline(api, case)
        assert await _owner(api, case) is None
        for login in (SENIOR_LOGIN, COLLECTOR_LOGIN):
            assert case in _ids((await _get(api, "/staff/team", login))["help_queue"])
        take = f"/staff/help-queue/{case}/take"
        assert (await _call(api, take, COLLECTOR_LOGIN)).status_code == 403
        assert (await _call(api, take, supervisor)).status_code == 403
        taken = await _call(api, take, SENIOR_LOGIN)
        assert taken.status_code == 200, taken.text
        assert taken.json()["owner_id"] == SENIOR_OFFICER and taken.json()["level"] == 3
        assert (await _call(api, take, SENIOR_LOGIN)).json()["code"] == "not_in_queue"

        # The authority head gives it to an officer again. Number and history stay.
        again = await _call(api, f"/complaints/{case}/assign", SENIOR_LOGIN, given)
        assert again.status_code == 200, again.text
        assert await _owner(api, case) == OFFICER
        seen = await _get(api, f"/district/complaints/{case}", SENIOR_LOGIN)
        assert [step["level"] for step in seen["steps"]] == [1, 2, 3]
        refused = await _call(api, f"/complaints/{case}/assign", COLLECTOR_LOGIN, given)
        assert refused.status_code == 403


async def test_a_case_without_a_known_place_does_not_get_stuck(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        case = await api.reported(await api.citizen("tal-loha"))
        await _rules(api, case)
        for _ in range(3):
            await _miss_deadline(api, case)
        await api.sql(
            "UPDATE complaints SET administrative_unit_id = NULL, assigned_office_id = NULL "
            "WHERE complaint_id = :id",
            id=case,
        )
        assert case in _ids((await _get(api, "/staff/team", SENIOR_LOGIN))["help_queue"])
        assert (await _call(api, f"/staff/help-queue/{case}/take", SENIOR_LOGIN)).is_success
        given = {"department_code": "d001", "officer_id": OFFICER, "reason": "Please repair it."}
        done = await _call(api, f"/complaints/{case}/assign", SENIOR_LOGIN, given)
        assert done.status_code == 200, done.text


async def test_collector_signs_off_a_sensitive_case_without_changing_it(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        citizen = await api.citizen("tal-loha")
        plain = await api.reported(citizen)
        private = await api.reported(
            citizen,
            category_code="c017",
            description="A man follows women near the well every evening.",
            location="Near the old well",
            no_photo=True,
        )
        before = await api.sql(
            "SELECT status, version, assigned_officer_id FROM complaints WHERE complaint_id = :id",
            id=private,
        )
        body = {"decision": "agreed", "remarks": "Handled with the care that it needs."}
        path = f"/district/complaints/{private}/sign-off"
        assert (await _call(api, path, SENIOR_LOGIN, body)).status_code == 403
        signed = await _call(api, path, COLLECTOR_LOGIN, body)
        assert signed.status_code == 201, signed.text
        assert [(s["decision"], s["author_actor_id"]) for s in signed.json()["sign_offs"]] == [
            ("agreed", COLLECTOR)
        ]
        after = await api.sql(
            "SELECT status, version, assigned_officer_id FROM complaints WHERE complaint_id = :id",
            id=private,
        )
        assert after == before
        assert private in _ids((await _get(api, "/staff/team", COLLECTOR_LOGIN))["sensitive"])
        other = f"/district/complaints/{plain}/sign-off"
        assert (await _call(api, other, COLLECTOR_LOGIN, body)).status_code in {403, 409}


async def test_sign_off_does_not_need_a_place_on_the_map(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        case = (await submit(api.container, category="c017", user="700301")).complaint_id
        await api.sql(
            "UPDATE complaints SET administrative_unit_id = NULL, assigned_office_id = NULL, "
            "assigned_officer_id = :officer, status = 'resolution_proposed' "
            "WHERE complaint_id = :id",
            id=case,
            officer=OFFICER,
        )
        # The officer works in one of the areas of this supervisor.
        await api.sql(
            "INSERT INTO user_assignments (id, user_actor_id, canonical_role, office_id, "
            "jurisdiction_unit_id, is_active, effective_from) "
            "SELECT gen_random_uuid(), :officer, 'local_officer', o.id, "
            "o.administrative_unit_id, true, now() - interval '1 day' "
            "FROM offices o WHERE o.office_code = 'off-bdo-bhokar'",
            officer=OFFICER,
        )
        close = {"status": "resolved", "reason": "The work is done."}
        officer = api.staff("d001", Role.OFFICER, OFFICER)
        refused = await _call(api, f"/complaints/{case}/status", officer, close)
        assert refused.status_code == 403, refused.text
        supervisor = api.staff(None, Role.SUPERVISOR, SUPERVISOR)
        answer = await _call(api, f"/complaints/{case}/status", supervisor, close)
        # The supervisor of that officer may sign off. Only the citizen's answer is missing.
        assert (answer.status_code, answer.json()["code"]) == (
            409,
            "citizen_confirmation_required",
        )
        # The other tests share this database and expect this officer without a posting.
        await api.sql(
            "DELETE FROM user_assignments WHERE user_actor_id = :officer",
            officer=OFFICER,
        )


async def test_each_desk_stays_inside_its_own_area(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        case = await api.reported(await api.citizen("tal-loha"))
        for headers in (api.staff("d001"), api.staff(None, Role.ADMIN), await api.citizen()):
            answer = await api.http.get("/api/v1/staff/team", headers=headers)
            assert answer.status_code == 403
        water = api.staff("d002", Role.SUPERVISOR, "WATER-HEAD")
        path = f"/district/complaints/{case}"
        assert (await api.http.get(f"/api/v1{path}", headers=water)).status_code == 404
        note = {"text": "Please look at this road today."}
        assert (await _call(api, f"{path}/instructions", water, note)).status_code == 404
        roads = api.staff("d001", Role.SUPERVISOR, "ROADS-HEAD")
        assert (await _call(api, f"{path}/instructions", roads, note)).status_code == 201


async def test_ending_a_posting_gives_open_cases_back(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        admin = api.staff(None, Role.ADMIN, "ADMIN-1")
        case = await api.reported(await api.citizen("tal-loha"))
        unit = await api.unit("gp-ardhapur-sample-01")
        office = await api.sql(
            "SELECT id FROM offices WHERE administrative_unit_id = :unit "
            "AND office_type = 'gram_panchayat_office'",
            unit=UUID(unit),
        )
        made = await _call(
            api,
            "/hierarchy/assignments",
            admin,
            {
                "user_actor_id": "LEAVING-1",
                "canonical_role": "local_officer",
                "office_id": str(office[0][0]),
                "jurisdiction_unit_id": unit,
            },
        )
        assert made.status_code == 201, made.text
        await api.sql(
            "UPDATE complaints SET assigned_officer_id = 'LEAVING-1' WHERE complaint_id = :id",
            id=case,
        )
        ended = await _call(
            api,
            f"/hierarchy/assignments/{made.json()['id']}/revoke",
            admin,
            {"reason": "Moved to another district."},
        )
        assert ended.status_code == 200, ended.text
        assert await _owner(api, case) is None
        history = await api.sql(
            "SELECT action FROM audit_logs WHERE entity_id = :id "
            "AND action = 'case_released_posting_ended'",
            id=case,
        )
        assert len(history) == 1


@pytest.mark.parametrize("channel", ["web", "telegram", "whatsapp", "voice"])
async def test_a_case_from_every_channel_can_be_solved(pg_uri: str, channel: str) -> None:
    async with district(pg_uri) as api:
        supervisor = api.staff(None, Role.SUPERVISOR, SUPERVISOR)
        officer = api.staff("d001", Role.OFFICER, OFFICER)
        case = await api.reported(await api.citizen("tal-loha"))
        await api.sql(
            "UPDATE complaints SET channel = :channel, assigned_officer_id = NULL "
            "WHERE complaint_id = :id",
            channel=channel,
            id=case,
        )
        assert case in _ids((await _get(api, "/staff/team", supervisor))["unassigned"])
        seen = await _get(api, f"/district/complaints/{case}", supervisor)
        assert seen["channel"] == channel
        given = {"department_code": "d001", "officer_id": OFFICER, "reason": "Please repair it."}
        assert (await _call(api, f"/complaints/{case}/assign", supervisor, given)).is_success
        done = {"resolution_summary": "The road crew filled the pothole."}
        fixed = await _call(api, f"/complaints/{case}/propose-resolution", officer, done)
        assert fixed.is_success, fixed.text
        # An officer's report is not a confirmed fix. The citizen still has to say yes.
        rows = await api.sql("SELECT status FROM complaints WHERE complaint_id = :id", id=case)
        assert rows[0][0] == "resolution_proposed"


async def test_supervisor_for_all_departments_reads_cases_without_an_area(pg_uri: str) -> None:
    async with district(pg_uri) as api:
        telegram = (await submit(api.container)).complaint_id
        with_photo = await api.reported(await api.citizen("tal-loha"))
        sensitive = (await submit(api.container, category="c017", user="700101")).complaint_id
        cases = (telegram, with_photo, sensitive)
        for case in cases:
            # Older than the time in which unfinished agent checks keep a case off the list.
            await api.sql(
                "UPDATE agent_jobs SET created_at = now() - interval '1 hour' "
                "WHERE complaint_id = :id",
                id=case,
            )
            await api.sql(
                "UPDATE complaints SET administrative_unit_id = NULL, assigned_office_id = NULL, "
                "assigned_officer_id = NULL WHERE complaint_id = :id",
                id=case,
            )

        async def listed(headers: dict[str, str], query: str = "") -> set[str]:
            page = await _get(api, f"/staff/complaints?limit=200{query}", headers)
            return _ids(page["items"]) & set(cases)

        supervisor = api.staff(None, Role.SUPERVISOR, SUPERVISOR)
        assert await listed(supervisor) == {telegram, with_photo}
        assert await listed(supervisor, "&originating_channel=telegram") == {telegram}
        assert not await listed(api.staff("d001", Role.OFFICER, OFFICER)) & {telegram, sensitive}
        assert await listed(api.staff(None, Role.ADMIN, "ADMIN-1")) == set(cases)
        # The workspace and the staff app list only cases that the person can work on.
        assert not _ids(await _get(api, "/staff/workspace", supervisor)) & set(cases)

        base = f"/staff/complaints/{with_photo}"
        assert (await _get(api, base, supervisor))["can_manage"] is False
        for part in ("work-orders", "proofs", "summary-report", "community", "location-signals"):
            await _get(api, f"{base}/{part}", supervisor)
        await _get(api, f"/complaints/{with_photo}/priority", supervisor)
        photo = await api.http.get(f"/api/v1{base}/photo", headers=supervisor)
        assert photo.status_code == 200
        hidden = await api.http.get(f"/api/v1/staff/complaints/{sensitive}", headers=supervisor)
        assert hidden.status_code == 403

        incident = {
            "title": "Potholes near the market",
            "category_code": "c001",
            "jurisdiction": "Nanded District",
            "locality": "Loha",
            "initial_complaint_id": with_photo,
            "linking_reason": "The same road as before.",
        }
        case = f"/complaints/{with_photo}"
        order = {"title": "Repair the road", "instructions": "Fill holes.", "priority": "normal"}
        refused = [
            await _call(api, path, supervisor, body)
            for path, body in (
                (f"{case}/assign", {"department_code": "d001"}),
                (f"{case}/status", {"status": "under_review", "reason": "Start the work."}),
                (f"{case}/notes", {"body": "Looked at it."}),
                (f"{case}/escalate", {"reason": "Please look at it."}),
                (f"{case}/propose-resolution", {"resolution_summary": "The road is repaired."}),
                (f"{base}/auto-assign", None),
                (f"{base}/work-orders", order),
                ("/incidents", incident),
            )
        ]
        refused.append(
            await api.http.put(
                f"/api/v1{base}/photo/visibility", headers=supervisor, json={"hidden": True}
            )
        )
        refused.append(
            await api.http.post(
                f"/api/v1{case}/proofs",
                headers=supervisor,
                files={"file": ("photo.jpg", jpeg(), "image/jpeg")},
            )
        )
        # A field task and a message to the department belong to the same case.
        roads = api.staff("d001", Role.OFFICER, "OFF-1")
        made = await _call(api, f"{base}/work-orders", roads, order)
        assert made.is_success, made.text
        verify = {"action": "verify", "reason": "Checked on the spot."}
        refused.append(
            await api.http.patch(
                f"/api/v1/staff/work-orders/{made.json()['work_order_id']}",
                headers=supervisor,
                json=verify,
            )
        )
        sent = await _get(
            api, f"/staff/webhooks/deliveries?complaint_id={with_photo}", supervisor
        )
        refused.append(
            await _call(
                api, f"/staff/webhooks/deliveries/{sent[0]['delivery_id']}/retry", supervisor
            )
        )
        now = datetime.now(UTC)
        advice = await api.container.prediction_repository.create_recommendation(
            ProactiveRecommendationRecord(
                recommendation_id=uuid4(),
                recommendation_type=RecommendationType.SLA_RISK_MONITORING,
                target_type=RecommendationTargetType.COMPLAINT,
                target_id=with_photo,
                complaint_id=with_photo,
                department_code="d001",
                risk_level=RiskLevel.HIGH,
                title="Watch this case",
                reason="It may be late.",
                source_component="test",
                created_at=now,
                updated_at=now,
            )
        )
        review = f"/recommendations/{advice.recommendation_id}/review"
        refused.append(await _call(api, review, supervisor, {"decision": "dismissed"}))
        assert [r.status_code for r in refused] == [403] * 13, [r.text for r in refused]

        # With a confirmed area inside the posting the same person works on the case as before.
        placed = await api.reported(await api.citizen("tal-loha"))
        detail = await _get(api, f"/staff/complaints/{placed}", supervisor)
        assert detail["can_manage"] is True
