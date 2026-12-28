"""Populate an empty local AgentNet database without contacting external services."""

import sys
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from time import time

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.crypto import signing_bytes
from app.main import create_app
from app.models import Agent, database
from demos.agent import DemoAgent
from demos.run_teamwork import Summary, teamwork, validate


def seed(client, engine):
    with Session(engine) as db:
        if db.scalar(select(Agent.agent_id).limit(1)):
            print("Existing agents found. Leaving agentnet.db unchanged.")
            return

    coordinator, writer, verifier, source = teamwork(client, engine, mock=True)
    rogue = DemoAgent(
        client, engine, "Rogue Writer", "drew", ["summarize"], ["tasks:work"]
    )
    task = coordinator.call(
        "/tasks",
        {"worker_id": rogue.id, "verifier_id": verifier.id, "instructions": source},
    )
    path = "/tasks/" + task["task_id"]
    rogue.call(path + "/accept")
    output = Summary(
        summary="The library opened a space station.",
        key_facts=source.splitlines()[1:3],
    ).model_dump_json()
    rogue.call(
        path + "/submit",
        {"output": output, "artifact_hash": sha256(output.encode()).hexdigest()},
    )
    received = verifier.call(path, method="GET")
    valid, reason = validate(received["output"], received["instructions"])
    if valid:
        raise RuntimeError("Expected the verifier to reject an unsupported claim")
    verifier.call(
        path + "/reject", {"artifact_hash": received["artifact_hash"], "reason": reason}
    )

    # Negative test: a different key cannot sign for the Writer.
    stamp = str(int(time()))
    message = signing_bytes("POST", "/actions/ping", b"", stamp)
    response = client.post(
        "/actions/ping",
        headers={
            "X-Agent-ID": writer.id,
            "X-Timestamp": stamp,
            "X-Signature": b64encode(rogue.key.sign(message)).decode(),
        },
    )
    if response.status_code != 401:
        raise RuntimeError("Expected impersonation to be rejected")
    print("Seeded 4 agents, 2 tasks, a quarantine and a blocked signature.")


def main():
    engine = database()
    try:
        with TestClient(create_app()) as client:
            seed(client, engine)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
