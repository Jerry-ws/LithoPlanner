"""README 成果圖：python lithoplanner/plot_readme.py lithoplanner/results/sim2_test56.csv docs/img/test_results.png [en]"""
import sys

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = ["Microsoft JhengHei", "Microsoft YaHei", "DejaVu Sans"]

en = len(sys.argv) > 3 and sys.argv[3] == "en"
d = pd.read_csv(sys.argv[1])
names = {"resched-RT:F3d_s8_w0.1": "F3d", "atcs": "ATCS", "nexperia": "Nexperia", "spt": "SPT", "edd": "EDD"}
d = d[d.policy.isin(names)]
if en:
    cols = [("tardy_lots", "Tardy lots", "low"),
            ("overdue_unfinished", "Overdue lots left unfinished", "low"),
            ("lots", "Lots done", "high"),
            ("transfers", "Reticle / pod moves", "low"),
            ("transfer_wait_h", "Scanner idle waiting for moves (h)", "low")]
    hi, lo = "\n(higher is better, axis not from 0)", "\n(lower is better)"
    note = "Blue: F3d (this project)\nGrey: dispatching rules and\nNexperia approximation\n\n7 test snapshots × 3 seeds\n2-day rolling simulation each, mean"
else:
    cols = [("tardy_lots", "遲交批數", "low"),
            ("overdue_unfinished", "期末仍逾期未完成（老單）", "low"),
            ("lots", "完成批數", "high"),
            ("transfers", "光罩／pod 搬運次數", "low"),
            ("transfer_wait_h", "搬運造成的機台空等（小時）", "low")]
    hi, lo = "（越高越好，縱軸非從 0 起）", "（越低越好）"
    note = "藍色：F3d（本專案）\n灰色：派工規則與\nNexperia 現行做法近似版\n\n7 張測試快照 × 3 個種子\n每組 2 天滾動模擬，取平均"
m = d.groupby("policy")[[c for c, _, _ in cols]].mean()
order = [p for p in names if p in m.index]

fig, axes = plt.subplots(2, 3, figsize=(13, 7.5))
for a, (c, t, better) in zip(axes.flat, cols):
    v = m.loc[order, c]
    a.bar([names[p] for p in order], v,
          color=["#2b6cb0" if p.startswith("resched") else "#a0aec0" for p in order])
    a.set_title(t + (hi if better == "high" else lo), fontsize=12)
    a.tick_params(axis="x", labelsize=11)
    if better == "high":
        a.set_ylim(v.min() * 0.97, v.max() * 1.01)
axes.flat[-1].axis("off")
axes.flat[-1].text(0.05, 0.5, note, fontsize=12, va="center")
fig.tight_layout()
fig.savefig(sys.argv[2], dpi=130)
print(m.loc[order].round(1))
