"""Local administration. Access to the SQLite file is the admin boundary."""

import argparse

from sqlalchemy import text
from sqlalchemy.orm import Session

from .auth import SCOPES
from .crypto import identity
from .models import Agent, Audit, Enrollment, Status, database, initialize
from .trust import record


def change_status(
    db: Session, audit: Audit, agent_id: str, status: Status, reason: str
) -> int:
    """CLI and dashboard both commit the human decision with its audit entry."""
    audit.actor = "local-admin"
    audit.action = "status"
    agent = db.get(Agent, agent_id)
    if not agent:
        audit.reason = f"Unknown agent {agent_id}"
        return 404
    if agent.status == Status.REVOKED:
        audit.reason = f"Revoked agent {agent_id} cannot change status"
        return 409

    previous = agent.status
    agent.status = status
    audit.accepted = True
    audit.reason = f"{agent_id} {previous} → {status}: {reason}"
    if previous == Status.PAUSED and status == Status.ACTIVE:
        record(db, agent, "ADMIN_RESUME", 0, reason)
    return 200


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    approve = commands.add_parser("approve")
    approve.add_argument("owner_id")
    approve.add_argument("public_key")
    approve.add_argument("--ping", action="store_true")
    approve.add_argument("--scope", choices=SCOPES, action="append", default=[])
    status = commands.add_parser("status")
    status.add_argument("agent_id")
    status.add_argument("status", choices=list(Status))
    args = parser.parse_args()

    engine = database()
    initialize(engine)
    with Session(engine, autoflush=False) as db, db.begin():
        db.execute(text("BEGIN IMMEDIATE"))
        audit = Audit(
            actor="local-admin", action=args.command, verified=False, accepted=False
        )
        db.add(audit)
        if args.command == "approve":
            try:
                agent_id = identity(args.public_key)
            except ValueError:
                audit.reason = "Invalid public key"
            else:
                if db.get(Enrollment, args.public_key):
                    audit.reason = f"Already enrolled {agent_id}"
                elif not args.owner_id.strip() or len(args.owner_id) > 100:
                    audit.reason = "Invalid owner ID"
                else:
                    db.add(
                        Enrollment(
                            owner_id=args.owner_id,
                            public_key=args.public_key,
                            permissions=args.scope
                            + (["actions:ping"] if args.ping else []),
                        )
                    )
                    audit.accepted = True
                    audit.reason = f"Approved {agent_id} for {args.owner_id}"
        else:
            change_status(db, audit, args.agent_id, Status(args.status), "Local CLI")
        accepted, reason = audit.accepted, audit.reason
    if not accepted:
        raise SystemExit(reason)
    print(reason)


if __name__ == "__main__":
    main()
