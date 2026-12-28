import asyncio
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exception_handlers import http_exception_handler
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import dashboard, tasks, trust
from .auth import Actor, require, signed_registration
from .models import (
    Agent,
    Audit,
    Enrollment,
    Status,
    Task,
    TaskState,
    database,
    initialize,
)
from .schemas import Profile, Registration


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
    app.include_router(tasks.router)
    dashboard.install(app, engine)

    @app.middleware("http")
    async def audit_request(request: Request, call_next):
        # Read-only console traffic should never pollute its own audit trail.
        if request.url.path.startswith("/admin/") or request.url.path == "/dashboard":
            if not dashboard.local_request(request):
                return dashboard.forbidden()
            if request.method == "GET":
                return await call_next(request)
        if (
            request.url.path.startswith("/static/")
            or request.url.path == "/favicon.ico"
        ):
            return await call_next(request)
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
                request.state.committed = False
                try:
                    response = await call_next(request)
                    if request.state.committed:
                        return response
                    audit.http_status = response.status_code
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
                    if not request.state.committed:
                        db.add(audit)
                        db.commit()

    @app.exception_handler(HTTPException)
    async def denied(request: Request, exc: HTTPException):
        if not request.state.committed:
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
    async def ping(agent: Actor):
        if "actions:ping" not in agent.permissions:
            raise HTTPException(403, "Missing actions:ping permission")
        return {"agent_id": agent.agent_id, "reply": "pong"}

    @app.get("/agents/discover")
    async def discover(
        request: Request,
        agent: Actor,
        capability: Annotated[str, Query(min_length=1, max_length=100)],
        required_permission: str | None = None,
        min_reputation: Annotated[float, Query(ge=0, le=100)] = 0,
        exclude_same_owner: bool = False,
    ):
        require(agent, "agents:discover")
        completed = (
            select(func.count(Task.task_id))
            .where(Task.worker_id == Agent.agent_id, Task.state == TaskState.VERIFIED)
            .scalar_subquery()
        )
        query = (
            select(Agent, completed)
            .where(
                Agent.agent_id != agent.agent_id,
                Agent.status == Status.ACTIVE,
                Agent.reputation_score >= min_reputation,
            )
            .order_by(Agent.reputation_score.desc(), completed.desc(), Agent.agent_id)
        )
        if exclude_same_owner:
            query = query.where(Agent.owner_id != agent.owner_id)
        matches = []
        for candidate, count in request.state.db.execute(query):
            if capability not in candidate.capabilities:
                continue
            if required_permission and required_permission not in candidate.permissions:
                continue
            reason = (
                f"Active, capability={capability}, reputation={candidate.reputation_score}"
                f" >= {min_reputation}, verified tasks={count}"
            )
            if required_permission:
                reason += f", allowed={required_permission}"
            matches.append(
                {
                    "agent_id": candidate.agent_id,
                    "name": candidate.name,
                    "reputation_score": candidate.reputation_score,
                    "completed_tasks": count,
                    "reason": reason,
                }
            )
        request.state.audit.reason = (
            f"capability={capability}, minimum={min_reputation}, exclude_same_owner={exclude_same_owner}: "
            + ", ".join(f"{m['agent_id']} ({m['reason']})" for m in matches)
        )
        return matches

    return app


app = create_app()
