import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Agent, Audit, Enrollment, ReputationEvent, database, initialize
from app.trust import VerifiedCompletion, apply_review, record


@pytest.fixture
def db():
    engine = database("sqlite://")
    initialize(engine)
    with Session(engine) as session:
        for name, owner in [("a", "alice"), ("b", "bob"), ("c", "alice")]:
            session.add(Enrollment(public_key=name, owner_id=owner, permissions=[]))
            session.flush()
            agent = Agent(
                agent_id=name,
                name=name,
                public_key=name,
                owner_id=owner,
                capabilities=[],
                permissions=[],
            )
            session.add(agent)
            record(session, agent, "REGISTRATION", 10, "Initial reputation")
        session.commit()
        yield session
    engine.dispose()


def review(db, actor="a", target="b", task="1", verified=True):
    completion = (
        VerifiedCompletion(task, frozenset([actor, target])) if verified else None
    )
    return apply_review(
        db, db.get(Agent, actor), db.get(Agent, target), task, completion, 10
    )


@pytest.mark.parametrize("case", ["self", "same owner", "duplicate", "unverified"])
def test_penalty(db, case):
    if case == "duplicate":
        assert review(db)
    target = {"self": "a", "same owner": "c"}.get(case, "b")
    assert not review(db, target=target, verified=case != "unverified")
    db.commit()
    assert db.get(Agent, "a").reputation_score == 0
    event = db.scalar(select(ReputationEvent).filter_by(kind="SYBIL_ATTEMPT"))
    assert event.agent_id == "a" and event.delta == -10
    audit = db.scalar(select(Audit).filter_by(action="SYBIL_ATTEMPT"))
    assert audit.actor == "a" and audit.verified and not audit.accepted


def test_weight_and_shared_owner_cap(db):
    assert review(db)
    assert db.get(Agent, "b").reputation_score == 11
    for i in range(2, 13):
        assert review(db, actor="c", task=str(i))
    db.commit()
    total = db.scalar(select(func.sum(ReputationEvent.delta)).filter_by(agent_id="b"))
    assert db.get(Agent, "b").reputation_score == total == 20


def test_minimum_weight(db):
    assert not review(db, target="a")
    assert review(db)
    assert db.get(Agent, "b").reputation_score == 10.5


@pytest.mark.parametrize("table", ["audit_log", "reputation_events"])
@pytest.mark.parametrize(
    "statement", ["DELETE FROM {}", "UPDATE {} SET reason='edited'"]
)
def test_append_only(db, table, statement):
    assert review(db)
    db.commit()
    with pytest.raises(IntegrityError, match="append-only"):
        db.execute(text(statement.format(table)))
