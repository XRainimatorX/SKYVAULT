# 路線圖 v3：Phase 25 起（2026-12-04 重寫）

使用者定的順序（`next_phases.md` 第 1 節）的第 2 步。以 next_phases.md 第 2 節「對照原文的缺口」為準，規劃 Phase 24 之後的所有 Phase。

原本的開發計劃（[`README.md`](README.md) 的 Phase 0–20）已經完成，之後由使用者加入 Phase 21–24。這份文件取代「之後做什麼」的部分；原計劃的各 Phase 規格仍是凍結紀錄。

---

## 1. 出發點

### 創始文件要 SKYVAULT 同時是三樣東西

| 角色 | 原文 | Phase 24 之後的狀態 |
|---|---|---|
| 有真實資料輸入的模擬環境 | Spec §0、§3.2、§11.3、§20C、§20D | **有了**：GIS 世界、FMU、五份歷史資料。量化驗證跑了，但軍事與城市模型都 not validated |
| 資料產生器 | Definition Ⅳ（可重跑的戰術訓練場、state-action-outcome）、§20E、§20B | 只能匯出 state-action-outcome；沒有訓練環境介面，batch 規模小 |
| 世界生成器 | Definition 核心定義（可計算世界生成）、§19 情報轉 scenario、§20E | Phase 26 後**有了**：四種輸入 → 草稿 → 標準格式的世界，分支與送審；三個 open-weights 模型在基準上都不合格，所以模型生成的世界一律送審 |

### 還沒做的（Phase 24 結束時）

| 原文要求 | 章節 | 排在 |
|---|---|---|
| RL 長期訓練 TAC ANGEL、Multi-Agent、Monte Carlo | §20E、§20B | Phase 25 |
| LLM-assisted Scenario Builder、RAG、entity extraction、confidence scoring、Planning Agent | §20E、§19 | Phase 26（開工前先問使用者） |
| 讓模型通過歷史驗證（Phase 24 量出的差距） | §11.3 | Phase 27 |
| Time-series DB、Graph DB、Object Storage、Metadata Registry | §20F | Phase 28 |
| Message bus、gRPC、WebSocket、API versioning | §20G | Phase 29 |
| DSL、Ontology / Knowledge Graph、Scenario Studio | §20A、§20J | Phase 30 |
| HLA 類分散式模擬 | §20B | Phase 31 |
| 商業場景的資料反哺核心 | §21 Phase J | Phase 32 |

---

## 2. 順序

| 順序 | Phase | 名稱 | 人話 | 為什麼在這裡 |
|---|---|---|---|---|
| 1 | 25 | Data Generator v2.5（TAC ANGEL 訓練場） | 把 SKYVAULT 變成可以大量產生資料的訓練場：任何外部學習者都能 reset / step 一個世界，看到自己的觀測，交出行動，拿回獎勵；世界可以隨機化，平行跑上千場 | 使用者定的第 3 步 |
| 2 | 26 | World Generation v2.6（AI-operated） | 讓 SKYVAULT 自己生成世界：從情報、地圖、歷史資料與自然語言描述生成 World Contract 與 scenario，附信心與來源 | 使用者定的第 4 步；已問使用者並完成（#42、ADR 028） |
| 3 | 27 | Historically Grounded Models v2.7 | 補上 Phase 24 量出的缺口：軍事的正面寬度、撤退決定、投入程度；城市的修復班數量與排隊。重新登記 criteria 1.1，保留 1.0 的結果 | 訓練場與世界生成產出的東西都繼承模型的可信度；越早補越好，但前兩步是使用者定的順序 |
| 4 | 28 | Data Layer v2.8 | event memory 與時間序列進 time-series DB、因果鏈與世界關係進 graph DB、大型產物進 object storage、資料集與 run 進 metadata registry | Phase 25 的資料量會讓 JSONL / SQLite 不夠用 |
| 5 | 29 | Integration Layer v2.9 | message bus（NATS 或 Kafka）、gRPC、WebSocket 推送、API 版本化 | 外部系統（TAC ANGEL、NEXUS）的長連線與大量 step |
| 6 | 30 | Scenario Language & Knowledge v3.0 | scenario DSL、ontology / knowledge graph、Scenario Studio（介面編輯 scenario） | 世界生成（26）需要一個可驗證的中間語言；Studio 讓人修正生成的世界 |
| 7 | 31 | Distributed Simulation v3.1 | HLA 類的分散式模擬：多個 SKYVAULT 實例或外部模擬器各自負責一部分世界，同步時間與狀態 | 需要 28、29 的基礎 |
| 8 | 32 | Commercial Feedback v3.2 | 商業版客戶的場景與結果，經匿名化、溯源後回到核心的資料與驗證 | 需要 28 的 metadata registry 與 30 的 ontology |

依賴關係：

```text
25 訓練場 ──► 26 世界生成 ──► 30 語言與知識
   │             │
   └──► 28 資料層 ◄──┘
          │
          ├──► 29 接入層 ──► 31 分散式模擬
          └──► 32 商業反哺
27 歷史模型：獨立；完成後 25、26 的產出改標 validated（若通過）
```

---

## 3. 每個 Phase 的範圍與驗收

### Phase 25 — Data Generator v2.5（TAC ANGEL 訓練場）

**原文：** Definition Ⅳ「SKYVAULT 提供可重跑的戰術訓練場、壓力測試、行動後果，以及 state-action-outcome 資料」；Spec §20E（RL 長期訓練 TAC ANGEL、Multi-Agent）、§20B（Monte Carlo）。

**範圍：**

1. **訓練環境介面**：reset(seed, options) → observation；step(actions) → observation、reward、terminated、truncated、info。
   - 觀測走 Phase 5 的 observation contract（有 fog of war）。
   - 行動走 Phase 6 的 Action 提交，學習者永遠拿不到世界本身。
   - 與 Gymnasium 的 API 相容，用它的 env checker 驗證。
2. **多智能體**：每個 actor slot 可以由不同的學習者控制（PettingZoo 式的 parallel API），包括 self-play。
3. **世界隨機化**：一份 generator spec 描述可以變的東西，每個 episode 抽一個世界，抽到什麼寫進 episode 的 metadata。可變的有：
   - 地圖：手寫、Gettysburg 一類的真實地圖、程序產生
   - 兵力組成與兵力比
   - doctrine
   - failure variable
   - seed
4. **大量產生**：平行 worker，episode 分片寫成 Parquet。每片帶：
   - §11.3 provenance
   - 模型的驗證狀態（目前 not_validated）
   - Phase 18 的刷分標籤與 clean / rejected 分流
5. **獎勵**：可設定，由 Phase 7 的多軸評估組成（不只勝負）。獎勵的定義與版本寫進 dataset。
6. **證明學得動**：一個不需要深度學習框架的基準學習者（例如 cross-entropy method），在固定的訓練場上的回報要明顯高於隨機策略與 baseline policy。

**驗收（草案）：**
- Gymnasium env checker 通過。
- 同 seed、同行動序列，逐位元相同。
- 學習者拿不到 world（AST 與執行期兩種檢查）。
- 隨機化的每個維度都要量過分布，確認不是 0% 或 100%（Phase 18 的教訓）。
- 一萬個 episode 的產生量與時間記錄在完成報告。
- 基準學習者勝過隨機策略與 baseline。
- dataset 的每片都可以重產。

**不負責：** 深度 RL 框架（PyTorch、RLlib）的整合；真正的 TAC ANGEL。

### Phase 26 — World Generation v2.6（AI-operated）

**開工前必須停下來先問使用者。** 要問的至少有：

- 生成的輸入是什麼：自然語言、EIDEN-01 的情報、地圖、歷史事件，哪幾種？
- 用哪個 LLM，以及在什麼環境（雲端 API、本地模型）？API key 怎麼給？
- 生成的世界誰批准：人、NEXUS，還是自動進 library？
- 信心太低時的行為：拒絕、交回補資料，還是標示後照跑？
- 範圍：只有軍事、城市、空域三種 domain，還是要生成新的 domain？

**原文：** Definition 核心定義（AI-operated world engine、可計算世界生成）；Spec §20E（LLM-assisted Scenario Builder、RAG、entity extraction、confidence scoring、Planning Agent）、§19（情報轉 scenario）。

**可能的範圍（待使用者確認）：**
- RAG 索引：歷史資料、GIS 地點、既有世界。
- entity extraction：從文字抽出單位、地點、資源、時間。
- 生成 §2 World Contract 與 §3.3 scenario，每個值附信心與來源（§11.2 / §11.3）。
- 生成的世界一律經 compile_scenario 驗證並試跑。
- planning agent 只提出方案，從不選方案（Final Authority Boundary）。

### Phase 27 — Historically Grounded Models v2.7

**原文：** §11.3（歷史記錄作為資料來源）、next_phases.md §3「驗證要量化」。

**範圍：**
- 軍事：
  - 正面寬度：同時能交戰的單位數受正面限制，CDB90 有 front_width。
  - 撤退決定：一方在損失或士氣到門檻時撤出，而不是打到殲滅。
  - 投入程度的不確定：預備隊、遲到的部隊。
- 城市：
  - 修復班的數量與排隊
  - 天氣事件的嚴重度分布（NOAA）
- criteria 1.1：在 1.0 的結果不改的前提下登記新版本，並寫進 ADR。

**驗收：** 在 criteria 1.1 的測試集上通過，或如實標為 not validated。每一個新機制都要有一場真實的 run 證明它會觸發（Phase 7 的教訓）。

### Phase 28 — Data Layer v2.8

**原文：** §20F。

**範圍：**
- time-series DB：TimescaleDB，或 PostgreSQL 的時間序列表。
- graph DB：因果鏈、世界關係、ontology。
- object storage：S3 相容（例如 MinIO），存放大型 dataset 與 replay。
- metadata registry：run、dataset、世界、模型版本與驗證狀態。

**驗收：**
- event memory 寫進資料庫再讀回，`rebuild_world` 仍然成立。
- 查詢「某個 dataset 由哪些 run、哪個模型版本產生」。
- SQLite 預設路徑仍可用。

### Phase 29 — Integration Layer v2.9

**原文：** §20G。

**範圍：** message bus、gRPC（給高頻的 step）、WebSocket 推送 run 進度、API 版本化（v1 / v2 並存與棄用政策）。

**驗收：**
- 外部學習者經 gRPC 跑 Phase 25 的訓練場，結果與 in-process 逐位元相同。
- 舊版 API 的契約測試保留。

### Phase 30 — Scenario Language & Knowledge v3.0

**原文：** §20A、§20J。

**範圍：** scenario DSL（編譯成 §3.3）、ontology 與 knowledge graph（單位、設施、能力、關係）、Scenario Studio（UI 編輯與驗證）。

**驗收：**
- DSL 與 §3.3 雙向轉換無損。
- Studio 編輯的 scenario 經 compile_scenario 驗證並可運行。

### Phase 31 — Distributed Simulation v3.1

**原文：** §20B（HLA 類分散式模擬）。

**範圍：** 時間同步（保守式或樂觀式）、所有權劃分、跨實例的 event memory 合併，以及一個 FMU 或外部模擬器作為 federate。

**驗收：**
- 分散式跑與單機跑的 event memory 相同，或差異有明確定義。
- 合併後 `rebuild_world` 仍然成立。

### Phase 32 — Commercial Feedback v3.2

**原文：** §21 Phase J。

**範圍：** 商業版的場景與結果經匿名化、redact、溯源後回到核心的 library 與驗證資料；客戶資料的授權。

**驗收：**
- 回流的資料不含內部名稱與客戶識別。
- 每筆回流資料有 §11.3 provenance。

---

## 4. 每個 Phase 共用的工作規則

沿用 next_phases.md 第 4 節，並加上 Phase 24 回顧的改法：

- Phase 流程：開設（issue）→ 開發 → 整合 → 收尾。每個 commit 閘門全綠；只推送到 review_branch。
- 推送前：
  - 沒有同名的測試模組
  - 收集整套測試不能有錯
  - 用乾淨 venv（只裝 `pip install -e .`）起一次服務
- 長時間的全套測試在 git worktree 裡跑。
- 每個 Phase 的驗收都回到創始文件的章節；判斷詞（validated、answered、learned）先寫定義，並至少有一個「看起來像但不是」的反例。

---

## 5. 帝國 AI 來源規則（2026-12-06 起適用）

使用者在 Phase 26 開工前定下[帝國 AI 來源規則](imperial_ai_rules.md)（凍結紀錄）。從 Phase 26 起，每個 Phase 都要對照它，鐵律是：

> 凡不能下載、不能修改、不能本地運行、不能自行訓練、不能替換來源者，不得作為帝國核心 AI。

### 各功能目前的符合程度

| 功能 | 現在用的 | 替代來源（第五條：至少兩到三套） | 狀態 |
|---|---|---|---|
| 世界生成的 LLM（Phase 26） | Qwen2.5（阿里巴巴，中國）、Llama 3.2（Meta，美國）、Mistral（Mistral AI，法國），llama.cpp 本地執行 | 三個家族走同一個 `TextModel` 介面，再加一個不用模型的規則抽取器 | 符合 |
| 世界生成的檢索（Phase 26） | 純 Python BM25 | 不依賴任何模型 | 符合（沒有供應線） |
| 封閉 API | 無 | — | 守護測試 `tests/worldgen/test_wg_guard.py` 擋住核心路徑的封閉 API 用戶端與主機 |
| 訓練場的學習者（Phase 25） | 自寫的 cross-entropy method（線性策略，無框架） | **只有一套** | **未符合第五條** |
| 訓練場的介面（Phase 25） | Gymnasium（Farama 基金會）與 PettingZoo 形狀 | Stable-Baselines3、CleanRL、RLlib 都直接吃這個介面 | 介面符合；但沒有實際接上任何一套 |

### 差距：訓練場的強化學習函式庫（使用者決定：寫進路線圖，不在 Phase 26 做）

規則第五條舉的例子正是「強化學習可有 Stable-Baselines3、RLlib、CleanRL」。Phase 25 的 `SideEnv` 已經是 Gymnasium 環境（通過 env checker），所以接上它們不需要改引擎。要補的工作：

- 選用相依 `rl`：PyTorch CPU 版、Stable-Baselines3；CleanRL 風格的單檔 PPO 寫進 `trainingground/`（CleanRL 本身是單檔腳本，不是函式庫）。
- 三套學習者（CEM、SB3 PPO、CleanRL PPO）在同一個 junction 訓練場上，用 Phase 25 登記的同一個標準判定，並證明可以互換。
- RLlib 依賴 Ray，體積與相依多，列為第三選項，等 Phase 29 接入層時再評估。
- 不進預設安裝；沒有 `rl` extra 時測試照常通過。

排在 **Phase 27 之後、Phase 28 之前** 的一個小 Phase（暫名 Phase 27.5 — RL Sources），或併入 Phase 29。開工前照例先問使用者。

### 之後每個 Phase 要對照的

- 新引入的 AI 元件（模型、函式庫）登記來源、授權、國家，至少兩套可替換；守護測試要能涵蓋。
- 商業版與內部版分開（第六條）：沿用 Phase 19 的 editions。
- 跨平台（第七條）：新功能的測試至少在 Linux CI 跑；與 AI 相關的部分在 Windows、macOS 也跑（Phase 26 起有 `worldgen-portable` job）。
