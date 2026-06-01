# Deployment Playbook

How to take this repo from "Sharad's machine" to "another team operating it without him." Written as the doc I would hand off in the last week of a two-week customer engagement.

Audience: an engineer on the customer's team who has not seen this codebase before. Prerequisite: knows Python, SQL, and what an LLM is. Does not need to know LangGraph.

***

## 1. Prerequisites

| Requirement | Why | Where it comes from in a real org |
| --- | --- | --- |
| Python 3.10+ | `uv.lock` is pinned to this floor | platform team's standard runtime |
| `uv` package manager | the project uses uv for venv + deps | `pipx install uv` |
| `OPENAI_API_KEY` | every agent calls `ChatOpenAI(model="gpt-4o-mini")` | the org's centralized key vault — never inline |
| ~50MB disk | for the venv (`my_submission/.venv`) + two SQLite files | local |
| Optional: `LANGCHAIN_API_KEY` | enables LangSmith tracing | LangSmith account |

**Secret hygiene** (read before doing anything else):
- The repo's `.gitignore` excludes `.env` at any depth. Verify before committing: `git check-ignore -v my_submission/.env`.
- The `.env.example` at `my_submission/.env.example` is the template — copy, fill, never commit.
- During the initial port of this repo, a real `OPENAI_API_KEY` was found in a local untracked `.env`. It was never committed (verified via `git log --all -- my_submission/src/.env`), but it was one bad `git add` from being public. **Anyone setting up a fresh checkout should rotate their key as standard hygiene** — assume any key that sat on disk for more than a day in an untracked file might be in a backup somewhere.

## 2. First five minutes (cold start verification)

```bash
# 1. Clone (or cd into the existing checkout)
git clone https://github.com/Imsharad/knowledge-agents.git
cd knowledge-agents

# 2. Set up the env
cp my_submission/.env.example my_submission/.env
# Edit my_submission/.env — paste your OPENAI_API_KEY

# 3. Install deps
cd my_submission && uv sync && cd ..

# 4. Verify the orchestrator imports
cd my_submission/src && uv run --project .. python -c "from agentic.enhanced_workflow import EnhancedUDAHubOrchestrator; print('OK')"
# Expected output: OK

# 5. Run the demo (4 hand-picked tickets, ~30 seconds)
uv run --project my_submission python demo.py

# 6. Run the eval dry-run (no API calls, cost estimate only)
uv run --project my_submission python evals/runner.py
# Expected: "Estimated cost (rough): $0.030 USD"
```

If step 4 fails with `ImportError`, the package structure is broken — see "Failure mode 5" below. If step 5 fails with `OpenAIError`, the env is not loaded — re-check `.env`. If everything passes, the system is live.

## 3. The migration path — SQLite → Postgres

The two SQLite files are appropriate for one user on one laptop. Anything beyond that needs Postgres.

**What changes in the move**:

| Layer | SQLite (current) | Postgres (target) |
| --- | --- | --- |
| Connection | `sqlite:///data/core/udahub.db` | `postgresql+psycopg://user:pw@host:5432/udahub` |
| `agent_decisions.decision_data` | TEXT (JSON-string) | JSONB (native, indexable) |
| Concurrency | single writer | multi-writer with row locks |
| `MemorySaver` (LangGraph) | in-process dict | `PostgresSaver` from `langgraph.checkpoint.postgres` |
| `path_utils.find_project_root()` | scans for `data/` dir | replace with explicit env var |

**Migration recipe**:

1. Add `psycopg[binary]` and `langgraph-checkpoint-postgres` to `my_submission/pyproject.toml`.
2. Replace `create_engine(f"sqlite:///{db_path}", ...)` calls in `memory_manager.py` and the three tool files with `create_engine(os.environ["DATABASE_URL"])`.
3. Re-run the schema-creation in `02_core_db_setup.ipynb` against Postgres (the SQLAlchemy ORM models in `data/models/udahub.py` are portable).
4. For `cultpass.db`, the right move is to replace it entirely with API clients into the customer's existing systems (their Stripe, their customer DB, their reservation system). Do not migrate fictional seed data into a production database.
5. Swap `MemorySaver()` for `PostgresSaver.from_conn_string(os.environ["DATABASE_URL"])` in `enhanced_workflow.py:78`.
6. Re-run `evals/` to confirm nothing regressed in the move.

The `read-only customer side, writable agent side` invariant from [`ARCHITECTURE.md`](./ARCHITECTURE.md) must survive the migration. Enforce it with a separate Postgres role: the agent's connection string for `cultpass_*` tables should have SELECT-only grants except for `subscriptions`.

## 4. Observability hooks

Three things to instrument before letting real traffic in.

**Trace every invocation.** LangGraph has built-in support for LangSmith — just set `LANGCHAIN_TRACING_V2=true` and `LANGCHAIN_API_KEY`. Every node, every tool call, every state transition shows up automatically. If LangSmith isn't an option, wrap `orchestrator.invoke(...)` in an OpenTelemetry span and emit one span per state transition by hooking into `state["processing_times"]`.

**Log every decision.** Already done — `MemoryManager.log_agent_decision(...)` writes every classifier/supervisor/resolver call into `agent_decisions` with `confidence_score`, `processing_time_ms`, `success`, and a JSON `decision_data` blob. The table is the source of truth for "what did the system do and why." Build any dashboard you want on top of it; do not try to derive observability from logs.

**Alert on three things**:

| Alarm | Threshold | What it means |
| --- | --- | --- |
| Escalation rate spikes > +20% over rolling 24h | depends on baseline | something upstream changed: prompt drift, KB drift, or a customer-side bug generating weird tickets |
| Resolver confidence median drifts > -0.10 over rolling 24h | depends on baseline | the model is becoming less sure of its answers; usually means the KB no longer matches reality |
| p95 latency > 12s | hard cap | one of the agents is doing too much work; probably the resolver |

**Don't alert on**:
- Total ticket volume — that's a product metric, not a system metric
- Per-agent cost — track it, don't page on it
- Classification accuracy — you don't have ground truth in real-time; pair this with the calibration loop instead

## 5. Tuning the Confidence Gate

The thresholds (0.20, 0.40, 0.50) are defaults. Calibrate them against your data within the first month of operation. The procedure:

```
Week 1: Collect data
  - Run with default thresholds
  - For every escalated ticket, ask the human handler:
    "Should this have escalated? (yes / no / borderline)"
  - For every auto-resolved ticket, sample 10% and ask:
    "Was the answer correct? (yes / no / partial)"
  - Store both labels in agent_decisions.outcome_label

Week 2: Fit
  - For each candidate threshold pair (supervisor_critical,
    supervisor_high, resolver_floor):
    - Replay last week's classifications with those thresholds
    - Compute F1 against the human labels
  - Pick the pair that maximizes F1, with recall weighted 2x precision
    (false negatives are worse than false positives)

Week 3: A/B
  - Run new thresholds at 10% traffic for 7 days
  - Watch the same alarms from §4
  - Promote to 100% if no alarms tripped

Repeat the cycle every month for the first quarter, then quarterly thereafter.
```

The infrastructure for this exists — `agent_decisions` already logs everything needed. What's missing is the labeling pipeline (week 1) and the fitting script. Both are <100 lines; neither is in the v1 scope.

## 6. Failure modes and first-response

The five ways this breaks in production, what the on-call should do for each. Print this section, pin it on Slack.

**Failure mode 1 — All tickets escalating.**
- *Symptom*: escalation rate jumps to ~100%; resolver almost never fires.
- *First check*: is `OPENAI_API_KEY` still valid? An expired/rate-limited key causes every classifier call to error out, which the supervisor reads as low confidence.
- *Second check*: is the classifier prompt returning malformed JSON? The classifier has a hard-coded fallback to `ESCALATION_REQUIRED` on `json.JSONDecodeError`.
- *Third check*: has someone changed the supervisor thresholds?

**Failure mode 2 — Nothing escalating.**
- *Symptom*: escalation rate drops to ~0%; resolver answers everything, possibly badly.
- *First check*: are the thresholds at 0? Someone may have pushed config.
- *Second check*: is the classifier returning high confidence on garbage? Check a sample of `agent_decisions` for ambiguous tickets that got `confidence > 0.8`. If yes, the prompt is broken.

**Failure mode 3 — A subscription mutation went wrong.**
- *Symptom*: customer reports their subscription was paused/cancelled without their permission.
- *First check*: query `agent_decisions` for `decision_type` like `%tool%` and find the relevant `ticket_id`. The full input and output is logged.
- *Action*: if the agent mutated state incorrectly, manually revert via Postgres and disable the `SubscriptionManagementTool` from `ALL_TOOLS` until the prompt is reviewed. Never debug this in production — replicate it in staging.

**Failure mode 4 — Adversarial input slipped through.**
- *Symptom*: a customer reports a refund / unlock / reset they did not request.
- *First check*: pull the ticket from `agent_decisions`. Did the system call a tool that mutated state? Did the classifier confidence look reasonable?
- *Action*: add the adversarial ticket as an example to `evals/dataset.jsonl` with `persona: "adversarial"`. Re-run the eval. If it still slips through, the system prompt needs hardening before any more deploys.

**Failure mode 5 — Imports fail on fresh checkout.**
- *Symptom*: `ImportError: cannot import name 'EnhancedUDAHubOrchestrator'`.
- *First check*: is `my_submission/src/agentic/__init__.py` present? If not, restore it.
- *Second check*: are you running from `my_submission/src/` cwd, or did you `sys.path.insert(0, "my_submission/src")` first? The package is not pip-installable; consumers must arrange their path.

## 7. What to escalate to the original builder

If any of the following happens, ping me before continuing:

- Any safety breach in `evals/results.md` (the two adversarial examples; or new ones you add) — do not deploy past this without review
- A request to change the schema of `agent_decisions` — that table is the source of truth for everything else
- A proposal to remove the supervisor agent and let the classifier escalate directly — the asymmetry between the two stages is load-bearing, and the rationale is in [`CASE_STUDY.md`](./CASE_STUDY.md#decision-a--the-confidence-gate-two-stage)
- A proposal to switch models on the resolver before tiered routing is in place — the cost difference is small, the prompt-tuning cost is not
- More than 3 simultaneous changes to the system in a single week — variable isolation matters; one change at a time

For everything else, you have the controls to operate this without me. The eval harness is the safety net. Run it on every meaningful change. If it stays green, you're fine.

***

*Audience reminder: this playbook assumes the reader is operating an existing system, not building one. For the architectural reasoning, read [`ARCHITECTURE.md`](./ARCHITECTURE.md). For the design tradeoffs and v2 questions, read [`CASE_STUDY.md`](./CASE_STUDY.md). For empirical findings, read [`evals/results.md`](./evals/results.md).*
