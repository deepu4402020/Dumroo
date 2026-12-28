import base64
import json
import sys
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import admin, crypto
from app.main import create_app
from app.models import Agent, Audit, ReputationEvent, database

PING = "/actions/ping"


def b64(raw):
    return base64.b64encode(raw).decode()


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    key = Ed25519PrivateKey.generate()
    public = b64(key.public_key().public_bytes_raw())
    actor = crypto.identity(public)
    engine = database()

    def command(*args):
        monkeypatch.setattr(sys, "argv", ["admin", *args])
        admin.main()

    command("approve", "alice", public, "--ping")
    with TestClient(create_app()) as client:

        def send(path=PING, body=b"", offset=0, signer=key, sent=None):
            stamp = str(int(time.time()) + offset)
            message = b"POST\n" + path.encode() + b"\n" + body + b"\n" + stamp.encode()
            headers = {
                "Content-Type": "application/json",
                "X-Agent-ID": actor,
                "X-Timestamp": stamp,
                "X-Signature": b64(signer.sign(message)),
            }
            return client.post(
                path, content=body if sent is None else sent, headers=headers
            )

        def register(owner="alice", **kwargs):
            body = json.dumps(
                {
                    "name": "Scout",
                    "owner_id": owner,
                    "public_key": public,
                    "capabilities": ["search"],
                }
            ).encode()
            return send("/agents", body, **kwargs)

        def last():
            with Session(engine) as db:
                return db.scalar(select(Audit).order_by(Audit.id.desc()))

        yield register, send, last, command, actor, engine
    engine.dispose()


def test_registration(api):
    register, send, last, _, actor, engine = api
    assert register(signer=Ed25519PrivateKey.generate()).status_code == 401
    assert not last().verified
    assert register("mallory").status_code == 403
    assert last().verified and not last().accepted
    response = register()
    assert response.status_code == 201
    profile = response.json()
    assert profile["agent_id"] == actor
    assert profile["status"] == "ACTIVE"
    assert profile["reputation_score"] == 10
    assert profile["permissions"] == ["actions:ping"]
    with Session(engine) as db:
        assert db.get(Agent, actor).public_key == profile["public_key"]
        assert db.scalar(select(ReputationEvent)).delta == 10
    assert send().json() == {"agent_id": actor, "reply": "pong"}
    assert last().accepted and last().verified


@pytest.mark.parametrize("case", ["forged", "tampered", "expired", "future", "repeat"])
def test_rejections(api, case, monkeypatch):
    register, send, last, _, actor, _ = api
    monkeypatch.setattr(time, "time", lambda: 1800000000)
    assert register().status_code == 201
    if case == "repeat":
        assert send().status_code == 200
    kwargs = {
        "forged": {"signer": Ed25519PrivateKey.generate()},
        "tampered": {"body": b"{}", "sent": b'{"changed":true}'},
        "expired": {"offset": -61},
        "future": {"offset": 61},
        "repeat": {},
    }
    response = send(**kwargs[case])
    assert response.status_code == 401
    row = last()
    assert row.actor == actor and not row.accepted
    assert row.reason == response.json()["detail"]
    assert row.verified == (case == "repeat")


@pytest.mark.parametrize("status", ["PAUSED", "REVOKED"])
def test_kill_switch(api, status):
    register, send, last, command, actor, _ = api
    assert register().status_code == 201
    assert send().status_code == 200
    command("status", actor, status)
    assert send(offset=1).status_code == 403
    assert status in last().reason and not last().accepted
    if status == "REVOKED":
        with pytest.raises(SystemExit):
            command("status", actor, "ACTIVE")
    else:
        command("status", actor, "ACTIVE")
        assert send(offset=2).status_code == 200
