# Model suite: the right engine for each job (2026-12-09)

## The job
Every specialist has to say how likely a rule signal is to finish above breakeven, as an honest %. "Honest" means that when it says 40%, the win happens about 40% of the time on years it never saw. "Precise" means it separates good signals from bad ones better than just counting past cases.

## What we had
- Tickets: **counted odds** (past cases for the same setup, widened when thin). Simple and honest, but noisy when n is small, and it jumps when it widens.
- Baselines: per strategy x bucket logistic regression plus gradient boosting (depth 3, 200 trees), one train/test split, uncalibrated, take if p >= 0.5.
- First real run: test AUC about 0.50 (coin flip). Boosting hit 100% train wins on 44–75 rows, which is overfitting. Each strategy x bucket model saw only 30–200 rows.

## What fits better, and why
| Problem | Fix | Why (evidence) |
|---|---|---|
| Tiny groups, one model per strategy x bucket | **One pooled model per bucket** (= per specialist), with strategy and direction as inputs | Pooling shares strength across setups; per-group models on <200 rows mostly memorise noise. |
| Counted odds jump when thin | **counted_shrunk**: (wins + a*p_wider)/(n + a), a = 20 | Empirical-Bayes / partial pooling: the standard fix for small-sample rates (e.g. batting averages, Efron & Morris). Steadier, never worse on average. |
| Boosting overfit | Depth 2, min leaf 40, L2 1.0, learning rate 0.05, early stopping | Boosted trees are the strongest family on medium tabular data (Grinsztajn et al. 2022), but only when regularised for the sample size. |
| Logistic default C=1 | Strong L2 (C = 0.1) | A small sample with noisy labels: shrink the weights. |
| Uncalibrated probabilities | **Sigmoid (Platt) calibration** on later slices of the training years (time-series CV) | Platt is the safer choice below ~1,000 rows; isotonic overfits small sets (Niculescu-Mizil & Caruana 2005). |
| One split can be lucky | **Yearly walk-forward**, purged: each fold trains only on labels that exited before it starts | Purging stops overlapping labels from leaking (López de Prado 2018). Five test years beat one. |
| Win rate as the judge | **Brier, log loss, ECE (said vs happened), AUC** | Proper scoring rules reward honest probabilities. Win rate and expectancy are shown beside them, but they are not used to pick. |
| Model swapped in on a hunch | A model replaces counted odds only if its Brier beats the best counted engine by >= 1% on unseen years | Rule 9: only if it wins on unseen data. |

Considered and not adopted now:
- **Monotonic constraints.** No defensible sign for our features that holds for both calls and puts. Revisit per feature once there's evidence.
- **Isotonic calibration.** Too few rows (see above).
- **Deep nets / big ensembles.** Too little data, and they hurt transparency.
- **Per-ticker models.** Hundreds of rows at most.

## What's built (dial `model.suite`, default off)
- `crowd_data/model_suite.py`: engines counted, counted_shrunk, logistic and boosting. Yearly walk-forward from `walk_forward_start`, never the holdout. Writes `reports/model_suite.md` with a winner per specialist and the reason.
- `crowd_data/scoreboard.py`: `reports/scoreboard.json` (always written). For each specialist: its job (from config numbers), the stocks it covers, test record overall and per setup, and its odds engine. Send with `push_signals.py --scoreboard`. /signals shows a 🤖 Model scoreboard (test vs live, never blended).
- `crowd_data/coach.py`: `reports/coach_report.md` facts sheet for the teacher loop (TEACHER_LOOP.md).

## Not yet (Later)
- Tickets using a winning model's odds live. That needs the fitted model saved per run plus a ticket field naming the engine. Do it only after the suite picks a model on unseen years.
- Counted_shrunk on live tickets, if the suite shows it wins.
