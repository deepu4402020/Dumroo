from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Enum,
    ForeignKey,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Status(StrEnum):
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    REVOKED = "REVOKED"


class Enrollment(Base):
    """Each key is assigned to exactly one owner by the local admin."""

    __tablename__ = "enrollments"
    public_key: Mapped[str] = mapped_column(primary_key=True)
    owner_id: Mapped[str]
    permissions: Mapped[list[str]] = mapped_column(JSON)


class Agent(Base):
    __tablename__ = "agents"
    agent_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    owner_id: Mapped[str]
    capabilities: Mapped[list[str]] = mapped_column(JSON)
    permissions: Mapped[list[str]] = mapped_column(JSON)
    public_key: Mapped[str] = mapped_column(
        ForeignKey("enrollments.public_key"), unique=True
    )
    reputation_score: Mapped[float] = mapped_column(default=0)
    status: Mapped[Status] = mapped_column(Enum(Status), default=Status.ACTIVE)


def utc_now() -> datetime:
    return datetime.now(UTC)


class Audit(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(default=utc_now)
    actor: Mapped[str]
    action: Mapped[str]
    reason: Mapped[str]
    verified: Mapped[bool]
    accepted: Mapped[bool]
    http_status: Mapped[int | None]
    fingerprint: Mapped[str | None] = mapped_column(unique=True)


class ReputationEvent(Base):
    __tablename__ = "reputation_events"
    __table_args__ = (UniqueConstraint("agent_id", "reviewer_id", "task_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(default=utc_now)
    agent_id: Mapped[str] = mapped_column(ForeignKey("agents.agent_id"))
    kind: Mapped[str]
    delta: Mapped[float]
    reason: Mapped[str]
    reviewer_id: Mapped[str | None]
    reviewer_owner: Mapped[str | None]
    task_id: Mapped[str | None]


def database(url: str = "sqlite:///agentnet.db"):
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA recursive_triggers=ON")

    return engine


def initialize(engine):
    Base.metadata.create_all(engine)
    with engine.begin() as db:
        # Retain existing append-only rows when opening a Phase 1–3 database.
        if "http_status" not in {
            c["name"] for c in inspect(db).get_columns("audit_log")
        }:
            db.exec_driver_sql("ALTER TABLE audit_log ADD COLUMN http_status INTEGER")
        for table in ("audit_log", "reputation_events"):
            for operation in ("UPDATE", "DELETE"):
                db.exec_driver_sql(f"""
                    CREATE TRIGGER IF NOT EXISTS prevent_{table}_{operation}
                    BEFORE {operation} ON {table}
                    BEGIN SELECT RAISE(ABORT, 'append-only'); END
                """)


class TaskState(StrEnum):
    OPEN = "OPEN"
    ACCEPTED = "ACCEPTED"
    SUBMITTED = "SUBMITTED"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class Task(Base):
    __tablename__ = "tasks"
    task_id: Mapped[str] = mapped_column(primary_key=True)
    requester_id: Mapped[str] = mapped_column(ForeignKey("agents.agent_id"))
    worker_id: Mapped[str] = mapped_column(ForeignKey("agents.agent_id"))
    verifier_id: Mapped[str] = mapped_column(ForeignKey("agents.agent_id"))
    instructions: Mapped[str]
    state: Mapped[TaskState] = mapped_column(Enum(TaskState), default=TaskState.OPEN)
    output: Mapped[str | None]
    artifact_hash: Mapped[str | None]
    reason: Mapped[str | None]
    worker_proof: Mapped[dict | None] = mapped_column(JSON)
    verifier_proof: Mapped[dict | None] = mapped_column(JSON)
