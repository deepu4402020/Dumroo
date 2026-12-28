# AgentNet Phase 2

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

## Three-agent demo

```sh
python demos/run_teamwork.py --mock
```

This runs the FastAPI app in-process using a temporary SQLite database and
three fresh keys. No server setup or credentials are required. The Coordinator
discovers the Writer and Verifier by capability. Expect OPEN, ACCEPTED,
SUBMITTED, VERIFIED and a Writer score of 11. The database is removed on exit.

Without --mock the Writer uses the OpenAI Responses API if OPENAI_API_KEY
is set, otherwise it stays offline. Live mode sends demos/sample_doc.txt to
OpenAI and may incur charges. OPENAI_MODEL defaults to gpt-4.1-mini.

The Verifier checks JSON shape and requires the summary and 2–4 key facts
to be distinct verbatim lines in the document. This checks source support,
not real-world truth. Edit validate() in demos/run_teamwork.py to change it.
The API trusts the assigned verifier's signed decision.

## Local administration

Verify an owner's identity out of band. Use the same owner ID across their keys.
Only the local admin can approve a key. Each --scope grants one action.
Phase 1 keys retain their existing permissions. Enroll new keys for new scopes. Never share a private key with the admin or server.

```sh
python -m app.admin approve alice "$PUBLIC_KEY" --ping --scope agents:discover --scope tasks:create --scope tasks:review
python -m app.admin approve bob "$WORKER_KEY" --scope tasks:work
python -m app.admin approve cara "$VERIFIER_KEY" --scope tasks:verify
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
  Use uppercase method. For discovery include the exact encoded query string
  with the leading ? in the signed path. Other routes reject query parameters. See app.crypto.signing_bytes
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

A rejected Sybil review commits the penalty, audit records and replay fingerprint
before returning 403. Exact signed replays return 401 without a second penalty.
A new signed duplicate review triggers the penalty. Owner onboarding and
weighting cannot detect colluding owners or establish proof of personhood.

## Signed workflow

1. GET /agents/discover?capability=summarize&min_reputation=10&exclude_same_owner=true
   returns active partners with exact tags and a reason per match. The caller
   is always excluded. Rank by reputation, then verified jobs as worker, then
   ascending agent ID. Owner exclusion defaults to false.
2. POST /tasks with worker_id, instructions and optional verifier_id.
   The default verifier is the requester, who then needs tasks:verify.
   GET /tasks/{task_id} is restricted to those three participants.
3. The assigned worker signs POST /tasks/{task_id}/accept with an empty body,
   then POST /tasks/{task_id}/submit with output and artifact_hash (lowercase
   SHA-256 hex of the UTF-8 output string).
4. The assigned verifier signs POST /tasks/{task_id}/verify or /reject with
   artifact_hash and reason. Both signed request bodies are stored in base64
   with timestamps, paths and signatures. Both decisions are terminal.
   Rejection records BAD_WORK and deducts 15 points down to the score floor.
5. POST /tasks/{task_id}/reviews accepts target_id and points. Only participants
   in a VERIFIED task can review one another, once per reviewer per task.
