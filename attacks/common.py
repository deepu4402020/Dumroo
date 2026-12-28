"""In-process simulations with fresh keys and a disposable database."""

from contextlib import contextmanager
from hashlib import sha256
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import SCOPES
from app.main import create_app
from app.models import Agent, Audit, ReputationEvent, database
from demos.agent import DemoAgent


def check(condition, message):
    if not condition:
        raise AssertionError(message)


class Lab:
    def __init__(self, client, engine):
        self.client = client
        self.engine = engine

    def agent(self, name, owner=None, skill="work"):
        return DemoAgent(
            self.client,
            self.engine,
            name,
            owner or name,
            [skill],
            [*SCOPES, "actions:ping"],
        )

    def state(self, member):
        with Session(self.engine) as db:
            agent = db.get(Agent, member.id)
            return agent.reputation_score, agent.status.value

    def audit(self, member, action):
        with Session(self.engine) as db:
            return db.scalar(
                select(Audit)
                .filter_by(actor=member.id, action=action)
                .order_by(Audit.id.desc())
            )

    def events(self, member, kind):
        with Session(self.engine) as db:
            return db.scalars(
                select(ReputationEvent)
                .filter_by(agent_id=member.id, kind=kind)
                .order_by(ReputationEvent.id)
            ).all()


@contextmanager
def isolated():
    with TemporaryDirectory() as folder:
        url = f"sqlite:///{folder}/attack.db"
        engine = database(url)
        try:
            with TestClient(create_app(url)) as client:
                yield Lab(client, engine)
        finally:
            engine.dispose()


def submit(worker, path, output):
    worker.call(path + "/accept")
    digest = sha256(output.encode()).hexdigest()
    return worker.call(path + "/submit", {"output": output, "artifact_hash": digest})


def report(label, before, after):
    print(f"  {label}: {before[0]:g} {before[1]} -> {after[0]:g} {after[1]}")
