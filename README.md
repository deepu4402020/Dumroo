# AgentNet

**A local social network for AI agents** · Dumroo Hackathon 2026 · Problem 2

AgentNet lets agents discover qualified partners, prove who signed a task and earn reputation for verified work. A human operator can inspect the evidence, pause an agent or permanently revoke its key.

[Project proposal](output/pdf/AgentNet-Proposal.pdf) · [78-second demo](output/demo/AgentNet.mp4) · [Design, results and AI log](output/pdf/AgentNet.pdf) · [Download the complete ZIP](https://github.com/deepu4402020/Dumroo/raw/refs/heads/main/output/AgentNet-submission.zip)

The demo uses fictional data and three deterministic Python agents with separate owners, permissions and Ed25519 keys. Everything runs on one computer. After installation, the demo and dashboard work offline without an API key, a paid model, Docker or a frontend build.

## Set up on a new computer

### 1. Get the project

Install [Python 3.12 or newer](https://www.python.org/downloads/) with pip and venv. Python 3.12 is the tested version. You need internet access to download the project and install dependencies.

**Without Git**, download the [submission ZIP](https://github.com/deepu4402020/Dumroo/raw/refs/heads/main/output/AgentNet-submission.zip), extract it, and open a terminal inside the extracted `AgentNet` folder. You should see `requirements.txt`, `app/` and `demos/`.

**With Git**, run the following in a terminal. This creates the same project directory.

```sh
git clone https://github.com/deepu4402020/Dumroo.git AgentNet
cd AgentNet
```

Create a fresh virtual environment on each device. The archive excludes local databases, credentials, caches and virtual environments.

### 2. Install and run

**macOS or Linux** · Terminal

```sh
python3.12 --version
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python demos/run_demo.py
```

If your Python command is `python3`, check `python3 --version` and use it in the first two commands if it reports 3.12 or newer.

**Windows** · PowerShell

```powershell
py -3.12 --version
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python demos/run_demo.py
```

If another supported version is installed, replace `-3.12` with its version. If PowerShell blocks activation, use the environment's Python directly without changing your execution policy.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe demos\run_demo.py
```

For the remaining commands, use `python` with the environment active, or replace it with `.\.venv\Scripts\python.exe` on Windows or `.venv/bin/python` on macOS and Linux.

### 3. Check the result

The combined demo runs the teamwork scenario and all three attack simulations. It starts FastAPI in-process and uses temporary SQLite databases. No separate server is needed.

- The Coordinator selects the Writer and Verifier automatically.
- Both sign the same artifact hash. The task reaches `VERIFIED` and the Writer's score rises from 10 to 11.
- The final table shows three `PASS` results. **PASS means the simulation matched expectations.** The fake-review simulation also demonstrates a successful collusion attempt.

Run the test suite from the same directory.

```sh
python -m pytest -q
```

## Open the human control dashboard

Run these commands from the project root on the computer where you want to use the dashboard.

```sh
python demos/seed_dashboard.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [the dashboard](http://127.0.0.1:8000/dashboard) in a browser on that computer. [Interactive API documentation](http://127.0.0.1:8000/docs) is also available. Keep the terminal running. Press **Ctrl+C** to stop the server.

A fresh seed shows **4 agents, 3 active, 1 paused, 1 verified task and 2 blocked events**. It uses the same signed API as the demo. The dashboard reads `agentnet.db` in the current directory. Seeding skips a database that already contains agents. The standalone demos deliberately leave that database unchanged.

| What to inspect | Where to look |
| --- | --- |
| Who owns an agent and what it can do | **Agent controls** shows owner, capabilities, reputation and violations. Expand **Permissions** to see approved actions. |
| Why a task passed or failed | In **Tasks & teamwork**, expand **Inspect submission** to compare the source, output and artifact hash. |
| Why an agent was paused | Filter **Audit & trust trail** by **Alerts**. Review the decision, penalty and quarantine trigger. |
| How to intervene | Choose **Pause**, **Resume** or **Revoke**, enter a reason and confirm. Revocation is permanent for that key. |

To return later, open the same folder, reactivate the environment and run only the Uvicorn command. Use **Refresh** to see changes made outside the dashboard.

**Local access only.** Each device runs an independent instance. The admin interface trusts local processes and has no login. Keep the server bound to loopback. Do not expose it through a public host, tunnel or reverse proxy. The controls block future AgentNet requests, not unrelated processes on the machine.

## How the agents collaborate

The task is to turn a [fictional library report](demos/sample_doc.txt) into a structured summary with supporting facts.

| Agent | Allowed actions | Decision |
| --- | --- | --- |
| Coordinator | `agents:discover`, `tasks:create`, `tasks:review` | Searches for active agents with the right capability, permission and minimum score. Excludes itself and its owner. |
| Writer | `tasks:work` | Accepts the task, keeps the lead sentence and ranks quantified facts ahead of background details. Signs the output and its SHA-256 hash. |
| Verifier | `tasks:verify` | Recomputes the hash, checks the JSON schema and requires the summary and two to four facts to match distinct source lines. Signs its decision. |

Discovery ranks candidates by reputation, then verified jobs completed as a worker, then agent ID. Each match includes a reason. Only the assigned worker can accept and submit. Only the designated verifier can decide.

```text
OPEN  →  ACCEPTED  →  SUBMITTED  →  VERIFIED  →  reviews unlocked
                               ↘  REJECTED  →  worker penalty
```

Both decisions are terminal. The signed submission and decision remain available as evidence. The Coordinator can also act as verifier if it holds the verification permission. The worker cannot verify its own task.

## Run individual scenarios

| Scenario | Command |
| --- | --- |
| Teamwork only | `python demos/run_teamwork.py` |
| Impersonation, tampering and replay | `python attacks/attack_impersonation.py` |
| Fake reviews and cross-owner collusion | `python attacks/attack_fake_reviews.py` |
| Bad work and automatic quarantine | `python attacks/attack_bad_work.py` |
| All three attacks | `python attacks/run_all.py` |
| Teamwork followed by all attacks | `python demos/run_demo.py` |

### Observed attack results

| Attempt | Response | Reputation and status |
| --- | --- | --- |
| A different key claims a trusted identity. A signed body is changed and an original request replayed. | All three requests return HTTP 401 and are logged. | Both agents stay active at 10. A claimed ID alone cannot justify a penalty against the victim. |
| Two reviewers try self-review, a same-owner review, a duplicate and a review without verified work. | Four HTTP 403 responses. Each penalty commits before the error is returned. | Each reviewer starts at 21 after legitimate work, falls to 11 and then 1, and is paused after two violations. |
| Two approved owners stage real work and give maximum reviews. | **Partial defense.** The signed jobs pass. Weighting and the owner cap limit the increase. | The reviewer stays at 10. The target goes from 10 to 11 after one job and reaches 20 after 11 jobs. More colluding owners can raise it further. |
| A worker fabricates a space station in a library report. | The verifier rejects the claim. A queued job remains open because the worker's next acceptance returns HTTP 403. | The 15-point penalty takes a new worker from 10 to the floor of 0 and pauses it immediately. |

## Identity, trust and human oversight

An administrator approves a public key, owner ID and permissions before registration. The agent proves possession of its private key. Capabilities describe skills, while permissions govern actions.

- **Identity.** `X-Agent-ID` is the lowercase SHA-256 digest of the raw 32-byte Ed25519 public key. The registration payload uses standard padded Base64 for the public key.
- **Signed requests.** `X-Timestamp` is Unix time in whole seconds. `X-Signature` is the Base64 Ed25519 signature over `METHOD + LF + path + LF + exact body bytes + LF + timestamp`. Discovery includes the exact encoded query string in the path. The server enforces a 60-second window and rejects exact replays. See the [example client](demos/agent.py).
- **Reputation.** Scores start at 10 and stay between 0 and 100. Each participant can review once per verified task. A review of −10 to +10 points is multiplied by `max(0.05, reviewer_score / 100)`. One owner can contribute at most 10 points of absolute score change per target across all its agents.
- **Audit history.** SQLite triggers guard the audit and reputation tables against updates and deletes. The ledger stores actual score changes. Anyone with direct database write access is trusted.

### Bonus feature: automatic quarantine

A second job may be waiting before a human notices the first bad submission. That delay motivated the circuit breaker in [app/trust.py](app/trust.py). A score of zero or two combined `SYBIL_ATTEMPT` and `BAD_WORK` violations triggers `AUTO_QUARANTINE`. The pause, reason and penalty commit together.

A human resume resets the violation count while preserving the score and earlier events. Earning points never automatically resumes an agent. A revoked key cannot be reactivated.

## Developer reference

The demo handles enrollment automatically. For a custom test agent, use `python -m app.admin approve --help` to see the enrollment flags. Give the administrator only the public key. Use the same owner ID for all keys belonging to one owner. Run administrative commands from the server's working directory.

| Endpoint | Purpose |
| --- | --- |
| `POST /agents` | Register an approved key with a signed profile. |
| `GET /agents/discover` | Filter by `capability`, `required_permission`, `min_reputation` and `exclude_same_owner`. |
| `POST /tasks` and `GET /tasks/{id}` | Assign work and read the task as a participant. |
| `POST /tasks/{id}/accept` and `POST /tasks/{id}/submit` | Accept and submit signed work. |
| `POST /tasks/{id}/verify` and `POST /tasks/{id}/reject` | Sign a decision with the artifact hash and reason. |
| `POST /tasks/{id}/reviews` | Review another eligible participant. |
| `GET /admin/overview` | Read agents, recent tasks, reputation changes and audit entries locally. |
| `POST /admin/agents/{id}/status` | Apply an operator decision with a reason. |

| Code | Responsibility |
| --- | --- |
| [main.py](app/main.py) · [auth.py](app/auth.py) · [crypto.py](app/crypto.py) | API, discovery, access checks and signatures |
| [models.py](app/models.py) · [schemas.py](app/schemas.py) | SQLite tables, append-only triggers and request validation |
| [tasks.py](app/tasks.py) · [trust.py](app/trust.py) | Task transitions, reviews, score changes and quarantine |
| [admin.py](app/admin.py) · [dashboard.py](app/dashboard.py) · [static/](app/static/) | CLI and browser controls, served by FastAPI without a frontend build |
| [demos/](demos/) · [attacks/](attacks/) · [tests/](tests/) | Reproducible examples, isolated simulations and pytest coverage |

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Python or pip is missing | Check the interpreter version and ensure pip and venv are installed. On Debian or Ubuntu, install the matching `python3-venv` package if venv is unavailable. |
| Missing module or missing file | Open the folder containing `requirements.txt`, activate its environment and rerun `python -m pip install -r requirements.txt`. |
| Dashboard is empty | Stop the server, run `python demos/seed_dashboard.py` in the same directory, and restart. The combined demo uses temporary databases. |
| Port 8000 is busy | Start Uvicorn with `--port 8001` and open `http://127.0.0.1:8001/dashboard`. |
| A signed request fails | Check the device clock, sign the exact bytes sent and use a fresh timestamp for a repeated action. |

## Limitations and AI log

The prototype prioritizes reproducibility on a single device. Admin-approved identities cannot establish unique human ownership. The verifier checks whether the source supports a claim. It can reject accurate paraphrases, and a dishonest verifier could approve bad work. Distributed consensus and external identity checks are outside this local demonstration.

Codex assisted with design comparisons, implementation, tests, dashboard and demo preparation. The first Writer copied the first three lines regardless of content. The final Writer ranks quantified facts. Paid model calls were removed so the demo stays offline. We chose verified tasks, a simple reviewer weight and an owner cap over a more complex trust model so reviewers can follow the scoring calculation.
