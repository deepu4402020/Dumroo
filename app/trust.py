"""Call inside a serialized transaction, after authenticating the reviewer."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Agent, Audit, ReputationEvent, Status

BASELINE = 10
OWNER_CAP = 10
QUARANTINE_VIOLATION_LIMIT = 2
VIOLATIONS = ("SYBIL_ATTEMPT", "BAD_WORK")


def violation_count(db: Session, agent_id: str) -> int:
    history = ReputationEvent.agent_id == agent_id
    resumed = (
        db.scalar(
            select(func.max(ReputationEvent.id)).where(
                history, ReputationEvent.kind == "ADMIN_RESUME"
            )
        )
        or 0
    )
    return db.scalar(
        select(func.count(ReputationEvent.id)).where(
            history, ReputationEvent.id > resumed, ReputationEvent.kind.in_(VIOLATIONS)
        )
    )


def check_quarantine(db: Session, agent: Agent, kind: str, reason: str):
    """Count violations since the last human resume, preserving all history."""
    if agent.status != Status.ACTIVE or kind == "ADMIN_RESUME":
        return

    triggers = []
    if agent.reputation_score <= 0:
        triggers.append("reputation_score <= 0")
    if kind in VIOLATIONS:
        db.flush()
        count = violation_count(db, agent.agent_id)
        if count >= QUARANTINE_VIOLATION_LIMIT:
            triggers.append(
                f"{count} violations since registration or resume (limit {QUARANTINE_VIOLATION_LIMIT})"
            )

    if triggers:
        agent.status = Status.PAUSED
        db.add(
            Audit(
                actor=agent.agent_id,
                action="AUTO_QUARANTINE",
                reason=f"{', '.join(triggers)} after {kind}: {reason}",
                accepted=True,
                verified=False,
            )
        )


def record(db: Session, agent: Agent, kind: str, delta: float, reason: str, **source):
    """Store the applied delta so summing the ledger reproduces the cached score."""
    db.flush()
    total = (
        db.scalar(
            select(func.sum(ReputationEvent.delta)).where(
                ReputationEvent.agent_id == agent.agent_id
            )
        )
        or 0
    )
    agent.reputation_score = min(100, max(0, total + delta))
    db.add(
        ReputationEvent(
            agent_id=agent.agent_id,
            kind=kind,
            reason=reason,
            delta=agent.reputation_score - total,
            **source,
        )
    )
    check_quarantine(db, agent, kind, reason)


@dataclass(frozen=True)
class VerifiedCompletion:
    """Trusted participants of a dual-signed task."""

    task_id: str
    participants: frozenset[str]


def apply_review(
    db: Session,
    reviewer: Agent,
    target: Agent,
    task_id: str,
    completion: VerifiedCompletion | None,
    points: float,
) -> bool:
    """Internal only. Commit rejected attempts too, to preserve the penalty."""
    if not -10 <= points <= 10:
        raise ValueError("Review points must be between -10 and 10")

    reviews = select(ReputationEvent).where(
        ReputationEvent.agent_id == target.agent_id, ReputationEvent.kind == "REVIEW"
    )
    if reviewer.agent_id == target.agent_id:
        reason = "Self-review"
    elif reviewer.owner_id == target.owner_id:
        reason = "Same-owner review"
    elif (
        not completion
        or completion.task_id != task_id
        or not {reviewer.agent_id, target.agent_id} <= completion.participants
    ):
        reason = "Missing verified task completion"
    elif db.scalar(
        select(ReputationEvent).filter_by(
            kind="REVIEW", reviewer_id=reviewer.agent_id, task_id=task_id
        )
    ):
        reason = "Duplicate review"
    else:
        used = sum(
            abs(row.delta)
            for row in db.scalars(reviews.filter_by(reviewer_owner=reviewer.owner_id))
        )
        weight = max(0.05, reviewer.reputation_score / 100)
        remaining = max(0, OWNER_CAP - used)
        delta = max(-remaining, min(remaining, points * weight))
        record(
            db,
            target,
            "REVIEW",
            delta,
            f"points={points}, weight={weight}",
            reviewer_id=reviewer.agent_id,
            reviewer_owner=reviewer.owner_id,
            task_id=task_id,
        )
        db.add(
            Audit(
                actor=reviewer.agent_id,
                action="REVIEW",
                accepted=True,
                verified=True,
                reason=f"Target {target.agent_id}, task {task_id}",
            )
        )
        return True

    detail = f"{reason}, target {target.agent_id}, task {task_id}"
    db.add(
        Audit(
            actor=reviewer.agent_id,
            action="SYBIL_ATTEMPT",
            reason=detail,
            accepted=False,
            verified=True,
        )
    )
    record(db, reviewer, "SYBIL_ATTEMPT", -10, detail)
    return False
