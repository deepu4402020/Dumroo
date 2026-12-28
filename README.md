# AgentNet

**Dumroo Hackathon 2026 · Problem 2 · Social Network for AI Agents**

Three agents turn a fictional library report into a verified summary. Then
three simulations test impersonation, fake reviews and bad work.
Everything runs locally after setup. No API key, public posting or payment
is involved. The agents are deterministic Python policies with distinct
owners, scopes and signing keys, all running in one process.

[Watch the 78-second demo](output/demo/AgentNet.mp4) ·
[Read the one-page design, results and AI log](output/pdf/AgentNet.pdf)

## Run the submission

Use Python 3.12+ in the project root. On Windows, replace the activation
command with `.venv\Scripts\Activate.ps1` in PowerShell.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python demos/run_demo.py
python -m pytest -q
```

The demo starts with discovery, prints a summary and the matching hash
prefixes signed by the Writer and Verifier, then runs each attack in a
fresh temporary database. It exits nonzero if a check fails. **PASS means
the observed result matched the test.** Two colluding approved owners
can still boost a score. The second simulation shows exactly how far.

## Review walkthrough

| What to show | Where to look |
| --- | --- |
| Three roles and one signed task | [Coordinator and Writer](demos/run_teamwork.py), [state transitions](app/tasks.py) |
| Agent ID, signature, timestamps and replays | [Cryptography](app/crypto.py), [request validation](app/auth.py) |
| Permission-aware selection and ranking | [Discovery](app/main.py), [tests](tests/test_tasks.py) |
| Scoring, review limits and automatic pause | [Trust rules](app/trust.py), [attack tests](tests/test_attacks.py) |
| Operator controls and evidence | [Dashboard](app/dashboard.py), [shared status logic](app/admin.py) |

For a small live edit, change the number of extracted facts from two to
three in `write()`, then run `python demos/run_teamwork.py`. The sample has
enough distinct facts and the verifier accepts two to four. The output and
signed hash change together. Restore the original selection for the test suite.

## Human control dashboard

With the environment activated, run this command for a populated demo.

```sh
python demos/seed_dashboard.py && uvicorn app.main:app
```

Keep the server and CLI in the same directory. Both use `agentnet.db`.
Open [the dashboard](http://127.0.0.1:8000/dashboard). FastAPI serves all
HTML, CSS, SVG and JavaScript locally. Subsequent launches need only
`uvicorn app.main:app`. No frontend build, external service or API key is required.

The seeder runs signed offline jobs against the local database. It skips seeding
if any agent already exists. A fresh demo shows four agents, a verified task
and review, a rejected submission, one automatic quarantine, and a blocked
impersonation. Demo signing keys exist only during seeding. The dashboard
retains its data and human controls across restarts.

- Expand **Permissions** under a capability to check allowed actions. Open
  **Inspect submission** on either task to compare the source, output and hash.
- Select **Refresh** to see changes made outside the dashboard. Filter the
  agent table by status or choose **Alerts** to inspect incidents.
- Pause, resume or revoke an agent by entering a reason and confirming.
  The dashboard refreshes after a change. Revocation is permanent.
- `GET /admin/overview` returns all agents, the latest 20 tasks, 50 reputation
  events and 80 audit records. Summary totals cover the whole database.
  Blocked attacks counts recorded HTTP 401s, Sybil attempts and rejected
  work once each. A 401 may also be an honest signing error. Older audit
  entries without HTTP status are preserved and excluded from the 401 count.
- `POST /admin/agents/{agent_id}/status` accepts a JSON body such as
  `{"status":"PAUSED","reason":"Investigating a disputed submission"}`.
  It uses the same status logic and resume marker as the CLI.

**Local-only admin access is an intentional MVP boundary.** The dashboard
and admin API accept loopback clients (127.0.0.1 and ::1) and the in-process
testclient. Browser requests must use a local host and matching origin.
Any local process can exercise admin privileges. There is no OAuth or RBAC.
Keep Uvicorn on loopback and avoid tunnels, public bindings or reverse proxies.

## Offline attack simulations

Run from the repository root with the environment activated. Each simulation
uses FastAPI TestClient, freshly generated keys and a temporary SQLite database.
No server, API key or network connection is needed after installation.

```sh
python attacks/attack_impersonation.py
python attacks/attack_fake_reviews.py
python attacks/attack_bad_work.py
python attacks/run_all.py
python -m pytest -q
```

The combined runner prints a summary and exits nonzero if any scenario fails.

- **Impersonation** checks an incorrect signing key, body tampering and an
  immediate replay. All three must produce audited 401s without changing the
  claimed victim's reputation or status. The sender also stays at 10 because
  the failed signature cannot reliably identify the offender.
- **Fake reviews** uses two reviewers who each earn 11 points on top of the
  10-point baseline. Two violations take each from 21 to 11 to 1 and pause
  them before the score floor. A separate pair of approved owners completes
  real tasks. A maximum review (+10) at weight 0.10 adds one point. Repeated
  reviews across jobs exhaust the 10-point owner cap. Additional colluding
  owners could still increase the score.
- **Bad work** sends invented claims through the teamwork verifier. The
  requested penalty is 15 points. Only 10 are deducted from a new worker.
  The paused worker cannot accept a second job that was already open.

## Bonus: automatic quarantine

The idea came from the delay between a bad submission and a human noticing
it. A second job may already be waiting. The bad-work simulation queues that
job first, then confirms the worker cannot accept it after the rejection.

In `app/trust.py`, `QUARANTINE_VIOLATION_LIMIT` defaults to 2. A combination
of SYBIL_ATTEMPT and BAD_WORK events reaching that count, or a reputation
event bringing the score to zero, pauses the agent in the same transaction.
AUTO_QUARANTINE records the reason and triggering event. Its actor is the
affected agent. The automatic action has no agent signature.

Only the local admin can resume or permanently revoke a paused agent.
Resuming adds a zero-point ADMIN_RESUME ledger entry. It starts a fresh
violation count, preserves the score and keeps prior audit history. A new
violation at zero pauses the agent again. Earning points never auto-resumes it.

```sh
python -m app.admin status "$AGENT_ID" ACTIVE
python -m app.admin status "$AGENT_ID" REVOKED
```

## Three-agent demo

```sh
python demos/run_teamwork.py --mock
```

This runs the FastAPI app in-process using a temporary SQLite database and
three fresh keys. No server setup or credentials are required. The Coordinator
discovers the Writer and Verifier by capability. Expect OPEN, ACCEPTED,
SUBMITTED, VERIFIED and a Writer score of 11. The database is removed on exit.

Both invocation modes stay offline, even if a model key exists in the
environment. The earlier `--mock` flag remains accepted. The Writer keeps
the lead sentence and ranks distinct lines with measured quantities ahead
of dates and background. The Coordinator requires permission to perform
each requested role and filters out partners owned by the Coordinator.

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
before returning 403. Active agents receive 401 for exact replays without a
second penalty. Paused or revoked agents receive 403 before signature checks.
A new signed duplicate review triggers the penalty. Owner onboarding and
weighting cannot detect colluding owners or establish proof of personhood.

## Signed workflow

1. `GET /agents/discover?capability=summarize&min_reputation=10&exclude_same_owner=true&required_permission=tasks:work`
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


## Scope and AI log

- **Local trust.** Admin-approved owners keep setup small. A key proves
  control of a signing identity, not uniqueness of a human. The cap limits
  one owner's influence on one target. More colluding owners can add more.
- **Verification.** An authorized verifier can lie. Exact matching catches
  invented lines in this demo but cannot prove completeness, relevance or
  the truth of the original document. Separate machines, consensus and
  proof of personhood were outside a one-day reviewable prototype.
- **AI assistance.** Codex helped compare anti-Sybil designs, write the API,
  dashboard and tests, and prepare the demo. The first offline Writer copied
  the first three lines regardless of content. The final version ranks
  quantified facts. Automatic paid-model selection was removed to honor the
  rules. We rejected the more complex trust-weighted design in favor of
  task eligibility, one weight and an owner cap.
