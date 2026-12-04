# Phase 25 — Data Generator v2.5（TAC ANGEL 訓練場）

issue：[#41](https://github.com/XRainimatorX/SKYVAULT/issues/41)
決定：[ADR 027](../decisions/027_training_ground.md)
runtime：2.5.0

---

## 1. 這個階段做什麼

這是使用者定的順序的第 3 步，路線圖 v3 的第 1 項。Definition Ⅳ 要的是可重跑的戰術訓練場與 state-action-outcome 資料，Formal Spec §20E / §20B 要的是 RL、multi-agent、Monte Carlo。

本 Phase 把 SKYVAULT 變成一個學習者可以反覆練習的地方，並把每一次練習變成帶來源、標明可信度的資料。

## 2. 這次執行發生了什麼

### 訓練場

`skyvault.trainingground`：

- `TrainingGround`：多智能體，PettingZoo parallel 的形狀。
- `SideEnv`：Gymnasium 單智能體，通過 env checker。

學習者坐在引擎的一個 participant 席位上，只拿 TAC_ANGEL 的 observation（fog of war），交出行動表的編號。行動表有 13 個行動，特徵有 20 個。

### 獎勵的一次失敗

第一版獎勵只算損失與佔領。CEM 學到的是：

- 什麼都不做（回報 0），因為待在射程外不會有損失。
- 隨機策略的回報是 −0.93，所以「什麼都不做」看起來比較好。

這正是 Phase 7 標為刷分的被動。加上 potential-based 的「接近目標」項之後，獎勵的版本定為 `team_attrition_objective@1.0`。

squad 那個 scenario 的任務是 destroy，沒有目標可以接近，所以改在有目標的 junction 上訓練。

### 學得動（標準先寫在 issue #41）

| 策略（junction，RED，測試 seed 100–149） | 平均回報 | 標準誤 |
|---|---|---|
| CEM 學到的線性策略 | 0.100 | 0.000 |
| 隨機 | −0.786 | 0.103 |
| 只等待 | 0.000 | 0.000 |
| 軍事 pack 的 baseline policy | −1.591 | 0.111 |

差距 0.886，大於門檻 2 × (0 + 0.103) = 0.206，**通過**。

但學到的策略只比等待多 0.1：它先往目標移一點，然後停在射程外。這證明訓練場學得動，不證明學到了好戰術。訓練花了 228 秒（10 代 × 16 個 × 4 個 seed）。

### 一萬個 episode

`skyvault training-ground --episodes 10000 --workers 4 --policy random`：

| 項目 | 結果 |
|---|---|
| 時間 | 13 分 57 秒（user 54 分），每個 episode 約 0.33 核心秒 |
| transition | 1,250,519 筆 |
| 大小 | 18 MB（Parquet，zstd），52 個分片 |
| 分流 | clean 7,927、risky 171、rejected 1,902 |
| 刷分標籤 | risk_spike 1,744、strategic_misalignment 158 |
| 地圖 | 六種各 1,577–1,718 次（Gettysburg 1,633） |
| 雙方單位數、對手 doctrine | 各級約均分 |
| 結果 | 時限到 9,963、BLUE 存活 36、RED 存活 1 |
| success_type | failure 9,841、false_success 158、genuine_success 1 |
| 模型驗證狀態 | 寫在 manifest：military_cdb90 not_validated、city_outage_duration not_validated |

結果有 99.6% 是時限到。依 Phase 18 的教訓，100% 附近要問為什麼：隨機策略 25 個 tick 內幾乎不可能拿下目標，也很少被全殲。這是隨機策略的性質，不是 generator 的缺陷。學到的策略也是時限到，因為它停在射程外。

### 驗收

`skyvault acceptance`：ACCEPTED。

- 創始文件：9/9、19/19、10/10、12/12
- real_world：4/4
- **data_generator（新）：1/1**
- 回歸：15/14/6/5

## 3. 範圍內做完的事

```text
步驟 AA  TrainingGround（parallel）、LearnerSeat、SideEnv（Gymnasium）
步驟 AB  行動表（13）、mask、特徵（20）、獎勵規格 team_attrition_objective@1.0
步驟 AC  generator spec squad_skirmish@1.0（六種地圖含 Gettysburg、兵力、對手 doctrine、seed）
步驟 AD  produce：平行、Parquet 分片、Phase 18 分流、manifest（provenance、驗證狀態、分布）；skyvault training-ground
步驟 AE  CEM 基準學習者；data/trainingground/cem_junction.json；scripts/dev/train_cem.py
收尾     acceptance data_generator、ADR 027、本報告、回顧、文件、runtime 2.5.0
```

## 4. 這一輪發現的問題

1. **第一個學會的是刷分。** 只看損失的獎勵，讓「不行動」成為最佳解；學習者找到它只花了四代。獎勵要和 Phase 7 的防刷分用同一套標準檢查。
2. **squad scenario 沒有目標。** 任務是 destroy，「接近目標」項永遠是 0，看起來像 shaping 沒有作用。新的訓練場要先確認任務有沒有空間上的目標。
3. **學習者那一方的 doctrine 沒有意義。** 學習者替那一方決策，doctrine 只影響 baseline policy。原本把它當成隨機化的維度，已改成變化對手的 doctrine。
4. **推送前沒跑 bandit。** assert 讓 CI 紅了一輪。

## 5. 驗收怎麼確認

- Gymnasium env checker 通過。同 seed、同行動序列，逐位元相同；PYTHONHASHSEED 1 與 2 的 episode 相同。
- 學習者拿到的資料都能 `json.dumps`。ACTION_SELECTED 的 system_id 是 TRAINING_GROUND。
- 行動表的每個行動在 40 個真實 episode 裡都出現過，並成為它應有的 order；MOVE、WAIT、ATTACK / MISS、ACTION_REJECTED 都有。
- 獎勵的每一項都有手算的數值測試。
- produce 可以重產（兩次的 manifest 與分片相同），clean 不含 rejected。反向驗證：拿掉分流，測試會紅。
- 只等待的策略：6 / 6 個 episode 標 inaction_gaming、全部進 rejected。

## 6. 已知限制

| 項目 | 影響 |
|---|---|
| 學到的策略很弱 | 線性 CEM 只找到「接近一點後停住」；要更強的學習者與更好的獎勵 |
| 訓練資料來自 not validated 的軍事模型 | manifest 寫明；Phase 27 補機制後才能提高可信度 |
| 觀測在 tick 開始時計算 | 同 tick 較晚決策的單位，引擎看到的世界已經有變化；decided_on 記下引擎的那份 |
| 只有軍事 | 行動表與特徵是軍事的；城市、空域要各自的 |
| 同 process 的學習者碰得到 ground.engine | 真正外部的學習者要經 API（Phase 29） |
| baseline policy 的回報 | 由前後快照重算，不含每 tick 的佔領項 |
