import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import crypto, trust
from .models import Agent, Audit, Enrollment, Status, database, initialize
from .schemas import Profile, Registration


def authenticate(request: Request, public_key: str, body: bytes):
    audit = request.state.audit
    timestamp = request.headers.get("X-Timestamp", "")
    if request.url.query:
        raise HTTPException(400, "Query parameters are unsupported")
    if audit.actor != crypto.identity(public_key):
        raise HTTPException(401, "Agent ID does not match key")
    message = crypto.signing_bytes(request.method, request.url.path, body, timestamp)
    try:
        crypto.verify(
            public_key, message, timestamp, request.headers.get("X-Signature", "")
        )
    except ValueError as error:
        raise HTTPException(401, str(error)) from error

    audit.verified = True
    fingerprint = sha256(audit.actor.encode() + message).hexdigest()
    if request.state.db.scalar(
        select(Audit.id).where(Audit.fingerprint == fingerprint)
    ):
        raise HTTPException(401, "Replayed request")
    audit.fingerprint = fingerprint


async def signed_agent(request: Request) -> Agent:
    agent = request.state.db.get(Agent, request.state.audit.actor)
    if not agent:
        raise HTTPException(401, "Unknown agent")
    if agent.status != Status.ACTIVE:
        raise HTTPException(403, f"Agent is {agent.status.value}")
    authenticate(request, agent.public_key, await request.body())
    return agent


async def signed_registration(request: Request, profile: Registration) -> Registration:
    authenticate(request, profile.public_key, await request.body())
    return profile


def create_app(url: str = "sqlite:///agentnet.db") -> FastAPI:
    engine = database(url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        initialize(engine)
        app.state.lock = asyncio.Lock()
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="AgentNet", lifespan=lifespan)

    @app.middleware("http")
    async def audit_request(request: Request, call_next):
        await request.body()
        audit = Audit(
            actor=request.headers.get("X-Agent-ID", "anonymous"),
            action=f"{request.method} {request.url.path}",
            verified=False,
            accepted=False,
            reason="Internal error",
        )
        # SQLite has one writer. Keep status, replay check and action atomic.
        async with app.state.lock:
            with Session(engine) as db:
                db.execute(text("BEGIN IMMEDIATE"))
                request.state.db, request.state.audit = db, audit
                action = db.begin_nested()
                try:
                    response = await call_next(request)
                    audit.accepted = 200 <= response.status_code < 300
                    if audit.reason == "Internal error":
                        audit.reason = (
                            "Accepted"
                            if audit.accepted
                            else f"HTTP {response.status_code}"
                        )
                    if not audit.accepted:
                        action.rollback()
                    return response
                except Exception:
                    action.rollback()
                    raise
                finally:
                    db.add(audit)
                    db.commit()

    @app.exception_handler(HTTPException)
    async def denied(request: Request, exc: HTTPException):
        request.state.audit.reason = str(exc.detail)
        return await http_exception_handler(request, exc)

    @app.post("/agents", response_model=Profile, status_code=201)
    async def register(
        request: Request, profile: Annotated[Registration, Depends(signed_registration)]
    ):
        db = request.state.db
        enrollment = db.get(Enrollment, profile.public_key)
        if not enrollment or enrollment.owner_id != profile.owner_id:
            raise HTTPException(403, "Owner and key require admin approval")
        agent_id = request.state.audit.actor
        if db.get(Agent, agent_id):
            raise HTTPException(409, "Agent already registered")
        agent = Agent(
            **profile.model_dump(),
            agent_id=agent_id,
            permissions=enrollment.permissions,
        )
        db.add(agent)
        trust.record(db, agent, "REGISTRATION", trust.BASELINE, "Initial reputation")
        return agent

    @app.post("/actions/ping")
    async def ping(agent: Annotated[Agent, Depends(signed_agent)]):
        if "actions:ping" not in agent.permissions:
            raise HTTPException(403, "Missing actions:ping permission")
        return {"agent_id": agent.agent_id, "reply": "pong"}

    return app


app = create_app()
