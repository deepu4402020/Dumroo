"""Negative authentication checks against the disposable in-process app."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacks.common import check, isolated, report


def run():
    print("\n1. Impersonation and replay")
    with isolated() as lab:
        victim = lab.agent("Trusted")
        other = lab.agent("Other")
        before = lab.state(victim)
        other_before = lab.state(other)
        path = "/actions/ping"
        previous_id = 0

        def rejected(response, label, reason):
            nonlocal previous_id
            entry = lab.audit(victim, "POST " + path)
            check(
                response.status_code == 401 and response.json()["detail"] == reason,
                label,
            )
            check(
                entry
                and entry.id > previous_id
                and not entry.accepted
                and entry.reason == reason,
                "Missing rejection audit",
            )
            previous_id = entry.id
            print(f"  {label} -> HTTP 401, {reason} (audit #{entry.id})")

        other_request = other.send(path, {"value": 1}).request
        headers = dict(other_request.headers)
        headers["x-agent-id"] = victim.id
        rejected(
            lab.client.post(path, content=other_request.content, headers=headers),
            "A. Victim ID with another key",
            "Invalid signature",
        )

        valid = victim.send(path, {"value": 1})
        check(valid.status_code == 200, "Original request did not pass")
        original = valid.request
        rejected(
            lab.client.post(path, content=b'{"value": 2}', headers=original.headers),
            "B. Changed signed body",
            "Invalid signature",
        )
        rejected(
            lab.client.send(original), "B. Exact immediate replay", "Replayed request"
        )
        after = lab.state(victim)
        check(
            before == after and not lab.audit(victim, "AUTO_QUARANTINE"),
            "Victim penalized",
        )
        check(lab.state(other) == other_before, "Unauthenticated penalty")
        report("Victim", before, after)
        report("Attacker", other_before, lab.state(other))
        print(
            "  No attributable signer. Penalizing a claimed ID would punish the victim."
        )
        return after


if __name__ == "__main__":
    run()
