# Evaluation

The system investigates 10 synthetic incidents without seeing the answers. A script then compares each report with the answer key in `evals/cases/`.

## Results

Each incident was investigated twice by the real model (`gpt-6-luna`) in three rounds, with a change to the prompts between them:

| Measure | [1. Baseline](../evals/results/2026-12-30-baseline.md) | [2. No hedging](../evals/results/2026-12-30-after-review-fix.md) | [3. Current](../evals/results/2026-12-30-after-trigger-search.md) |
|---|---|---|---|
| Root cause right | 13 of 20 | 15 of 20 | **17 of 20** |
| Root cause partial | 7 of 20 | 2 of 20 | **3 of 20** |
| Root cause wrong | 0 of 20 | 3 of 20 | **0 of 20** |
| Expected evidence cited in the report | 72 of 76 | 71 of 76 | 70 of 76 |
| Investigations that used every expected tool | 17 of 20 | 19 of 20 | 17 of 20 |
| Average time | 45 s | 38 s | 53 s |
| Average estimated cost | US$ 0.0115 | US$ 0.0093 | US$ 0.0136 |

1. **Baseline.** The system usually found the culprit but called it only "a plausible contributor".
2. **No hedging.** The orchestrator was told to state the most likely cause. Vague answers fell, but the review sometimes stopped too early: two reports said "not confirmed" although the cause was in the data, and one named slow queries without the migration behind them.
3. **Current.** The review asks what started the chain of causes, the logs agent looks for deploys, migrations and jobs before the failure, and the model lists its doubts before it writes the cause. The wrong answers disappeared, for more time and cost. The weak spot is the campaign incident: both reports blame the traffic peak but leave out the campaign that caused it.

The incident without an identifiable cause was answered "not confirmed" in every round, and also in [5 extra investigations](../evals/results/2026-12-30-unexplained-case.md) after round 2.

## How a root cause is graded

- **Rubric, in code:** the answer must mention the facts listed in `required_facts` of the case, such as the name of the job.
- **Judge, an LLM with fixed questions:** is it the same cause, does the report commit to it, and does it also blame something else? It is asked three times and the majority counts.
- **Right** needs both. **Wrong** means that neither accepts it, or that the report gave no cause when there was one. Anything between is **partial**.

## What these numbers do not show

- 20 investigations are few, and answers vary between runs. A difference of two between rounds could be chance.
- The prompts were changed after looking at these same 10 incidents. There is no separate set of unseen incidents.
- The judge is the same model that investigates.
- The incidents are synthetic and cleaner than real ones.

## Run it again

This is paid: about US$ 0.30 and 20 minutes for two investigations per incident.

```powershell
uv run python -m evals.run --label my-test --repeat 2
```

The table and the raw results are saved in `evals/results/`. Because the model varies, expect similar numbers, not identical ones. `--case 01` runs one incident, `--max-cost` sets a limit in US dollars, and `--run-id <id>` grades an investigation already saved in `runs/`.
