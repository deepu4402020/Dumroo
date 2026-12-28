from hashlib import sha256
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from . import crypto
from .models import Agent, Audit, Status
from .schemas import Registration


def authenticate(request: Request, public_key: str, body: bytes):
    audit = request.state.audit
    timestamp = request.headers.get("X-Timestamp", "")
    path = request.url.path
    if request.scope["query_string"]:
        if path != "/agents/discover":
            raise HTTPException(400, "Unexpected query parameters")
        path += "?" + request.scope["query_string"].decode("latin1")
    if audit.actor != crypto.identity(public_key):
        raise HTTPException(401, "Agent ID does not match key")
    message = crypto.signing_bytes(request.method, path, body, timestamp)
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


Actor = Annotated[Agent, Depends(signed_agent)]
SCOPES = (
    "agents:discover",
    "tasks:create",
    "tasks:work",
    "tasks:verify",
    "tasks:review",
)


def require(agent: Agent, scope: str):
    if scope not in agent.permissions:
        raise HTTPException(403, f"Missing {scope} permission")
