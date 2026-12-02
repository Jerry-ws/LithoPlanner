# LithoPlanner — 半導體黃光區排程

[English](README.en.md)

黃光是晶圓廠的瓶頸：每批晶圓要同時拿到曝光機、指定的光罩和裝光罩的 pod，光罩換機台要搬運，機台常常空等光罩。

**F3d** 是一個雙層的黃光排程器：每 2 小時用模擬退火（SA）決定每批晶圓和光罩放在哪台曝光機；機台一空下來，用遺傳規劃（GP）演化出的派工公式挑下一批。

在 Nexperia 真實工單資料上做滾動模擬，跟 ATCS 比，遲交批數少 16%、光罩／pod 搬運少 82%。這兩項在 7 張事先保留的測試快照上全部成立，統計上顯著（符號檢定 p = 0.016），而且產出沒有變差。

## 方法

```mermaid
flowchart TD
    A["工單快照<br/>新到單、故障"] --> B["<b>規劃層 SA</b><br/>每 2 小時<br/>決定放哪台"]
    B --> C["<b>派工層 GP</b><br/>機台空下來時<br/>挑下一批"]
    C --> D["機台開工"]
    D -. 實際完工時間 .-> B
```

- **規劃層**：用模擬退火（Simulated Annealing, SA）決定每批晶圓和光罩放在哪台機台，盡量少搬光罩。每次搬運當作損失 20 分鐘機台時間（在開發資料上比較 0、2、5、10、20、40 分鐘後選定）。
- **派工層**：機台只做計畫分給它的批次；計畫外的新單，只在光罩和 pod 已經在這台時才做，不另外搬；2 小時內就要遲交、而且光罩剛好閒置時才例外。

### 規劃層的目標

SA 會排出一份完整的試算計畫（先後和機台），用下面的成本打分數、找成本最小的那份。實際只採用其中「哪批晶圓、哪片光罩放哪台」的分配，開工先後交給派工層決定：

```
成本 = 0.5 × (1 − PE) + 0.5 × 遲交 + λ × 搬運次數
```

| 項目 | 意思 |
|---|---|
| PE | 產出效率：接下來 1.5 小時內，機台時間花在有效加工的比例（Nexperia 論文的定義） |
| 遲交 | 平均每片晶圓的遲交小時數，加上會遲交的批數比例 |
| λ | 一次搬運等於少了 20 分鐘機台時間的產出 |

前兩項和 0.5 的權重沿用 Nexperia 論文的目標函數，搬運項是這個專案加的。

### 派工公式

在可以做的批次裡打分數、挑最高的。公式由遺傳規劃（Genetic Programming, GP）在開發資料上演化出來：

```
分數 = min( EFF / max(SLACK, 0.5) − 0.5 ,  1 / SLACK − MOVES )
```

| 變數 | 意思 |
|---|---|
| SLACK | 離交期還剩幾小時（扣掉加工時間）。越少越急，分數越高 |
| EFF | 這台機台做這批的效率：最快機台的加工時間 ÷ 這台的加工時間 |
| MOVES | 開工前還要搬幾樣東西（光罩、pod）。要搬就扣分 |

**一個修正**：演化出來的原版（F3）遲交批數最少，但已經逾期的批次 SLACK 是負的，`1 / SLACK` 讓它分數變最低、一直被排到最後，期末堆了一堆沒做的老單。F3d 把逾期批次的 SLACK 改當 8 小時，再依逾期時間加分：遲交批數多了 8%，但期末逾期未完成的老單少了 27%。工廠不能放著老單不管，所以最後用 F3d。

## 資料

Nexperia 黃光區的 10 張真實工單快照：每張 292～823 批、118～245 種產品、12 台曝光機、24～36 個 pod，含合格機台、加工時間、換線時間和搬運時間（300 秒）。開發用 3 張，測試用另外 7 張。

## 成果

在 7 張測試快照上做 2 天滾動模擬（持續到新單，含加工波動、換線延遲、機台故障），每張 3 個種子：

| F3d 對 | 遲交批數 | 光罩／pod 搬運 | 搬運造成的機台空等 | 完成批數 |
|---|---|---|---|---|
| 最強派工規則 ATCS | **−16%** | **−82%** | **−70%** | +1.9% |
| Nexperia 現行做法近似版 | **−53%** | **−73%** | **−61%** | +2.4% |

百分比：同一張快照、同一個種子的 21 組配對，各自算變化率再平均。

![測試結果](docs/img/test_results.png)

灰色是工廠常見的派工規則：EDD（交期最早先做）、SPT（加工最快先做）、ATCS（綜合考慮交期、加工時間與換線），以及 Nexperia 現行做法近似版。

- 7 張測試快照中，遲交、搬運、搬運空等每一張都比 ATCS 好（符號檢定 p = 0.016，統計上顯著）；完成批數 5 張較好、2 張較差，統計上不顯著。
- 遲交批數已經包含期末沒做完的逾期單，不能靠晾著老單讓數字變好看；老單數量本身也比 ATCS 少 23%、比 Nexperia 現行做法少 65%（有些配對的老單是 0，這裡用平均值相比）。
- 搬運次數對所有對手都是 7 張全贏（顯著）。遲交對 SPT、Nexperia 現行做法近似版和 PrioODD 也是 7 張全贏；對 EDD 是 6 贏 1 輸，對 SRP 和 Two-phase 是 5 贏 1 平 1 輸，平均比較少但不顯著。
- 3 個文獻方法（PrioODD、SRP、Two-phase）的遲交和搬運平均都比 F3d 多。
- 每份模擬都經精確檢查器驗證（機台不重疊、光罩不同時出現在兩台、搬運時間足夠）。

<details>
<summary>所有方法的平均值（21 組；SRP、Two-phase 為 7 組）</summary>

| 方法 | 完成批數 | 遲交批數 | 期末逾期未完成 | 搬運次數 | 搬運空等（小時） |
|---|---|---|---|---|---|
| **F3d**（本專案） | 1587 | 240 | 39 | 182 | 3.2 |
| F3（修正前） | 1584 | 222 | 53 | 158 | 2.8 |
| SA 計畫 + 規則派工 | 1586 | 301 | 36 | 266 | 3.4 |
| Two-phase（Ham & Cho 2015 重建） | 1584 | 285 | 35 | 579 | 8.4 |
| SRP（Doleschal et al. 2013） | 1573 | 312 | 45 | 413 | 11.1 |
| PrioODD（Doleschal et al. 2013） | 1531 | 342 | 61 | 395 | 8.6 |
| ATCS | 1558 | 291 | 51 | 1001 | 8.3 |
| EDD | 1546 | 287 | 50 | 1060 | 8.2 |
| SPT | 1598 | 549 | 236 | 698 | 8.7 |
| Nexperia 現行做法近似版 | 1549 | 530 | 113 | 677 | 7.0 |

SRP 和 Two-phase 只有種子 211 的 7 組，平均值跟其他方法不是同一批情境。

原始資料：`lithoplanner/results/sim2_test56.csv`；統計檢定：`lithoplanner/results/test56_summary.md`。
</details>

## 限制

- 全部是模擬，所有快照來自同一座工廠；加工波動和故障的分布是假設的。
- 完成批數的提升不顯著，只能說產出沒有變差。
- Nexperia 現行做法是依論文描述重建的近似版，不是工廠實際系統。

## 重現

```powershell
pip install -r requirements.txt
python lithoplanner/download.py              # 下載公開快照
python -m pytest lithoplanner -q             # 單元測試
python lithoplanner/batch_sim2.py a5-test    # 最終測試（數小時）
python lithoplanner/plot_readme.py lithoplanner/results/sim2_test56.csv docs/img/test_results.png
```

主要程式：`sim2.py`（滾動模擬、SA 規劃與所有策略）、`gp.py`（GP 派工規則）、`lit_baselines.py`（文獻對手）、`core.py`（資料與檢查器）。

## 資料來源

- Deenen, P. C., Nuijten, W. P. M., & Akcay, A. (2023). Scheduling a real-world photolithography area with constraint programming. *IEEE Transactions on Semiconductor Manufacturing*.
- 快照資料：[paatrickd/Lithography_scheduling_problem_instances](https://github.com/paatrickd/Lithography_scheduling_problem_instances)（用 `download.py` 下載，不隨本專案散布）
