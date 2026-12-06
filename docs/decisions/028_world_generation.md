# 028 — World Generation：用自己持有的模型生成世界

狀態：已採納
日期：2026-12-06
階段：Phase 26 — World Generation v2.6（issue #42；next_phases.md 步驟 4；路線圖 v3 第 2 項）

## 背景

原文的要求：

- Definition 核心定義：SKYVAULT 是 AI-operated world engine，世界要可計算地生成。
- Formal Spec §20E：LLM-assisted Scenario Builder、RAG、entity extraction、confidence scoring；同一節也說 AI 不是本體。
- §19：情報轉 scenario。§17：authority handoff。§11.2 / §11.3：假設與資料來源。

開工前停下來問了使用者（路線圖 v3 的規定），答案是：

| 問題 | 使用者的決定 |
|---|---|
| 輸入 | 四種全部：NEXUS 任務、EIDEN-01 情報、真實資料（Phase 24）、STARTX 戰略分支 |
| LLM | 依[帝國 AI 來源規則](../plan/imperial_ai_rules.md)（逐字凍結）：open-weights、本地運行、至少兩到三個可替換來源；封閉 API 不得成為核心 |
| 核准 | 「2+3」：預設全自動並標明是生成的世界；高風險交回 NEXUS / 陛下 |
| 高風險 | 確認的定義：(a) 取自輸入的值信心低於門檻；(b) 值沒有來源；(c) 輸入含 EIDEN-01 或 STARTX；(d) 分支之間結果差異超過門檻 |
| 信心不足 | 產生多個分支，一起跑，比較差多少 |
| 範圍 | 既有三個 domain；讓 AI 用標準契約與格式生成更多 scenario |
| RL 替代來源（規則第五條對 Phase 25） | 只寫進路線圖 |

開設時的測量：

- 三個 domain 各有一份緊湊的 domain spec，由既有 builder 組成 §2 World Contract 與 §3.3 scenario。
- §11.3 已經有 EIDEN_01、STARTX、manual_input、external_data、historical_record 這幾種 source_type。
- 這台容器沒有 GPU。llama-cpp-python 可以編譯，Qwen2.5-1.5B 與 Llama-3.2-3B 能在 CPU 上做 JSON schema 約束的輸出。

## 決定

### 1. LLM 只寫草稿，世界由既有的 builder 組成

生成的世界 = 一個 commit 的地點範本，換掉幾個值。換掉的值就是「草稿」：

| domain | 草稿欄位 |
|---|---|
| 共同 | domain、site、duration_ticks |
| 軍事 | attacker_units、defender_units、defender_mission、attacker_doctrine、defender_doctrine |
| 城市 | hazard、hazard_target、hazard_onset_tick、hazard_duration_ticks、hazard_severity、repair_crews |
| 空域 | waves、drones_per_wave、altitude、first_wave_tick、target |

`compose` 把草稿鋪到範本上，交給 domain 自己的 builder。接著：

- 經 `compiler.publish` 寫成 World Contract 與 §3.3 scenario。
- 再用 `compile_scenario` 編回去。
- 每個分支都試跑。

任何一步失敗，就不算生成成功。模型的錯誤值會被 `coerce` 擋下（型別、範圍、選項、地點的地名），範本值保留，世界不會壞掉。

地點目錄 `data/worldgen/sites.json` 有八個地點：

- 軍事五個：junction、mountain、open_field、courtyard、gettysburg
- 城市兩個：harbor_city、new_orleans
- 空域一個：power_station

這就是使用者說的「標準契約與格式」：AI 生成的是更多 scenario，不是新的格式。

### 2. 模型：三個 open-weights 家族，同一個介面

`TextModel.complete(messages, schema, seed) -> Completion`。

| model_id | 家族 | 組織 | 國家 | 授權 |
|---|---|---|---|---|
| qwen2.5-1.5b-instruct-q4km | Qwen2.5 | 阿里巴巴 | CN | Apache-2.0 |
| llama3.2-3b-instruct-q4km | Llama 3.2 | Meta | US | Llama 3.2 Community License（open weights，非 OSI） |
| mistral-7b-instruct-v0.3-q4km | Mistral | Mistral AI | FR | Apache-2.0 |

- 權重是 GGUF，由 llama.cpp（llama-cpp-python，MIT）在 CPU 上本地執行；temperature 0、固定 seed。
- `data/worldgen/models.json` 登記來源 URL、位元組數與 sha256。
- `registry()` 拒絕任何不是「可下載、可修改、可本地運行、可再訓練、可替換」五項都為 true 的登記（鐵律）。
- 權重放在 `SKYVAULT_MODEL_DIR`（預設 `~/.cache/skyvault/models`），由 `scripts/data/fetch_models.py` 下載並驗 sha256，不進 repo。
- `llama-cpp-python` 是選用的 `llm` extra；沒有它時，世界生成用規則抽取器，或重播紀錄。

**封閉 API**：不寫任何 adapter。

- 規則允許封閉 API 做原型，但原型不屬於核心，所以不放在 repo 裡。
- `worldgen.guard` 掃描 src/ 的 import 與主機名稱，以及 pyproject 的相依；`tests/worldgen/test_wg_guard.py` 一有命中就失敗。
- 反向驗證：注入 `import openai`、`from google import genai`、`api.anthropic.com`、`openai>=1.0`，都會被抓到。

**重播**：`ReplayModel` 以「messages + schema」的 sha256 為鍵，回放 commit 的真實 completion。測試與驗收因此不需要權重，也不需要網路。

`RecordingModel` 在真實模型執行時錄下每個 completion。已錄過的 prompt 直接回放，所以長時間的執行中斷後可以接著跑。

### 3. 輸入、edition 與檢索

`GenerationRequest` 有四種輸入，各對應一個 §11.3 source_type：

| 輸入 | source_type |
|---|---|
| NEXUS 任務 | manual_input |
| EIDEN-01 文件（帶 Admiralty code：可靠度 A–F、可信度 1–6） | EIDEN_01 |
| GIS 地點 | external_data |
| 歷史紀錄 | historical_record |
| STARTX 分支的假設 | STARTX |

edition 把關：沒有掛載的系統，它的輸入一律拒絕，從不默默丟掉。commercial 不掛任何系統，所以只收客戶自己的任務（`issued_by: customer`），輸出也套 Phase 19 的替換表。

檢索是純 Python 的 BM25（k1 1.5、b 0.75），不需要任何嵌入模型：

- 索引的內容：地點目錄、十份 commit 的 domain spec、CDB90 / NOAA / OE-417 的四千多筆紀錄。
- 斷詞：拉丁字母拆成詞，CJK 拆成單字與雙字。所以繁體中文的請求也能找到同一個地點。

### 4. 抽取：模型與規則，同一個介面，互相檢查

**`LLMExtractor`**：問模型兩次，每次都帶 JSON schema（llama.cpp 用 grammar 強制輸出格式）。

- 第一次：問 domain 與 site。
- 第二次：問那個 domain 的欄位。
- 每個值都要附 quote、source 與 alternatives。

**`RuleExtractor`**：中英文的 pattern，不用模型。它是基準，也是每次跑模型時旁邊的交叉檢查：

- 兩者對同一欄位讀出不同的值：兩個值都列為 alternatives，信心 ×0.7。
- 兩者選了不同的地點：另一個地點也做成一個分支，用規則抽取器讀到的值組成。

### 5. 信心：SKYVAULT 算，不問模型

公式登記在 `criteria.json`，從不採用模型對自己答案的評估：

| 情況 | 信心 |
|---|---|
| NEXUS 任務的值 | 0.9 |
| EIDEN-01 的值 | 可靠度（A 0.95 … E 0.3，F 0.5）× 可信度（1 1.0 … 5 0.3，6 0.6） |
| quote 不在它聲稱的來源裡，或沒有說出這個值（1.1） | 0.3 |
| 來源留下多個可能（範圍） | ×0.5 |
| 兩個抽取器不一致 | ×0.7 |
| 模型沒有通過基準 | 上限 0.5 |
| 真實資料 | 0.9 |
| STARTX | 該假設的機率 |
| 範本值 | 不評分；provenance 記錄它來自範本 |

**criteria 1.1**：

- 在任何模型跑基準之前，為了確認流程能走通，用 Qwen 試跑了兩個請求。
- 結果看到整句引用，卻填了句子裡沒有的值（例如把 attacker_doctrine 填成 defensive，引用的句子裡根本沒有 doctrine）。
- 所以把「quote 要說出這個值」加進信心公式，登記為 1.1。
- 指標、標準與標準答案都沒有改；citation_precision 仍照 1.0 的定義計算。

### 6. 分支與核准

**不確定的值**：

- 有 alternatives
- 信心低於 0.6（另一個版本是範本值）
- 有 STARTX 假設

除了 base 之外，每個分支只改一個值，所以結果的差異能指到一個原因。每個分支跑 5 個 seed；divergence 是 pass rate（`overall_judgement.status`）的最大值減最小值。最多跑 8 個分支，超過的列在 `branches_not_run`。

**判定**：

- 沒有任何 trigger：`verdict: auto`，世界進 generated library。
- 有 trigger：產生 `generation_review` package，交給 edition 的 decision_authorities（internal 是 NEXUS、SOVEREIGN；commercial 是 customer）。
  - package 只陳述觸發的事實與分支的比較，`may_execute_final_decision` 恆為 false。
  - package 不推薦，也不指名任何分支（測試檢查）。

**標明是生成的**：

- scenario_id 以 `gen_` 開頭
- World Contract 的 provenance 的 source_type 是 `generated`
- §11.3 的 reliability_notes 第一行是 `GENERATED WORLD`
- package 帶 `generated: true`
- 不夠確定的值寫進 §11.2 assumption_registry；有分支的值列為 critical

### 7. 可再訓練的資料（規則第四條）

每次生成都存成一份 record：

- 請求
- 檢索結果
- 每個問題與模型的原始回答
- 草稿
- 判定

`skyvault worldgen correct` 記下人的修正：誰改的、從什麼改成什麼，值必須通過 `coerce`。`skyvault worldgen export` 輸出 chat 格式的 JSONL，llama.cpp、TRL 與一般的 LoRA 工具都讀得懂：

| label | 內容 | 預設匯出 |
|---|---|---|
| human_correction | 修正後的值 | 是 |
| auto_accepted | 模型自己的回答 | 是 |
| unreviewed | 送審但還沒決定 | 否 |

本 Phase 不做真正的微調：容器沒有 GPU。

### 8. 基準（先登記）

- 12 個請求、82 個標準答案。涵蓋四種輸入、三個 domain、中英文兩種語言。
- `criteria.json` 1.0 在任何模型跑之前 commit（a4806ad）。
- 標準：
  - validity = 1.0
  - field_accuracy ≥ 0.80
  - citation_precision ≥ 0.90
  - 正確率與引用率兩項都過，才算合格。
- 換模型的要求：至少兩個不同組織、不同國家的家族，validity 都是 1.0。

結果見完成報告 `docs/phases/phase26_world_generation.md`，以及 `data/worldgen/report.json`。

### 9. 跨平台（規則第七條）

- CI 新增 `worldgen-portable` job：Windows 與 macOS 跑 `tests/worldgen`。
- Linux 由原本的 check job 負責。
- Docker：`--build-arg EXTRAS=llm` 會在 image 內編譯 llama.cpp；權重掛載到 `/models`。

### 10. 驗收：world_generation 群組

**sovereign_models**：

- 核心沒有封閉 API
- 鐵律
- swap 通過
- 每個模型的重播結果和 commit 的報告一致

**generated_worlds**：

- 五種 source_type 都出現
- 標明是生成的
- 有分支
- 情報輸入送審，package 不選擇
- 只有真實資料的請求自動通過
- commercial 拒絕情報

## 後果

- 新套件 `worldgen/`，在 `tests/layers.py` 排 rank 4（它經過 edition 的把關）。
- 新的選用相依 `llm`（llama-cpp-python）；預設安裝不變。
- 驗收多一個群組，共 57 條。
- runtime 2.6.0。
- 不在範圍：
  - 真正的微調
  - 新 domain
  - scenario DSL 與 Studio（Phase 30）
  - 封閉 API 的原型 adapter
  - Phase 25 的 RL 替代來源（路線圖 v3 第 5 節）
