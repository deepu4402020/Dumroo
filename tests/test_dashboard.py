import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.models import database
from demos.seed_dashboard import seed


@pytest.fixture
def app(tmp_path):
    return create_app(f"sqlite:///{tmp_path}/test.db")


@pytest.fixture
def seeded(app, tmp_path):
    engine = database(f"sqlite:///{tmp_path}/test.db")
    with TestClient(app) as client:
        seed(client, engine)
        seed(client, engine)
        yield client
    engine.dispose()


def test_dashboard_assets_and_empty_database(app):
    with TestClient(app) as client:
        page = client.get("/dashboard")
        assert page.status_code == 200
        assert "text/html" in page.headers["content-type"]
        assert "Agent controls" in page.text
        for asset in ("dashboard.css", "dashboard.js", "mark.svg"):
            assert client.get(f"/static/{asset}").status_code == 200
        overview = client.get("/admin/overview").json()
        assert not overview["agents"] and not overview["audit_log"]


def test_overview(seeded):
    view = seeded.get("/admin/overview").json()
    assert view["summary"] == {
        "total_agents": 4,
        "active": 3,
        "paused": 1,
        "revoked": 0,
        "verified_tasks": 1,
        "blocked_attacks": 2,
    }
    assert [t["state"] for t in view["tasks"]] == ["REJECTED", "VERIFIED"]
    assert all(t["artifact_hash"] and t["verdict_reason"] for t in view["tasks"])
    assert "space station" in view["tasks"][0]["output"]
    assert "space station" not in view["tasks"][0]["instructions"]
    assert "42 bicycles" in view["tasks"][1]["output"]
    assert view["tasks"][1]["worker"] == "Writer"
    assert view["tasks"][1]["verifier"] == "Verifier"
    assert view["agents"][-1]["violation_count"] == 1
    assert view["agents"][1]["permissions"] == ["tasks:work"]
    assert view["agents"][1]["reputation_score"] == 11
    assert view["audit_log"][0]["http_status"] == 401
    assert any(a["action"] == "AUTO_QUARANTINE" for a in view["audit_log"])
    assert view["reputation_events"][0]["kind"] == "BAD_WORK"
    for collection in ("audit_log", "reputation_events"):
        ids = [row["id"] for row in view[collection]]
        assert ids == sorted(ids, reverse=True)
    assert seeded.get("/admin/overview").json() == view


def test_status_changes_and_permanent_revocation(seeded):
    def overview():
        return seeded.get("/admin/overview").json()

    agent = overview()["agents"][-1]
    url = f"/admin/agents/{agent['agent_id']}/status"
    assert seeded.post(url, json={"status": "ACTIVE", "reason": " "}).status_code == 422
    for state in ("ACTIVE", "PAUSED", "REVOKED"):
        reason = f"Operator requested {state}"
        result = seeded.post(url, json={"status": state, "reason": reason})
        assert result.status_code == 200 and result.json()["status"] == state
        view = overview()
        assert view["agents"][-1]["status"] == state
        assert view["agents"][-1]["violation_count"] == 0
        audit = view["audit_log"][0]
        assert audit["actor"] == "local-admin" and audit["accepted"]
        assert reason in audit["reason"]
    denied = seeded.post(url, json={"status": "ACTIVE", "reason": "Try to undo"})
    assert denied.status_code == 409
    assert overview()["agents"][-1]["status"] == "REVOKED"
    assert not overview()["audit_log"][0]["accepted"]
    assert (
        sum(e["kind"] == "ADMIN_RESUME" for e in overview()["reputation_events"]) == 1
    )


@pytest.mark.parametrize("address", ["127.0.0.1", "::1", "testclient"])
def test_local_only(app, address):
    with TestClient(app, client=(address, 4000)) as client:
        assert client.get("/admin/overview").status_code == 200
        url = "/admin/agents/unknown/status"
        change = {"status": "PAUSED", "reason": "Local check"}
        assert client.post(url, json=change).status_code == 404
        assert (
            client.post(
                url, json=change, headers={"Origin": "https://example.org"}
            ).status_code
            == 403
        )
        assert (
            client.get("/admin/overview", headers={"Host": "example.org"}).status_code
            == 403
        )


def test_remote_client_denied(app):
    with TestClient(
        app, client=("192.0.2.8", 4000), headers={"X-Forwarded-For": "127.0.0.1"}
    ) as client:
        assert client.get("/admin/overview").status_code == 403
        assert client.get("/dashboard").status_code == 403
        assert (
            client.post(
                "/admin/agents/abc/status", json={"status": "PAUSED", "reason": "test"}
            ).status_code
            == 403
        )
