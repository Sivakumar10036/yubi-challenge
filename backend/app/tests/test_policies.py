"""Policy CRUD, immutable versioning, validation, and RBAC tests."""

import httpx
import pytest

from app.tests.conftest import register_and_login


@pytest.mark.anyio
async def test_policy_crud_versioning_and_immutability(client: httpx.AsyncClient):
    _, admin_token = await register_and_login(
        client,
        full_name="Policy Admin",
        email="policy_admin@example.com",
        role="admin",
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    # Seeded policies from Alembic 0002 should be visible
    seeded = await client.get("/api/v1/policies?page_size=50", headers=headers)
    assert seeded.status_code == 200
    assert seeded.json()["total"] == 7

    # Create custom policy (v1)
    create_resp = await client.post(
        "/api/v1/policies",
        json={
            "code": "CUSTOM_FEE_WAIVER",
            "name": "Fee Waiver Guarantee Policy",
            "description": "Prohibits unauthorized fee waiver promises.",
            "category": "unauthorized_commitment",
            "default_severity": "medium",
            "rule_id": "unauthorized_commitment",
            "rule_configuration": {
                "required_authorization": "fee_waiver_authority",
                "commitment_patterns": [r"\bwaive\s+all\s+fees\b"],
            },
            "is_active": True,
        },
        headers=headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    policy = create_resp.json()
    policy_id = policy["id"]
    v1 = policy["current_version"]
    assert v1["version_number"] == 1
    assert v1["severity"] == "medium"
    assert v1["rule_configuration"]["required_authorization"] == "fee_waiver_authority"

    # Update policy -> creates v2, leaves v1 untouched
    update_resp = await client.put(
        f"/api/v1/policies/{policy_id}",
        json={
            "default_severity": "critical",
            "rule_configuration": {
                "required_authorization": "senior_fee_waiver_authority",
                "commitment_patterns": [r"\bwaive\s+all\s+fees\b", r"\brefund\s+everything\b"],
            },
        },
        headers=headers,
    )
    assert update_resp.status_code == 200
    updated = update_resp.json()
    v2 = updated["current_version"]
    assert v2["version_number"] == 2
    assert v2["severity"] == "critical"
    assert v2["id"] != v1["id"]

    # Historical v1 must remain intact
    versions_resp = await client.get(f"/api/v1/policies/{policy_id}/versions", headers=headers)
    assert versions_resp.status_code == 200
    versions = versions_resp.json()["items"]
    assert [v["version_number"] for v in versions] == [2, 1]

    v1_fetch = await client.get(f"/api/v1/policies/{policy_id}/versions/{v1['id']}", headers=headers)
    assert v1_fetch.status_code == 200
    assert v1_fetch.json()["severity"] == "medium"
    assert v1_fetch.json()["rule_configuration"]["required_authorization"] == "fee_waiver_authority"

    # Disable policy without modifying versions
    disable_resp = await client.put(
        f"/api/v1/policies/{policy_id}",
        json={"is_active": False},
        headers=headers,
    )
    assert disable_resp.status_code == 200
    assert disable_resp.json()["is_active"] is False
    assert disable_resp.json()["current_version"]["version_number"] == 2


@pytest.mark.anyio
async def test_policy_validation_and_rbac(client: httpx.AsyncClient):
    _, admin_token = await register_and_login(
        client,
        full_name="Admin User",
        email="p_admin@example.com",
        role="admin",
    )
    _, auditor_token = await register_and_login(
        client,
        full_name="Auditor User",
        email="p_auditor@example.com",
        role="auditor",
    )
    _, reviewer_token = await register_and_login(
        client,
        full_name="Reviewer User",
        email="p_reviewer@example.com",
        role="reviewer",
    )

    # Non-admins cannot create policies
    for token in (auditor_token, reviewer_token):
        resp = await client.post(
            "/api/v1/policies",
            json={
                "code": "TEST_POLICY",
                "name": "Test Policy",
                "description": "Blocked for non-admin.",
                "category": "privacy_violation",
                "default_severity": "high",
                "rule_id": "privacy_sensitive_disclosure",
                "rule_configuration": {},
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 403

    # Unknown rule_id rejected
    bad_rule = await client.post(
        "/api/v1/policies",
        json={
            "code": "BAD_RULE_POLICY",
            "name": "Invalid Rule",
            "description": "Unknown rule id test.",
            "category": "privacy_violation",
            "default_severity": "high",
            "rule_id": "non_existent_rule",
            "rule_configuration": {},
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_rule.status_code == 422
    assert bad_rule.json()["error"]["code"] == "UNKNOWN_RULE_ID"

    # Invalid regex rejected
    bad_regex = await client.post(
        "/api/v1/policies",
        json={
            "code": "BAD_REGEX_POLICY",
            "name": "Bad Regex",
            "description": "Broken regex pattern test.",
            "category": "unauthorized_commitment",
            "default_severity": "high",
            "rule_id": "unauthorized_commitment",
            "rule_configuration": {"commitment_patterns": ["[unclosed-group"]},
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert bad_regex.status_code == 422
    assert bad_regex.json()["error"]["code"] == "INVALID_RULE_CONFIGURATION"

    # Reviewers/Auditors can read policies
    read_resp = await client.get(
        "/api/v1/policies?category=privacy_violation",
        headers={"Authorization": f"Bearer {reviewer_token}"},
    )
    assert read_resp.status_code == 200
    assert read_resp.json()["total"] >= 1
