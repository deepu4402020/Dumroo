"""Local administration. Access to the SQLite file is the admin boundary."""

import argparse

from sqlalchemy import text
from sqlalchemy.orm import Session

from .auth import SCOPES
from .crypto import identity
from .models import Agent, Audit, Enrollment, Status, database, initialize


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
            agent = db.get(Agent, args.agent_id)
            if not agent or agent.status == Status.REVOKED:
                audit.reason = f"Unknown or revoked agent {args.agent_id}"
            else:
                agent.status = Status(args.status)
                audit.accepted = True
                audit.reason = f"Set {args.agent_id} to {args.status}"
        accepted, reason = audit.accepted, audit.reason
    if not accepted:
        raise SystemExit(reason)
    print(reason)


if __name__ == "__main__":
    main()
