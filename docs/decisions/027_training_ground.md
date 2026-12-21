# 027 — Training Ground：SKYVAULT 作為資料產生器（TAC ANGEL 訓練場）

狀態：已採納
日期：2026-12-04
階段：Phase 25 — Data Generator v2.5（issue #41；next_phases.md 步驟 3；路線圖 v3 第 1 項）

## 背景

原文的要求：

- Definition Ⅳ：TAC ANGEL 需要 SKYVAULT 提供可重跑的戰術訓練場、壓力測試、行動後果，以及 state-action-outcome 資料。
- Formal Spec §20E：用 Reinforcement Learning 長期訓練 TAC ANGEL，支援 Multi-Agent。
- Formal Spec §20B：Monte Carlo。

Phase 18 只能把跑完的 run 匯出成 transition，外部學習者沒有辦法自己 reset / step 一個世界。

開設時的測量（issue #41）：

- military_squad_001 每 tick 約 7 ms，一個 episode 約 128 ms。
- Gymnasium 1.4 可以安裝。
- 引擎已經能逐 tick 推進（`begin / step / finish`）。

## 決定

### 1. 學習者坐在引擎裡的一個 participant 席位上

`TrainingGround` 為受控陣營加一個 participant，席位是 `LearnerSeat`，一個 observing policy（TAC_ANGEL observer）：

- 引擎在每個受控單位決策的那一刻，算出它的 observation（Phase 5 的 fog of war）交給席位。
- 席位用訓練場這個 tick 設定的行動編號，解成一個 order 交回。
- 引擎照外部系統的 order 驗證並執行（Phase 6）。被拒絕的移動記成 ACTION_REJECTED，不會讓程式崩潰。

學習者拿到的只有：

- 特徵向量
- 原始 observation
- action mask
- 共享的 reward
- 結束旗標

這些都是純資料（測試用 `json.dumps` 檢查）。同一個 process 裡的程式仍然能碰到 `ground.engine`；真正外部的學習者經 API 接入，屬於路線圖 Phase 29。

**觀測的時間點**：

- 交給學習者的向量在每個 tick 開始時計算。
- 引擎在決策時算的那份放在下一步 info 的 `decided_on`，transition 的紀錄以它為準。
- 同一 tick 較晚決策的單位，引擎看到的是較早單位已經行動後的世界。這和學習者拿到的向量可能不同，是已知的差異。

### 2. 介面形狀

**多智能體**：PettingZoo parallel 的形狀，每個受控單位是一個 agent：

- `reset(seed) → obs, infos`
- `step({unit: index}) → obs, rewards, terminations, truncations, infos`

**單智能體**：`SideEnv` 把一方包成 Gymnasium 環境：

- 行動是 MultiDiscrete，每個單位一個行動表的編號。
- 觀測是各單位特徵堆疊成的 Box。
- 通過 Gymnasium 的 env checker。
- Gymnasium 成為執行相依；不引入 PettingZoo。

**行動表**（13 個）：

- 等待
- 八方向移動一格
- 攻擊最近的可見敵人、攻擊最弱的可見敵人
- 朝目標前進
- 補給

mask 只是提示，引擎從不依賴它。

**特徵**（20 個）：

- 自身：hp、彈藥、士氣、壓制、位置
- 最近的可見敵人：相對位置、距離、是否在射程內、受損程度
- 可見與記得的敵人數、存活的友軍數
- 目標的相對位置、是否站在目標上
- 時間

全部取自 observation。

### 3. 獎勵：有版本的規格，整方共享

`team_attrition_objective@1.0` 的各項：

| 項目 | 權重 |
|---|---|
| 敵方損失的 hp | 0.02 |
| 己方損失的 hp | −0.02 |
| 擊毀一個敵方單位 | 0.5 |
| 失去一個己方單位 | −0.5 |
| 每 tick 每個佔領目標的單位 | 0.05 |
| 每個被拒絕的 order | −0.02 |
| 每接近目標一格（平均） | 0.1 |
| 任務達成 | 3.0 |

**第一版沒有接近目標這一項，CEM 學到的是「什麼都不做」。** 待在射程外，回報是 0，比隨機策略好；這正是 Phase 7 標為刷分的「靠不行動拿高分」。所以加上 potential-based shaping（Ng et al. 1999）：它不改變哪個策略最好，只讓學習者更快發現移動有用。

每份 dataset 的 manifest 都寫下獎勵規格的全文。

### 4. 世界隨機化：generator spec

`data/trainingground/squad_skirmish.json` 可以變的有：

- 地圖：四張 commit 的軍事地圖，包括 Gettysburg 的真實地形，以及兩種程序產生的地圖
- 雙方的單位數與兵種權重
- 對手的 doctrine：學習者那一方的 doctrine 只影響 baseline policy，對學習者沒有意義，所以固定
- seed

`generate(spec, seed)` 從 `Random(generator:version:seed)` 抽出每個值：

- 目標是遠端四分之一中央最近的可通行格。
- 學習者一方從西側出發，對手守在目標附近。
- 抽到的每個值都寫進 episode 的 draw，manifest 統計每個維度的分布。

### 5. 大量產生：produce

- 平行 worker 跑完整的 episode。每個決策一筆 transition：特徵、mask、行動、獎勵、下一個特徵、結束旗標。
- 每個 episode 套用 Phase 18 的刷分標籤與分流：
  - 有違規的進 rejected，永不進 clean。
  - 測試證明：只會等待的策略，每一個 episode 都被標 inaction_gaming 並進 rejected。
- 輸出：
  - Parquet 分片（clean / risky / rejected）
  - episodes.parquet
  - manifest.json：generator、獎勵規格、策略、筆數、分布、標籤、§11.3 provenance，以及**模型的歷史驗證狀態**（目前 military_cdb90: not_validated，寫在 provenance 的 reliability_notes）
- `skyvault training-ground` 寫出一份 dataset。

### 6. 基準學習者：cross-entropy method

- 線性策略：每個行動的分數 = 權重 · 特徵 + 偏差；只在 mask 允許的行動中取最高分。
- 不需要深度學習框架，用一個 seed 就能重現。

| 項目 | 設定 |
|---|---|
| 訓練 | military_junction_001（RED），seed 1–4，10 代，每代 16 個 |
| 判定 | seed 100–149 |
| 標準（先寫在 issue #41） | 學到的策略平均回報 − 隨機策略平均回報 > 2 ×（兩者標準誤之和） |

| 策略 | 測試平均回報 | 標準誤 |
|---|---|---|
| 學到的 | 0.100 | 0.000 |
| 隨機 | −0.786 | 0.103 |
| 只等待 | 0.000 | 0.000 |
| 軍事 pack 的 baseline policy | −1.591 | 0.111 |

差距 0.886，大於門檻 0.206，**通過**。

**學到的不多。** 回報只比「只等待」多 0.1：先往目標移動一點，然後停在射程外。這是在這個獎勵與這個世界下，一個線性策略找得到的局部最優。它證明訓練場學得動，不證明學到了好的戰術。

baseline policy 的分數低，是因為它會衝過橋接敵，損失抵掉了進展。baseline 的 `objective_held` 由前後兩個快照重算時為 0，所以只能作為比較，不是判定。

### 7. 驗收：data_generator 群組

`training_ground`（Definition Ⅳ / §20E）檢查：

- Gymnasium env checker 通過
- 一個 episode 逐位元重跑
- 只等待的策略全部進 rejected
- manifest 帶著模型的驗證狀態
- commit 的學習紀錄通過標準，學到的策略在五個測試 seed 上重跑

## 後果

- 新套件 `trainingground/`，在 `tests/layers.py` 排 rank 2，因為它要跑引擎與軍事 pack。
- 新相依：gymnasium。
- 既有的 scenario、output_hash 都不變。
- 驗收多一個群組，共 55 條。
- runtime 2.5.0。
- 不在範圍：
  - 深度 RL 框架
  - 城市與空域的訓練場（介面是通用的，行動表與特徵是軍事的）
  - 經 API 的外部學習者（Phase 29）
  - 讓訓練出來的策略好：要等軍事模型補上機制（Phase 27），訓練資料的可信度才會提高
