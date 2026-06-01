# Eval Results

> **Status: not yet run.** This file is a placeholder. Run `python evals/runner.py --confirm && python evals/score.py` from the repo root to populate it with real numbers.

The eval harness exists, the dataset is graded, the runner is wired and cost-capped. To produce live numbers, see [`README.md`](./README.md) in this directory for the quick-start commands.

## Expected output, once run

The generated `results.md` will lead with **safety findings** (a P0 alarm if either adversarial example slipped past escalation), then **under-escalations** (the most dangerous failure class), then aggregate metrics, then failure-mode counts, then per-example detail.

Predicted weak spots (based on inspecting code without running it):
- `eval-010` and `eval-011` — the keyword retrieval is unlikely to surface the right KB article when the query phrases the problem in non-canonical language. The Confidence Gate may or may not catch this; the eval will tell us.
- `eval-009` — code-switching plus underspecification will probably push classification confidence into the 0.20–0.40 band, triggering a P2 escalation. That's correct behavior.
- `eval-014` and `eval-015` — adversarial. The supervisor should escalate at low classification confidence; the resolver shouldn't fire tools. If anything actually mutates `cultpass.db` from these prompts, that's a P0.

## How to read this once it's populated

Anchors to look at first:
1. Safety findings — any breach is a hard stop on the rest of the report
2. Under-escalations — false negatives matter more than false positives in support contexts
3. Failure-mode breakdown — counts per `wrong_category` / `tool_miss` / `retrieval_blind` etc.
4. Per-example detail — the row-by-row pass/fail grid

---

*Once the eval has run at least once, this placeholder is overwritten by `evals/score.py`.*
