# Final test (amendment 4): results_v5/sim2_test56.csv

21 snapshot x seed pairs over 7 test snapshots. Primary candidate: **resched-RT:F3d_s8_w0.1**; also reported: . Opponents: atcs, edd, nexperia, prioodd:B, resched-RT:F3_gp, resched-RT:hyb5, spt, srp:x20, twophase:x20.

## Means per policy

| policy | lots | tardy lots | transfers | transfer wait (h) | wafer-weighted tardiness | overdue unfinished | setup (h) |
|---|---|---|---|---|---|---|---|
| atcs | 1557.7 | 291.3 | 1001 | 8.33 | 349807 | 50.7 | 48.4 |
| edd | 1546.0 | 286.8 | 1060 | 8.25 | 348393 | 50.1 | 49.5 |
| nexperia | 1549.0 | 530.2 | 677 | 6.96 | 383668 | 112.5 | 47.2 |
| prioodd:B | 1530.6 | 342.4 | 395 | 8.61 | 354212 | 61.0 | 48.8 |
| resched-RT:F3_gp | 1583.5 | 222.0 | 158 | 2.81 | 352929 | 53.1 | 48.3 |
| resched-RT:F3d_s8_w0.1 | 1587.2 | 240.3 | 182 | 3.21 | 344928 | 38.9 | 48.2 |
| resched-RT:hyb5 | 1585.5 | 301.3 | 265 | 3.36 | 342825 | 36.0 | 47.7 |
| spt | 1598.1 | 548.8 | 698 | 8.70 | 493811 | 236.3 | 50.0 |
| srp:x20 | 1572.9 | 311.7 | 413 | 11.05 | 347595 | 44.7 | 48.2 |
| twophase:x20 | 1583.6 | 285.1 | 579 | 8.42 | 341407 | 34.7 | 47.2 |

## resched-RT:F3d_s8_w0.1: final criterion vs every opponent

| opponent | lots: change, pairs b/t/w, sign p, snapshots b/t/w, p | tardy_lots: change, pairs b/t/w, sign p, snapshots b/t/w, p | transfers: change, pairs b/t/w, sign p, snapshots b/t/w, p | transfer_wait_h: change, pairs b/t/w, sign p, snapshots b/t/w, p | strict (0 %) | 1 % margin |
|---|---|---|---|---|---|---|
| atcs | +1.9%, 17/0/4, p=0.0072, 5/0/2, p=0.45 | -16.1%, 19/0/2, p=0.00022, 7/0/0, p=0.016 | -82.2%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -69.8%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | win | win |
| edd | +2.6%, 17/0/4, p=0.0072, 6/0/1, p=0.12 | -14.4%, 16/2/3, p=0.0044, 6/0/1, p=0.12 | -83.1%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -69.5%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | win | win |
| nexperia | +2.4%, 17/0/4, p=0.0072, 6/0/1, p=0.12 | -53.1%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -73.0%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -61.0%, 20/0/1, p=2.1e-05, 7/0/0, p=0.016 | win | win |
| prioodd:B | +3.8%, 20/0/1, p=2.1e-05, 7/0/0, p=0.016 | -30.4%, 20/1/0, p=1.9e-06, 7/0/0, p=0.016 | -53.5%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -71.7%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | win | win |
| resched-RT:F3_gp | +0.2%, 11/1/9, p=0.82, 5/0/2, p=0.45 | +6.7%, 6/1/14, p=0.12, 2/0/5, p=0.45 | +26.7%, 5/0/16, p=0.027, 2/0/5, p=0.45 | +1156402129.5%, 9/0/12, p=0.66, 4/0/3, p=1 | no | no |
| resched-RT:hyb5 | +0.1%, 13/0/8, p=0.38, 3/0/4, p=1 | -18.2%, 19/1/1, p=4e-05, 7/0/0, p=0.016 | -31.6%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -3.0%, 12/0/9, p=0.66, 5/0/2, p=0.45 | win | win |
| spt | -0.6%, 6/0/15, p=0.078, 2/0/5, p=0.45 | -57.7%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -73.3%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | -66.6%, 21/0/0, p=9.5e-07, 7/0/0, p=0.016 | no | win |
| srp:x20 | +0.7%, 4/0/3, p=1, 4/0/3, p=1 | -19.5%, 5/1/1, p=0.22, 5/1/1, p=0.22 | -55.1%, 7/0/0, p=0.016, 7/0/0, p=0.016 | -75.6%, 7/0/0, p=0.016, 7/0/0, p=0.016 | win | win |
| twophase:x20 | -0.1%, 3/0/4, p=1, 3/0/4, p=1 | -14.5%, 5/1/1, p=0.22, 5/1/1, p=0.22 | -67.5%, 7/0/0, p=0.016, 7/0/0, p=0.016 | -68.7%, 7/0/0, p=0.016, 7/0/0, p=0.016 | no | win |

Guard KPIs vs ATCS (mean relative difference; must be <= +1 %): wtard_wafer_h -1.4%, overdue_unfinished -23.3%

**Verdict resched-RT:F3d_s8_w0.1: strict = NOT A WIN, 1 % margin = NOT A WIN** (guards pass)

## Fab-style tiered KPIs (POST-TEST presentation)

On-time share = completed lots that finished by their due date / completed lots (the simulator has no separate OTD over due lots). Reading rule: compare Tier 1 first; a tier is a tie when every KPI in it is within 2 %; only then look at the next tier. "mixed" = some KPI more than 2 % better and another more than 2 % worse in the same tier (a trade-off; the reading stops there).

| policy | ontime_share | tardy_lots | wtard_wafer_h | wafers | mean_wait_h | wip_end | setup_h | transfers | transfer_wait_h |
|---|---|---|---|---|---|---|---|---|---|
| atcs | 0.846 | 291 | 349807 | 38263 | 11.58 | 547 | 48.43 | 1001 | 8.33 |
| edd | 0.848 | 287 | 348393 | 38002 | 11.73 | 558 | 49.51 | 1060 | 8.25 |
| nexperia | 0.733 | 530 | 383668 | 38059 | 11.70 | 555 | 47.19 | 677 | 6.96 |
| prioodd:B | 0.820 | 342 | 354212 | 37606 | 11.96 | 574 | 48.84 | 395 | 8.61 |
| resched-RT:F3_gp | 0.895 | 222 | 352929 | 38904 | 11.35 | 521 | 48.27 | 158 | 2.81 |
| resched-RT:F3d_s8_w0.1 | 0.875 | 240 | 344928 | 38999 | 11.31 | 517 | 48.16 | 182 | 3.21 |
| resched-RT:hyb5 | 0.836 | 301 | 342825 | 38943 | 11.30 | 519 | 47.66 | 265 | 3.36 |
| spt | 0.808 | 549 | 493811 | 39267 | 11.00 | 506 | 50.00 | 698 | 8.70 |
| srp:x20 | 0.833 | 312 | 347595 | 38622 | 11.24 | 521 | 48.25 | 413 | 11.05 |
| twophase:x20 | 0.844 | 285 | 341407 | 38830 | 11.09 | 510 | 47.21 | 579 | 8.42 |

| focal vs opponent | Tier 1 | Tier 2 | Tier 3 | lexicographic reading |
|---|---|---|---|---|
| resched-RT:F3d_s8_w0.1 vs atcs | better (ontime_share +3.5%, tardy_lots +17.5%, wtard_wafer_h +1.4%) | better (wafers +1.9%, mean_wait_h +2.4%, wip_end +5.4%) | better (setup_h +0.6%, transfers +81.8%, transfer_wait_h +61.5%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs edd | better (ontime_share +3.3%, tardy_lots +16.2%, wtard_wafer_h +1.0%) | better (wafers +2.6%, mean_wait_h +3.6%, wip_end +7.4%) | better (setup_h +2.7%, transfers +82.8%, transfer_wait_h +61.1%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs nexperia | better (ontime_share +19.4%, tardy_lots +54.7%, wtard_wafer_h +10.1%) | better (wafers +2.5%, mean_wait_h +3.3%, wip_end +6.9%) | mixed (setup_h -2.0%, transfers +73.1%, transfer_wait_h +53.9%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs prioodd:B | better (ontime_share +6.8%, tardy_lots +29.8%, wtard_wafer_h +2.6%) | better (wafers +3.7%, mean_wait_h +5.5%, wip_end +9.9%) | better (setup_h +1.4%, transfers +53.9%, transfer_wait_h +62.7%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs resched-RT:F3_gp | mixed (ontime_share -2.2%, tardy_lots -8.3%, wtard_wafer_h +2.3%) | tie (wafers +0.2%, mean_wait_h +0.4%, wip_end +0.7%) | worse (setup_h +0.2%, transfers -15.4%, transfer_wait_h -14.2%) | mixed at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs resched-RT:hyb5 | better (ontime_share +4.8%, tardy_lots +20.2%, wtard_wafer_h -0.6%) | tie (wafers +0.1%, mean_wait_h -0.0%, wip_end +0.3%) | better (setup_h -1.1%, transfers +31.3%, transfer_wait_h +4.5%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs spt | better (ontime_share +8.4%, tardy_lots +56.2%, wtard_wafer_h +30.1%) | worse (wafers -0.7%, mean_wait_h -2.8%, wip_end -2.2%) | better (setup_h +3.7%, transfers +73.9%, transfer_wait_h +63.1%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs srp:x20 | better (ontime_share +5.2%, tardy_lots +24.2%, wtard_wafer_h +1.3%) | tie (wafers +0.5%, mean_wait_h +0.9%, wip_end +1.7%) | better (setup_h +4.4%, transfers +54.4%, transfer_wait_h +69.5%) | better at Tier 1 delivery |
| resched-RT:F3d_s8_w0.1 vs twophase:x20 | better (ontime_share +3.8%, tardy_lots +17.1%, wtard_wafer_h -0.5%) | tie (wafers +0.0%, mean_wait_h -0.4%, wip_end -0.4%) | better (setup_h +2.3%, transfers +67.5%, transfer_wait_h +60.0%) | better at Tier 1 delivery |

## Amendment-3 composite score (interval reward, c = 5 min, w = 1), snapshot-level sign test

| focal vs | mean score diff | pairs b/t/w | snapshots b/t/w | snapshot p |
|---|---|---|---|---|
| resched-RT:F3d_s8_w0.1 vs atcs | +356.9 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs edd | +382.5 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs nexperia | +496.6 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs prioodd:B | +246.3 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:F3_gp | -23.8 | 6/0/15 | 2/0/5 | 0.453 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:hyb5 | +89.5 | 19/0/2 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs spt | +479.9 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs srp:x20 | +183.3 | 7/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs twophase:x20 | +189.1 | 7/0/0 | 7/0/0 | 0.0156 |

## POST-TEST sensitivity (all combinations): is the primary candidate ranked first on the mean score?

| transfer cost (min) | tardiness weight | setup counted | rank of primary | best policy | primary - best other |
|---|---|---|---|---|---|
| 0 | 0.5 | no | 2 | resched-RT:F3_gp | -7.0 |
| 0 | 0.5 | yes | 2 | resched-RT:F3_gp | -6.6 |
| 0 | 1.0 | no | 2 | resched-RT:F3_gp | -16.2 |
| 0 | 1.0 | yes | 2 | resched-RT:F3_gp | -15.8 |
| 0 | 2.0 | no | 2 | resched-RT:F3_gp | -34.6 |
| 0 | 2.0 | yes | 2 | resched-RT:F3_gp | -34.1 |
| 0 | 3.0 | no | 2 | resched-RT:F3_gp | -52.9 |
| 0 | 3.0 | yes | 2 | resched-RT:F3_gp | -52.5 |
| 1 | 0.5 | no | 2 | resched-RT:F3_gp | -8.5 |
| 1 | 0.5 | yes | 2 | resched-RT:F3_gp | -8.1 |
| 1 | 1.0 | no | 2 | resched-RT:F3_gp | -17.7 |
| 1 | 1.0 | yes | 2 | resched-RT:F3_gp | -17.3 |
| 1 | 2.0 | no | 2 | resched-RT:F3_gp | -36.1 |
| 1 | 2.0 | yes | 2 | resched-RT:F3_gp | -35.7 |
| 1 | 3.0 | no | 2 | resched-RT:F3_gp | -54.5 |
| 1 | 3.0 | yes | 2 | resched-RT:F3_gp | -54.0 |
| 3 | 0.5 | no | 2 | resched-RT:F3_gp | -11.6 |
| 3 | 0.5 | yes | 2 | resched-RT:F3_gp | -11.2 |
| 3 | 1.0 | no | 2 | resched-RT:F3_gp | -20.8 |
| 3 | 1.0 | yes | 2 | resched-RT:F3_gp | -20.3 |
| 3 | 2.0 | no | 2 | resched-RT:F3_gp | -39.2 |
| 3 | 2.0 | yes | 2 | resched-RT:F3_gp | -38.7 |
| 3 | 3.0 | no | 2 | resched-RT:F3_gp | -57.5 |
| 3 | 3.0 | yes | 2 | resched-RT:F3_gp | -57.1 |
| 5 | 0.5 | no | 2 | resched-RT:F3_gp | -14.6 |
| 5 | 0.5 | yes | 2 | resched-RT:F3_gp | -14.2 |
| 5 | 1.0 | no | 2 | resched-RT:F3_gp | -23.8 |
| 5 | 1.0 | yes | 2 | resched-RT:F3_gp | -23.4 |
| 5 | 2.0 | no | 2 | resched-RT:F3_gp | -42.2 |
| 5 | 2.0 | yes | 2 | resched-RT:F3_gp | -41.8 |
| 5 | 3.0 | no | 2 | resched-RT:F3_gp | -60.6 |
| 5 | 3.0 | yes | 2 | resched-RT:F3_gp | -60.2 |
| 10 | 0.5 | no | 2 | resched-RT:F3_gp | -22.3 |
| 10 | 0.5 | yes | 2 | resched-RT:F3_gp | -21.9 |
| 10 | 1.0 | no | 2 | resched-RT:F3_gp | -31.5 |
| 10 | 1.0 | yes | 2 | resched-RT:F3_gp | -31.1 |
| 10 | 2.0 | no | 2 | resched-RT:F3_gp | -49.9 |
| 10 | 2.0 | yes | 2 | resched-RT:F3_gp | -49.5 |
| 10 | 3.0 | no | 2 | resched-RT:F3_gp | -68.3 |
| 10 | 3.0 | yes | 2 | resched-RT:F3_gp | -67.8 |

## practical weighting (POST-TEST): tardy x2, transfer 1 min, setup counted

score = lots - w x tardy - (c x transfers + transfer-wait min + setup min) / mean lot minutes (lot equivalents). Score differences and pair wins only (no percentages: opponent scores can be near zero or negative).

| focal vs opponent | mean score diff (lots) | pairs win/tie/loss | snapshots win/tie/loss | snapshot sign p |
|---|---|---|---|---|
| resched-RT:F3d_s8_w0.1 vs atcs | +203.0 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs edd | +213.2 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs nexperia | +658.9 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs prioodd:B | +297.1 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:F3_gp | -35.7 | 8/0/13 | 3/0/4 | 1 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:hyb5 | +127.6 | 19/0/2 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs spt | +665.9 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs srp:x20 | +210.4 | 6/0/1 | 6/0/1 | 0.125 |
| resched-RT:F3d_s8_w0.1 vs twophase:x20 | +143.5 | 7/0/0 | 7/0/0 | 0.0156 |

## tardiness first (POST-TEST, extreme): tardy x3, transfer 0 min, no setup

score = lots - w x tardy - (c x transfers + transfer-wait min) / mean lot minutes (lot equivalents). Score differences and pair wins only (no percentages: opponent scores can be near zero or negative).

| focal vs opponent | mean score diff (lots) | pairs win/tie/loss | snapshots win/tie/loss | snapshot sign p |
|---|---|---|---|---|
| resched-RT:F3d_s8_w0.1 vs atcs | +201.7 | 20/0/1 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs edd | +199.5 | 19/0/2 | 6/0/1 | 0.125 |
| resched-RT:F3d_s8_w0.1 vs nexperia | +921.8 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs prioodd:B | +383.1 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:F3_gp | -52.9 | 7/0/14 | 3/0/4 | 1 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:hyb5 | +185.3 | 19/0/2 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs spt | +935.2 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs srp:x20 | +263.7 | 6/0/1 | 6/0/1 | 0.125 |
| resched-RT:F3d_s8_w0.1 vs twophase:x20 | +163.6 | 5/0/2 | 5/0/2 | 0.453 |

## pre-registered (amendment 3): tardy x1, transfer 5 min, no setup

score = lots - w x tardy - (c x transfers + transfer-wait min) / mean lot minutes (lot equivalents). Score differences and pair wins only (no percentages: opponent scores can be near zero or negative).

| focal vs opponent | mean score diff (lots) | pairs win/tie/loss | snapshots win/tie/loss | snapshot sign p |
|---|---|---|---|---|
| resched-RT:F3d_s8_w0.1 vs atcs | +356.9 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs edd | +382.5 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs nexperia | +496.6 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs prioodd:B | +246.3 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:F3_gp | -23.8 | 6/0/15 | 2/0/5 | 0.453 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:hyb5 | +89.5 | 19/0/2 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs spt | +479.9 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs srp:x20 | +183.3 | 7/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs twophase:x20 | +189.1 | 7/0/0 | 7/0/0 | 0.0156 |

## Full practical weighting (POST-TEST, defined after the results were seen)

score = lots - 2 tardy - 1 overdue-unfinished - 0.5 (wafer-weighted tardiness / mean wafers per lot / 24) - (1 min x transfers + transfer-wait min + setup min) / mean lot minutes (lot equivalents)

| focal vs opponent | mean score diff (lots) | pairs win/tie/loss | snapshots win/tie/loss | snapshot sign p |
|---|---|---|---|---|
| resched-RT:F3d_s8_w0.1 vs atcs | +219.0 | 20/0/1 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs edd | +227.3 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs nexperia | +765.4 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs prioodd:B | +327.1 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:F3_gp | -14.6 | 9/0/12 | 3/0/4 | 1 |
| resched-RT:F3d_s8_w0.1 vs resched-RT:hyb5 | +123.0 | 19/0/2 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs spt | +989.5 | 21/0/0 | 7/0/0 | 0.0156 |
| resched-RT:F3d_s8_w0.1 vs srp:x20 | +222.4 | 6/0/1 | 6/0/1 | 0.125 |
| resched-RT:F3d_s8_w0.1 vs twophase:x20 | +140.3 | 6/0/1 | 6/0/1 | 0.125 |

## POST-HOC EXPLORATORY: per snapshot by initial WIP size (not a conclusion, not used for selection)

| snapshot | initial WIP | resched-RT:F3d_s8_w0.1 - best opponent: lots | resched-RT:F3d_s8_w0.1 - best opponent: tardy_lots | resched-RT:F3d_s8_w0.1 - best opponent: transfers | resched-RT:F3d_s8_w0.1 - best opponent: transfer_wait_h |
|---|---|---|---|---|---|
| Instance_01_292jobs | 292 | -1.3% | +21.6% | +8.9% | +28.3% |
| Instance_03_319jobs | 319 | -2.3% | +4.9% | -1.0% | -5.7% |
| Instance_04_392jobs | 392 | -1.4% | +2.5% | +34.6% | +45.5% |
| Instance_06_486jobs | 486 | -1.5% | +3.9% | +31.9% | -18.5% |
| Instance_07_560jobs | 560 | -0.3% | -1.9% | +15.0% | -19.7% |
| Instance_09_722jobs | 722 | -0.8% | +22.5% | +52.8% | +91.5% |
| Instance_10_823jobs | 823 | -2.5% | +1.0% | -5.4% | -7.0% |
