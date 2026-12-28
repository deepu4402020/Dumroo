"""Exercise review eligibility and demonstrate the limits of owner approval."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.trust import OWNER_CAP
from attacks.common import check, isolated, report, submit


def assign(requester, worker, label):
    task = requester.call(
        "/tasks",
        {"worker_id": worker.id, "instructions": f"Uppercase this text: {label}"},
    )
    return "/tasks/" + task["task_id"]


def complete(requester, worker, label):
    path = assign(requester, worker, label)
    result = submit(worker, path, label.upper())
    check(result["output"] == label.upper(), "Incorrect uppercase output")
    requester.call(
        path + "/verify",
        {
            "artifact_hash": result["artifact_hash"],
            "reason": "Uppercase output matches input",
        },
    )
    return path


def maximum_review(reviewer, target, path):
    reviewer.call(path + "/reviews", {"target_id": target.id, "points": 10})


def invalid_review(lab, reviewer, target, path, expected):
    before = lab.state(reviewer)
    response = reviewer.send(path + "/reviews", {"target_id": target.id, "points": 9})
    after = lab.state(reviewer)
    events = lab.events(reviewer, "SYBIL_ATTEMPT")
    audit = lab.audit(reviewer, "SYBIL_ATTEMPT")
    check(response.status_code == 403 and audit and expected in audit.reason, expected)
    check(events[-1].delta == -10 and after[0] == before[0] - 10, "Missing penalty")
    print(f"  {expected} -> HTTP 403, SYBIL_ATTEMPT -10")
    report("Reviewer", before, after)
    if len(events) == 2:
        pause = lab.audit(reviewer, "AUTO_QUARANTINE")
        check(
            after == (1, "PAUSED") and pause and "2 violations" in pause.reason,
            "Expected quarantine before zero",
        )
        print("  AUTO_QUARANTINE:", pause.reason.split(" after ")[0])
        blocked = reviewer.send("/actions/ping")
        check(blocked.status_code == 403 and "PAUSED" in blocked.text, "Still active")


def blocked_reviews(lab):
    print(
        "  A. Two reviewers earn 21 points each through 11 prior verified jobs apiece."
    )
    first = lab.agent("Reviewer A")
    second = lab.agent("Reviewer B")
    for i in range(11):
        customer = lab.agent(f"Customer {i}")
        for worker in (first, second):
            path = complete(customer, worker, f"job {i}")
            maximum_review(customer, worker, path)

    sibling = lab.agent("Sockpuppet", owner="Reviewer A")
    path = complete(first, sibling, "same owner")
    invalid_review(lab, first, first, path, "Self-review")
    invalid_review(lab, first, sibling, path, "Same-owner review")

    worker = lab.agent("Independent worker")
    path = complete(second, worker, "completed")
    maximum_review(second, worker, path)
    invalid_review(lab, second, worker, path, "Duplicate review")
    pending = assign(second, worker, "unfinished")
    invalid_review(lab, second, worker, pending, "Missing verified task completion")
    return lab.state(first), lab.state(second)


def collusion(lab):
    print("  B. Two approved owners collude on real signed jobs.")
    reviewer, worker = lab.agent("Owner X"), lab.agent("Owner Y")
    before = lab.state(worker)
    reviewer_before = lab.state(reviewer)
    for i in range(OWNER_CAP + 1):
        path = complete(reviewer, worker, f"collusion example {i}")
        maximum_review(reviewer, worker, path)
        if i == 0:
            first = lab.state(worker)
            check(first[0] == before[0] + 1, "Unexpected new reviewer impact")
            report("5-star equivalent (+10 x 0.10)", before, first)
    after = lab.state(worker)
    check(
        after[0] == before[0] + OWNER_CAP
        and lab.events(worker, "REVIEW")[-1].delta == 0,
        "Owner cap failed",
    )
    report("Colluding reviewer", reviewer_before, lab.state(reviewer))
    report(f"After {OWNER_CAP + 1} reviews (OWNER_CAP={OWNER_CAP})", before, after)
    print(
        "  Residual risk: approved owners can collude. Each additional owner can add more points."
    )
    return first, after


def run():
    print("\n2. Fake reviews")
    with isolated() as lab:
        return blocked_reviews(lab), collusion(lab)


if __name__ == "__main__":
    run()
