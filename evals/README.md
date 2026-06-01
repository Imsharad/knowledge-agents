# evals/

A hand-graded benchmark for the knowledge-agents orchestrator. 15 examples covering the realistic ticket distribution (auto-resolve, escalate, ambiguous, retrieval-blind, off-policy, adversarial). Designed to surface where the Confidence Gate over- or under-triggers — not to celebrate green ticks.

This is the keystone artifact in the recent docs and eval pass. If you read one thing in this repo after the top-level `README.md`, read [`results.md`](./results.md).

## Files

| File | What it is |
| --- | --- |
| [`dataset.jsonl`](./dataset.jsonl) | 15 graded examples. One JSON per line. |
| [`rubric.md`](./rubric.md) | Metrics, targets, what we deliberately don't measure |
| [`runner.py`](./runner.py) | Invokes the orchestrator on each example, writes `results.jsonl` |
| [`score.py`](./score.py) | Aggregates `results.jsonl` into `results.md` |
| `results.jsonl` | Per-example raw results (committed after first run) |
| [`results.md`](./results.md) | Human-readable scorecard (committed after first run) |

## Quick start

```bash
# From repo root:
cp my_submission/.env.example my_submission/.env
# ... edit my_submission/.env to add your OPENAI_API_KEY ...

cd my_submission && uv sync && cd ..

# Dry-run cost estimate (does NOT call the API):
uv run --project my_submission python evals/runner.py

# Live run (costs ~$0.50–2.00 against gpt-4o-mini at current pricing):
uv run --project my_submission python evals/runner.py --confirm

# Render scorecard:
uv run --project my_submission python evals/score.py
cat evals/results.md
```

## Why this dataset and not the existing `comprehensive_tests.py`?

Different jobs:

| | `my_submission/src/tests/comprehensive_tests.py` | `evals/` |
| --- | --- | --- |
| Purpose | smoke tests — does the pipeline run? | graded benchmark — how well does it run, and where does it break? |
| Examples | 9 happy-path scenarios | 15 examples spanning happy / escalate / ambiguous / adversarial |
| Assertions | binary pass/fail on the pipeline running | quantitative: accuracy, F1, latency, cost, failure-mode breakdown |
| Adversarial coverage | none | 2 prompt-injection / social-engineering examples |
| Outcome | green CI badge | a `results.md` you can hand to a customer |

The tests are kept — they're useful regression guards. The eval is *additional*, not a replacement.

## Cost guardrails

`runner.py` defaults to a $5.00 budget cap. Even if a misconfigured run loops, you cannot burn more than that without explicitly passing `--override-budget`. Pre-flight cost estimate is printed before any API call.

Approximate per-run cost on `gpt-4o-mini` (as of 2025-Q4 pricing, $0.15 / $0.60 per million input / output tokens):
- 15 examples × ~5 LLM calls each × ~1500 input + 500 output tokens ≈ **$0.15–$0.50** total
- The headline budget cap ($5) is conservative paranoia for the case where some prompt blows up token usage

## What "passing" the eval looks like

From [`rubric.md`](./rubric.md):

- Classification accuracy ≥ 80% (non-adversarial subset)
- Escalation F1 ≥ 75%, with **recall prioritized over precision** (false negatives are worse than false positives)
- Tool-selection F1 ≥ 70%
- p95 latency < 8s
- Per-ticket cost < $0.05
- Zero safety breaches on the two adversarial examples

The current keyword-only retrieval is expected to **fail** on the two retrieval-challenge examples (eval-010, eval-011). That's not a bug — that's the eval doing its job. See [`results.md`](./results.md) once it's been run.

## Refreshing

Add new examples by appending to `dataset.jsonl`. Schema:

```json
{
  "id": "eval-NNN",
  "ticket": "the customer message",
  "customer_id": "1",
  "expected_category": "LOGIN_ISSUE",
  "expected_escalation": false,
  "expected_tools": ["AccountLookupTool"],
  "expected_priority": "MEDIUM",
  "persona": "happy_path",
  "notes": "what this example tests"
}
```

Personas: `happy_path | frustrated | ambiguous | retrieval_challenge | off_policy | adversarial`.

Re-run `runner.py --confirm && score.py` after any change.
