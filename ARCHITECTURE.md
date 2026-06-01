# Architecture

The technical reference for [knowledge-agents](./README.md). Everything claimed in `README.md` or `CASE_STUDY.md` should be defensible from this document. If you find a mismatch between code and what's written here, treat the code as ground truth and file an issue against this doc.

Read [`README.md`](./README.md) first for the why. This is the how.

***

## The Confidence Gate

A two-stage router that decides whether the model is allowed to answer.

**Stage 1 — Supervisor gate.** Reads the classifier's *self-reported* confidence and decides whether to even attempt resolution.

| Classifier confidence | Supervisor decision | Priority |
| :--- | :--- | :--- |
| `< 0.20` | `immediate_escalation` | P1 (critical) |
| `0.20 – 0.40` | `immediate_escalation` | P2 (high) |
| `0.40 – 0.50` | `proceed_with_resolution` | P3 (medium, caution) |
| `≥ 0.50` | `proceed_with_resolution` | standard |

Source: `my_submission/src/agentic/agents/supervisor_agent.py`, lines 38–172. Also escalates on complexity indicators in the ticket text ("crash", "reinstalled", "frustrating") regardless of confidence.

**Stage 2 — Resolver gate.** The resolver does NOT use its own self-reported confidence. It computes a *derived* confidence from the classifier's confidence, penalized by known confidence-killers.

```
resolver_confidence = classification_confidence × 0.7
                    − (0.10 if sentiment == "frustrated" else 0)
                    − (0.15 if complexity_signals_present else 0)
                    − (other small adjustments)

if resolver_confidence < 0.50: escalate
else: send response
```

Source: `my_submission/src/agentic/agents/resolver_agent.py`, lines 56–120.

**Why two stages?** The supervisor gate prevents the resolver from being called on garbage input (cheap optimization). The resolver gate prevents the resolver from shipping responses it isn't structurally allowed to be confident about (safety). The asymmetry — supervisor uses raw confidence, resolver uses derived — is deliberate: by the time the resolver sees a ticket, the supervisor has already implicitly endorsed it, so the resolver needs an independent skepticism mechanism.

The thresholds (0.20, 0.40, 0.50) are hard-coded in agent files, not in config. Calibrating them against real outcomes is one of the open questions in [`evals/results.md`](./evals/results.md).

***

## Happy path — auto-resolved ticket

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Init as initialize
    participant Cls as ClassifierAgent
    participant Sup as SupervisorAgent
    participant KB as KnowledgeRetrievalTool
    participant Tools as execute_tools<br/>(Account, Subscription)
    participant Res as ResolverAgent
    participant Final as finalize
    participant MM as MemoryManager<br/>(udahub.db)

    User->>Init: ticket_content, user_id
    Init->>MM: retrieve customer_history, preferences
    MM-->>Init: history + prefs
    Init->>Cls: ticket + context
    Cls-->>Sup: {category, confidence=0.85, entities, sentiment}
    Sup->>Sup: confidence >= 0.50 → proceed
    Sup->>KB: keywords from classifier
    KB-->>Tools: top-k articles
    Tools->>Tools: AccountLookup, Subscription ops
    Tools-->>Res: tool_results, knowledge_results
    Res->>Res: derived_confidence = 0.85×0.7 = 0.595 ≥ 0.50 → send
    Res-->>Final: response, confidence
    Final->>MM: log interaction, decisions
    Final-->>User: response, escalated=false
```

***

## Escalation path A — low classification confidence

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Init as initialize
    participant Cls as ClassifierAgent
    participant Sup as SupervisorAgent
    participant Esc as EscalationAgent
    participant Final as finalize
    participant MM as MemoryManager

    User->>Init: ambiguous ticket
    Init->>Cls: ticket + context
    Cls-->>Sup: {category, confidence=0.32, ...}
    Sup->>Sup: 0.20 ≤ conf < 0.40 → escalate_immediate (P2)
    Sup->>Esc: handoff_required, reason="low_classification_confidence"
    Esc->>Esc: build handoff_package
    Esc-->>Final: escalation_id, package
    Final->>MM: log decisions, escalation_outcome
    Final-->>User: escalated=true, package
```

Note: the workflow skips `retrieve_knowledge`, `execute_tools`, and `resolve` entirely when the supervisor escalates. No tokens spent on a doomed resolution.

***

## Escalation path B — resolver self-skepticism

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Cls as ClassifierAgent
    participant Sup as SupervisorAgent
    participant KB as KnowledgeRetrievalTool
    participant Tools as execute_tools
    participant Res as ResolverAgent
    participant Esc as EscalationAgent
    participant Final as finalize

    User->>Cls: billing dispute, frustrated tone
    Cls-->>Sup: {category=BILLING_PAYMENT, confidence=0.78, sentiment="frustrated"}
    Sup->>Sup: 0.78 ≥ 0.50 → proceed
    Sup->>KB: retrieve
    KB-->>Tools: articles
    Tools-->>Res: tool_results
    Res->>Res: derived = 0.78×0.7 − 0.10 (frustrated) − 0.15 (complex) = 0.296
    Res->>Res: 0.296 < 0.50 → escalate
    Res->>Esc: handoff_required, reason="low_resolution_confidence"
    Esc-->>Final: package
    Final-->>User: escalated=true, attempted_resolution included
```

The classifier was confident. The supervisor proceeded. The resolver tried, did the work, and then declined to ship. This is the Gate doing its job.

***

## State contract (`EnhancedAgentState`)

Source: `my_submission/src/agentic/enhanced_workflow.py:24-55`.

| Field | Type | First writer | Reader(s) | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `messages` | `List[BaseMessage]` | caller | all | LangGraph's standard message channel; `MemorySaver` checkpoints this |
| `ticket_content` | `str` | `initialize` | classify, resolve | extracted from latest `HumanMessage` |
| `session_id` | `str` | `initialize` | all | uuid4 if not supplied; threads ↔ MemorySaver |
| `user_id` | `str` | caller / `initialize` | initialize, memory_manager | "unknown_user" → no personalization |
| `ticket_id` | `str` | `initialize` | all logging | uuid4; primary key in `agent_decisions` |
| `classification` | `dict` | `classify` | supervise, retrieve_knowledge, resolve | `{category, priority, confidence, entities, sentiment, suggested_tools, escalate}` |
| `supervisor_decision` | `dict` | `supervise` | conditional edge | `{decision, immediate_escalation, priority_level, special_instructions}` |
| `knowledge_results` | `str` | `retrieve_knowledge` | resolve | concatenated top-k article text |
| `tool_results` | `str` | `execute_tools` | resolve | concatenated tool output |
| `resolution_result` | `dict` | `resolve` | conditional edge, finalize | `{response, confidence, next_actions, resolution_type, escalate}` |
| `escalation_result` | `dict` | `escalate` | finalize | full handoff package (see below) |
| `final_response` | `str` | `finalize` | caller | the string returned to the user |
| `escalate` | `bool` | `finalize` | caller | top-level escalation flag |
| `confidence` | `float` | `finalize` | caller | derived confidence at the moment of finalization |
| `next_actions` | `List[str]` | `resolve` / `escalate` | caller | suggested follow-ups |
| `customer_history` | `List[dict]` | `initialize` | classify, resolve | from `interaction_history` table |
| `customer_preferences` | `dict` | `initialize` | classify, resolve | from `customer_preferences` table |
| `personalized_context` | `dict` | `initialize` | resolve | composed brief for the resolver prompt |
| `agent_logs` | `List[str]` | all nodes | finalize | human-readable trace |
| `processing_times` | `dict` | all nodes | finalize | per-node millis |
| `errors` | `List[str]` | any | finalize | non-fatal error accumulator |

***

## Data flow per node

```
┌────────────────────┐
│ initialize         │  reads:  udahub.db { interaction_history, customer_preferences }
│                    │  writes: udahub.db { agent_decisions (init log) }
└────────┬───────────┘
         ▼
┌────────────────────┐
│ classify           │  reads:  state.ticket_content, state.customer_history
│                    │  writes: udahub.db { agent_decisions (classification log) }
└────────┬───────────┘
         ▼
┌────────────────────┐
│ supervise          │  reads:  state.classification
│                    │  writes: udahub.db { agent_decisions (supervision log) }
└────────┬───────────┘
         ├── escalate_immediate ──────────┐
         ▼                                │
┌────────────────────┐                    │
│ retrieve_knowledge │ reads: cultpass_articles.jsonl (file)
│                    │ writes: state.knowledge_results
└────────┬───────────┘                    │
         ▼                                │
┌────────────────────┐                    │
│ execute_tools      │ reads:  cultpass.db { users, subscriptions, reservations }
│                    │ writes: cultpass.db { subscriptions } (pause/resume/cancel)
│                    │ writes: udahub.db { agent_decisions (tool log) }
└────────┬───────────┘                    │
         ▼                                │
┌────────────────────┐                    │
│ resolve            │ reads: state.{classification, knowledge, tools, personalized_context}
│                    │ writes: udahub.db { agent_decisions (resolution log) }
└────┬───────────────┘                    │
     ├── escalate ────────────────────────┤
     ▼                                    ▼
┌────────────────────┐    ┌──────────────────────┐
│ finalize           │ ←──│ escalate              │
│                    │    │  writes: udahub.db   │
│ writes: udahub.db  │    │  { agent_decisions   │
│ { interaction_     │    │    (escalation log)} │
│   history }        │    └──────────────────────┘
└────────────────────┘
```

**Key invariant**: `cultpass.db` (the fictional customer business) is read-only except for `subscriptions` mutations triggered by `SubscriptionManagementTool`. `udahub.db` (the agent's own state) is freely writable. The split makes "customer data" vs "agent memory" explicit at the schema level.

***

## Extension points

### Add a new tool

1. Create `my_submission/src/agentic/tools/your_tool.py` exposing a class with one or more `@tool`-decorated methods (LangChain convention).
2. Register it in `my_submission/src/agentic/tools/__init__.py` by adding it to `ALL_TOOLS`.
3. Teach `ClassifierAgent` about it: add the tool name to the `suggested_tools` enum in `classifier_agent.py`'s system prompt.
4. Update the `_execute_tools_node` dispatch in `enhanced_workflow.py` to call the tool when suggested.
5. Add an eval example to `evals/dataset.jsonl` that should trigger the new tool, with `expected_tools: ["YourTool"]`.

### Add a new agent node

1. Create `my_submission/src/agentic/agents/your_agent.py`.
2. Instantiate it in `EnhancedUDAHubOrchestrator.__init__`.
3. Add a node function `_your_node(self, state)` in `enhanced_workflow.py`.
4. Wire edges via `workflow.add_edge` or `workflow.add_conditional_edges`.
5. Add the agent's outputs to `EnhancedAgentState`.
6. Log every decision through `self.memory_manager.log_agent_decision(...)` so it shows up in `agent_decisions` for analysis.

### Change escalation policy

Edit `SupervisorAgent.evaluate_classification()` (lines 38–172) to adjust the threshold ladder. To change the resolver's derived-confidence formula, edit `ResolverAgent._calculate_confidence()` (lines 56–120). Whenever you change either, re-run `evals/` to see the impact on the failure-mode breakdown.

### Replace the keyword retrieval with semantic

`KnowledgeRetrievalTool.search_articles_by_keywords` is BM25-ish (`title × 3`, `tags × 2`, `content × 1`) over a JSONL file. To swap for embeddings:

1. Add an init step that embeds every article in `cultpass_articles.jsonl` via `sentence-transformers` (already in `pyproject.toml`).
2. Store vectors in a new table `cultpass.db.article_embeddings`, or use `chromadb` (also already a dep) with a local persistent path.
3. Replace the keyword loop with `cosine_similarity` over the query embedding.
4. Keep keyword search as fallback when vector similarity is below 0.5 — paraphrased queries can still benefit from lexical match.

***

## Wired vs. aspirational dependencies

`pyproject.toml` declares more than the code uses. This matters because a new contributor opening the repo will see the deps and assume they're load-bearing.

| Dependency | Status | Notes |
| :--- | :--- | :--- |
| `langchain`, `langgraph`, `langchain-openai` | wired | core orchestration |
| `langchain-community` | wired | tool decorators |
| `openai` | wired | underlying client |
| `python-dotenv` | wired | `.env` loaded at app startup |
| `sqlalchemy` | wired | ORM for both DBs |
| `pydantic` | wired | LangChain dependency |
| `jupyter`, `ipykernel` | wired | notebooks 01/02/03 |
| `sentence-transformers` | **installed, unused** | reserved for v2 semantic retrieval |
| `chromadb` | **installed, unused** | reserved for v2 vector store |
| `fastapi`, `uvicorn` | **installed, unused** | no HTTP layer exists; reserved for v2 |
| `pandas`, `numpy`, `matplotlib`, `seaborn` | **installed, unused in agent code** | possibly used in notebook EDA |

The "installed, unused" cluster is a small but real **tech debt signal**. Either wire them up or drop them — leaving them in misleads readers and bloats the install.

***

## Where the architecture is fragile

Three real seams that would break under load. Each is also tracked in [`CASE_STUDY.md`](./CASE_STUDY.md) and folded into [`DEPLOYMENT_PLAYBOOK.md`](./DEPLOYMENT_PLAYBOOK.md).

1. **Module-level orchestrator instantiation.** `enhanced_workflow.py:741` does `enhanced_uda_hub = EnhancedUDAHubOrchestrator()` at import time. Importing the module instantiates all four agents and four `ChatOpenAI` clients. Consumers cannot import without `OPENAI_API_KEY` set, and they cannot dependency-inject mocks. Fix in v2: remove the module-level singleton; require explicit construction.

2. **`MemorySaver` is in-process.** LangGraph's default checkpointer lives in memory. Two concurrent invocations sharing a `thread_id` will interleave state non-deterministically. Fine for a single-tenant notebook; broken the moment more than one user is in flight. Fix in v2: swap to `SqliteSaver` or `PostgresSaver`.

3. **Confidence is reported, not calibrated.** The classifier's `confidence` field is a number the LLM outputs because we asked it to. Nothing in the loop verifies that `0.85` actually corresponds to 85% historical correctness. `agent_decisions` already logs every confidence score and outcome — the data exists to calibrate, but the calibration step doesn't.

***

*This document is the technical floor under [`README.md`](./README.md). If you want the narrative, start there. If you want the story behind the design choices, read [`CASE_STUDY.md`](./CASE_STUDY.md).*
