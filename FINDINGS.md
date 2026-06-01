# Findings — what running my own dogfood revealed

A side-effect of doing the FDE portfolio reframe was actually running the demo and eval harness against the live system for the first time since the course submission. The system has real bugs that the original test suite never surfaced. This document is the punch list — and the demonstration that the eval harness is doing its job.

If you came here from [`README.md`](./README.md) expecting "Where this breaks" to be theoretical, it isn't. Here's what's actually broken.

***

## Bug 1 — Classifier returns identical output regardless of ticket content

**Severity**: P0 (system is fundamentally non-functional)

**Symptom**: every ticket — login issues, billing disputes, password resets, "hello, I have a question about the thing", a customer raging about a double-billing — gets classified the same way:

```
category=GENERAL_INQUIRY  confidence=0.7  priority=medium  sentiment=neutral
```

The classifier is not actually reading the ticket content into its decision in a meaningful way. The supervisor reasonably proceeds with a 0.7-confidence GENERAL_INQUIRY classification (which exceeds the 0.50 threshold), so the resolver runs every time, even on tickets that should escalate.

**Why the original tests missed it**: `comprehensive_tests.py` checks that the classifier returns a dict with the expected keys, not that it returns *different* values for *different* tickets. The smoke tests pass; the system doesn't work.

**Predicted impact on eval harness**: classification accuracy will be ~14% (only `GENERAL_INQUIRY`-labeled examples will pass). Escalation recall will be ~0% on the Stage-1 cases (eval-007, eval-008, eval-009) because the classifier reports 0.7 confidence, well above the supervisor's 0.40 threshold. The Confidence Gate cannot fire if the inputs to the gate are uniform.

**Hypothesis on root cause**: the LLM is treating `{ticket_content}` in the prompt template as a literal string rather than substituting the actual ticket. Worth checking whether `ChatPromptTemplate.from_messages` is doing variable substitution correctly across `langchain_core` versions.

**Fix scope**: small, but requires touching `classifier_agent.py:18-62`. Out of scope for this portfolio reframe (per the plan in `~/.claude/plans/twinkling-waddling-swing.md`).

***

## Bug 2 — Resolver returns prompt template variables as literal output

**Severity**: P0 (customer would receive unintelligible response)

**Symptom**: the resolver's generated responses contain unresolved template variables in the actual output sent to the customer. Excerpt from `demo_output.md` (ticket 1, a password-reset request):

> Thank you for reaching out to us regarding your concern. I understand that you may be experiencing an issue related to your account, and I'm here to help.
>
> Based on the information provided, it seems that you are looking for assistance with **{specific topic mentioned in ticket or knowledge base results}**. Here's how we can address this:
>
> 1. **For Password Issues**: If you need to reset your password, please visit the login page...

The `{specific topic mentioned in ticket or knowledge base results}` is a prompt-template instruction that the LLM is echoing back as if it were literal output. The model was told "fill in this slot with the relevant topic" but interpreted it as "say the words `{specific topic mentioned in ticket or knowledge base results}` in your response."

This is a classic prompt-engineering anti-pattern: putting instructional metadata inside curly braces in a generation prompt. The model can't reliably distinguish "template variable I should fill" from "string I should reproduce."

**Why the original tests missed it**: same reason as Bug 1 — `comprehensive_tests.py` checks for the presence of a response, not its quality or its lack of unfilled placeholders.

**Predicted impact on eval harness**: every example where the resolver fires (the non-escalated ones) will have a non-functional response. The eval harness's tool-selection and escalation metrics will still work; the response-quality metric is intentionally not graded by v1 of the harness (see [`evals/rubric.md`](./evals/rubric.md) "What we are NOT scoring"), but a v2 LLM-as-judge step would catch this immediately.

**Fix scope**: rewrite the resolver prompt to avoid `{...}` in instructional text. Half a day. Out of scope for the portfolio reframe.

***

## Bug 3 — Latency is 14–36 seconds per ticket

**Severity**: P1 (4–10× over the documented target)

**Symptom**: per-ticket latencies from running `demo.py` against `gpt-4o-mini`:

| Ticket | Latency |
| --- | --- |
| 1. Auto-resolve | 16,264 ms |
| 2. Stage-1 escalation | 36,576 ms |
| 3. Stage-2 escalation | 14,109 ms |
| 4. Tool-driven resolve | 13,851 ms |

p95 here is well above the documented < 8s target from [`evals/rubric.md`](./evals/rubric.md).

**Hypothesis on root cause**: the workflow makes ~5 sequential LLM calls per ticket (init/classify, supervise, knowledge_retrieve does not call LLM, resolve, optionally escalate). At ~2–3s per `gpt-4o-mini` call, the floor is ~10s. The 36-second outlier (ticket 2) suggests one call hit a timeout retry.

**Fix scope**: two cheap wins available. (1) Parallelize the classifier and the knowledge retrieval — they don't depend on each other in the current graph. (2) Skip the supervisor LLM call when classification confidence is unambiguously high (> 0.80) or low (< 0.20); use threshold logic directly instead.

***

## Why this is the right portfolio artifact, not a portfolio liability

A clean, working demo would have shown that the system runs. A broken demo with a structured punch list shows something more important: **I run my own systems, I notice when they're broken, I diagnose root causes, and I scope fixes against a deadline.**

The original course submission's `comprehensive_tests.py` returned 9/9 green, and the system is broken. Tests-pass-but-system-doesn't is the most common failure mode in real engagements. The lesson for the customer would be: smoke tests are not enough; you need graded benchmarks on actual outputs.

That lesson is the case study. This document is the evidence.

***

## Next steps (in priority order)

For anyone — including future me — picking this up:

1. Fix Bug 1 (classifier identical output). This unblocks everything else.
2. Fix Bug 2 (resolver template variables). This makes the responses usable.
3. Run [`evals/runner.py --confirm`](./evals/runner.py) and populate [`evals/results.md`](./evals/results.md) with real numbers.
4. Calibrate Confidence Gate thresholds against the now-meaningful eval data.
5. Address Bug 3 (latency) via parallelization.
6. Then — and only then — wire up `chromadb` for semantic retrieval. Doing it earlier would have masked Bugs 1 and 2 behind better retrieval.

***

*The demo transcript that surfaced these findings is at [`demo_output.md`](./demo_output.md). The eval harness that would have caught them earlier is at [`evals/`](./evals/). The repo-wide architectural reasoning is in [`ARCHITECTURE.md`](./ARCHITECTURE.md) and [`CASE_STUDY.md`](./CASE_STUDY.md).*
