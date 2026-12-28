"""Loopback operator console. Read requests never append to the trail."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from .admin import change_status
from .models import Agent, Audit, ReputationEvent, Status, Task, TaskState
from .trust import violation_count

STATIC = Path(__file__).with_name("static")
LOCAL = {"127.0.0.1", "::1", "testclient"}


def local_request(request: Request) -> bool:
    if not request.client or request.client.host not in LOCAL:
        return False
    # Reject foreign browser origins and DNS rebinding against localhost.
    origin = request.headers.get("origin")
    return request.url.hostname in LOCAL | {"localhost", "testserver"} and (
        not origin or origin == f"{request.url.scheme}://{request.headers.get('host')}"
    )


def forbidden():
    return JSONResponse({"detail": "Local dashboard access only"}, status_code=403)


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: Status
    reason: str = Field(min_length=1, max_length=300)


def overview(db: Session):
    agents = db.scalars(select(Agent).order_by(text("rowid"))).all()
    names = {a.agent_id: a.name for a in agents}
    tasks = db.scalars(select(Task).order_by(text("rowid DESC")).limit(20))
    # Count one block per authentication failure or policy violation.
    blocked = db.scalar(
        select(func.count(Audit.id)).where(
            or_(Audit.http_status == 401, Audit.action == "SYBIL_ATTEMPT")
        )
    )
    bad_work = db.scalar(
        select(func.count(ReputationEvent.id)).where(ReputationEvent.kind == "BAD_WORK")
    )
    return {
        "summary": {
            "total_agents": len(agents),
            "active": sum(a.status == Status.ACTIVE for a in agents),
            "paused": sum(a.status == Status.PAUSED for a in agents),
            "revoked": sum(a.status == Status.REVOKED for a in agents),
            "verified_tasks": db.scalar(
                select(func.count(Task.task_id)).where(Task.state == TaskState.VERIFIED)
            ),
            "blocked_attacks": blocked + bad_work,
        },
        "agents": [
            {
                "agent_id": a.agent_id,
                "name": a.name,
                "owner_id": a.owner_id,
                "capabilities": a.capabilities,
                "permissions": a.permissions,
                "reputation_score": a.reputation_score,
                "status": a.status,
                "violation_count": violation_count(db, a.agent_id),
            }
            for a in agents
        ],
        "tasks": [
            {
                "task_id": t.task_id,
                "state": t.state,
                "worker": names[t.worker_id],
                "requester": names[t.requester_id],
                "verifier": names[t.verifier_id],
                "instructions": t.instructions,
                "output": t.output,
                "artifact_hash": t.artifact_hash,
                "verdict_reason": t.reason,
            }
            for t in tasks
        ],
        "reputation_events": db.scalars(
            select(ReputationEvent).order_by(ReputationEvent.id.desc()).limit(50)
        ).all(),
        "audit_log": db.scalars(
            select(Audit).order_by(Audit.id.desc()).limit(80)
        ).all(),
    }


def install(app: FastAPI, engine):
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/dashboard", include_in_schema=False)
    async def dashboard():
        return FileResponse(
            STATIC / "index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Cache-Control": "no-store",
            },
        )

    @app.get("/admin/overview")
    async def read_overview(response: Response):
        response.headers["Cache-Control"] = "no-store"
        with Session(engine) as db:
            db.execute(text("BEGIN"))
            return overview(db)

    @app.post("/admin/agents/{agent_id}/status")
    async def update_status(agent_id: str, data: StatusChange, request: Request):
        audit = request.state.audit
        code = change_status(
            request.state.db, audit, agent_id, data.status, data.reason
        )
        if code != 200:
            raise HTTPException(code, audit.reason)
        return {"agent_id": agent_id, "status": data.status}
