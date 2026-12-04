# Phase 24 — Real-World Input v2.4

issue：[#40](https://github.com/XRainimatorX/SKYVAULT/issues/40)
決定：[ADR 026](../decisions/026_real_world_input.md)
runtime：2.4.0

---

## 1. 這個階段做什麼

這是使用者 2026-12-04 定的順序的第 1 步（`docs/plan/next_phases.md`）。對照創始文件，Formal Spec §19 / §20 還缺三件事，本 Phase 補上：

- 真實空間（GIS）
- 真的外部工程仿真（FMI / FMU）
- 真實歷史資料，並用它量出模型錯了多少

## 2. 這次執行發生了什麼

### 步驟 Y：五份歷史資料

`data/historical/` 有五份資料：CDB90、UCDP GED、OpenFEMA、NOAA Storm Events、OE-417，共 9,048 筆抽取後的紀錄。

- 每份都附授權、取得日期、sha256，以及 §11.3 provenance（historical_record）。
- www.eia.gov 拒絕自動化請求，所以 OE-417 取自 Zenodo 的重新發布。這件事寫在該資料的 reliability_notes 裡。

### 步驟 X：真的 FMU

`EquipmentPower.fmu` 是 FMI 2.0、用 pythonfmu 寫的電池與熱容模型，由 FMPy 執行。用途有兩個：

- virtual test 需要外部仿真時由它回答，只回答 energy 和 heat，其餘交回。
- co-simulation 隨世界每 tick 推進，結果以 event 寫回。

| 裝備 | physics-lite（穩態） | FMU（暫態） |
|---|---|---|
| PAX | energy 與 heat 都不夠 | 2.12 h 過熱，比 2.25 h 電池耗盡更早；先到的限制是熱 |
| EXO（電池剩 5%） | 太接近邊線，交給外部仿真 | 90% 可用時只撐 3.78 h，不到宣告的 4 h |
| MSX | stability、joint_load 太接近 | 只回答 energy（1.37 h，不到 2 h）；stability、joint_load 交回 |

### 步驟 W：真實空間

**`military_gettysburg_001`**

- 範圍：CDB90 Gettysburg 座標周圍 1.8 × 1.2 km，100 m 一格。
- 資料：OSM 2026-07-24 的 26 棟建築、17 片樹林、21 條車行道路；USGS 高程 138–185 m。
- 東南角的高地成為 hill。三個 seed 都打到時限，RED 沒有拿下高地。

**`geo_new_orleans_001`**

- OSM 的 16 個 suburb、35 個變電站（11 個服務某區）、11 家醫院、1,962 條主要道路，構成 28 條區間道路。
- Ida 風暴潮（NOAA，New Orleans East，72 小時）讓 New Orleans East 停電 72 小時，結果 order_not_restored。

### 步驟 Z：量化驗證

驗證標準在任何結果之前 commit（76831b1）。

**軍事：CDB90，測試 217 場**

| | outcome_skill | exchange_skill | exchange_trend（歷史 +0.142） | 判定 |
|---|---|---|---|---|
| 標準 | ≥ 0 | ≥ 0 | 同號且差 ≤ 0.3 | |
| 原值 | −0.700 | −0.321 | −0.858 | 未過 |
| 訓練集最佳的校準 | −0.660 | −0.269 | −0.854 | 未過，不採用 |

攻方勝率：模型 0.50，歷史 0.58。整體接近，但模型的勝負幾乎只看兵力比：兵力比 ≤ 0.8 時 0%，> 3 時 100%；歷史是 51% 到 69%。

**城市：OE-417，測試 2018–2023 年 366 件**

| | 模型中位數 | 標準 | 判定 |
|---|---|---|---|
| 原值 | 72 h | 9.1–52 h，且 ≤ 2 × 24.4 h | 未過 |
| 訓練集最佳（failure_ticks 1） | 54 h | 同上 | 未過，不採用 |

兩個 case 都是 **not_validated**。軍事 pack 和城市規則都不改；城市登記檔的 `repair.failure_ticks` 記下這個 verdict。

### 驗收

`skyvault acceptance` 是 ACCEPTED：

| 群組 | 結果 |
|---|---|
| Formal Spec §0 | 9 / 9 |
| 契約 | 19 / 19 |
| §21 | 10 / 10 |
| Definition | 12 / 12 |
| **real_world（新）** | **4 / 4** |
| 回歸 | 15 / 14 / 6 / 5 |

historical_validation 通過，代表的是 verdict 誠實、report 是現在的結果，不代表模型通過驗證。

## 3. 範圍內做完的事

```text
步驟 Y  history/（extract、registry）；data/historical/ 五份；fetch / extract 腳本；原始片段的抽取測試
步驟 X  cosim/（FmuModel、session）；data/fmu/EquipmentPower.fmu；virtualtest/fmu.py；cosim_step handler；virtual-test --cosim
步驟 W  geo/（osm、elevation、grid、network、site）；geo_reference；Gettysburg 與 New Orleans 兩個世界；fetch_gis / build_geo
步驟 Z  criteria.json（先 commit）；validation/；calibrate_military、run_validation；report.json；skyvault validate；acceptance real_world
收尾    ADR 026、本報告、回顧、README / architecture / handoff、runtime 2.4.0
```

順序與 issue 寫的不同：OSM 開設時拿不到，所以 W 最後做。

## 4. 這一輪發現的問題

1. **模型與歷史的差距在結構，不在係數。** 24 組校準候選沒有一組讓軍事模型在訓練集上轉正。分隊尺度的模型套用在師級戰役時，缺少正面寬度、撤退決定、投入程度這幾個機制，這些要在路線圖裡排成模型工作。
2. **外部仿真只能回答它模擬的東西。** 第一版的 adapter 對 MSX 回報 answered，但 MSX 被問的是 stability 和 joint_load，FMU 根本沒模擬。改成逐題標示 answered / unanswered。
3. **測試模組名稱撞名，CI 紅了。** `tests/validation/test_metrics.py` 和 `tests/evaluation/test_metrics.py` 同名，整套收集會停下。Z 推送前只跑了子集，沒看到。
4. **上游相依壞了。** 乾淨安裝會裝到 opentelemetry-api 1.46，fastapi 的 telemetry 用舊簽名呼叫它，服務每個請求都回 500。本機的 venv 是兩週前的版本，所以沒看到；CI 的 UI job 抓到了。現在限制在 < 1.46。
5. **網路：** OSM 主站與 Geofabrik 在 egress 的 TLS 握手被重置。鏡像時好時壞，Overpass 查詢平均要重試 3–10 次。

## 5. 驗收怎麼確認

- criteria.json 的 commit（76831b1）早於任何驗證結果，report 記下 criteria 版本。
- 抽取測試：原始片段 → 純函式 → 必須等於 commit 的紀錄。反向驗證抓到兩個存活的變異（地形取第一列、best / low 互換），補了能區分的測試資料。
- FMU：能量 = 功率 × 時間；熱的穩態 = 25 + 熱 / 散熱 × 55；同輸入同輸出；FMU 內的原始碼等於 commit 的原始碼。co-simulation：每 tick 一步、負載跟著上一個動作（補測試殺掉一個存活變異）、電池耗盡後不再行動、`rebuild_world` 成立、可重現。
- GIS：多數地物、橋、坡度、重疊的優先順序（補測試殺掉一個存活變異）、Terrarium 解碼、Everest 8,727 m。兩個真實世界由 commit 的資料重建，與 commit 的 spec 和檔案一致。
- real_world 驗收的反例：verdict 和測試結果矛盾、採用了失敗的校準、過期的 report、不同的 criteria 版本、登記檔宣稱不同的 verdict，各自都會讓檢查失敗。
- 既有的所有 output_hash 不變。系統基線仍是 1f0a2ea2641a，參考 trace 不變。

## 6. 已知限制

| 項目 | 影響 |
|---|---|
| 軍事與城市模型都 not validated | 結論不能說「與歷史一致」；量出來的差距見第 2 節 |
| CDB90 與模型尺度不同 | 只比勝負、交換比和趨勢；兵力縮放成 16 個單位是假設 |
| New Orleans 的人口、治安、電廠、兵力是假設 | 只有空間、變電站、醫院、道路與洪水來自資料 |
| 變電站服務哪一區是猜的 | 取最近的；真正的饋線拓撲不公開 |
| FMU 只模擬電池與熱 | 穩定、關節負載仍沒有外部仿真 |
| 世界服務重啟後的 co-simulation | FMU 狀態不在 checkpoint 裡；恢復的 persistent world 不能接著推進 FMU |
| OE-417 取自重新發布 | 沒有逐筆和 EIA 原檔比對 |
| Overpass 鏡像不穩 | 重抓 OSM 可能要多次重試 |
