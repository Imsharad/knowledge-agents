# demo_script.md — Loom recording cue sheet

Three-minute screencast of the system in action. Sharad records this off-camera; the link goes in `README.md`.

**Setup**: terminal in `knowledge-agents/` repo root, font ≥ 16pt, dark theme. Editor open in a second tile with `README.md`, `ARCHITECTURE.md`, `CASE_STUDY.md`, `evals/results.md` in tabs but not visible at start.

**Total runtime**: 3:00.

***

## Scene 1 — The frame (0:00 – 0:25)

> *On screen: README.md, scrolled to top.*

"This is `knowledge-agents` — a customer-support agent system I built as a Udacity capstone and reframed as a Forward Deployed Engineer portfolio. The repo is on GitHub at `Imsharad/knowledge-agents`.

The interesting decision in the system is what I call the Confidence Gate — a two-stage router that decides whether the model is allowed to answer at all. Stage 1 catches low classification confidence. Stage 2 catches low resolution confidence even when classification was confident.

Let me show you it running."

> *Cut to terminal.*

***

## Scene 2 — Auto-resolve (0:25 – 0:55)

> *Run: `uv run --project my_submission python demo.py`*
> *Wait for ticket 1 to print. Pause on the output.*

"First ticket: a clear password-reset request. The classifier picks `LOGIN_ISSUE` with high confidence. The supervisor passes it through. The resolver computes a derived confidence above 0.50 and answers.

Note the structure of the trace — every stage is logged, with the actual confidence numbers visible. This is the audit log a customer's support team would use to debug a wrong answer six months later."

***

## Scene 3 — Stage 1 escalation (0:55 – 1:25)

> *Ticket 2 prints — "I have a question about the thing."*

"Second ticket: maximally vague input. The classifier returns low confidence — somewhere in the 0.20 to 0.40 band. The supervisor's job here is to *not* call the resolver. Escalation fires immediately.

This is the gate's first virtue: it doesn't waste tokens trying to resolve a doomed ticket. The human handler gets it with full context — what the system saw, why it gave up — instead of having to reverse-engineer a bad answer."

***

## Scene 4 — Stage 2 escalation (1:25 – 2:00)

> *Ticket 3 prints — billing dispute, frustrated tone.*

"Third ticket is the interesting one. The classifier confidently identifies a billing issue. The supervisor passes it through. The resolver runs the tools, retrieves the right knowledge article, drafts a response — and *then escalates anyway*.

Why? Because the resolver's confidence is *derived*, not self-reported. It starts from the classifier's number, then subtracts for frustrated sentiment and complexity signals. The math here works out under 0.50, so the resolver declines to ship.

This is the asymmetry that makes the gate non-trivial. The model is not allowed to vote on whether to send its own answer."

***

## Scene 5 — Where the evidence lives (2:00 – 2:50)

> *Cut to editor. Open `evals/results.md`.*

"All of that is testable. There's a graded eval dataset — 15 examples covering happy-path, escalate, ambiguous, retrieval-blind, off-policy, and adversarial. The runner has a cost guardrail; it'll dry-run by default and refuses to burn more than five dollars without an override.

> *Open `CASE_STUDY.md`.*

The case study is the deployment-retro narrative. It includes the eight questions I'd have asked the customer on day one, the three architectural decisions I'd defend, the scope-cut table, and the week-two customer meeting in script form.

> *Open `DEPLOYMENT_PLAYBOOK.md`.*

The deployment playbook is the handoff doc — what an engineer on the customer's team would need to operate this without me. SQLite-to-Postgres migration recipe, observability hooks, the Confidence Gate calibration runbook, five named failure modes with first-response steps."

***

## Scene 6 — Close (2:50 – 3:00)

> *Cut to terminal showing the demo's final output.*

"That's the repo. The reframe took about a day. The substantive work is in the eval harness and the case study — those are what convert a course project into something a hiring manager can read in eight minutes and understand what I'd do under deadline. Thanks for watching."

***

## Post-record checklist

- [ ] Trim silence at start/end
- [ ] Captions auto-generated, then proofread for `LangGraph`, `Confidence Gate`, `gpt-4o-mini`
- [ ] Loom thumbnail: terminal frame from Scene 3 (the Stage 2 escalation — visually most distinctive)
- [ ] Link pinned in repo README's hero section
- [ ] Description: "Four-agent customer-support graph. Two-stage Confidence Gate. Eval harness with 15 graded examples. Built as Udacity capstone, reframed as FDE portfolio artifact. github.com/Imsharad/knowledge-agents"
