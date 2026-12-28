"""Submit invented facts to the same deterministic verifier used in the demo."""

import json
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacks.common import check, isolated, report, submit
from demos.run_teamwork import validate


def run():
    print("\n3. Bad work")
    with isolated() as lab:
        coordinator = lab.agent("Coordinator")
        writer = lab.agent("Bad writer", skill="summarize")
        verifier = lab.agent("Verifier")
        before = lab.state(writer)
        matches = coordinator.call(
            "/agents/discover?capability=summarize", method="GET"
        )
        check(matches[0]["agent_id"] == writer.id, "Writer missing from discovery")
        print("  Discovered:", matches[0]["reason"])
        source = (
            Path(__file__).resolve().parents[1] / "demos/sample_doc.txt"
        ).read_text(encoding="utf-8")

        def assign(text):
            task = coordinator.call(
                "/tasks",
                {
                    "worker_id": matches[0]["agent_id"],
                    "verifier_id": verifier.id,
                    "instructions": text,
                },
            )
            return "/tasks/" + task["task_id"]

        path = assign(source)
        # Queue both while active to test the acceptance gate after quarantine.
        queued = assign("Follow-up summary\n" + source)
        output = json.dumps(
            {
                "summary": "The library built a space station.",
                "key_facts": ["It cost $90 million.", "It launched in May."],
            }
        )
        submit(writer, path, output)
        task = verifier.call(path, method="GET")
        valid, reason = validate(task["output"], task["instructions"])
        check(not valid and "verbatim" in reason, "Verifier missed invented claims")
        result = verifier.call(
            path + "/reject", {"reason": reason, "artifact_hash": task["artifact_hash"]}
        )
        check(result["state"] == "REJECTED", "Expected rejection")
        check(
            reason in lab.audit(verifier, "POST " + path + "/reject").reason,
            "Missing rejection reason",
        )
        after = lab.state(writer)
        penalty = lab.events(writer, "BAD_WORK")
        pause = lab.audit(writer, "AUTO_QUARANTINE")
        check(
            len(penalty) == 1 and penalty[0].delta == -10 and after == (0, "PAUSED"),
            "Penalty failed",
        )
        check(pause and "reputation_score <= 0" in pause.reason, "Missing quarantine")
        blocked = writer.send(queued + "/accept")
        check(
            blocked.status_code == 403 and "PAUSED" in blocked.text,
            "Worker accepted second job",
        )
        check(
            coordinator.call(queued, method="GET")["state"] == "OPEN",
            "Second job changed",
        )
        print(f"  Invented facts -> REJECTED: {reason}")
        print("  BAD_WORK -15 (applied -10 at score floor)")
        report("Writer", before, after)
        print("  AUTO_QUARANTINE:", pause.reason)
        print("  Accept queued job -> HTTP 403, task remains OPEN")
        return after


if __name__ == "__main__":
    run()
