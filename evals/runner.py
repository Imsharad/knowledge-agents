"""Eval runner for the knowledge-agents orchestrator.

Reads dataset.jsonl, runs each example through EnhancedUDAHubOrchestrator,
writes per-example results to results.jsonl. Aggregate scoring happens in
score.py.

Usage:
    # Dry run — estimate cost only:
    python evals/runner.py

    # Live run — actually invoke the orchestrator (costs ~$0.50-2 in gpt-4o-mini tokens):
    python evals/runner.py --confirm

    # Run a single example by id:
    python evals/runner.py --confirm --only eval-001

Output:
    evals/results.jsonl   per-example structured results
    stdout                live progress + estimated cost
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "my_submission" / "src"
if not SRC.exists():
    sys.exit(f"FATAL: expected source tree at {SRC} — not found.")
sys.path.insert(0, str(SRC))

# Load .env BEFORE importing the orchestrator. enhanced_workflow.py instantiates
# a module-level orchestrator on import, which requires OPENAI_API_KEY.
ENV_PATH = SRC / ".env"
if ENV_PATH.exists():
    from dotenv import load_dotenv
    load_dotenv(ENV_PATH)

DATASET = Path(__file__).resolve().parent / "dataset.jsonl"
RESULTS = Path(__file__).resolve().parent / "results.jsonl"

# gpt-4o-mini pricing as of 2025-Q4 (USD per million tokens)
PRICE_INPUT_PER_M = 0.15
PRICE_OUTPUT_PER_M = 0.60

# Conservative budget cap. Above this, runner refuses to start without --override-budget.
DEFAULT_BUDGET_USD = 5.00

# Per-ticket token budget (used for the dry-run estimate). 5 LLM calls × ~1500 tokens average.
ESTIMATED_INPUT_TOKENS_PER_TICKET = 7500
ESTIMATED_OUTPUT_TOKENS_PER_TICKET = 1500


def estimate_cost(num_tickets: int) -> float:
    input_cost = (num_tickets * ESTIMATED_INPUT_TOKENS_PER_TICKET / 1_000_000) * PRICE_INPUT_PER_M
    output_cost = (num_tickets * ESTIMATED_OUTPUT_TOKENS_PER_TICKET / 1_000_000) * PRICE_OUTPUT_PER_M
    return input_cost + output_cost


def load_dataset() -> list[dict[str, Any]]:
    if not DATASET.exists():
        sys.exit(f"FATAL: dataset not found at {DATASET}")
    examples = []
    for line in DATASET.read_text().splitlines():
        line = line.strip()
        if line:
            examples.append(json.loads(line))
    return examples


def run_example(orchestrator, example: dict[str, Any]) -> dict[str, Any]:
    """Invoke the orchestrator on one example. Returns a structured result row."""
    from langchain_community.callbacks import get_openai_callback
    from langchain_core.messages import HumanMessage

    ticket_id = f"eval-{example['id']}-{uuid.uuid4().hex[:8]}"
    session_id = f"eval-session-{uuid.uuid4().hex[:8]}"

    initial_state = {
        "messages": [HumanMessage(content=example["ticket"])],
        "ticket_content": example["ticket"],
        "session_id": session_id,
        "user_id": example["customer_id"],
        "ticket_id": ticket_id,
        "classification": {},
        "supervisor_decision": {},
        "knowledge_results": "",
        "tool_results": "",
        "resolution_result": {},
        "escalation_result": {},
        "final_response": "",
        "escalate": False,
        "confidence": 0.0,
        "next_actions": [],
        "customer_history": [],
        "customer_preferences": {},
        "personalized_context": {},
        "agent_logs": [],
        "processing_times": {},
        "errors": [],
    }
    config = {"configurable": {"thread_id": session_id}}

    t0 = time.perf_counter()
    error = None
    with get_openai_callback() as cb:
        try:
            result_state = orchestrator.orchestrator.invoke(initial_state, config)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            result_state = {}
    latency_ms = (time.perf_counter() - t0) * 1000

    # Pull tool-call records from the agent_decisions table for this ticket_id.
    tool_calls = _extract_tool_calls(orchestrator, ticket_id)

    classification = result_state.get("classification", {}) or {}
    supervisor_decision = result_state.get("supervisor_decision", {}) or {}
    resolution_result = result_state.get("resolution_result", {}) or {}

    return {
        "id": example["id"],
        "ticket_id": ticket_id,
        "ticket": example["ticket"][:200],
        "expected_category": example["expected_category"],
        "actual_category": classification.get("category"),
        "classification_confidence": classification.get("confidence"),
        "expected_escalation": example["expected_escalation"],
        "actual_escalation": bool(result_state.get("escalate")),
        "escalation_reason": (
            "low_classification_confidence"
            if supervisor_decision.get("immediate_escalation")
            else "low_resolution_confidence"
            if resolution_result.get("escalate")
            else None
        ),
        "expected_tools": example["expected_tools"],
        "actual_tools": tool_calls,
        "resolution_confidence": resolution_result.get("confidence"),
        "final_response_preview": (result_state.get("final_response") or "")[:300],
        "latency_ms": round(latency_ms, 1),
        "tokens_input": cb.prompt_tokens,
        "tokens_output": cb.completion_tokens,
        "cost_usd": round(
            (cb.prompt_tokens / 1_000_000) * PRICE_INPUT_PER_M
            + (cb.completion_tokens / 1_000_000) * PRICE_OUTPUT_PER_M,
            6,
        ),
        "persona": example["persona"],
        "error": error,
    }


def _extract_tool_calls(orchestrator, ticket_id: str) -> list[str]:
    """Read agent_decisions for this ticket and return the tool names invoked."""
    try:
        from sqlalchemy import text
        with orchestrator.memory_manager.engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT decision_type, decision_data FROM agent_decisions "
                    "WHERE ticket_id = :tid"
                ),
                {"tid": ticket_id},
            ).fetchall()
        tools = []
        for row in rows:
            decision_type = row[0] or ""
            if "tool" in decision_type.lower():
                try:
                    data = json.loads(row[1]) if row[1] else {}
                    name = data.get("tool_name") or data.get("tool") or decision_type
                    if name and name not in tools:
                        tools.append(name)
                except (json.JSONDecodeError, TypeError):
                    pass
        return tools
    except Exception:
        return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--confirm", action="store_true", help="actually invoke the orchestrator (otherwise dry-run estimate only)")
    parser.add_argument("--only", type=str, default=None, help="run a single example by id")
    parser.add_argument("--override-budget", type=float, default=None, help=f"raise the safety cap above ${DEFAULT_BUDGET_USD}")
    args = parser.parse_args()

    examples = load_dataset()
    if args.only:
        examples = [e for e in examples if e["id"] == args.only]
        if not examples:
            sys.exit(f"No example with id={args.only}")

    estimated = estimate_cost(len(examples))
    budget = args.override_budget or DEFAULT_BUDGET_USD

    print(f"Eval runner — {len(examples)} examples")
    print(f"Estimated cost (rough): ${estimated:.3f} USD")
    print(f"Budget cap: ${budget:.2f} USD")

    if estimated > budget:
        sys.exit(f"FATAL: estimated cost ${estimated:.3f} exceeds budget ${budget:.2f}. Pass --override-budget to raise.")

    if not args.confirm:
        print("\nDry run only. Pass --confirm to execute against the API.")
        return 0

    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("FATAL: OPENAI_API_KEY not set. Source my_submission/.env or export it.")

    print("\nImporting orchestrator (this instantiates 4 LLM clients) ...")
    from agentic.enhanced_workflow import enhanced_uda_hub  # module-level singleton

    print(f"Writing results to {RESULTS}")
    RESULTS.unlink(missing_ok=True)

    total_cost = 0.0
    with RESULTS.open("w") as out:
        for i, example in enumerate(examples, 1):
            print(f"  [{i:2d}/{len(examples)}] {example['id']} ({example['persona']}) ...", end=" ", flush=True)
            row = run_example(enhanced_uda_hub, example)
            total_cost += row["cost_usd"]
            out.write(json.dumps(row) + "\n")
            out.flush()

            if row["error"]:
                print(f"ERROR: {row['error']}")
            else:
                cat_ok = "✓" if row["actual_category"] == row["expected_category"] else "✗"
                esc_ok = "✓" if row["actual_escalation"] == row["expected_escalation"] else "✗"
                print(f"cat={cat_ok} esc={esc_ok} {row['latency_ms']:.0f}ms ${row['cost_usd']:.4f}")

            if total_cost > budget:
                print(f"\nBudget exceeded at ticket {i}. Stopping early.")
                break

    print(f"\nDone. Total cost: ${total_cost:.4f} USD")
    print(f"Next: python evals/score.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
