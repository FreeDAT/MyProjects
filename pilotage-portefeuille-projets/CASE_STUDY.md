# Case study: steering a portfolio of 163 government IT projects

*Linda Ben Rais · data & PMO · [Dashboard](https://freedat.github.io/MyProjects/pilotage-portefeuille-projets/docs/) · [Code](.) · Version française : [README](README.md)*

## The question

A Project Management Office has three recurring jobs: keep a reliable list of what is in the portfolio, tell the steering committee which projects are drifting, and help the next projects budget realistically. This case study does all three on a real, public portfolio: the **major digital projects of the French State**, published twice a year by the interministerial digital directorate (DINUM) in its *Panorama des grands projets numériques*.

**What can a PMO learn from nine years of published estimates, and what should it do with it?**

## The data

- **22 editions** of the Panorama, from November 2016 to December 2025 (one spreadsheet per edition, open licence).
- For each project and edition: name, ministry, start date, planned duration, estimated cost, phase.
- **1,143 project-edition rows, 196 published names, 163 distinct projects.** On the latest edition, 59 projects are in progress, for an estimated **€4.5 billion**.

What the Panorama does **not** publish matters as much: no actual spend, no progress percentage. Cost and schedule drift can be measured; earned value cannot (see the toolkit below).

## Approach

**1. Build the project referential.** The same project appears under several names across editions ("PIB Mistral", "Mistr@l", "Mistral"). 196 published names are mapped to 163 projects in a versioned file, one documented decision per alias, covered by tests. Without this step every later figure is wrong: a renamed project looks like a project that ended plus a new one that started on budget.

**2. Clean the raw editions.** Start dates come in five formats (month names, dd/mm/yyyy, Excel serial dates…), costs as decimals with commas or as text ("in scoping"). Figures deliberately withheld (tender in progress, trajectory under review) stay missing, never zero.

**3. Set the baseline.** For each project, the baseline is its **first published estimate**: cost, and planned end date (start + duration). Cost drift = latest estimate / baseline − 1. Schedule slip = current planned end − baseline planned end.

**4. Separate scope changes from overruns.** A project whose cost triples because its scope tripled is not "late", it is a different project. Scope changes are flagged by hand where they are documented (SI Samu, INPT, NexSIS, RRF, NED) and automatically when the estimate is multiplied or divided by more than 2.5 between two editions. **7 projects are excluded** from drift statistics on that basis.

**5. Define the reference class.** Projects followed for at least two years, scope changes excluded: **87 projects**, €3.5 billion at baseline.

**6. Produce the PMO deliverables.** RAG status per project, portfolio review between the last two editions, early-warning test, contingency by reference class forecasting, and an Excel steering pack.

## Findings

**Overruns are the norm, not the exception.**
- **74% of projects saw their estimated cost revised upwards**, 16% downwards. Across all editions the Panorama publishes 277 upward revisions for 129 downward ones.
- **Median cost drift: +13%. One project in five exceeds +49%**, one in ten +90%. 39% end above +20%.
- **The planned end date slips by 12 months at the median**, by more than 25 months for one project in five.
- Overall, the 87 projects went from **€3.5 to €4.4 billion (+26%)**.

**The December 2025 portfolio is under stress.** Of 59 projects in progress (€4.5 billion), **28 are red, 11 amber, 20 green** with default thresholds (cost and schedule, worst of the two).

**The latest portfolio review (December 2025):** 24 cost revisions, 17 end dates pushed back by more than a month, 10 projects in, 4 out. Example: *Paysage* goes from €59.7M to €75.8M and slips 34 months; *NexSIS* changes scope (€77M → €236M) and is treated as such, not as an overrun.

**Early drift is a warning sign worth acting on.** Among projects followed for at least three years, those drifting more than 5% in their first year end above +20% in **79% of cases**, against 50% for the others (median final drift +66% vs +17%). The direction is clear but the sample is small (48 projects, Fisher's exact test p = 0.06): this is a **trigger for a review, not a law**.

**Budgets should carry an explicit contingency.** To hold the budget in four cases out of five, an initial estimate needs about **+49% (P80)** on this reference class; a +13% buffer only works one time in two (P50).

## What I would recommend to the portfolio owner

1. **Treat first-year drift above 5% as a formal review trigger**: re-baseline or confirm the plan within the next committee, with a named owner.
2. **Budget new projects at P50 and hold portfolio-level contingency up to P80**, rather than padding each project: the reference class gives the size of that reserve.
3. **Record scope changes as decisions, with a new baseline**, so that overrun statistics stay meaningful and committees argue about the right thing.
4. **Publish progress and actual spend**, even quarterly: it is the missing input that would allow earned value management and earlier warnings than cost revisions.

## The PMO toolkit delivered with the analysis

| PMO practice | What is in the repository |
| --- | --- |
| Project referential | `referentiel/alias_projets.yml`: aliases, scope-change flags, tested rules |
| RAG status | `pmo/meteo.py`: configurable cost and schedule thresholds, worst status wins, grey when data is missing |
| Portfolio review | `outputs/revue_derniere_edition.json`: entries, exits, cost revisions, slips between the last two editions |
| Reference class forecasting | P50 / P80 / P90 contingency, with a calculator in the dashboard |
| Critical path | `pmo/planning.py`: reads a **GanttProject** file (.gan), CPM with finish-to-start, start-to-start, finish-to-finish and start-to-finish links, lags, loop detection |
| Earned value | `pmo/valeur_acquise.py`: PV, EV, AC, SPI, CPI, EAC, TCPI |
| Committee pack in Excel | `outputs/tableau_de_bord_portefeuille.xlsx`, regenerated at every run: summary, RAG and drifts **as formulas** (change a threshold in the *Paramètres* sheet and everything recalculates), conditional formatting, filterable table, chart, review sheet |
| Power Query and VBA | `excel/charger_portefeuille.pq` loads the published list and applies the workbook thresholds; `excel/MiseAJourPortefeuille.bas` refreshes, checks projects without data and exports the committee PDF |

The planning file `exemple/planning_deploiement_logiciel.gan` is **illustrative and fictitious** (deployment of a business application, 83 working days). It demonstrates the critical-path and earned-value calculations; it does not describe a real project.

## Limits

- The baseline is the **first published** estimate, not necessarily the very first one: a project that entered the Panorama after an early overrun looks better than it is.
- For projects still in progress, measured drift is a **floor**: it can still grow.
- Mapping names to projects is a human decision, documented line by line; a questionable mapping is a one-line fix.

## How it runs

Everything runs end to end in **GitHub Actions**: download of the 22 editions, cleaning, analysis, tests (pytest), Excel generation and dashboard publication. A weekly schedule picks up new editions automatically.

**Stack:** Python (pandas, SciPy, openpyxl) · Excel formulas, Power Query, VBA · portfolio management (RAG, review, reference class forecasting) · scheduling (CPM, GanttProject) · earned value management · pytest · GitHub Actions · HTML/JavaScript.

**Data:** [Panorama des grands projets numériques de l'État](https://www.data.gouv.fr/datasets/panorama-des-grands-projets-numeriques-de-letat), DINUM, Licence Ouverte.

---
© 2025-2026 Linda Ben Rais. All rights reserved: free to read, no reuse without written permission (see [LICENSE](../LICENSE)).
