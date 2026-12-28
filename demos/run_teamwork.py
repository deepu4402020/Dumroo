"""Run from the repository root with python -m demos.run_teamwork --mock."""

import argparse
import re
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


def write(source: str) -> str:
    """Extract the lead and prefer quantified outcomes over dates or background."""
    lines = list(
        dict.fromkeys(line.strip() for line in source.splitlines() if line.strip())
    )
    if len(lines) < 3:
        raise ValueError("Need a lead and at least two distinct supporting lines")

    def relevance(line: str) -> int:
        if re.search(r"\b\d+\s+[a-z]+", line):
            return 2
        return int(any(char.isdigit() for char in line))

    facts = sorted(lines[1:], key=relevance, reverse=True)[:2]
    return Summary(summary=lines[0], key_facts=facts).model_dump_json()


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


def teamwork(client, engine):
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

    def discover(capability, permission):
        path = f"/agents/discover?capability={capability}&min_reputation=10&exclude_same_owner=true"
        path += f"&required_permission={permission}"
        matches = coordinator.call(path, method="GET")
        if not matches:
            raise RuntimeError(f"No active partner for {capability}")
        best = matches[0]
        print(f"Selected {best['name']}: {best['reason']}")
        return directory[best["agent_id"]], best["reputation_score"]

    print("Coordinator seeks independent partners for a library report.")
    writer, submitted_score = discover("summarize", "tasks:work")
    verifier, _ = discover("grounding", "tasks:verify")
    source = Path(__file__).with_name("sample_doc.txt").read_text(encoding="utf-8")
    task = coordinator.call(
        "/tasks",
        {"worker_id": writer.id, "verifier_id": verifier.id, "instructions": source},
    )
    path = "/tasks/" + task["task_id"]
    print(task["state"], task["task_id"])
    accepted = writer.call(path + "/accept")
    print(accepted["state"])
    output = write(accepted["instructions"])
    submitted = writer.call(
        path + "/submit",
        {"output": output, "artifact_hash": sha256(output.encode()).hexdigest()},
    )
    print(submitted["state"], "Writer signed", submitted["artifact_hash"][:16])
    summary = Summary.model_validate_json(output)
    print("Summary:", summary.summary)
    for fact in summary.key_facts:
        print("Fact:", fact)

    received = verifier.call(path, method="GET")
    digest = sha256(received["output"].encode()).hexdigest()
    valid, reason = validate(received["output"], received["instructions"])
    decision = verifier.call(
        path + ("/verify" if valid else "/reject"),
        {"artifact_hash": digest, "reason": reason},
    )
    print(decision["state"], reason)
    if decision["state"] != "VERIFIED" or decision["artifact_hash"] != digest:
        raise RuntimeError("Task did not pass verification")
    print("Verifier signed", digest[:16])
    review = coordinator.call(path + "/reviews", {"target_id": writer.id, "points": 10})
    print("Writer reputation:", submitted_score, "->", review["reputation_score"])
    return coordinator, writer, verifier, source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mock", action="store_true", help="Compatibility flag. All runs are offline."
    )
    parser.parse_args()
    with TemporaryDirectory() as folder:
        url = f"sqlite:///{folder}/demo.db"
        engine = database(url)
        try:
            with TestClient(create_app(url)) as client:
                teamwork(client, engine)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
