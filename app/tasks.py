"""Signed task transitions. Only the assigned worker and verifier can advance work."""

from base64 import b64encode
from hashlib import sha256
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request

from . import trust
from .auth import Actor, require
from .models import Agent, Status, Task, TaskState
from .schemas import Assignment, Decision, Review, Submission

router = APIRouter(prefix="/tasks")


def participants(task: Task) -> frozenset[str]:
    return frozenset((task.requester_id, task.worker_id, task.verifier_id))


def get_task(request: Request, task_id: str, actor: Agent) -> Task:
    task = request.state.db.get(Task, task_id)
    if not task:
        raise HTTPException(404, "Unknown task")
    if actor.agent_id not in participants(task):
        raise HTTPException(403, "Not a task participant")
    return task


def check_transition(actor: Agent, assigned_id: str, task: Task, expected: TaskState):
    if actor.agent_id != assigned_id:
        raise HTTPException(403, "Action reserved for assigned agent")
    if task.state != expected:
        raise HTTPException(409, f"Expected {expected}, found {task.state}")


async def proof(request: Request) -> dict:
    # Preserve the exact signed bytes, including JSON whitespace, for later inspection.
    return {
        "path": request.url.path,
        "timestamp": request.headers["X-Timestamp"],
        "signature": request.headers["X-Signature"],
        "body": b64encode(await request.body()).decode(),
    }


@router.post("", status_code=201)
async def create(request: Request, actor: Actor, assignment: Assignment):
    require(actor, "tasks:create")
    db = request.state.db
    verifier_id = assignment.verifier_id or actor.agent_id
    if assignment.worker_id in {actor.agent_id, verifier_id}:
        raise HTTPException(400, "Worker must be independent of requester and verifier")
    for agent_id, scope in [
        (assignment.worker_id, "tasks:work"),
        (verifier_id, "tasks:verify"),
    ]:
        agent = db.get(Agent, agent_id)
        if not agent or agent.status != Status.ACTIVE or scope not in agent.permissions:
            raise HTTPException(
                400, f"Assignment requires an active agent with {scope}"
            )
    task = Task(
        task_id=uuid4().hex,
        requester_id=actor.agent_id,
        verifier_id=verifier_id,
        worker_id=assignment.worker_id,
        instructions=assignment.instructions,
    )
    db.add(task)
    db.flush()
    request.state.audit.reason = f"Created task {task.task_id}"
    return task


@router.get("/{task_id}")
async def read(request: Request, task_id: str, actor: Actor):
    return get_task(request, task_id, actor)


@router.post("/{task_id}/accept")
async def accept(request: Request, task_id: str, actor: Actor):
    require(actor, "tasks:work")
    task = get_task(request, task_id, actor)
    check_transition(actor, task.worker_id, task, TaskState.OPEN)
    task.state = TaskState.ACCEPTED
    return task


@router.post("/{task_id}/submit")
async def submit(request: Request, task_id: str, actor: Actor, data: Submission):
    require(actor, "tasks:work")
    task = get_task(request, task_id, actor)
    check_transition(actor, task.worker_id, task, TaskState.ACCEPTED)
    if sha256(data.output.encode()).hexdigest() != data.artifact_hash:
        raise HTTPException(400, "Output does not match artifact hash")
    task.output = data.output
    task.artifact_hash = data.artifact_hash
    task.worker_proof = await proof(request)
    task.state = TaskState.SUBMITTED
    request.state.audit.reason = f"Submitted {task.artifact_hash}"
    return task


@router.post("/{task_id}/verify")
@router.post("/{task_id}/reject")
async def decide(request: Request, task_id: str, actor: Actor, data: Decision):
    require(actor, "tasks:verify")
    task = get_task(request, task_id, actor)
    check_transition(actor, task.verifier_id, task, TaskState.SUBMITTED)
    if data.artifact_hash != task.artifact_hash:
        raise HTTPException(409, "Decision refers to a different artifact")
    task.verifier_proof = await proof(request)
    task.reason = data.reason
    if request.url.path.endswith("/reject"):
        task.state = TaskState.REJECTED
        db = request.state.db
        trust.record(
            db,
            db.get(Agent, task.worker_id),
            "BAD_WORK",
            -15,
            data.reason,
            task_id=task.task_id,
        )
    else:
        task.state = TaskState.VERIFIED
    request.state.audit.reason = f"{task.state} {task.artifact_hash}: {task.reason}"
    return task


@router.post("/{task_id}/reviews")
async def review(request: Request, task_id: str, actor: Actor, data: Review):
    require(actor, "tasks:review")
    db = request.state.db
    target = db.get(Agent, data.target_id)
    if not target:
        raise HTTPException(404, "Unknown review target")
    task = db.get(Task, task_id)
    completion = None
    if (
        task
        and task.state == TaskState.VERIFIED
        and task.worker_proof
        and task.verifier_proof
    ):
        completion = trust.VerifiedCompletion(task_id, participants(task))
    if not trust.apply_review(db, actor, target, task_id, completion, data.points):
        # Persist the penalty, domain audit and replay fingerprint together before 403.
        audit = request.state.audit
        audit.http_status = 403
        audit.reason = "Invalid review (SYBIL_ATTEMPT)"
        db.add(audit)
        db.commit()
        request.state.committed = True
        raise HTTPException(403, "Invalid review (SYBIL_ATTEMPT)")
    return {"target_id": target.agent_id, "reputation_score": target.reputation_score}
