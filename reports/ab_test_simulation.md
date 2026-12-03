# A/B Test Framework - Simulated Validation

> **SIMULATED EXPERIMENT.** Every figure below comes from synthetic
> binomial draws, not a real campaign. No customer was contacted, no
> offer was sent, and no revenue was earned or lost. The report exists
> to show how the framework behaves against known answers.

## Design

- Randomization unit: **customer** (orders from one
  customer are not independent, so they cannot be the unit)
- Baseline repeat rate: **38.8%**, measured
  from the cooling-off segment in `docs/experiment_design_winback.md`
- Pool: **441** customers, **220 per arm**
- Target lift: **+13.3 pp**
- Minimum sample size for that lift: **219 per arm**
- Smallest lift this pool can detect: **+13.3 pp**
- alpha = 0.05, power = 0.8

The interval is Newcombe's hybrid score interval. It stays sensible at
0% and 100%, where the textbook Wald interval has zero width.

## Three scenarios

| Scenario | What happens | Rejection rate | CI coverage |
|---|---|---|---|
| No effect: both arms repeat at 38.8% | about 5% false positives; interval covers 0 about 95% of the time | 5.0% | 95.0% |
| Designed effect: 38.8% vs 52.1% (+13.3 pp) | about 80% power at 220 per arm; interval covers the true lift about 95% of the time | 79.3% | 94.5% |
| Broken allocation: 300 control vs 141 treatment | SRM fails (p = 3.7e-14); no outcome computed | n/a | n/a |

Rejection rate is the share of 2,000 simulated trials with p < 0.05. In the
null scenario that is the false-positive rate; in the designed scenario it
is power. CI coverage is the share of trials whose 95% interval contains
the true lift.

### Readouts from one seeded draw

**No effect: both arms repeat at 38.8%**

- control: 85 of 220 (38.6%)
- treatment: 86 of 220 (39.1%)
- absolute lift: +0.5 pp, 95% CI [-8.6, +9.5] pp
- p = 0.9221, significant at 0.05: False

**Designed effect: 38.8% vs 52.1% (+13.3 pp)**

- control: 85 of 220 (38.6%)
- treatment: 115 of 220 (52.3%)
- absolute lift: +13.6 pp, 95% CI [+4.3, +22.6] pp
- p = 0.0041, significant at 0.05: True

**Broken allocation: 300 control vs 141 treatment**

- control: 116 of 300 (38.7%)
- treatment: 73 of 141 (51.8%)
- SRM p = 3.7e-14 at alpha 0.001: the allocation is wrong, so no p-value or interval is computed

**Do not use this allocation.** The arms are not the sizes the design promised. Investigate randomization and rerun; no outcome comparison is reported.

The third scenario is the important one. The treatment rate is higher, and
a naive readout would call it a win. The allocation is wrong, so the
comparison is meaningless. The allocation is checked before the outcome
is computed, so there is no p-value to misquote.

## What the simulation does not cover

- Binary outcome only; revenue per customer needs a different test.
- Fixed horizon; the reported p-values are not valid after peeking.
- Independent units assumed; one row per customer, not per order.
- No covariate adjustment in the headline test.

Real experiments also lose customers to non-compliance, delayed
conversions and multiple interim looks. The first is handled by
intention-to-treat analysis, the second by a fixed readout window, and
the third only by pre-registering a single look.
