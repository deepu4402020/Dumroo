"""Run from the repository root with python -m demos.run_teamwork --mock."""

import argparse
import os
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app
from app.models import database
from demos.agent import DemoAgent


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str
    key_facts: list[str] = Field(min_length=2, max_length=4)


def write(source: str, mock: bool) -> str:
    if mock:
        lines = source.splitlines()
        return Summary(summary=lines[0], key_facts=lines[1:3]).model_dump_json()

    from openai import OpenAI

    response = OpenAI().responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
        instructions=(
            "Extract a summary and two distinct supporting facts. Copy one "
            "complete source line verbatim for each, including punctuation."
        ),
        input=source,
        text={
            "format": {
                "type": "json_schema",
                "name": "summary",
                "schema": Summary.model_json_schema(),
                "strict": True,
            }
        },
        store=False,
    )
    if not response.output_text:
        raise RuntimeError("The model returned no summary")
    return response.output_text


def validate(output: str, source: str) -> tuple[bool, str]:
    try:
        result = Summary.model_validate_json(output)
    except ValidationError as exc:
        return False, f"Schema failed: {exc.errors()[0]['msg']}"
    claims = [result.summary, *result.key_facts]
    lines = {line.strip() for line in source.splitlines() if line.strip()}
    if any(claim not in lines for claim in claims):
        return False, "A claim was not found verbatim in the source"
    if len(set(claims)) != len(claims):
        return False, "Repeated claims"
    return True, "Schema valid and every claim matches a distinct source line"


def teamwork(client, engine, mock):
    coordinator = DemoAgent(
        client,
        engine,
        "Coordinator",
        "alice",
        ["planning"],
        ["agents:discover", "tasks:create", "tasks:review"],
    )
    team = [
        DemoAgent(client, engine, "Writer", "bob", ["summarize"], ["tasks:work"]),
        DemoAgent(client, engine, "Verifier", "cara", ["grounding"], ["tasks:verify"]),
    ]
    directory = {member.id: member for member in team}

    def discover(capability):
        path = f"/agents/discover?capability={capability}&min_reputation=10&exclude_same_owner=true"
        matches = coordinator.call(path, method="GET")
        if not matches:
            raise RuntimeError(f"No active partner for {capability}")
        best = matches[0]
        print(f"Selected {best['name']}: {best['reason']}")
        return directory[best["agent_id"]]

    writer = discover("summarize")
    verifier = discover("grounding")
    source = Path(__file__).with_name("sample_doc.txt").read_text(encoding="utf-8")
    task = coordinator.call(
        "/tasks",
        {"worker_id": writer.id, "verifier_id": verifier.id, "instructions": source},
    )
    path = "/tasks/" + task["task_id"]
    print(task["state"], task["task_id"])
    accepted = writer.call(path + "/accept")
    print(accepted["state"])
    output = write(accepted["instructions"], mock)
    submitted = writer.call(
        path + "/submit",
        {"output": output, "artifact_hash": sha256(output.encode()).hexdigest()},
    )
    print(submitted["state"], output)

    received = verifier.call(path, method="GET")
    digest = sha256(received["output"].encode()).hexdigest()
    valid, reason = validate(received["output"], received["instructions"])
    decision = verifier.call(
        path + ("/verify" if valid else "/reject"),
        {"artifact_hash": digest, "reason": reason},
    )
    print(decision["state"], reason)
    if valid:
        review = coordinator.call(
            path + "/reviews", {"target_id": writer.id, "points": 10}
        )
        print("Writer reputation:", review["reputation_score"])
    return coordinator, writer, verifier, source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mock", action="store_true")
    args = parser.parse_args()
    mock = args.mock or not os.getenv("OPENAI_API_KEY")
    print("Mock writer" if mock else "OpenAI writer")
    with TemporaryDirectory() as folder:
        url = f"sqlite:///{folder}/demo.db"
        engine = database(url)
        try:
            with TestClient(create_app(url)) as client:
                teamwork(client, engine, mock)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
