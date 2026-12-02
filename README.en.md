# LithoPlanner — Photolithography Scheduling

[中文](README.md)

Lithography is the bottleneck of a wafer fab. A lot can only start when it has a qualified scanner, its own reticle and a pod to hold the reticle. Moving a reticle to another scanner takes time, and scanners often sit idle waiting for one.

**F3d** is a two-layer lithography scheduler: simulated annealing assigns lots and reticles to scanners every 2 hours, and a dispatching rule evolved with genetic programming picks the next lot when a scanner is free.

In rolling simulations on real Nexperia work-order data, it cut tardy lots by 16% and reticle/pod moves by 82% compared with ATCS. The gains were significant, holding on all 7 held-out test snapshots (sign test, p = 0.016), with no loss in output.

## Method

```mermaid
flowchart TD
    A["WIP snapshot<br/>new lots, downs"] --> B["<b>Planning: SA</b><br/>every 2 h<br/>assign to scanners"]
    B --> C["<b>Dispatching: GP</b><br/>scanner frees up<br/>pick next lot"]
    C --> D["Scanner starts"]
    D -. actual end times .-> B
```

- **Planning layer**: simulated annealing (SA) assigns each lot and reticle to a scanner, keeping reticle moves low. Each move is charged as 20 minutes of lost scanner time (chosen on the dev data from 0, 2, 5, 10, 20 and 40 minutes).
- **Dispatching layer**: a scanner only runs lots the plan gave it. A new lot outside the plan may run only where its reticle and pod already are. The exception is a lot due within 2 hours whose reticle is idle.

### Planning objective

SA builds full trial plans (order and scanner) and scores them with the cost below. Only the lot and reticle assignment of the best plan is kept; the dispatching layer decides the actual order:

```
cost = 0.5 × (1 − PE) + 0.5 × tardiness + λ × moves
```

| Term | Meaning |
|---|---|
| PE | productive efficiency: share of scanner time in the next 1.5 h spent on useful processing (as defined in the Nexperia paper) |
| tardiness | mean tardy hours per wafer, plus the share of lots that will be late |
| λ | one move costs as much as 20 minutes of scanner output |

The first two terms and the 0.5 weights follow the Nexperia paper's objective; the move term is added in this project.

### Dispatching rule

Among the lots a scanner may run, it picks the highest score. The formula was evolved by genetic programming (GP) on the dev data:

```
score = min( EFF / max(SLACK, 0.5) − 0.5 ,  1 / SLACK − MOVES )
```

| Term | Meaning |
|---|---|
| SLACK | hours left until the due date, minus processing time; less slack means more urgent and a higher score |
| EFF | how fast this scanner is for the lot: fastest processing time ÷ this scanner's time |
| MOVES | how many items (reticle, pod) must be moved before the lot can start; each move lowers the score |

**One fix**: the evolved rule (F3) had the fewest tardy lots, but for an overdue lot SLACK is negative, so `1 / SLACK` gives it the lowest score and it keeps getting pushed back. Old lots piled up. F3d treats an overdue lot's slack as 8 hours and adds a bonus that grows with lateness. Tardy lots went up 8%, but old overdue lots left unfinished went down 27%. A fab cannot leave old lots behind, so F3d is the final version.

## Data

10 real WIP snapshots from the Nexperia lithography area: 292–823 lots, 118–245 products, 12 scanners and 24–36 pods each, with machine qualifications, processing times, setup times and a 300 s transfer time. 3 snapshots are used for development and the other 7 for testing.

## Results

2-day rolling simulation on the 7 test snapshots (new lots keep arriving; processing-time noise, setup delays and machine downs), 3 seeds each:

| F3d vs | Tardy lots | Reticle/pod moves | Scanner idle waiting for moves | Lots done |
|---|---|---|---|---|
| ATCS (best dispatching rule) | **−16%** | **−82%** | **−70%** | +1.9% |
| Approximation of Nexperia's current practice | **−53%** | **−73%** | **−61%** | +2.4% |

Percentages: the relative change in each of the 21 pairs (same snapshot, same seed), averaged.

![Test results](docs/img/test_results_en.png)

Gray bars are common fab dispatching rules: EDD (earliest due date first), SPT (shortest processing time first), ATCS (weighs due date, processing time and setup together), plus the approximation of Nexperia's current practice.

- On every one of the 7 test snapshots, F3d beats ATCS on tardy lots, moves and move wait (sign test p = 0.016, significant); lots done is better on 5 snapshots and worse on 2, not significant.
- Tardy lots include overdue lots still unfinished at the end, so a policy cannot look better by leaving old lots behind. F3d also has 23% fewer of those than ATCS and 65% fewer than the Nexperia approximation (compared on means, since some pairs have zero).
- Moves: F3d wins on all 7 snapshots against every opponent (significant). Tardy lots: all 7 against SPT, the Nexperia approximation and PrioODD; 6 of 7 against EDD; 5 wins, 1 tie and 1 loss against SRP and Two-phase, so fewer on average but not significant.
- The three methods from the literature (PrioODD, SRP, Two-phase) all have more tardy lots and more moves than F3d on average.
- Every simulated schedule is checked by an exact validator (no machine overlap, no reticle on two scanners at once, enough transfer time).

<details>
<summary>Mean of every method (21 runs; 7 for SRP and Two-phase)</summary>

| Method | Lots done | Tardy lots | Overdue unfinished | Moves | Move wait (h) |
|---|---|---|---|---|---|
| **F3d** (this project) | 1587 | 240 | 39 | 182 | 3.2 |
| F3 (before the fix) | 1584 | 222 | 53 | 158 | 2.8 |
| SA plan + rule dispatching | 1586 | 301 | 36 | 266 | 3.4 |
| Two-phase (Ham & Cho 2015, reconstructed) | 1584 | 285 | 35 | 579 | 8.4 |
| SRP (Doleschal et al. 2013) | 1573 | 312 | 45 | 413 | 11.1 |
| PrioODD (Doleschal et al. 2013) | 1531 | 342 | 61 | 395 | 8.6 |
| ATCS | 1558 | 291 | 51 | 1001 | 8.3 |
| EDD | 1546 | 287 | 50 | 1060 | 8.2 |
| SPT | 1598 | 549 | 236 | 698 | 8.7 |
| Nexperia approximation | 1549 | 530 | 113 | 677 | 7.0 |

SRP and Two-phase only have the 7 runs with seed 211, so their means come from a different set of scenarios than the others.

Raw data: `lithoplanner/results/sim2_test56.csv`; tests: `lithoplanner/results/test56_summary.md`.
</details>

## Limitations

- Simulation only, and all snapshots come from one fab; noise and breakdown distributions are assumed.
- The gain in lots done is not significant, so the honest claim is only that output does not get worse.
- The Nexperia baseline is rebuilt from a published description, not the fab's actual system.

## Reproduce

```powershell
pip install -r requirements.txt
python lithoplanner/download.py              # download the public snapshots
python -m pytest lithoplanner -q             # unit tests
python lithoplanner/batch_sim2.py a5-test    # final test (several hours)
python lithoplanner/plot_readme.py lithoplanner/results/sim2_test56.csv docs/img/test_results_en.png en
```

Each SA planning step has a 10 s time limit (4 searches in parallel), so numbers vary slightly with machine speed. The results here were run on Windows 11, Python 3.13, an Intel i7-13620H and 16 GB RAM.

Main code: `sim2.py` (rolling simulation, SA planning and all policies), `gp.py` (GP rules), `lit_baselines.py` (literature baselines), `core.py` (data model and validator).

## Data source

- Deenen, P. C., Nuijten, W. P. M., & Akcay, A. (2023). Scheduling a real-world photolithography area with constraint programming. *IEEE Transactions on Semiconductor Manufacturing*.
- Snapshots: [paatrickd/Lithography_scheduling_problem_instances](https://github.com/paatrickd/Lithography_scheduling_problem_instances) (downloaded by `download.py`, not redistributed here)
