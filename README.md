# LithoPlanner — 半導體黃光區排程

黃光是晶圓廠的瓶頸：每批晶圓要同時拿到曝光機、指定的光罩和裝光罩的 pod，光罩換機台要搬運，機台常常空等光罩。

**F3d**：每 2 小時用最佳化決定光罩放哪台機台，機台空下來時用 GP 演化出的派工公式即時挑下一批。

## 成果

在 Nexperia **真實工單資料**上做 2 天滾動模擬（含加工波動、換線延遲、機台故障），7 張測試快照 × 3 個種子：

| F3d 對 | 遲交批數 | 光罩搬運 | 搬運造成的機台空等 | 完成批數 |
|---|---|---|---|---|
| 最強派工規則 ATCS | **−16%** | **−82%** | **−70%** | +1.9% |
| Nexperia 現行做法近似版 | **−53%** | **−73%** | **−61%** | +2.4% |

![測試結果](docs/img/test_results.png)

灰色是工廠常見的派工規則：EDD（交期最早先做）、SPT（加工最快先做）、ATCS（綜合考慮交期、加工時間與換線），以及 Nexperia 現行做法近似版。

- 遲交和搬運的改善在 7 張快照上全部成立。
- 沒有為了衝準時率而晾著舊單：期末仍逾期未完成的批數比 ATCS 少 23%、比 Nexperia 現行做法少 65%。
- 對手還包括其他派工規則、3 個文獻方法和 SA／GA 重排，F3d 都不輸。
- 開發／測試資料事先切開，每份模擬都經精確檢查器驗證。

## 限制

- 全部是模擬，所有快照來自同一座工廠。

## 重現

```powershell
pip install -r requirements.txt
python lithoplanner/download.py              # 下載公開快照（Deenen et al.）
python -m pytest lithoplanner -q             # 單元測試
python lithoplanner/batch_sim2.py a5-test    # 最終測試（數小時）
python lithoplanner/plot_readme.py lithoplanner/results/sim2_test56.csv docs/img/test_results.png
```

主要程式：`sim2.py`（滾動模擬與所有策略）、`gp.py`（GP 派工規則）、`lit_baselines.py`（文獻對手）、`core.py`（資料與檢查器）。
