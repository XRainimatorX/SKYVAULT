# 接手指南

給下一個接手 SKYVAULT 的人。假設你沒參與過先前任何階段。

先讀 [`architecture.md`](architecture.md) 了解系統怎麼運作 —— 這份文件只講「接手時要注意什麼」。接手的是 AI 代理的話，先讀 [`ai_handoff.md`](ai_handoff.md)（開發方法、雲端環境的操作、現在停在哪、下一步）。

---

## 1. 三十分鐘上手

```bash
git clone https://github.com/XRainimatorX/SKYVAULT.git
cd SKYVAULT
python3 -m pip install -e . pytest pypdf ruff black mypy bandit
skyvault serve &                                   # 服務 + worker + 介面（介面要先 cd ui && npm ci && npm run build）
skyvault run military_urban_001/v0.2
skyvault acceptance
python3 -m pytest tests/ -q
```

應該看到：

```text
job_000001  completed
  events: 528
  output_hash: 78aa3fe5bbdf…
  result: no_winner_duration_limit
ACCEPTED                     （acceptance  15/15、must_have 14/14、may 6/6、may_not 5/5）
1496 passed, 82 skipped      （設定 SKYVAULT_TEST_REDIS 與 SKYVAULT_TEST_POSTGRES 時全部通過、沒有 skip）
```

**如果數字不一樣，先停下來查清楚再繼續。** 系統基線 `military_urban_001` v0.2 用固定 seed，結果應該永遠相同；output_hash 前 12 碼（`78aa3fe5bbdf`）也一樣 —— event id 是決定性的。不一樣就 `skyvault replay <job>`（或 `python3 scripts/dev/verify_run.py output/result_package.json`）看是輸入變了還是行為變了。

接著打開 http://127.0.0.1:8000 的 Timeline 頁從頭讀到尾，或 `python3 scripts/dev/run_scenario.py` 之後讀 `output/timeline.txt`。三分鐘就能理解這個引擎在做什麼。

**SKYVAULT 只靠自己運作（Phase 21）。** 系統的檔案不提 Phase 0 的參考切片，`src/` 不 import `tests/` 或 `scripts/`（`tests/test_standalone.py`）。參考切片在 `tests/fixtures/reference/`，測試以 `SKYVAULT_SCENARIO_PATH`、`SKYVAULT_BATCH_PATH`、`SKYVAULT_POLICY_MODULES` 取得它 —— 部署加入自己的東西也走這條路。

---

## 2. 動手前必須知道的五條規則

這四條違反了不會立刻報錯，會在整合階段才爆。Phase 4 就是這樣浪費掉一輪。

### 規則 1：`event_memory` 是唯一真相來源

其他所有輸出都由它推導。任何模組都不得修改它。

如果你要新增一種輸出，它的輸入應該是 `result_package` 的欄位，**不是 scenario 檔，也不是別的輸出檔**。

### 規則 2：exporter 是純函式

```python
def build_something(data) -> data:
    ...
    return result
```

不開檔、不寫檔、module 層級不執行任何東西。

自我檢查：

```bash
python3 -c "import skyvault.your_module"
```

如果 `output/` 冒出檔案，你的模組在做不該做的事。

### 規則 3：寫檔只在 runner

`scripts/dev/run_scenario.py` 只做 `import exporter → call exporter → write file`。服務把結果存在 store；檔案只由開發腳本寫。

模組決定「內容是什麼」，runner 決定「寫去哪」。

### 規則 4：禁止向上 import

依賴階層見 [`architecture.md`](architecture.md) 第 2 節。

最常犯的：在 `world_state.py` 裡 import policy，或在 exporter 裡 import 任何專案模組。`runtime/` 也不得 import engine、policy、exporter，`tests/runtime/test_event_sourcing.py` 逐檔檢查。

### 規則 5：改世界只有一條路

actor 的 action 一律交給 `ActionResolver.execute()`。新增一種 action 就寫一個 handler：`validate()` 與 `resolve()` **只讀**世界，把改變寫成 `DirectEffect` 放進 Consequence，由 `apply_consequence()` 套用。handler 裡任何 `.state[...] =`、`.position =`、`record_event()` 都會被 AST 測試擋下。

不屬於任何 action 的改變（腳本事件、測試）用 `world.mutate_entity()`、`world.update_entity_state()` 或 `world.change_resource()` —— 它們都會記 event。

**`rebuild_world(initial_world_state, event_memory) == final_world_state` 是不變量**，CI 每次都驗。偷偷改世界不記 event，重建就對不上。

---

## 3. 測試要測函式，不要測檔案

這是 Phase 4 最貴的一課。

```python
# 錯：測的是磁碟上剛好放著什麼
def test_something():
    with open("output/replay_state_at_tick.json") as f:
        replay = json.load(f)
    assert "states" in replay

# 對：測的是你的程式
def test_something():
    replay = build_replay_state_at_tick(initial, events, final)
    assert "states" in replay
```

讀檔的測試在殘留檔存在時會**假通過**，在檔案被覆寫時會**假失敗**，兩種情況下受測程式都沒被執行。

自我檢查：

```bash
grep -rn "open(" tests/
```

任何一筆指向 `output/` 都要改。

---

## 4. 現有測試的盲點

Phase 4 的測試**只檢查結構，不檢查數值**，所以 `timeline.txt` 的致命一擊傷害數字錯了三處，34 個測試全綠。

Phase 1 補了數值測試，過程中又發現一個更隱蔽的盲點：

```python
# 不夠：另一筆傷害值相同的攻擊也會讓它成立
assert f"(damage = {damage})" in text

# 要這樣：整句精確比對，別的行不可能剛好吻合
assert f"HP {hp_before} -> {shown_after} (damage = {damage})" in text
```

第一種寫法在缺陷存在時**仍然會過** —— Phase 4 回顧裡建議的測試就是這種寫法。Phase 1 把缺陷放回去實際跑過才發現。

**寫完一個要抓缺陷的測試，把缺陷放回去跑一次，確認它真的會紅。** 沒做這一步，就不知道它是「有效的測試」還是「會過的測試」。

其餘三個 exporter 的測試仍以結構為主；Phase 1 的契約測試補上了形狀的部分。Phase 2 的 `rebuild_world()` 測試則逐 tick 對照 replay exporter 的 entity 狀態，等於替 replay 補上了數值對照。

Phase 3 又發現 Phase 2 留下兩個全綠的缺陷：節點位置被 `Event.to_dict()` 拆成字元（測試用的是手寫 dict），tick 0 的事件不被重放（測試資料從 tick 1 開始）。**新能力要用觸發它的資料、走過真正產生資料的程式碼來測。**

Phase 2 也發現：**守護不變量的測試也要反向驗證。** 分層測試第一版看不到 `from .. import engine`，放回去跑才發現。變異存活時先判斷是不是等價變異 —— 判斷方法是**找一個讓兩者結果不同的輸入**，找得到就是測試缺口；找不到且說得出原因，才是等價、該刪程式碼。Phase 2 曾把「現有測試分不出來」當成等價，結果是一個 Phase 3 才發現的缺陷。

Phase 7 再發現：**設定值也會沉默。** profile 的 hidden_risk 門檻原本是 0.5，契約通過、手調門檻的測試也會觸發，但 reference scenario 的 300 個 seed 裡沒有一場會讓它觸發。每個門檻都要有一場真實的 run 證明它會觸發。反向驗證的變異也要確認真的被執行 —— 插在 docstring 裡的 import 不是 import。

Phase 8 再發現：**指紋要在資料交出去的那一刻算，驗證要用獨立的證據。** output_hash 一度取自驗證前的 dict，兩次 run 仍然相同（同樣地錯），只有「從呼叫端拿到的 package 重算」的測試抓得到。

Phase 9 再發現：**規則的測試資料要能區分有無這條規則。** crushing 同分規則的測試用了兩個名稱順序剛好等於崩潰順序的變量，拿掉規則照樣綠。寫測試前先問：拿掉這條規則，結果會不同嗎？

Phase 10 再發現：**同一個 process 內的重跑證明不了可重現。** failure map 的同分 cause 從 set 計數，順序跟著字串雜湊走，每個 process 不同；所有測試都在同一個 process 裡比較，所以看不到。新增或改動輸出檔時，用兩個不同的 `PYTHONHASHSEED` 各跑一次，比較位元組。

Phase 17 再發現：**本機能跑不等於宣告的相依能跑。** websockets 是開設測量時手動裝的，沒有宣告，CI 的 replay 就連不上；本機只有 3.11，3.10 上 `asyncio.TimeoutError` 不是 `TimeoutError` 的問題只在 CI 出現。測量工具用 scratch venv；推送前用 uv 的 3.10 venv 跑一次完整測試。

Phase 13 再發現：**只被一種輸入測過的輸出，只證明了那一種輸入。** briefing 在 reference run 上完美，第一次跑軍事 run 就念出「1 entity_state_changed」。新增 scenario 來源或 domain 時，把 timeline、views、briefing 在它上面跑一次並讀過。另外：反向驗證的 pattern 對不上時（black 重排過），腳本必須報錯而不是照跑沒變異的程式。

Phase 18 再發現：**過濾器正確不代表過濾的結果正確。** 軍事 run 100% 被判刷分，原因是 Phase 13 的 handler 把每一發都標成風險；filter 的邏輯完全對。寫任何「分類」之前，先量真實資料的分布，任何 0% 或 100% 都要問為什麼。

Phase 5 再發現：**跑得完不等於用得對。** TAC ANGEL 範例把 known_risks 的 in_range（敵人打得到我）當成「我打得到敵人」，在每個 scenario 都跑得完、測試全綠。新介面的第一個使用者要逐欄讀過：它讀的每個欄位是什麼意思、它拿來做什麼。另外：policy registry 是 process 層級的狀態，同一個 .py 檔載入兩次會撞名 —— 單一測試檔綠、全套紅；推送前一定跑全套。

Phase 6 再發現：**要證明「只能」，先寫一個違反它的程式。** 「actor 只能透過 Action 提交意圖」看起來早已成立，直到一個 policy 在 decide_action 裡把敵人全設成 destroyed、4 筆 event 就贏了。另外：**效能比較用牆鐘時間、兩個版本交替跑**；cProfile 看不到 `__getattr__` 內部被丟出又接住的 AttributeError，曾讓兩個差 45% 的版本在 profiler 裡看起來一樣快。

Phase 11 再發現：**限制必須和它限制的東西用同一個函式計數。** max_batch_count 的估計第一版自己數 batch 的 run，少了衝突分支 —— 擋的是 30、放進來的是 45。另外：**不要新增 conftest.py**：軍事測試在執行期 `from conftest import`，第二個 conftest 會蓋掉它（world service 的 fixture 在 `tests/worldservice/service_fixtures.py`，以 `pytest_plugins` 載入）。SQLite 的 spec 是 SQLAlchemy 慣例：三個斜線是相對路徑。

Phase 12 再發現：**交給決策者的輸出，要以不看程式的讀者的眼光讀一遍。** 測試全綠之後打開 output/external/：星衞「不可行」的理由是格子被佔、handoff 在平手時點名一個分支、provenance 沒有 scenario —— 測試照程式算出的數字寫，所以都對。每個判斷詞（可行、最高、缺口、成功）先寫定義，測試至少有一個「看起來像但不是」的反例。另外：**用到 Redis / PostgreSQL 的測試套件一次只跑一套**（兩套同時跑會互相 DROP 表）；新的輸入來源先試邊界值（`move_range: 0` 讓軍事 policy 崩潰了好幾個 Phase 才被發現）。

Phase 14 再發現：**新 domain 的第一個 run，逐欄讀 core 給它的評估。** 一座全部陷入暴動的城市第一次被判 pass —— core 的軸是戰鬥的形狀，沒有對手時大多不適用，剩下的「保住多少實體」在城市裡恆為滿分。恆為滿分或恆為零的軸是警訊。另外：**動態的測試要讀「之後」**（連鎖測試都綠時，修好的變電站還會再跳脫）；係數從一輪多 seed 的測量開始，不要先寫「看起來合理」的數字。

Phase 15 再發現：**校準新場景時，core 的每個工具也要在基線上跑一次。** 空域的第一版讓 HADES 與 AEROGRID 的比較都有差異，但基線只守住一成 —— failure exploration 在每個變數的第一級就「斷」，failure map 沒有資訊。另外：failure variable 的測試要斷言**每一級之間有差**（整數速度 × 1.25 進位後三級相同）；metrics 從 history 讀「當時」時要記得快照是 tick 結束時（一發擊落的威脅曾不在它自己的攔截窗口裡）。

Phase 16 再發現：**和 baseline 比較時，每條規則先問 baseline 在那一項是什麼。** 外骨骼第一次被判得比它取代的步槍兵還差 —— 疲勞被當成懲罰，而步槍兵根本沒有疲勞模型；baseline 沒有建模的量只能以相對的方式進入。另外：手寫的測試資料不要落在門檻上（兩個 margin 剛好 0.25、0.4961 顯示為 0.50）；判斷詞先列出它涵蓋的維度（後勤裝備的價值在任務達成率，不在分數）。

Phase 19 再發現：**一層會改寫輸出的程式，會讓沒生效的設定看起來生效了。** 商業版第一次回傳的決定者是被 redact 改了名的 NEXUS —— 佇列在套用 edition 之前就建好了。驗證會被改寫的設定時，用改寫不到的值（customer）斷言。另外：結論裡的「most」「at least」是判斷詞，要測邊上的情況；分層測試用負面清單定義 core，加了上層就漏。

Phase 20 再發現：**每加一個可設定的值，同時寫下它不能是什麼。** Phase 19 讓決定者可以設定，卻沒有規定 SKYVAULT 不能是決定者 —— 一份設定檔就能抹掉 Final Authority Boundary。現在它在契約層強制。另外：每個驗收檢查先看它失敗一次（一個寫死為通過的檢查只在反向驗證時被看見）；改寫程式碼不用字串切割（一個帶裝飾器的測試被刪掉過）。

Phase 24 再發現：**模型和歷史的差距，先問是係數還是結構。** 軍事模型對 CDB90 的 24 組校準候選沒有一組讓訓練集轉正 —— 勝負幾乎只看兵力比，缺的是正面寬度、撤退決定、投入程度這些機制。另外：**標準要先登記再跑**（`data/validation/criteria.json` 早於任何結果 commit），改標準是新版本、舊結果保留；外部系統的「answered」也是判斷詞 —— FMU 只模擬電池與熱，被問到穩定性時要交回而不是說答了；**推送前收集整套測試**（兩個 `test_metrics.py` 撞名讓 CI 紅了一輪），並用乾淨 venv 只裝 `pip install -e .` 起一次服務（opentelemetry-api 1.46 讓每個請求回 500，本機舊 venv 看不到）。長時間的全套測試放在 `git worktree` 裡跑。

Phase 25 再發現：**任何會被最佳化的量，先用「什麼都不做」和「亂做」量一次。** 訓練場第一版的獎勵只算損失，學習者四代就學會什麼都不做（Phase 7 標的刷分）；加了 potential-based 的接近目標項才學得動。隨機化的每個維度先問對受控方有沒有作用（學習者那方的 doctrine 沒有）；推送前也要跑 bandit。

Phase 26 再發現：**「有來源」要有反例：引用存在、卻沒說出這個值。** 小模型會整句引用、填一個句子裡沒有的值；Mistral 欄位最準，卻幾乎每個引用都是自己改寫的。只看正確率會選錯模型。小模型在多選一時偏向清單的第一個選項，選項順序也是 prompt 的一部分。跑模型的工作先讓它能中斷後接著跑（錄音即快取）；一個分支被 builder 拒絕不能拖垮整個生成。

**reference run 被釘住了。** `tests/fixtures/reference_trace.json` 記錄 97 筆 event 的 (time, type, actor, target, data) 與整包去 uuid 後的雜湊。模擬行為有任何變化，`test_reference_run_matches_the_committed_trace` 就紅。刻意改變時用 `python3 tests/reference_trace.py > tests/fixtures/reference_trace.json` 重新產生，並在完成報告記錄新舊數字。

---

## 5. 地雷區

| 位置 | 注意什麼 |
|---|---|
| `engine.py` 的 `self.rng` | 整場模擬唯一的隨機來源，交給 policy 共用。多建一個 `Random()` 會破壞決定論 |
| `Entity.position` | 型別是 `Location \| None`：grid 上是 `(x, y)`，graph / network 上是節點 id 字串。算距離前先確認不是 None；需要拆 `x, y` 的地方先確認不是字串 |
| `EntityRegistry.get()` | Mapping 原生語意，找不到回傳 None。要 raise 用 `require()` 或 `world.get_entity()` |
| `ResourceState.change()` | 扣到負數 raise，不夾 0。行動前自己檢查夠不夠 |
| `PhaseClock` | 每次 `advance()` 前進一整個 `phase_length`，不是 1 |
| `Action.target` | Phase 3 起是 `ActionTarget(entity_id, location, system_id)`，沒有 `target_entity_id` / `target_position` 屬性了 |
| handler | 只讀。要改世界就回傳 `DirectEffect`；連 `target.state.update(...)` 都會被 AST 測試擋 |
| 致命一擊 | 是 ATTACK effect 加一個 ENTITY_DESTROYED chain reaction，兩筆 event 的 before / after 相同 |
| `rule_set.action_costs` | 有定義的 action type 以它收費，actor 的 `required_resources` 被忽略；supply 運送的就是收的費 |
| failure variable | 是 scenario 轉換，不碰執行中的世界。新增一個要同時加進 `failure/variables.py`、`contracts/failure.py` 的名稱清單與 `failure/analysis.py` 的 RECOMMENDATIONS（有測試比對） |
| `rule_set.faults` | 只有 failure exploration 會設。它用 `ActionContext.fault_rng`，不碰主 rng；沒有 faults 時 fault_rng 一次都不抽 |
| 驗證過的設定少了欄位 | `check()` 只回傳提供的欄位，預設值不會被填。讀設定的地方要自己補（`failure/explore.py` 的 `_with_defaults`） |
| sensitivity 為負 | 不是 bug：壓力讓方案更常存活（例如壞天氣保護守方） |
| `runtime.scheduled_actions` | 該 tick 該 actor 的命令取代 policy；action id 仍由 `world.ids` 產生。只有 batch 的衝突分支會設 |
| 輸出清單的排序 | 來源是 set / Counter / dict 時，排序鍵要明確（次數遞減、再依名稱）。依賴 set 的迭代順序 = 不同 process 寫出不同的檔 |
| batch 的平行 | `pool.map` 保持輸入順序，所以平行 = 循序；唯一不同的是 batch_result 的 `workers` 欄位本身 |
| conflict package | 永不選邊。`decision_reason` 只列每個指標誰領先；改它時不要加「建議採用」 |
| `tests/conftest.py` 的 workspace | reference workspace（1 + 760 + 900 次模擬）每個 session 產生一次，約 20 秒。測試不讀 `output/`；要 workspace 就用 `reference_workspace` / `run_only_workspace` fixture |
| briefing 的可重現 | PDF 用 invariant 模式；DOCX 的日期與 zip 內時間固定為 run 的 ended_at。加新內容時不要放當下時間 |
| `asyncio.wait_for` 逾時 | 要接 `asyncio.TimeoutError`；在 3.10 上它不是內建 `TimeoutError`（ruff 會建議改，不要改） |
| uvicorn 與 WebSocket | uvicorn 本身不支援 WebSocket，靠 `websockets`（已宣告）。少了它 replay 會連不上，server 只印一行警告 |
| `ui/` | 改頁面後 `npm run build`；`npm run e2e` 需要 server 在跑（`SKYVAULT_URL`）。playwright 釘在 1.63.0 |
| `scenario.domain` | `"military"` 才載入 pack；null 時 engine 完全照舊。新增 domain 要在 `domains/__init__.py` 的 KNOWN_DOMAINS 登記名稱 → `module:attr` |
| policy 的選擇順序 | `engine(policy=…)` → `runtime.policy.name`（已註冊）→ domain 的預設 → 都沒有就 ContractError（Phase 21 起不再退回 Phase 0 的 policy）。policy 有 `system_id` 屬性就會記在 event 上 |
| 軍事 scenario 是產生的 | 改 `data/domains/military/` 的 profile 或 spec 後跑 `scripts/dev/build_military_scenarios.py`；漂移測試會在不一致時失敗。之後的版本寫在 spec 的 `revisions` |
| 軍事 pack 的 handler | 與 core handler 同樣只讀世界（同一個 AST 檢查）；ATTACK / MISS 的 data 鍵與 core 相同，exporter 才能照讀 |
| 指揮延遲 | 延遲的命令在抵達時才驗證，所以「Move target occupied」的 ACTION_REJECTED 是正常的摩擦 |
| `tac_angel_dataset.jsonl` | 不進版本控制（2.8 MB）；episode 以 input / output hash 命名，可重現 |
| `training/` 的集合 | rejected（有違規）永不進 clean；clean 包含沒有刷分的真失敗，以 success_type 區分 |
| 參考切片的 run 是假成功 | RED 存活但穩定性被 flagged → success_type false_success、進 rejected。這是正確的（它現在只在測試裡） |
| pack 改寫 core handler | evaluation_relevance 要與 core 一致（只有擊毀算 risk），否則評估與訓練資料都會偏 |
| 訓練資料 | `output/training/` 不進版本控制；由 `data/training/sources.json` 重產，跨 PYTHONHASHSEED 相同 |
| 參考切片的位置 | Phase 21 起在 `tests/fixtures/reference/`（policy、scenarios/、batches/）；系統裡沒有它，也不得再出現 |
| 依名稱找 scenario | 一律經 `skyvault.library`（`find`、`scenario_folder`）；直接 `data/scenarios / name` 會繞過部署的 SKYVAULT_SCENARIO_PATH |
| `skyvault` 指令 | 只支援 editable 安裝（讀 repo 的 data/）；改了 `pyproject` 的 scripts 要重新 `pip install -e .` |
| `pip install -e .` 的 egg-info | `src/skyvault.egg-info/` 已 gitignore；守護測試跳過它 |
| event / action id | 每個 world 自己的計數器（`event_0000000001`）。policy 要從 `world.ids.action()` 取 id；不要再用 uuid（有測試擋） |
| output_hash | 在**驗證過的** package 上算。驗證會把 int 正規化成 float；在驗證前算的 hash 對不上呼叫端拿到的 package |
| verify_reproducibility | 比三個值：從 package 重算的、記錄的、重跑的。只比後兩者會放過被改過的 package |
| `runs/registry.jsonl` | runner 每跑一次追加一行；已 gitignore。測試一律用 tmp_path |
| `skyvault.__version__` | 每個 Phase 調升 minor，pyproject 同步；它就是 reproducibility 的 runtime_version |
| evaluation/ | 與 exporter 同級：只吃 plain dict，不 import 專案模組。評估只能看見 event memory 記下的東西 |
| SCENARIO_END.data vs evaluation_result | SCENARIO_END 存的是勝負摘要；package 的 evaluation_result 是摘要 + 多軸判斷，key_findings 多三條 |
| evaluation profile | 不給就是 balanced；perspective 為 null 時取 scenario.evaluation.perspective，再沒有就取第一個 entity 的陣營 |
| profile 的 `pass` | Python 關鍵字，model 用 alias；`check()` 依 alias 輸出，所以驗證後仍是 `pass` |
| 新增評估軸 | 要同時加進 `evaluation/metrics.py` 的 registry 與 `contracts/evaluation_profile.py` 的 METRIC_NAMES（有測試比對兩者） |
| `git stash` 切版本比對 | 同大小、同一秒改寫的檔案會讓 Python 沿用舊 `.pyc`。切換後先 `find . -name __pycache__ -prune -exec rm -rf {} +` |
| engine 的世界 | 只接受 tick；空間由 domain pack 宣告（預設 grid、城市 graph）。其他世界在 `build_world()` 就 raise。要跑別的世界用 `create_world()` |
| `runtime/__init__.py` | 不匯出 `create_world`（會循環 import），從 `skyvault.runtime.world` 取 |
| scenario 的 `schema_version` | 必須是 `"0.2"`。0.1 檔案被拒，遷移方式見 `spec/contracts.md` 第 3 節 |
| `snapshot()` | 回傳深拷貝。改成淺拷貝會讓已記錄的事件被後續變動污染，回放就失效了 |
| `evaluation_result.event_count` | 在 `SCENARIO_END` 寫入前計算，所以由 `run()` 明確傳入 `len(...) + 1`；result package 契約會檢查它等於 `len(event_memory)` |
| `Event` 的屬性 vs `to_dict()` | 屬性是攤平的，輸出是巢狀的。engine 用屬性；exporter 與測試讀的是巢狀輸出 |
| 新的事件型別 | 要先登記到 `contracts/event.py` 的 `EVENT_TYPES`，否則 `record_event()` 直接 raise |
| PATH 上的 `mypy` | 可能是隔離環境裝的，看不到 pydantic。一律用 `python3 -m mypy src/` |
| 契約的 docstring | 會被寫進 JSON Schema 的 `description`。改了要重跑 `scripts/dev/export_schemas.py`，否則漂移測試失敗 |
| `tests/` 與 `scripts/dev/` 的 `sys.path` 區塊 | 這是刻意的，`pyproject.toml` 已為它豁免 E402 |
| 會被存進 store 的輸出 | store 以 sort_keys 存 JSON；依 dict 順序輸出的東西（報告、清單）讀回後順序會變。測試要經過一次存取往返 |
| `data/historical/` | 每份資料的 records.csv 有 sha256 記在 dataset.json；`history.load` 拒絕不符的資料夾。改抽取要重跑 `scripts/data/extract_historical.py`（原始檔在 `data/raw/`，用 fetch 腳本重抓） |
| `data/raw/` | 不進版本控制（已 gitignore）；`scripts/data/fetch_historical.py`、`fetch_gis.py` 重抓。www.eia.gov 擋自動化請求 —— 不要繞過，OE-417 取自 Zenodo |
| criteria.json | 驗證標準先登記；改了要升版本、在 ADR 寫理由。`data/validation/report.json` 由 `scripts/dev/run_validation.py` 重產（約 10 分鐘），acceptance 會當場重跑城市測試集與五場戰役比對 |
| 校準 ≠ 採用 | `data/validation/calibration.json` 記訓練集選了什麼；只有測試集全過才改 pack / rules。沒過就標 not_validated，城市登記檔的 `historical_validation` 必須和 report 一致 |
| FMU | `data/fmu/*.fmu` 是 commit 的二進位，執行只要 fmpy；改模型改 `data/fmu/src/` 再 `scripts/dev/build_fmus.py`（每次重建 GUID 與 sha256 都變）。`data/fmu/src` 排除在 ruff 外 —— FMU 內嵌原始碼，有測試比對 |
| co-simulation | 單位 `capabilities.cosim` 綁 FMU；軍事 upkeep 每 tick 一個 `cosim_step`。FMU 狀態在 world 之外（`cosim.session_for`，以 id(world) 為鍵），只經 event 進世界；persistent world 從 checkpoint 恢復後不能接著推進 FMU |
| geo_reference | 選填；沒有它的世界逐位元不變。格子要 cell_size_m，網路的 node_coordinates 只能放已知節點 |
| 真實地點 | `data/geo/sites.json` 描述範圍與來源；`scripts/data/build_geo.py` 從 `data/geo/<site>/` 重寫 spec 與世界檔，測試比對。New Orleans 放在 `data/domains/city/geo/`，不在參考城市（否則 Phase 23 的敏感度報告會過期） |
| 訓練場 | 學習者是引擎的一個 participant 席位（`LearnerSeat`，TAC_ANGEL observer）；訓練場以 `register_policy` 的 factory 拿回席位。觀測在 tick 開始時算，引擎決策時的那份在 info 的 `decided_on`。改獎勵就升 `reward_spec` 的版本 |
| `data/trainingground/` | generator spec 改了要升 version（episode 的世界由 `generator:version:seed` 決定）；`cem_junction.json` 由 `scripts/dev/train_cem.py` 重產（約 4 分鐘），acceptance 會在五個測試 seed 上重跑它 |
| 測試模組名稱 | tests/ 沒有 `__init__.py`，同名的 `test_*.py` 會讓整套收集停下 |
| UI 路由的 404 | 只有 `NoSuchRun` 是 404；其他例外是 500。不要用 LookupError（KeyError 是它的子類） |
| 世界生成的錄音 | `data/worldgen/recordings/` 以 sha256(messages + schema) 為鍵。改 `worldgen/extract.py` 的 prompt、`sites.json` 的 aliases / description 或 schema，錄音全部失效、驗收紅；那等於開新的 criteria 版本並重跑三個模型 |
| 世界生成的模型 | 只能是 `data/worldgen/models.json` 登記、鐵律五項都為 true 的 open-weights 模型；權重不進 repo。`src/` 出現封閉 API 的 import、主機或相依，守護測試就紅 |
| 換行 | `.gitattributes` 讓所有檔案以 LF checkout；歷史資料與錄音以 sha256 / 位元比對，不要改掉 |

---

## 6. 送 PR 前

```bash
python3 -c "import skyvault.your_module"          # output/ 有東西冒出來就是有副作用
grep -rn "open(" tests/                            # 指向 output/ 的都要改
python3 scripts/dev/run_scenario.py                # 然後真的打開產生的檔案讀一次
python3 -m pytest tests/ -q
ruff check . && black --check src/ tests/ scripts/
python3 -m mypy src/
python3 scripts/dev/export_schemas.py && git status src/skyvault/schemas/   # 改過契約就要有變動
skyvault serve & skyvault run military_urban_001/v0.2   # 系統本身還能從空資料夾跑起來
cd /tmp && python3 -m pytest ~/SKYVAULT/tests -q   # 換個目錄再跑一次
git diff                                           # 註解掉的除錯碼、死變數，推之前刪掉
```

第三行是重點：**「檔案存在」和「檔案內容正確」是兩回事。**

這些檢查 CI 也會在乾淨環境再跑一次（[`.github/workflows/ci.yml`](../.github/workflows/ci.yml)）。**「測試過不過」以 CI 為準**，本機結果只是參考 —— 本機可能留著舊的 `output/`，也可能裝著另一個環境的工具。

---

## 7. 這個專案怎麼運作

工作以 **phase** 為單位，順序照 [`plan/README.md`](plan/README.md) 的重排序版本，不照編號。

每個 phase 開設時：

```text
1. 規格已在 docs/plan/phase<N>_<name>.md
2. 建 milestone：Phase <N> — <名稱>
3. 開 issue，固定十二節，第 11 節 Final Done Criteria 是驗收的唯一依據
4. 先 commit fixture，再寫程式
```

**單一工作者時，一個 phase 只開一份 issue**，Frozen Shape / Frozen Interface 寫在它的第 6 節，不拆 section、不另開共同基準 issue。範例：[#17](https://github.com/XRainimatorX/SKYVAULT/issues/17)（Phase 1，19 條）、[#19](https://github.com/XRainimatorX/SKYVAULT/issues/19)（Phase 2，17 條）、[#20](https://github.com/XRainimatorX/SKYVAULT/issues/20)（Phase 3，18 條）、[#21](https://github.com/XRainimatorX/SKYVAULT/issues/21)（Phase 7，19 條）、[#22](https://github.com/XRainimatorX/SKYVAULT/issues/22)（Phase 8，18 條）、[#23](https://github.com/XRainimatorX/SKYVAULT/issues/23)（Phase 9，17 條）、[#24](https://github.com/XRainimatorX/SKYVAULT/issues/24)（Phase 10，18 條）、[#25](https://github.com/XRainimatorX/SKYVAULT/issues/25)（Phase 17，17 條）、[#26](https://github.com/XRainimatorX/SKYVAULT/issues/26)（Phase 13，18 條）、[#27](https://github.com/XRainimatorX/SKYVAULT/issues/27)（Phase 18，18 條）、[#28](https://github.com/XRainimatorX/SKYVAULT/issues/28)（Phase 5，16 條）、[#29](https://github.com/XRainimatorX/SKYVAULT/issues/29)（Phase 6，17 條）、[#30](https://github.com/XRainimatorX/SKYVAULT/issues/30)（Phase 11，19 條）、[#31](https://github.com/XRainimatorX/SKYVAULT/issues/31)（Phase 12，17 條）、[#32](https://github.com/XRainimatorX/SKYVAULT/issues/32)（Phase 14，16 條）、[#33](https://github.com/XRainimatorX/SKYVAULT/issues/33)（Phase 15，16 條）、[#34](https://github.com/XRainimatorX/SKYVAULT/issues/34)（Phase 16，16 條）、[#35](https://github.com/XRainimatorX/SKYVAULT/issues/35)（Phase 19，16 條）、[#36](https://github.com/XRainimatorX/SKYVAULT/issues/36)（Phase 20，16 條）、[#37](https://github.com/XRainimatorX/SKYVAULT/issues/37)（Phase 21，14 條）、[#38](https://github.com/XRainimatorX/SKYVAULT/issues/38)（Phase 22，16 條）、[#39](https://github.com/XRainimatorX/SKYVAULT/issues/39)（Phase 23，10 條）、[#40](https://github.com/XRainimatorX/SKYVAULT/issues/40)（Phase 24，16 條）、[#41](https://github.com/XRainimatorX/SKYVAULT/issues/41)（Phase 25，14 條）、[#42](https://github.com/XRainimatorX/SKYVAULT/issues/42)（Phase 26，20 條）。

設計依賴現有系統的行為時，**開設前先量**，把數字寫進 issue 第 1 節（Phase 9 回顧改法 4）。

第 6 節開頭先列規格矛盾與決定（Phase 1 回顧改法 3）；Frozen Interface 的每個函式附一行行為，不只寫簽名（Phase 2 回顧改法 2）。每個步驟 commit 前，對照第 6 節檢查這一步新增的公開函式 —— **簽名與語意分開對照**（Phase 3 回顧改法 3）。拆步驟時寫下每一步結束時哪些測試是綠的；寫不出來就和下一步合併（Phase 3 回顧改法 4）。

**多人平行開發時**，每個 section 一份 issue，另開一份共同基準 issue，**同時凍結資料形狀與函式簽名** —— Phase 4 的 [#9](https://github.com/XRainimatorX/SKYVAULT/issues/9) 只凍了資料形狀，結果三組的介面對不上。範例：[#7](https://github.com/XRainimatorX/SKYVAULT/issues/7)、[#8](https://github.com/XRainimatorX/SKYVAULT/issues/8)。

---

## 8. 文件放哪

判準只有一條：**這份文件會不會因為程式碼改動而過期？**

```text
會過期   →  放 repo，跟程式碼一起改、一起 review
不會過期 →  放哪都行
```

目前的配置：

```text
README.md              路標，不放技術細節
docs/architecture.md   系統怎麼運作（會隨程式碼改）
docs/handoff.md        這份
docs/phases/           各階段的凍結紀錄（寫完就不改）
                       phase4_tactical_slice.md 是 Phase 4 結束時的
                       完整技術文件，1510 行，未刪節
docs/plan/             每個 phase 的原文規格（抽自上傳的規劃文件，寫完就不改）
docs/spec/             契約的現行規格（會隨程式碼改）
docs/decisions/        ADR，寫完就不改
docs/postmortems/      回顧，寫完就不改
GitHub Issues          任務規格與驗收
GitHub Wiki            Phase 0 原稿的存檔，不再更新
```

**wiki 不要拿來放技術文件。** 它是獨立的 git repo，不會出現在任何 PR diff 裡，所以沒有任何機制能逼人更新它 —— 它現在停留在 Phase 0，就是這個原因。

---

## 9. 下一步

**roadmap 的二十一個 Phase 與之後的 Phase 21–26 已完成**（Phase 0–26）。Phase 22 起，**SKYVAULT 2.0 以兩份創始文件驗收**：`skyvault acceptance` 逐條檢查《Long-Term Framework & Formal Spec》（§0 九條、§2–§18 契約逐欄、§21 Phase A–J）與《SKYVAULT Definition》（Ⅰ–Ⅸ），開發計劃的 15 / 14 / 6 / 5 作為回歸（目前 ACCEPTED，output/v2/acceptance.md）—— 之後任何變更都應該讓它保持 ACCEPTED（CI 的 Full v2 acceptance 與 SKYVAULT on its own 步驟會擋）。

兩份創始文件的原文不在 repo（使用者的決定）；它們對系統的要求以可執行的形式存在：`data/v2/spec_acceptance.json`（每條附章節）、`src/skyvault/acceptance/spec_fields.py`（原文範例的欄位）、`failure/taxonomy.py`（§14.2）、`virtualtest/conditions.py`（Definition Ⅶ）、`interface/systems.py` 的 `RETURNS`（§9.2）。改契約前先看這幾個檔。

**下一步（2026-12-04 使用者定的順序）見 [`plan/next_phases.md`](plan/next_phases.md)：真實世界輸入 + 歷史資料（Phase 24，已完成）→ 重寫路線圖（`plan/roadmap_v3.md`，已完成）→ 資料產生器（Phase 25，已完成）→ 世界生成（Phase 26，已完成；使用者的四個答案與[帝國 AI 來源規則](plan/imperial_ai_rules.md)寫在 ADR 028）。之後照路線圖 v3：Phase 27 起，每個 Phase 開工前對照帝國 AI 來源規則（路線圖第 5 節）。**

之後的變更先讀：

```text
docs/plan/imperial_ai_rules.md            帝國 AI 來源規則（使用者原文，凍結）：只用可下載、可修改、可本地運行、可再訓練、可替換的模型
docs/phases/phase26_world_generation.md   世界生成、三個 open-weights 模型的基準結果、送審的行為
docs/decisions/028_world_generation.md    草稿 + 範本、模型層與守護、信心公式、分支、審核、微調紀錄
docs/phases/phase25_training_ground.md    訓練場、獎勵的一次失敗、學得動的判定、一萬個 episode
docs/decisions/027_training_ground.md     學習者席位、介面、獎勵規格、generator、produce、CEM
docs/plan/roadmap_v3.md                   Phase 25–32 的路線圖；第 5 節是帝國 AI 來源規則的符合程度與差距
docs/phases/phase24_real_world_input.md   GIS、FMU、五份歷史資料、驗證結果（兩個 not validated）
docs/decisions/026_real_world_input.md    geo_reference、co-simulation、criteria 與校準規則、real_world 驗收
docs/postmortems/phase24.md               回顧：差距在結構；推送前收集整套、乾淨 venv
docs/phases/phase23_evidence_anchored.md  城市係數的來源、行為改變（舊 → 新）、敏感度分析
docs/decisions/025_evidence_anchored_coefficients.md  登記檔、可信度三級、錨點、產能、敏感度的判定
docs/phases/phase22_spec_grounded.md      第 4 節（這一輪發現的問題）與第 6 節（已知限制）
docs/postmortems/phase22.md               回顧：驗收來源要回到最上游的文件；mid-run 改檔與安裝路徑的教訓
docs/decisions/024_spec_grounded.md       §3.3 / §2 格式與 compiler、§8.3 評估、§10.4 服務、NEXUS mission、三角包、驗收
docs/decisions/023_standalone.md          skyvault 指令、library 與三個環境變數、系統基線、介面讀服務
docs/reviews/2026-11-09_code_review.md    world service 的並行、治理與授權：十項修正
tests/layers.py                           新的套件或頂層模組要不要給它一個 rank
```

城市的係數（Phase 23，ADR 025）：

```text
data/domains/city/rules.json         引擎執行的值（information_defaults、disaster_effects、time、recovery.rebuild）
data/domains/city/calibration.json   每個係數的來源、可信度、換算、範圍、重要度 —— 必須與 rules.json 一致（registry_problems）
data/domains/city/sensitivity.json   一次一個係數推到範圍兩端的結果；skyvault calibration --sweep 重算（約 5 分鐘）
```

改城市係數時：改 rules.json，同步 calibration.json，跑 `skyvault calibration --sweep --out data/domains/city/sensitivity.json`，把重要度抄回 calibration.json，再 `python scripts/dev/build_city_scenarios.py`。`test_the_committed_report_is_what_the_sweep_finds_now` 會擋住過期的報告。
