# Phase 26 — World Generation v2.6（世界生成，AI-operated）

issue：[#42](https://github.com/XRainimatorX/SKYVAULT/issues/42)
決定：[ADR 028](../decisions/028_world_generation.md)
規則：[帝國 AI 來源規則](../plan/imperial_ai_rules.md)（使用者原文，凍結）
runtime：2.6.0

---

## 1. 這個階段做什麼

這是使用者定的順序的第 4 步，路線圖 v3 的第 2 項。

- Definition 說 SKYVAULT 是 AI-operated world engine。
- Spec §20E 要 LLM-assisted Scenario Builder、RAG、entity extraction、confidence scoring。
- §19 要把情報轉成 scenario。

開工前停下來問了使用者，答案寫在 ADR 028：

| 問題 | 使用者的決定 |
|---|---|
| 輸入 | 四種全部 |
| LLM | 照帝國 AI 來源規則 |
| 核准 | 「2+3」：預設全自動並標明是生成的；高風險交回 NEXUS / 陛下 |
| 信心不足 | 產生多個分支 |
| 範圍 | 既有三個 domain |
| RL 替代來源 | 只寫進路線圖 |

本 Phase 讓 SKYVAULT 用自己持有的模型，把任務、情報、真實資料與戰略分支變成世界：

- 可驗證
- 每個值說得出來源
- 標明是生成的
- 不確定的地方各做一個版本
- 該由人決定的交回人

## 2. 這次執行發生了什麼

### 世界怎麼生成

```text
請求（NEXUS 任務 / EIDEN-01 情報 / GIS、CDB90 / STARTX 分支）
  → edition 把關 → BM25 檢索
  → 模型抽草稿（兩次 JSON schema 約束的提問）＋ 規則抽取器交叉檢查
  → 每個值：quote、§11.3 來源、SKYVAULT 算的信心
  → 鋪到 commit 的地點範本 → domain 的 builder → World Contract + §3.3 scenario → compile_scenario
  → 不確定的值各一個分支，每個跑 5 個 seed，比 pass rate
  → auto（進 generated library）或 review（交 NEXUS / SOVEREIGN，package 不選擇）
  → record（可微調的 JSONL）
```

### 三個 open-weights 模型

| model_id | 家族 | 組織 | 國家 | 授權 | 權重 |
|---|---|---|---|---|---|
| qwen2.5-1.5b-instruct-q4km | Qwen2.5 | 阿里巴巴 | CN | Apache-2.0 | 1.1 GB |
| llama3.2-3b-instruct-q4km | Llama 3.2 | Meta | US | Llama 3.2 Community License | 2.0 GB |
| mistral-7b-instruct-v0.3-q4km | Mistral | Mistral AI | FR | Apache-2.0 | 4.4 GB |

- 三個都是 GGUF Q4_K_M，由 llama.cpp 在這台 4 核心、沒有 GPU 的容器上執行。
- 權重從 Hugging Face 下載（主機經使用者核准加入環境的允許清單），驗過 sha256，放在 `~/.cache/skyvault/models`，不進 repo。
- 核心沒有任何封閉 API；守護測試會擋。

### 基準（criteria 1.0 先 commit 於 a4806ad，判定照 1.1）

12 個請求、82 個標準答案，涵蓋四種輸入、三個 domain、中英文。

| backend | 欄位正確率（≥ 0.80） | 引用正確率（≥ 0.90） | quote 說出值 | validity（= 1.0） | 判定 | 模型時間 |
|---|---|---|---|---|---|---|
| Qwen2.5-1.5B | 0.41（34/82） | 0.68 | 0.38 | 1.0 | **不合格** | 547 秒（每請求 46 秒） |
| Llama 3.2-3B | 0.46（38/82） | **0.94** | 0.86 | 1.0 | **不合格** | 537 秒（45 秒） |
| Mistral-7B | **0.66**（54/82） | 0.07 | 0.07 | 1.0 | **不合格** | 1,558 秒（130 秒） |
| 規則抽取器 | 1.00（82/82） | 1.00 | 0.87 | 1.0 | （不判定） | 0 |

**換模型（swap）通過**：三個家族、三個組織、三個國家（CN、US、FR），走同一個介面跑完整個基準，validity 都是 1.0。

**沒有任何模型合格**，所以依登記的規則：

- 模型抽出的值，信心上限 0.5。
- 三個模型生成的 36 個世界**全部送審**。

用規則抽取器時：8 個自動通過，4 個送審（都含情報或 STARTX）。

### 模型錯在哪裡

| 模型 | 地點選對 | 主要錯誤 |
|---|---|---|
| Qwen | 3/12 | 幾乎全部判成軍事；選了錯的地點後，那個 domain 的欄位就全錯 |
| Llama | 5/12 | 城市與空域的請求都判成軍事、選 junction（清單的第一個地點） |
| Mistral | 8/12 | 欄位讀得最準；但 quote 幾乎都是自己改寫的句子（"The hazard is a flood."），不在原文裡；還把每個選項都列為 alternatives |

三個模型都有同一個傾向：拿不準的時候選清單上的第一個地點。

**送審的機制擋住了這些錯誤**：

- 選錯地點時，規則抽取器的地點變成另一個分支。
- 低信心觸發 review。
- 世界本身仍經過契約驗證與試跑。

### 一個流程的 bug（基準找到的）

Mistral 第一次跑的 validity 是 0.75：bm_city_01、02、04 生成失敗。

- 原因：Mistral 把 hazard 的每個選項都列為可能。只改 hazard 的分支，把變電站故障打到一個區上，city builder 正確地拒絕了。但 `generate` 讓這一個分支的失敗拖垮整個生成。
- 這是流程的 bug，不是模型的錯。
- 修正：被 builder 拒絕的分支列進 `branches_not_run`，寫明原因；base 世界仍必須建得起來。
- 修正後**用同一批錄音**重新產生報告：沒有重跑模型，也沒有改 prompt。抽取的指標不變，validity 變成 1.0。
- `report.json` 的 notes 記下了這件事。

### 四種輸入，各一個真實的請求

| 輸入 | 請求 | 結果 |
|---|---|---|
| NEXUS 任務 | bm_mil_01（中英文各數個） | source_type manual_input；規則抽取：自動通過，紅方 12 人 |
| EIDEN-01 情報 | bm_mil_04（D4）、bm_air_03（C3） | source_type EIDEN_01；信心 = 可靠度 × 可信度；送審（sensitive_input） |
| 真實資料 | bm_mil_03（Gettysburg + CDB90 199） | 地點來自 GIS（external_data），兵力比來自 CDB90（historical_record），7 對 8 |
| STARTX 分支 | bm_mil_04（守方增援到 10 人，p 0.3）、bm_air_03（中空，p 0.35） | source_type STARTX；各成一個分支 |

bm_mil_04 的分支（規則抽取器，5 個 seed）：

| 分支 | 變動 | 原因 | pass rate |
|---|---|---|---|
| b0 | 守方 4 人 | base | 0.8 |
| b1 | 守方 7 人 | 情報給的範圍 | 0.0 |
| b2 | 守方 5 人 | 低信心，改用範本值 | 0.0 |
| b3 | 守方 10 人 | STARTX 假設 | 0.0 |

divergence 0.8 → 送審。package 只列事實與比較，不指名分支。

### 可再訓練的資料

- 每次生成都存成一份 record：請求、檢索、每個問題與原始回答、草稿、判定。
- `skyvault worldgen correct` 記下人的修正（誰、從什麼改成什麼）。
- `skyvault worldgen export` 輸出 chat 格式的 JSONL（llama.cpp、TRL、LoRA 工具都能讀）。
- 沒人決定過的 record 預設不匯出。

### 驗收

`skyvault acceptance`：ACCEPTED。

- 創始文件：9/9、19/19、10/10、12/12
- real_world：4/4
- data_generator：1/1
- **world_generation（新）：2/2**
- 回歸：15/14/6/5

## 3. 範圍內做完的事

```text
開設     帝國 AI 來源規則逐字凍結；地點目錄、12 個請求 / 82 個標準答案、criteria 1.0 先 commit（a4806ad）
步驟 AF  模型層：TextModel、LlamaCppModel、ReplayModel、RecordingModel；models.json 三個家族；鐵律；守護測試；
         fetch_models.py；llm extra；Docker EXTRAS；CI 的 worldgen-portable（Windows、macOS）
步驟 AG  GenerationRequest（四種輸入）、edition 把關、BM25（地點、spec、四千多筆歷史紀錄）
步驟 AH  草稿欄位、RuleExtractor（中英文）、LLMExtractor（JSON schema）、信心公式（criteria 1.1）
步驟 AI  compose（三個 domain）、build、publish、compile_scenario；標明是生成的
步驟 AJ  分支（alternatives、低信心、STARTX、地點不一致）、run、compare、四個 review trigger、generation_review
步驟 AK  record、correct、export_jsonl；基準與報告、錄音；skyvault worldgen；驗收 world_generation
收尾     ADR 028、本報告、回顧、README / architecture / handoff、路線圖 v3 第 5 節、runtime 2.6.0
```

## 4. 這一輪發現的問題

1. **小模型分不清 domain。** 三個模型都會在拿不準時選清單上的第一個地點；問題出在 prompt 設計（選項順序、一次問 domain 與 site），但基準已經開跑，本 Phase 不改，留給下一版 criteria。
2. **整句引用不等於有來源。** 試跑時 Qwen 引用整句卻填了句子裡沒有的值，所以在基準跑之前加了 criteria 1.1。
3. **Mistral 會改寫引用。** 欄位正確率最高，引用正確率卻只有 0.07。只看正確率會選它，但它說不出值從哪裡來，SKYVAULT 不能信它。
4. **一個分支不該拖垮整個生成**（見上文的 bug）。
5. **規則抽取器的 82/82 是樂觀的。** 它是看著基準的文字寫的。

## 5. 驗收怎麼確認

- `tests/worldgen/` 有 88 個測試，涵蓋：
  - 守護：四種 import、主機、相依；反向驗證
  - 鐵律
  - 重播：同一個 prompt 逐位元回放；長時間的執行可以接著跑
  - 信心：每一項手算
  - 輸入：中英文、edition
  - BM25：手算一例
  - 組成：每個地點都能建、空草稿等於範本
  - 分支、四個 trigger、package 不選擇
  - commercial 的替換與拒絕
  - 同一個請求兩次結果相同
  - 微調紀錄、CLI
- 驗收的 `sovereign_models` 用錄音重跑三個模型的基準，和 commit 的報告逐項比對。
- CI 的 `worldgen-portable` 在 Windows 與 macOS 跑 `tests/worldgen`。

## 6. 已知限制

| 項目 | 影響 |
|---|---|
| 三個模型都不合格 | 模型生成的世界一律送審；要自動化，需要更大的模型（需要 GPU）、更好的 prompt，或用帝國資料微調 |
| 沒有真正的微調 | 容器沒有 GPU；本 Phase 只產出資料與格式 |
| 草稿欄位少 | 每個 domain 5–6 個值；地圖、兵種組成、城市的區都來自範本 |
| 規則抽取器的基準偏差 | 82/82 不代表它能處理沒看過的文字 |
| 檢索只用 BM25 | 沒有語意相近的召回；換成 open-weights 嵌入模型時，也要走鐵律 |
| 生成的世界繼承模型的可信度 | 軍事與城市模型對歷史仍是 not validated（Phase 24），生成的世界也一樣 |
| Phase 25 的 RL 只有一套學習者 | 路線圖 v3 第 5 節 |
