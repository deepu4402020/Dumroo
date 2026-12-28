import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import admin, trust
from app.main import create_app
from app.models import Agent, Audit, ReputationEvent, Status, database
from attacks import attack_bad_work, attack_fake_reviews, attack_impersonation
from attacks.common import Lab


@pytest.fixture
def lab(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    engine = database()
    with TestClient(create_app()) as client:
        yield Lab(client, engine)
    engine.dispose()


def test_impersonation_preserves_victim(capsys):
    assert attack_impersonation.run() == (10, "ACTIVE")
    output = capsys.readouterr().out
    assert output.count("HTTP 401") == 3
    assert output.count("Invalid signature") == 2
    assert "Replayed request" in output
    assert "Attacker: 10 ACTIVE -> 10 ACTIVE" in output


def test_four_review_penalties_and_residual_risk():
    paused, gains = attack_fake_reviews.run()
    assert paused == ((1, "PAUSED"), (1, "PAUSED"))
    assert gains == ((11, "ACTIVE"), (20, "ACTIVE"))


def test_bad_work_blocks_pending_acceptance():
    assert attack_bad_work.run() == (0, "PAUSED")


def resume(monkeypatch, member):
    monkeypatch.setattr(sys, "argv", ["admin", "status", member.id, "ACTIVE"])
    admin.main()


def test_floor_quarantine_and_human_recovery(lab, monkeypatch):
    reviewer = lab.agent("Reviewer")
    response = reviewer.send(
        "/tasks/unknown/reviews", {"target_id": reviewer.id, "points": 10}
    )
    assert response.status_code == 403
    assert lab.state(reviewer) == (0, "PAUSED")
    assert (
        "reputation_score <= 0 after SYBIL_ATTEMPT"
        in lab.audit(reviewer, "AUTO_QUARANTINE").reason
    )
    assert reviewer.send("/actions/ping").status_code == 403
    resume(monkeypatch, reviewer)
    assert lab.state(reviewer) == (0, "ACTIVE")
    assert reviewer.send("/actions/ping").status_code == 200
    replay = lab.client.send(response.request)
    assert replay.status_code == 401 and "Replayed request" in replay.text
    assert len(lab.events(reviewer, "SYBIL_ATTEMPT")) == 1


def test_mixed_violations_reset_only_on_resume(lab, monkeypatch):
    member = lab.agent("Worker")

    def record(kind, delta):
        with Session(lab.engine) as db, db.begin():
            trust.record(db, db.get(Agent, member.id), kind, delta, "test event")

    record("PRIOR_WORK", 60)
    record("BAD_WORK", -15)
    assert lab.state(member) == (55, "ACTIVE")
    record("SYBIL_ATTEMPT", -10)
    assert lab.state(member) == (45, "PAUSED")
    assert "2 violations" in lab.audit(member, "AUTO_QUARANTINE").reason
    record("REVIEW", 1)
    assert lab.state(member) == (46, "PAUSED")
    resume(monkeypatch, member)
    record("BAD_WORK", -15)
    assert lab.state(member) == (31, "ACTIVE")
    record("BAD_WORK", -15)
    assert lab.state(member) == (16, "PAUSED")
    with Session(lab.engine) as db:
        assert (
            len(db.scalars(select(Audit).filter_by(action="AUTO_QUARANTINE")).all())
            == 2
        )
        assert (
            db.scalar(select(ReputationEvent).filter_by(kind="ADMIN_RESUME")).delta == 0
        )


def test_configurable_limit_and_revocation(lab, monkeypatch):
    monkeypatch.setattr(trust, "QUARANTINE_VIOLATION_LIMIT", 1)
    member = lab.agent("Worker")
    with Session(lab.engine) as db, db.begin():
        agent = db.get(Agent, member.id)
        trust.record(db, agent, "PRIOR_WORK", 30, "Prior work")
        trust.record(db, agent, "BAD_WORK", -15, "Invalid schema")
    assert lab.state(member) == (25, "PAUSED")
    monkeypatch.setattr(sys, "argv", ["admin", "status", member.id, "REVOKED"])
    admin.main()
    with pytest.raises(SystemExit):
        resume(monkeypatch, member)
    assert lab.state(member) == (25, Status.REVOKED)
