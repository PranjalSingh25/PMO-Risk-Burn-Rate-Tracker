# Interview stories and preparation

The technical stories come from the PMO project. The behavioural prompts are frameworks; replace the bracketed sections with your own experience before using them.

## 90-second introduction

> "I am Pranjal, and I build the measurement layer that makes business decisions testable. My background is in [your background], and my portfolio project is a PMO analytics platform for a simulated $6.7M hardware deployment portfolio. It has three layers: a SQL warehouse that computes burn rate, earned value and health scores; a matched-pair experiment across 140 stores that separated real lift from cannibalization; and an early-warning model that ranks projects by their probability of finishing over budget. The experiment found an 8.2% lift but 2.65% cannibalization, which changed the recommendation; the model reached 0.87 AUC and put two-thirds of material overruns in the top quartile. I am applying to the Launch Program because I want to do that work across clients and markets, starting with Performance Analytics and building toward Business Experimentation."

---

## Story 1 — Structuring an ambiguous problem

**Situation.** A PMO was tracking seven concurrent hardware deployments in spreadsheets. Status was a colour, not a rule, and overruns were discovered after month-end.

**Task.** Turn the weekly review into something reproducible, and add forward-looking analysis without pretending the data was better than it was.

**Action.** I started with the decision, not the dashboard. The decision was "which projects need attention this week, and why?" That produced three layers: a star-schema warehouse with SQL views for burn rate, overrun and EVM; a quality gate that blocks bad data; and two analytical extensions — an experiment for a growth question and a model for prioritisation. I wrote the metric definitions down first, then built the pipeline around them. The test was whether a reviewer could reproduce any number from the saved SQL.

**Result.** One command rebuilds the warehouse, 14/14 quality checks pass, and the dashboard reports a $173.8k projected overrun with one critical and four warning events. The same architecture supported the experiment and the model without a second data store.

**What it demonstrates.** Hypothesis-driven structuring, metric design and the discipline to stop at the decision rather than at the visual.

---

## Story 2 — The experiment that changed its own recommendation

**Situation.** A promotion looked successful on total sales. The business wanted to roll it out nationally.

**Task.** Determine whether the lift was incremental, and whether it came at the expense of nearby stores.

**Action.** I designed a matched-pair test: 50 treatment stores matched to 50 controls on format, region and baseline revenue, with 8 pre-weeks and 8 test-weeks. I added 20 nearby and 20 far stores to measure spillover without contaminating the primary comparison. I pre-specified the primary metric (percentage change in weekly revenue), the test (paired t-test), and two robustness checks (Welch and a seeded bootstrap for incremental revenue). Then I cut the result by region and format.

**Result.** Direct lift was +8.20% (95% CI +6.92% to +9.48%, p < 0.001), worth $84.6k over eight weeks. But nearby stores grew 2.65% less than far controls (CI −4.37% to −0.92%), so the net lift in dense markets fell to +5.56%. The recommendation changed from "roll out nationally" to "start with urban formats in North and South, hold outlets, and measure net revenue for a full quarter."

**What it demonstrates.** Experimental design, comfort with uncertainty, and the willingness to let a result change the story rather than fitting the story to the result.

---

## Story 3 — Choosing an honest model over a better number

**Situation.** The first version of the overrun model included the maximum overrun observed in the early window. It scored 0.985 AUC — almost too good.

**Task.** Decide whether the feature belonged in the model.

**Action.** I traced the label. The outcome was "ever crosses the critical threshold," and most projects that crossed did so inside the first 25% of the timeline. The early maximum was therefore not a predictor; for many projects it was the outcome in disguise. I removed it and rebuilt the evaluation around a harder target: finishing more than 4% over budget at completion. I also dropped a duplicate feature (`early_burn_rate` is a linear copy of `early_overrun_pct`) because it destabilised the coefficients.

**Result.** AUC fell to 0.871, which is the number I present. The model still put 66.7% of material overruns in the top quartile versus 0% in the bottom. The feature layer now has a comment explaining the exclusion so a reviewer does not "fix" it back in.

**What it demonstrates.** Integrity under pressure, understanding of leakage, and the judgment to prefer a defensible model to an impressive metric.

---

## Story 4 — Building a gate, not just a dashboard

**Situation.** The pipeline had several ways to publish a plausible but wrong number: orphan facts, missing days, stale snapshots, alerts outside a project window.

**Task.** Prevent bad data from reaching the Power BI files.

**Action.** I wrote 14 checks as zero-row SQL queries: each returns the violating rows, so zero rows means healthy. I added reconciliation to the source CSV (fact row count and project count), and wired the gate into the orchestrator so a failure returns a non-zero exit code before the exports run. I also added nine experiment-specific checks for pair balance, complete pre/post periods and spillover references.

**Result.** The gate runs on every build and reports 14/14. The test suite covers the checks, and CI runs the full pipeline on three Python versions. A failed check stops the publish.

**What it demonstrates.** Operational rigor, ownership of the last mile, and the understanding that trust in analytics is built at the failure path, not the happy path.

---

## Story 5 — Explaining a limitation without losing the room

**Situation.** In the retrospective live scoring, the model's top pick was AMR-006 at 0.79, while the one project that actually breached the critical line was AMR-003. Neither outcome was a material overrun at completion, so the live sample had no positives.

**Task.** Present the result honestly without overselling or undermining the work.

**Action.** I separated the two claims. The historical cross-validation is the evidence: 0.871 AUC, 66.7% vs 0% quartile separation, Brier 0.134. The live scores are a watchlist, not a validation set. I also explained that AMR-003 was caught by the threshold rule on day one — the model is the wrong tool for a current breach. The model answers "who is likely to breach next," not "who is breached now."

**Result.** The case study states the limitation explicitly and defines a 30/60/90-day plan: recalibrate on real outcomes, track precision at the top 10, and keep the model out of the escalation policy until it has two quarters of evidence.

**What it demonstrates.** Executive communication, calibrated confidence, and the ability to defend a method without hiding its boundaries.

---

## Story 6 — Prioritising under a time constraint

**Situation.** The project could have grown indefinitely: more projects, more models, a cloud deployment, a live API.

**Task.** Deliver a coherent, defensible portfolio piece in the time available.

**Action.** I scoped to three questions and one command. I cut features that did not change a decision (a second model, a parameter-heavy dashboard) and kept the parts that made the analysis credible (the quality gate, the bootstrap, the leakage exclusion, the tests). I wrote the seven-minute demo script before the final polish so the narrative, not the feature list, drove the scope.

**Result.** A reproducible pipeline, 41 tests, a written case study and a demo that runs offline. The project is deep enough to defend and small enough to explain in seven minutes.

**What it demonstrates.** Scope discipline, audience awareness and the consulting habit of starting from the deliverable.

---

## Why Mastercard

Use three specifics, not a list of adjectives:

1. **The data is consequential.** Payments produces a clean, high-volume trail for every product, pricing and merchant decision. That makes experimentation and performance analytics part of the operating model, not a side project.
2. **The problems are cross-functional.** A consultant has to move between product, risk, marketing and client teams. My project is deliberately cross-functional: finance metrics, experimental design and a model, all in one narrative.
3. **The Launch Program's range.** The rotation is a chance to test the Performance Analytics track against real client problems while building the Business Experimentation toolkit. India is a large, fast-growing payments market, and the learning curve is steep in the right way.

Avoid: "Mastercard is a global leader in payments" as a standalone reason. Every candidate can say that. Connect it to a decision you want to make.

## Why consulting

> "I like problems that have a decision at the end. In research, the deliverable is a paper; in consulting, it is a recommendation someone acts on. I want the constraint of a client, a deadline and a number that has to hold up."

## Why the Performance Analytics track first

> "Because measurement is the bottleneck. A recommendation is only as good as the metric behind it. I want to build the KPI definitions, the data models and the experiment readouts that make the rest of the engagement testable. Business Experimentation is the natural second track because that is where the measurement gets used."

---

## Behavioural prompts

Answer in 60–90 seconds; one situation, two or three actions, one quantified result, one reflection.

| Prompt | Story to use | Reflection |
|---|---|---|
| Tell me about an ambiguous problem you structured. | Story 1 | "I started with the decision, not the data." |
| Tell me about a time you changed your mind. | Story 2 | "The cannibalization result changed the recommendation." |
| Tell me about a time you chose integrity over speed. | Story 3 | "I removed a feature that made the model look better." |
| Tell me about a time you prevented a mistake. | Story 4 | "The gate stops the publish, not just the dashboard." |
| Tell me about a failure or a limitation. | Story 5 | "The live sample is too small; I said so." |
| Tell me about a time you prioritised. | Story 6 | "I scoped to three questions and one command." |
| Tell me about working with a difficult stakeholder. | [Your experience] | Focus on what you changed in your approach, not on the other person. |
| Tell me about leading a team. | [Your experience] | Use a concrete decision and a measurable outcome. |

## Questions to ask them

- "Which track do associates typically rotate into first, and how is the preference balanced against staffing?"
- "What does a successful first engagement look like in the India office?"
- "How do consulting teams work with the data and product organisations on a typical performance analytics study?"
- "What is the biggest analytical constraint in client work here: data access, data quality, or decision speed?"
- "How does the Launch Program support the transition from structured case work to independent client ownership?"

## Thirty-second close

> "The through-line in my work is making a recommendation testable. I build the metric, check the data, quantify the uncertainty and write down what would change my mind. That is the habit I want to bring to client work, and it is why Performance Analytics is my first choice."

---

## Notes

- Replace the bracketed background in the introduction with your actual degree and experience.
- Do not claim the project was client work. Say "simulated portfolio" once, early, and then talk about the method.
- If asked for a number you do not remember, give the range or say "I would check the output file." Precision matters more than recall.
- The strongest differentiator is not the model. It is the combination of SQL depth, experimental discipline and written recommendation.
