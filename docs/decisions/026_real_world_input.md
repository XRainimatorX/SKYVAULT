# 026 — Real-World Input：真實空間、外部工程仿真、歷史資料與量化驗證

狀態：已採納
日期：2026-12-04
階段：Phase 24 — Real-World Input v2.4（issue #40；`docs/plan/next_phases.md` 步驟 1）

## 背景

2026-12-04 對照兩份創始文件，發現 Formal Spec §19 / §20 有三項要求還沒做（next_phases.md 第 2 節）：

| 原文要求 | 章節 | Phase 23 結束時 |
|---|---|---|
| GIS data model、network graph | §20C | 空間是手寫的格子與道路圖 |
| 外部工程仿真接入：FMI / FMU、co-simulation | §20D、§0、Definition Ⅰ | `virtualtest/external.py` 只有介面，替身回傳 not_run |
| 歷史記錄作為資料來源、用歷史事件驗證模型 | §3.2、§11.3 | 幾乎沒有真實歷史資料 |

開設時的測量（issue #40 第 1 節）：

- CDB90、UCDP、OpenFEMA、NOAA、AWS Terrain Tiles 可以取得。
- www.eia.gov 對自動化請求回 403。我們不繞過，改用 Zenodo 15507759 重新發布的 OE-417 年度摘要。
- OpenStreetMap 的 overpass-api.de 與 download.geofabrik.de 在 egress 的 TLS 握手被重置。使用者同意加入兩個 Overpass 鏡像，overpass.kumi.systems 稍後恢復。
- 第一次用 CDB90 對照，軍事模型的攻方幾乎不會贏，損失交換比的趨勢與歷史相反。
- 城市模型的停電時長約為歷史的兩倍。

## 決定

### 1. 歷史資料：五份資料集，每份帶 §11.3 溯源（步驟 Y）

- 位置：`data/historical/<dataset>/`。
- 每份資料三個檔：
  - `records.csv`：抽取後的紀錄
  - `dataset.json`：授權、來源網址、取得日期、版本、紀錄數、欄位、sha256、怎麼抽取
  - `provenance.json`：§11.3 data_provenance，source_type 為 `historical_record`，附 reliability_notes 與 missing_data
- 原始檔不進 repo：
  - `scripts/data/fetch_historical.py` 下載到 `data/raw/`（忽略）。
  - `scripts/data/extract_historical.py` 用 `history.extract` 的純函式抽取。
- 測試用 `tests/fixtures/historical/` 的原始片段跑同一個抽取，必須得到 commit 的紀錄。
- `history.load` 拒絕和自己 dataset.json 不符的資料夾，包括 sha256、欄位、筆數與溯源。

| 資料集 | 內容 | 筆數 | 授權 | 可信度 |
|---|---|---|---|---|
| cdb90 | 1600–1973 年戰役：兵力、損失、勝負、姿態、地形 | 660 | CC0 | 0.6 |
| ucdp_ged | 每國每年每種暴力的事件數與死亡估計（GED 26.1） | 3,999 | CC BY 4.0 | 0.8 |
| fema_declarations | 2011 年起的天氣災害宣告（每個宣告一筆） | 950 | 公有領域 | 0.9 |
| noaa_storm_events | 2021 年路易斯安那州的洪水與風災 | 225 | 公有領域 | 0.8 |
| oe417 | 2011–2023 年電力中斷事件與時長 | 3,214 | 公有領域（經 Zenodo，CC BY 4.0） | 0.7 |

UCDP 在模型裡沒有對應的量，本 Phase 只引入資料，給步驟 3、4 當輸入來源。

### 2. 外部工程仿真：真的 FMU（步驟 X）

- `data/fmu/EquipmentPower.fmu` 是 FMI 2.0 co-simulation，模擬電池與熱容。
  - 用 pythonfmu 寫，原始碼在 `data/fmu/src/`，`scripts/dev/build_fmus.py` 重建。
  - 用 FMPy 執行。FMPy 成為執行相依；pythonfmu 只是開發相依，因為 FMU 內已帶執行時。
  - Python 3.10 與 3.11 都試過。
- `cosim.FmuModel`：設參數、推進、讀輸出。
- `virtualtest.fmu.FmuSimulator` 實作原本的 `ExternalSimulator` protocol，是 virtual test 預設的 adapter。
  - 它只回答自己模擬得到的問題（energy、heat），其餘原樣交回（unanswered）。
  - 所以狀態有四種：answered、partially_answered、not_applicable、not_run。
- 例子：PAX 依 physics-lite 的穩態判斷是過熱。FMU 積分暫態後得出：2.12 小時過熱，比 2.25 小時電池耗盡更早。
- co-simulation：
  - 單位的 `capabilities.cosim` 綁定一個 FMU。
  - 軍事 pack 的 upkeep 每 tick 發一個 `cosim_step`，FMU 依單位上一個動作的負載推進一個 tick。
  - 輸出以 ENTITY_STATE_CHANGED 寫回世界；`power_spent` 或 `overheated` 讓單位不能再行動。
  - FMU 的狀態在世界之外（每個 world 一個 session），結果只經 event 進入世界。所以 `rebuild_world` 不需要 FMU，不變量照舊。
- `skyvault virtual-test --cosim` 在戰術 run 裡用 FMU 取代固定的 endurance_ticks。
- §0 的 `external_engineering` 驗收改為：需要時交給真的 FMU 回答。

### 3. 真實空間：GIS → space_model（步驟 W）

- `space_model.geo_reference` 是選填欄位，包含：
  - WGS 84 範圍
  - 格子的 cell_size_m 與 origin north_west，或網路每個節點的座標
  - 來源與授權
- 沒有 geo_reference 的世界逐位元不變。
- `skyvault.geo` 全是純函式：
  - Overpass JSON → 點、線、面。
  - Terrarium 高程：自己寫的 PNG 解碼，Everest 驗證為 8,727 m。
  - 格子：每格取多數地物，順序是水 > 建築 > 樹林；只有車行道路算道路；道路跨河是橋；坡度 ≥ 8% 成為 hill，≥ 35% 成為 rock。
  - 網路：每個道路頂點屬於最近的區，跨區的道路邊連起兩區。
- `military_gettysburg_001`：
  - 範圍是 CDB90 Gettysburg（isqno 199）座標周圍 1.8 × 1.2 km，100 m 一格。
  - 地形取自 OSM 的建築、道路、樹林與 USGS 高程（AWS Terrain Tiles）。
  - 東南角的高地是 Little Round Top 一帶，成為 hill。
- `geo_new_orleans_001`：
  - OSM 的 16 個 suburb 是區；35 個變電站中最近的服務各區。
  - 醫院提高所在區的 medical；主要道路決定區之間的連結。
  - 洪水是 NOAA 記錄的 Ida 風暴潮：New Orleans East 淹水 72 小時。
  - OSM 沒有的值（人口、治安、電廠、兵力）列為 assumed。
  - 這個城市放在 `data/domains/city/geo/`，不在參考城市裡，所以 Phase 23 的敏感度分析不受影響。
- 原始 OSM 與圖磚不進 repo。`data/geo/<site>/` 存抽取後的地物與每格中心的高程；測試由這些檔重建 map 與 spec，必須和 commit 的一致。

### 4. 量化驗證：先登記標準，再跑（步驟 Z）

`data/validation/criteria.json` 在任何驗證結果之前 commit（76831b1）。內容：

- 每個 case 的資料、訓練 / 測試分割
- 把紀錄變成 run 的方法（harness），寫成資料
- 指標、天真基準、標準
- 校準可以動的參數

`validation/` 執行，`scripts/dev/run_validation.py` 寫出 `data/validation/report.json`，`skyvault validate` 印出。

| case | 分割 | 指標（基準） | 標準 |
|---|---|---|---|
| military_cdb90 | isqno % 3 == 0 為測試（217 場），其餘訓練（435 場） | outcome_skill：Brier skill score（永遠猜訓練集的攻方勝率） | ≥ 0 |
| | | exchange_skill：損失交換比的對數誤差（1:1） | ≥ 0 |
| | | exchange_trend：兵力比與交換比的 Spearman 相關 | 同號且差 ≤ 0.3 |
| city_outage_duration | 2011–2017 訓練（357 件），2018–2023 測試（366 件） | 區停電時長的中位數（測試事件的四分位距） | 落在四分位距內 |
| | | median_ratio：與測試事件中位數的倍數 | ≤ 2 倍 |

校準規則：

- 只在訓練集上搜尋。
- 只有測試集全部通過才採用；否則保持原值，並標為 not validated。
- 使用者在開設時確認這條規則：不放寬標準。

### 5. 結果：兩個模型都 not validated

**軍事（測試集）**

| | outcome_skill | exchange_skill | exchange_trend（歷史 +0.14） |
|---|---|---|---|
| 原值 | −0.700 | −0.321 | −0.858 |
| 訓練集最佳的校準（retreat 65、accuracy × 0.6） | −0.660 | −0.269 | −0.854 |

網格搜尋 24 組，沒有一組讓訓練集的任何指標轉正。原因在結構，不在係數：

| 兵力比 | 歷史攻方勝率 | 模型攻方勝率 | 歷史交換比 | 模型交換比 |
|---|---|---|---|---|
| ≤ 0.8 | 0.51 | 0.00 | 0.55 | 2.71 |
| 0.8–1.25 | 0.60 | 0.09 | 0.82 | 1.78 |
| 1.25–2 | 0.59 | 0.69 | 0.97 | 1.28 |
| 2–3 | 0.64 | 0.96 | 1.22 | 0.83 |
| > 3 | 0.69 | 1.00 | 1.15 | 0.74 |

- 模型近乎兵力比的階梯函數，相當於分隊尺度的 Lanchester 平方律。
- 歷史上兵力比只微幅影響勝負，而且兵力越多的攻方相對損失越大。
- 歷史有、模型沒有的機制：
  - 正面寬度限制（多出來的兵力上不了線）
  - 撤退的決定（戰役多半在殲滅前就結束）
  - 投入程度的不確定
- 這些要在路線圖裡排成模型工作，不能靠調參數。

**城市（測試集）**

| | 模型中位數 | 歷史中位數 | 歷史四分位距 |
|---|---|---|---|
| 原值（failure_ticks 4） | 72 h | 24.4 h | 9.1–52 h |
| 訓練集最佳（failure_ticks 1） | 54 h | 24.4 h | 9.1–52 h |

修復時間降到 6 小時，中位數仍有 54 小時。剩下的時間來自兩處：

- 單一修復班的排隊
- 參考城市自己的洪水長度

`repair.failure_ticks` 保持 4。登記檔記下 `historical_validation: not_validated`；Phase 23 的 1 anchored、5 derived、23 assumed 不變。

### 6. 驗收：real_world 群組

`skyvault acceptance` 新增 real_world 群組（4 條），在開發計劃的回歸之前與創始文件一起報告：

| id | 章節 | 證明什麼 |
|---|---|---|
| gis_space | §20C | 兩個真實世界由 commit 的 GIS 資料重建、帶 geo_reference、可以運行 |
| historical_records | §3.2 / §11.3 | 五份資料完好，每份引用為 historical_record |
| external_cosimulation | §20D | FMU 每 tick 推進、電池耗盡讓單位停下、由 event 重建、可重現 |
| historical_validation | §11.3 | 見下 |

historical_validation 檢查：

- report 用的是目前的 criteria 版本。
- 每個 verdict 跟著它的測試結果。
- 採用的校準確實通過了測試。
- report 與現在程式算出的一致：城市測試集與五場戰役當場重跑。
- 沒有登記檔宣稱和 report 不同的 verdict。

**它通過，是因為結果誠實，不是因為模型對。** 兩個 not validated 是它的證據。

## 後果

- 所有既有的 scenario、output_hash、參考 trace 都不變。新的能力都是 opt-in：geo_reference、cosim 綁定、新的世界。
- 改變：
  - virtual test 的 `require_external_simulation.adapter`，需要外部仿真時由 FMU 回答。
  - 驗收從 50 條變 54 條。
- 新相依：fmpy（執行）、pythonfmu（開發）。
- 不在範圍：
  - 時序 / 圖 / 物件資料庫、message bus（交給路線圖）
  - 用 UCDP 驗證模型（沒有對應的量）
  - 讓軍事模型通過 CDB90（要新的機制，見第 5 節）
