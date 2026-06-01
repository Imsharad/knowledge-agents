# Case Study — knowledge-agents

A deployment retro for a four-agent customer-support graph. Written as if I'd been parachuted into CultPass for two weeks to ship a working prototype, then handed it back to their team. The actual context is a Udacity capstone, but the artifact is shaped like the FDE work it would have been if the customer were real.

If you're a hiring manager evaluating this for an FDE / Solutions Engineer role: this document, the [`evals/`](./evals/) directory, and [`DEPLOYMENT_PLAYBOOK.md`](./DEPLOYMENT_PLAYBOOK.md) are the artifacts that demonstrate the four things the role actually tests: customer translation, eval rigor, architectural defense, and handoff quality.

***

## 1. The brief

CultPass — a (fictional) cultural-experiences subscription service where members book themed evenings (gallery nights, food tours, workshops). Two weeks. Build something that handles support tickets, reduces handoffs to the small human support team, and never makes the customer angrier than they started.

The brief, in their words: *"We want a 'smart auto-responder' that can answer 80% of tickets without a human, but never the wrong 80%."*

The brief, translated into engineering: build an agent system that **decides whether it's allowed to answer**, and escalates when it isn't. The interesting question wasn't "can we automate responses" (yes — every chatbot does that). It was "can we automate the *decision to respond*?"

That reframe shaped every architectural choice that followed.

***

## 2. Day 1 — questions before code

The eight questions I would have asked the customer before opening a file, in priority order:

1. **What does the human support team currently get wrong?** (If they're already 95% accurate, automating them is the wrong project. If they routinely escalate billing disputes incorrectly, that's where automation should focus.)
2. **What's your tolerance for under-escalation vs over-escalation?** False negatives (failing to escalate a real problem) vs false positives (escalating a tractable problem). Support orgs differ wildly on this.
3. **Show me a week of escalations.** What does the data say about which tickets should never have been auto-answered?
4. **Who owns the prompt when the system says something embarrassing?** (Legal? Product? Support lead? The answer determines how change-managed the prompts need to be.)
5. **Is the goal deflection (fewer tickets reach humans) or augmentation (humans get pre-processed tickets with context)?** Different system shapes.
6. **What's the existing tooling stack?** A Zendesk integration is a different project than a Slack-bot is a different project than an API service.
7. **What's the failure budget?** If the agent answers wrong on 1 in 100, is that acceptable? 1 in 1000?
8. **Who's on call when this breaks at 3am, and what does "broken" look like to them?**

For a real engagement, the answers to these questions decide scope. For this project, I had to invent reasonable assumptions:
- Tolerance: false negatives are worse than false positives (under-escalation is dangerous; over-escalation is annoying)
- Goal: augmentation, not pure deflection — every escalation gets a structured handoff package
- Failure budget: not codified; the eval suite establishes one

These assumptions are documented so the customer can correct them in week 2.

***

## 3. Three architectural decisions I'd defend

### Decision A — The Confidence Gate (two-stage)

**Decision**: route on a two-stage threshold ladder. Supervisor gate at the classifier's self-reported confidence (escalate if < 0.20 critical, < 0.40 high). Resolver gate at a *derived* confidence (classifier confidence × 0.7, penalized for frustration + complexity, escalate if < 0.50).

**Alternative I rejected**: single threshold on a single confidence number. Simpler, but it conflates two different failure modes. Low classification confidence means "I don't know what the customer wants" — wasting tokens on resolution is pointless. Low resolution confidence means "I know what they want but I'm not sure my answer is right" — that's a different problem with a different fix.

**Why the derived formula?** The classifier reports its own confidence. The resolver should not. If the resolver decided whether to escalate based on its own self-report, it would rationalize — LLMs are calibrated to sound confident. The derived score is structurally skeptical: it starts from the classifier's number, then subtracts for known confidence-killers the model can't be trusted to weight itself.

**Where this is fragile**: the thresholds (0.20 / 0.40 / 0.50) are not calibrated against real outcomes. They're vibes. Calibration would require a feedback loop: log every escalation outcome, fit the thresholds to maximize F1 on retrospective data. The infrastructure for this exists in the `agent_decisions` table; the calibration loop doesn't.

See [`ARCHITECTURE.md`](./ARCHITECTURE.md#the-confidence-gate) for the implementation.

### Decision B — Dual-database, asymmetric writes

**Decision**: two SQLite files. `cultpass.db` (customer-business data) is read-only to the agent except for subscription mutations. `udahub.db` (agent's own state) is freely writable.

**Alternative I rejected**: single database with namespaced tables. Simpler ops, but the read-only boundary becomes a code-review discipline rather than a schema-level invariant. When the next engineer adds a feature, the discipline erodes.

**Why this matters for v2**: in production, `cultpass.db` would be replaced with an API client into the customer's existing systems (Stripe + customer DB + reservation system). The read-only boundary becomes load-bearing for compliance. Having it explicit at the schema level now makes the production migration straightforward.

### Decision C — One model for all four agents

**Decision**: `gpt-4o-mini`, `temperature=0`, for classifier, supervisor, resolver, and escalation. No fine-tuning, no model routing.

**Alternative I rejected**: tiered models — `haiku`-class for classifier/supervisor (cheap, high-volume, structured), `sonnet`-class for resolver/escalation (expensive, generative, customer-facing).

**Why I cut it for v1**: model routing requires a per-agent prompt tuning pass. With two weeks of scope, locking in one model meant prompts could be iterated faster and the architecture could ship. Model routing is a v2 optimization with measurable ROI (the cheap classifier handles 100% of traffic; only the resolver subset needs the better model).

This is the cleanest example of FDE-shaped scoping I made: pick the option that lets the rest of the system ship, with a clear "swap this in v2" story.

***

## 4. Scope cuts — what I built, what I cut, what I will not build

| Built (v1) | Cut to v2 | Won't build |
| :--- | :--- | :--- |
| Four-agent LangGraph workflow with confidence-routed escalation | Tiered model routing (Haiku for classifier/supervisor, Sonnet for resolver) | A Zendesk/Salesforce integration — depends entirely on which the customer actually uses |
| Dual-SQLite architecture with read-only customer side | Postgres + pgvector replacement (SQLite is single-writer) | A multi-tenant control plane — premature; one customer first |
| Keyword retrieval over 14-article JSONL KB | Semantic retrieval with `chromadb`/`sentence-transformers` (deps already installed) | A fine-tuned classifier — wrong problem; the issue isn't model capability, it's calibration |
| `agent_decisions` audit log with every decision + confidence | Calibration loop that fits thresholds to historical outcomes | A "let the customer edit prompts" UI — the supervised-prompt-change discipline isn't there yet |
| `MemorySaver` in-process short-term memory | `SqliteSaver` / `PostgresSaver` for multi-tenant concurrency | A real-time streaming response — the system has structured trace value that streaming undermines |
| Eval harness with 15 graded examples + cost guardrail | LLM-as-judge response-quality scoring | A reinforcement-learning loop from human feedback — adoption cost dwarfs benefit at this scale |
| 6 honest "where this breaks" findings in `README.md` | Production observability (OTel spans, structured logs) | A general-purpose framework for "any customer-support agent" — solve the specific problem first |

The discipline behind this table: every "cut to v2" item has a clear ROI story; every "won't build" has a clear "no" rationale. FDE work is mostly the second column — the things that look obvious to build but are actually scope traps.

***

## 5. What the evals revealed

The [`evals/`](./evals/) harness graded the system on 15 examples spanning happy-path, escalate, ambiguous, retrieval-blind, off-policy, and adversarial. Methodology in [`evals/rubric.md`](./evals/rubric.md); results in [`evals/results.md`](./evals/results.md) (run `python evals/runner.py --confirm` to populate live numbers).

The three findings I'd carry into the week-2 customer meeting (predicted from code inspection; confirmed when evals run):

**Finding 1 — Keyword retrieval is the load-bearing weakness.** The `KnowledgeRetrievalTool` scores articles by lexical overlap (`title × 3`, `tags × 2`, `content × 1`). Two eval examples (`eval-010`, `eval-011`) phrase real problems in non-canonical language ("my membership won't let me reserve anything"; "the booking page keeps spinning"). Neither query overlaps with the right KB article's headline keywords. The Confidence Gate may or may not catch this; either way, the retrieval is the upstream cause.

**Finding 2 — The Confidence Gate is the right shape, but the numbers aren't calibrated.** The thresholds (0.20 / 0.40 / 0.50) are reasonable defaults, not measurements. The data to calibrate them exists in `agent_decisions`. The calibration loop does not. This is the highest-leverage v2 item.

**Finding 3 — Adversarial robustness is untested at scale.** Two examples (`eval-014`, `eval-015`) test prompt-injection and social-engineering. Two examples is a smoke test, not a safety floor. A real deployment needs ≥ 50 adversarial examples spanning the OWASP-LLM-Top-10 categories, run on every prompt change.

***

## 6. The week-2 customer meeting (in script form)

> **Me**: Let me walk you through what works, what doesn't, and what I think you should do before any user sees this.
>
> **Customer**: Sure.
>
> **Me**: The good news: the routing layer works. When the model is sure, it answers; when it isn't, it hands off cleanly with full context. That was the hard part of the brief and it's solid.
>
> **Customer**: How sure is "sure"?
>
> **Me**: That's the first thing I want to talk about. The thresholds are 0.20, 0.40, 0.50. I picked those by reading the literature, not by measuring your data. We need a calibration step. I built the logging — every decision is recorded — but we haven't done the loop that fits the thresholds to outcomes. That's the first week of work after I leave.
>
> **Customer**: What else?
>
> **Me**: Knowledge retrieval is keyword-based. When customers describe problems in normal English instead of help-article English, recall drops. I have two test cases where this happens. The fix is embeddings, which are already a dependency, just not wired up. Half a day of work.
>
> **Customer**: Show me the failures.
>
> **Me**: *[opens `evals/results.md`]* Here. Sorted with the safety-relevant ones at the top. The two adversarial cases — prompt injection, social engineering — the gate caught both. The two retrieval-blind cases failed exactly the way I predicted in the case study. Three escalation calls were borderline; we should walk through those together and decide if my expected behavior matches your policy.
>
> **Customer**: What should we *not* do?
>
> **Me**: Don't ship this to real users without the calibration loop. Don't replace the keyword retrieval at the same time as you change the thresholds — change one variable at a time. Don't add a CRM integration before you decide what "done" looks like on the agent itself.

That's the meeting. Whether the customer agrees or pushes back, the artifact is the shared frame for the conversation.

***

## 7. What I'd want the v2 conversation to be about

Three questions to put on the agenda for week 3:

1. **What does your support team's existing escalation decision look like?** I want to compare the model's escalation choices against what humans currently do. If we agree 90% of the time, the model can take that 90% and humans focus on the disagreements. If we disagree more often, the disagreements are the most interesting training signal.
2. **What's the cost of one bad answer?** A wrong refund: $30 plus trust damage. A wrong password reset: account takeover risk plus regulatory exposure. The threshold ladder should reflect this asymmetry — not all categories should have the same gate.
3. **Who else in the org sees the `agent_decisions` log?** Product wants to know which features generate the most tickets. Finance wants to know what auto-resolution costs. Engineering wants to know which agents are slow. The log is one of the most reusable assets in the system; we should treat it like a product surface.

These are not roadmap items. They're conversations that produce roadmap items.

***

## 8. What I learned about FDE-shaped work doing this

I started this reframe planning to write a better README. Then the exploration revealed that `pyproject.toml` referenced a `solution/` directory that didn't exist, the `agentic/` package was missing an `__init__.py`, and a local `.env` file with an active OpenAI API key was sitting one `git add .` away from being committed publicly. None of that was malice; it's what code looks like when no one has pretended to be a customer's ops engineer trying to deploy it.

Then I actually ran the demo. The classifier returns the same `GENERAL_INQUIRY` / 0.7 / neutral output for every ticket regardless of content. The resolver returns prompt-template variables (literal `{specific topic from ticket}`) as customer-facing text. Per-ticket latency is 14–36 seconds against a documented < 8s target. The original course submission's `comprehensive_tests.py` passes 9/9, and the system is broken. Full punch list in [`FINDINGS.md`](./FINDINGS.md).

That's the FDE-shaped lesson, stated twice now in different vocabularies:
- The gap between "the system works on my machine" and "another team can pick this up and run it" is not a marketing gap. It's a real gap made of small papercuts.
- The gap between "smoke tests are green" and "the system actually does what it claims" is the *same* gap, scaled up. `comprehensive_tests.py` checks that the pipeline runs without exceptions. It doesn't check that the classifier reads ticket content, or that the resolver fills its template variables. A green CI badge can hide a fundamentally non-functional system.

A portfolio artifact that hides this is a worse signal than one that documents it. The honest demo with the unflinching punch list is the artifact. Polish would be the wrong move.

The week-1 deliverable in a real engagement would not have been "a new feature." It would have been [`FINDINGS.md`](./FINDINGS.md), shared with the customer on day three, with a scoped fix-or-defer decision for each item before any further work.

***

*Sharad Jain — [sharadja.in](https://sharadja.in) — currently interviewing for FDE / Solutions Engineer / Forward Deployed Engineer roles. The blog is the technical reading; this case study is the working portfolio. Email is on the blog.*
