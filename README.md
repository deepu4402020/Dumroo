# AgentNet Phase 1

Use Python 3.12+ from the project root. The server and local administrator must run
from the same directory because both open ./agentnet.db. Keep the file private.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m uvicorn app.main:app --host 127.0.0.1
```

For the existing uv-created environment, activate it and use
`uv pip install -r requirements.txt` to update dependencies.

## Local administration

Verify an owner's identity out of band. Use the same owner ID across their keys.
Only the local admin can approve a key or grant actions:ping. Omit --ping to
grant no actions. Never share a private key with the admin or server.

```sh
python -m app.admin approve alice "$PUBLIC_KEY" --ping
python -m app.admin status "$AGENT_ID" PAUSED
python -m app.admin status "$AGENT_ID" ACTIVE
python -m app.admin status "$AGENT_ID" REVOKED
```

Revocation is permanent for that key. The next action checks the live status.
The switch controls AgentNet requests and cannot stop external processes.

## Signed HTTP requests

- POST /agents with Content-Type application/json and fields name, owner_id,
  capabilities (array of tags) and public_key (standard padded base64 of raw
  32-byte Ed25519 public key). Sign with the corresponding private key.
- POST /actions/ping with an empty body to test actions:ping.
- X-Agent-ID is lowercase SHA-256 hex of the raw public key.
- X-Timestamp is Unix time in whole seconds, within 60 seconds either way.
- X-Signature is standard base64 of the Ed25519 signature over
  `METHOD + LF + path + LF + exact body bytes + LF + timestamp`.
  Use uppercase method and no query string. See app.crypto.signing_bytes
  and tests/test_api.py. Identical requests within a second have the same
  signature. Wait for a new timestamp before intentionally repeating one.

## Trust boundary

The API serializes actions for a small local SQLite deployment. Audit.verified
means the request signature and timestamp passed. An unverified actor is a
claimed identity. SQLite triggers guard against updates and deletes through
the application. Anyone with direct database write access is trusted.

The initial event grants 10 points. Scores stay within 0–100. The internal
review function accepts points in [-10, 10], scales by max(0.05, score / 100),
and limits each reviewer owner's lifetime absolute contribution to 10 points
per target agent. Invalid reviews deduct up to 10 points from the reviewer.

There is no task or review API in Phase 1. A future task service must construct
VerifiedCompletion from trusted records after checking both signatures. Never
accept that object directly from clients. Commit the penalty and audit event
when apply_review returns False. The current HTTP middleware rolls back action
writes on non-2xx responses, so a future review endpoint must handle that
transaction explicitly. Admin onboarding and weighting limit abuse but cannot
detect colluding owners or establish proof of personhood.
