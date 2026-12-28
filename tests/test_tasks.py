import json
from base64 import b64decode
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import trust
from app.auth import SCOPES
from app.crypto import signing_bytes
from app.main import create_app
from app.models import Agent, Audit, ReputationEvent, Status, Task, database
from demos.agent import DemoAgent
from demos.run_teamwork import validate, write

OUTPUT = "Signed work"
DIGEST = sha256(OUTPUT.encode()).hexdigest()
WORK = {"output": OUTPUT, "artifact_hash": DIGEST}
DECISION = {"artifact_hash": DIGEST, "reason": "Source checked"}


@pytest.fixture
def team(tmp_path):
    url = f"sqlite:///{tmp_path}/test.db"
    engine = database(url)
    with TestClient(create_app(url)) as client:

        def agent(name, owner, skill="write"):
            return DemoAgent(client, engine, name, owner, [skill], list(SCOPES))

        yield (
            engine,
            agent("Coordinator", "alice"),
            agent("Writer", "bob"),
            agent("Verifier", "cara", "verify"),
            agent,
        )
    engine.dispose()


def assign(coordinator, worker, verifier):
    task = coordinator.call(
        "/tasks",
        {
            "instructions": "Extract facts",
            "worker_id": worker.id,
            "verifier_id": verifier.id,
        },
    )
    assert task["state"] == "OPEN"
    return "/tasks/" + task["task_id"]


def submitted(coordinator, worker, verifier):
    path = assign(coordinator, worker, verifier)
    assert worker.call(path + "/accept")["state"] == "ACCEPTED"
    assert worker.call(path + "/submit", WORK)["state"] == "SUBMITTED"
    return path


def test_dual_signed_completion_and_review(team):
    engine, c, w, v, _ = team
    path = submitted(c, w, v)
    assert c.send(path + "/verify", DECISION).status_code == 403
    wrong = {**DECISION, "artifact_hash": "0" * 64}
    assert v.send(path + "/verify", wrong).status_code == 409
    assert v.call(path + "/verify", DECISION)["state"] == "VERIFIED"
    assert v.send(path + "/reject", DECISION).status_code == 409
    with Session(engine) as db:
        task = db.get(Task, path.split("/")[-1])
        for actor, proof, suffix in [
            (w, task.worker_proof, "/submit"),
            (v, task.verifier_proof, "/verify"),
        ]:
            body = b64decode(proof["body"])
            assert json.loads(body)["artifact_hash"] == DIGEST
            message = signing_bytes("POST", path + suffix, body, proof["timestamp"])
            actor.key.public_key().verify(b64decode(proof["signature"]), message)
    review = {"target_id": w.id, "points": 10}
    assert c.call(path + "/reviews", review)["reputation_score"] == 11
    assert c.send(path + "/reviews", {**review, "points": 8}).status_code == 403
    with Session(engine) as db:
        assert db.get(Agent, c.id).reputation_score == 0
        assert db.get(Agent, w.id).reputation_score == 11


def test_role_state_and_hash_checks(team):
    _, c, w, v, _ = team
    path = assign(c, w, v)
    assert v.send(path + "/accept").status_code == 403
    assert w.send(path + "/submit", WORK).status_code == 409
    w.call(path + "/accept")
    assert w.send(path + "/submit", {**WORK, "output": "changed"}).status_code == 400
    assert v.call(path, method="GET")["state"] == "ACCEPTED"


def test_unverified_review_commits_before_403(team):
    engine, c, w, v, _ = team
    path = submitted(c, w, v) + "/reviews"
    response = c.send(path, {"target_id": w.id, "points": 10})
    assert response.status_code == 403
    with Session(engine) as db:
        event = db.scalars(
            select(ReputationEvent).filter_by(kind="SYBIL_ATTEMPT")
        ).one()
        assert event.agent_id == c.id and event.delta == -10
        assert db.get(Agent, c.id).reputation_score == 0
        audit = db.scalars(select(Audit).filter_by(action="SYBIL_ATTEMPT")).one()
        assert audit.verified and not audit.accepted
        assert "Missing verified task" in audit.reason
        assert db.get(Agent, c.id).status == Status.PAUSED
    # The status gate precedes replay detection once quarantine is active.
    blocked = c.client.send(response.request)
    assert blocked.status_code == 403 and "PAUSED" in blocked.text


def test_bad_work(team):
    engine, c, w, v, _ = team
    with Session(engine) as db, db.begin():
        trust.record(db, db.get(Agent, w.id), "BONUS", 10, "Prior contribution")
    path = submitted(c, w, v)
    rejection = {**DECISION, "reason": "Unsupported claim"}
    assert v.call(path + "/reject", rejection)["state"] == "REJECTED"
    assert v.send(path + "/verify", DECISION).status_code == 409
    assert (
        c.send(path + "/reviews", {"target_id": w.id, "points": 5}).status_code == 403
    )
    with Session(engine) as db:
        assert db.get(Agent, w.id).reputation_score == 5
        event = db.scalars(select(ReputationEvent).filter_by(kind="BAD_WORK")).one()
        assert event.delta == -15 and event.task_id == path.split("/")[-1]
        audit = db.scalars(
            select(Audit).filter_by(action="POST " + path + "/reject")
        ).one()
        assert rejection["reason"] in audit.reason


def test_discover(team):
    engine, c, w, v, agent = team
    same = agent("Sibling", "alice")
    leader = agent("Leader", "david")
    other = agent("Other", "eva")
    paused = agent("Paused", "fred")
    path = submitted(c, w, v)
    v.call(path + "/verify", DECISION)
    with Session(engine) as db, db.begin():
        db.get(Agent, paused.id).status = Status.PAUSED
        trust.record(db, db.get(Agent, leader.id), "BONUS", 1, "Prior contribution")
    query = "/agents/discover?capability=write"
    result = c.call(query, method="GET")
    assert [m["agent_id"] for m in result] == [
        leader.id,
        w.id,
        *sorted([same.id, other.id]),
    ]
    assert result[1]["completed_tasks"] == 1
    with Session(engine) as db:
        log = db.scalar(select(Audit).order_by(Audit.id.desc()))
        assert result[1]["reason"] in log.reason
    matches = c.call(query + "&exclude_same_owner=true", method="GET")
    assert [m["agent_id"] for m in matches] == [leader.id, w.id, other.id]
    assert len(c.call(query + "&min_reputation=11", method="GET")) == 1
    signed = c.send(query + "&min_reputation=9", method="GET")
    assert (
        c.client.get(
            query + "&min_reputation=0", headers=signed.request.headers
        ).status_code
        == 401
    )


def test_verifier():
    source = "Summary.\nFirst fact.\nSecond fact."
    output = write(source, True)
    assert validate(output, source)[0]
    assert not validate("{}", source)[0]
    assert not validate(output.replace("First", "Invented"), source)[0]


def test_sdk_writer_offline(monkeypatch):
    import httpx2
    import openai

    source = "Overview.\nOne fact.\nAnother fact."
    output = write(source, True)

    def respond(request):
        assert request.url.path.endswith("/responses")
        body = json.loads(request.content)
        assert body["input"] == source
        assert body["text"]["format"]["strict"] is True
        return httpx2.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "id": "msg_test",
                        "content": [
                            {"type": "output_text", "text": output, "annotations": []}
                        ],
                    }
                ],
            },
        )

    with httpx2.Client(transport=httpx2.MockTransport(respond)) as http:
        sdk = openai.OpenAI(api_key="offline", http_client=http)
        monkeypatch.setattr(openai, "OpenAI", lambda: sdk)
        assert write(source, False) == output
