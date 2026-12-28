"""Run all three offline simulations and fail the process if any check fails."""

import logging
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from attacks import attack_bad_work, attack_fake_reviews, attack_impersonation

logger = logging.getLogger(__name__)


def main():
    cases = [
        (
            "Impersonation",
            attack_impersonation.run,
            "Victim unchanged, 3 requests rejected",
        ),
        (
            "Fake reviews",
            attack_fake_reviews.run,
            "4 blocked, collusion passed up to owner cap",
        ),
        ("Bad work", attack_bad_work.run, "Rejected, writer paused, next job blocked"),
    ]
    rows = []
    for name, run, outcome in cases:
        try:
            run()
        except Exception as error:
            logger.exception("%s simulation failed", name)
            rows.append((name, "FAIL", f"{type(error).__name__}: {error}"))
        else:
            rows.append((name, "PASS", outcome))
    print(f"\n{'Simulation':<18} | Result | Outcome")
    print("-" * 72)
    for name, status, detail in rows:
        print(f"{name:<18} | {status:<6} | {detail}")
    print(
        "PASS means the checks matched expectations. Cross-owner collusion remains possible."
    )
    return int(any(status == "FAIL" for _, status, _ in rows))


if __name__ == "__main__":
    sys.exit(main())
