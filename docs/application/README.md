# Application kit

This folder holds the narrative material for the Mastercard **Associate Consultant, Launch Program 2027 – India** application (req **R-287684**). The technical evidence lives in the repository; this kit turns it into a coherent application.

## Positioning

**Primary track preference: Performance Analytics.**
**Secondary track preference: Business Experimentation.**

The project supports that order directly:

- **Performance Analytics:** SQL warehouse, KPI definitions, earned-value metrics, alert thresholds, data quality gate, Power BI/Tableau extracts, executive HTML report.
- **Business Experimentation:** matched-pair design, hypothesis test, confidence intervals, bootstrap, cannibalization analysis, segment readout and a rollout recommendation.
- **Consulting craft:** the case study frames a ambiguous operating problem, states assumptions, quantifies trade-offs and makes a recommendation with a "what I would do next" section.

## Files

| File | Use |
|---|---|
| `resume_bullets.md` | Drop-in bullets for the experience or projects section |
| `cover_letter.md` | One-page letter that states the track preference in the first paragraph |
| `interview_stories.md` | STAR stories, a 90-second intro and likely questions |
| `../../CASE_STUDY.md` | Writing sample; send this, not the README |
| `../../docs/DEMO.md` | Seven-minute live walkthrough |

## Before you submit

- **Confirm eligibility and location.** The posting is India-based but the copy also references US work authorization and excludes F-1/OPT in some versions. Check the live requisition and confirm with the recruiter before investing in a relocation plan. Do not claim authorization you do not have.
- **Replace the placeholders** in the cover letter: `[Email]`, `[Phone]`, `[LinkedIn]`, `[City]`, `[University]`, `[Graduation Month Year]`.
- **Keep the numbers consistent.** If you rerun the pipeline with a different seed or config, update the metrics in the letter, resume and case study. The canonical values are in `output/model_metrics.json` and `output/experiment_lift.csv`.
- **Do not overclaim.** The data is simulated. Say "built and validated on a simulated portfolio" rather than "managed $6.7M of client spend."
- **Attach the PDF**, not a localhost link. Export the HTML report to PDF or attach `CASE_STUDY.md` as a PDF.

## The one-sentence version

> I built a PMO analytics system that turns daily deployment telemetry into budget alerts, a statistically tested promotion readout, and an early-warning risk model — all reproducible from one command.

## The thirty-second version

> Hardware deployment PMOs often track $5–10M of spend in spreadsheets and discover overruns after they happen. I built a SQL warehouse that computes burn rate, earned value and health scores, plus a quality gate that blocks bad data. On top of it I ran a matched-pair promotion experiment and trained a model that ranks projects by their probability of finishing more than 4% over budget. The experiment found an 8.2% lift but 2.65% cannibalization; the model reaches 0.87 AUC and puts two-thirds of material overruns in the top quartile. The recommendation is to roll out by density and use the model as a review queue, not an automatic escalation.

## What to send

1. Resume with the tailored bullets.
2. Cover letter with the track preference in paragraph one.
3. `CASE_STUDY.pdf` as the writing sample.
4. Repository link: `https://github.com/PranjalSingh25/PMO-Risk-Burn-Rate-Tracker`.
5. Optional: a two-page PDF of the dashboard.

Do not send the whole repository as an attachment. Send the link and the two documents.
