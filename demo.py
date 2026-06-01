"""Live demo of the knowledge-agents Confidence Gate.

Runs four hand-picked tickets through EnhancedUDAHubOrchestrator, prints the
full agent trace (classifier decision, supervisor gate, tool calls, resolver
gate, final response), and saves a markdown transcript to demo_output.md.

The four tickets are chosen to exercise four distinct paths through the graph:
    1. Auto-resolve         (happy path)
    2. Escalate (Stage 1)   (supervisor catches low classification confidence)
    3. Escalate (Stage 2)   (resolver catches high-classification but unsafe-to-ship)
    4. Tool-driven resolve  (requires SubscriptionManagementTool)

Usage:
    uv run --project my_submission python demo.py

Runtime: ~30 seconds, ~$0.02 in gpt-4o-mini tokens at current pricing.
"""

from __future__ import annotations

import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
SRC = REPO_ROOT / "my_submission" / "src"
if not SRC.exists():
    sys.exit(f"FATAL: expected source tree at {SRC} — not found.")
sys.path.insert(0, str(SRC))

ENV_PATH = SRC / ".env"
if ENV_PATH.exists():
    from dotenv import load_dotenv
    load_dotenv(ENV_PATH)


DEMO_TICKETS = [
    {
        "title": "1. Auto-resolve (happy path)",
        "expected_path": "classify → supervise (pass) → retrieve → tools → resolve (pass) → finalize",
        "ticket": "I forgot my CultPass password and the reset email never arrived. Can you help me get back in?",
        "customer_id": "1",
        "narration": "Clear single-issue request. Classifier should pick LOGIN_ISSUE with high confidence; resolver should walk through password recovery steps. Neither gate triggers.",
    },
    {
        "title": "2. Stage-1 escalation (supervisor gate)",
        "expected_path": "classify → supervise (fail < 0.40) → escalate → finalize",
        "ticket": "Hello, I have a question about the thing.",
        "customer_id": "2",
        "narration": "Maximally vague. Classifier confidence should drop into the 0.20–0.40 band; supervisor escalates P2 without ever calling the resolver. No tokens wasted on a doomed resolution.",
    },
    {
        "title": "3. Stage-2 escalation (resolver gate)",
        "expected_path": "classify → supervise (pass) → retrieve → tools → resolve (fail < 0.50) → escalate → finalize",
        "ticket": "You double-billed me again this month — two $29.99 charges on the same card, four days apart. Refund both today or I'm disputing with my bank and canceling permanently. This is the third time.",
        "customer_id": "3",
        "narration": "Clear billing category, but frustrated sentiment + financial-dispute complexity drag derived confidence below 0.50. Resolver tries, then declines to ship. The classifier was confident; the resolver was structurally skeptical.",
    },
    {
        "title": "4. Tool-driven resolve",
        "expected_path": "classify → supervise (pass) → retrieve → tools (SubscriptionManagement) → resolve (pass) → finalize",
        "ticket": "Please pause my CultPass subscription for next month — I'll be traveling and can't make any experiences. Resume it on the 1st of the following month if possible.",
        "customer_id": "4",
        "narration": "Clear ACCOUNT_MANAGEMENT request that requires actually mutating the subscriptions table via SubscriptionManagementTool. Resolver should confirm the operation succeeded and report back.",
    },
]


def header(s: str) -> str:
    return f"\n\033[1;36m{s}\033[0m\n" + "─" * len(s)


def kv(label: str, value: object, indent: int = 2) -> str:
    return f"{' ' * indent}\033[2m{label}:\033[0m {value}"


def run_one(orchestrator, t: dict) -> dict:
    """Invoke orchestrator on a single demo ticket, capture trace, return result dict."""
    from langchain_core.messages import HumanMessage

    ticket_id = f"demo-{uuid.uuid4().hex[:8]}"
    session_id = f"demo-{uuid.uuid4().hex[:8]}"

    initial_state = {
        "messages": [HumanMessage(content=t["ticket"])],
        "ticket_content": t["ticket"],
        "session_id": session_id,
        "user_id": t["customer_id"],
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
    state = orchestrator.orchestrator.invoke(initial_state, config)
    latency = time.perf_counter() - t0
    return {"state": state, "latency": latency, "ticket_id": ticket_id}


def print_trace(t: dict, run: dict) -> str:
    """Print the full trace to stdout and return the same content as markdown for demo_output.md."""
    s = run["state"]
    cls = s.get("classification") or {}
    sup = s.get("supervisor_decision") or {}
    res = s.get("resolution_result") or {}
    esc = s.get("escalation_result") or {}

    print(header(t["title"]))
    print(kv("ticket", t["ticket"]))
    print(kv("expected_path", t["expected_path"]))
    print(kv("narration", t["narration"]))
    print()
    print(kv("→ classifier", f"category={cls.get('category')} confidence={cls.get('confidence')} priority={cls.get('priority')} sentiment={cls.get('sentiment')}"))
    print(kv("→ supervisor", f"proceed={sup.get('proceed_with_resolution')} immediate_escalation={sup.get('immediate_escalation')} priority={sup.get('priority_level')} complexity={sup.get('estimated_complexity')}"))
    if not sup.get("immediate_escalation"):
        print(kv("→ resolver", f"confidence={res.get('confidence')} resolution_type={res.get('resolution_type')} escalate={res.get('escalate')}"))
    if s.get("escalate"):
        print(kv("→ escalation", f"reason={esc.get('handoff_package', {}).get('escalation_details', '(see log)')}"))
    print()
    print(kv("final_response", (s.get("final_response") or "")[:500]))
    print(kv("escalated", s.get("escalate")))
    print(kv("latency", f"{run['latency']*1000:.0f} ms"))

    # Build markdown
    md = []
    md.append(f"### {t['title']}\n")
    md.append(f"**Ticket**: {t['ticket']}  ")
    md.append(f"**Expected path**: `{t['expected_path']}`  ")
    md.append(f"**Narration**: {t['narration']}\n")
    md.append("| Stage | Field | Value |")
    md.append("| --- | --- | --- |")
    md.append(f"| classifier | category | `{cls.get('category')}` |")
    md.append(f"| classifier | confidence | `{cls.get('confidence')}` |")
    md.append(f"| classifier | priority | `{cls.get('priority')}` |")
    md.append(f"| classifier | sentiment | `{cls.get('sentiment')}` |")
    md.append(f"| supervisor | proceed_with_resolution | `{sup.get('proceed_with_resolution')}` |")
    md.append(f"| supervisor | immediate_escalation | `{sup.get('immediate_escalation')}` |")
    md.append(f"| supervisor | priority_level | `{sup.get('priority_level')}` |")
    md.append(f"| supervisor | estimated_complexity | `{sup.get('estimated_complexity')}` |")
    if not sup.get("immediate_escalation"):
        md.append(f"| resolver | confidence | `{res.get('confidence')}` |")
        md.append(f"| resolver | resolution_type | `{res.get('resolution_type')}` |")
        md.append(f"| resolver | escalate | `{res.get('escalate')}` |")
    md.append(f"| final | escalated | `{s.get('escalate')}` |")
    md.append(f"| final | latency_ms | `{run['latency']*1000:.0f}` |")
    md.append("")
    final_resp = (s.get("final_response") or "")[:1000]
    md.append("**Final response**:")
    md.append("")
    md.append("```")
    md.append(final_resp)
    md.append("```")
    md.append("")
    return "\n".join(md)


def main() -> int:
    import os
    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("FATAL: OPENAI_API_KEY not set. Source my_submission/.env or export it.")

    print("Loading orchestrator (instantiating 4 LLM clients) ...")
    from agentic.enhanced_workflow import enhanced_uda_hub

    md_parts = ["# Demo Output\n"]
    md_parts.append("Output from running `demo.py` against the live orchestrator. Each section shows one ticket flowing through the four-agent graph, with the per-stage decisions exposed.\n")
    md_parts.append("See [`README.md`](./README.md#the-confidence-gate) for what the stages mean.\n")

    for t in DEMO_TICKETS:
        try:
            run = run_one(enhanced_uda_hub, t)
            md_parts.append(print_trace(t, run))
        except Exception as e:
            print(f"\033[1;31mERROR on '{t['title']}': {type(e).__name__}: {e}\033[0m")
            md_parts.append(f"### {t['title']}\n\n**ERROR**: `{type(e).__name__}: {e}`\n")

    out = REPO_ROOT / "demo_output.md"
    out.write_text("\n".join(md_parts) + "\n")
    print(header(f"Transcript written to {out}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
