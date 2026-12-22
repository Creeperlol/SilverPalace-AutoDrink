# 咖啡工坊 小遊戲邏輯規格

整理自遊戲客戶端腳本（`pakchunk0_ScriptRelease-WindowsClient.pak`）與資料表（`pakchunk1-BaseTable-WindowsClient_7_P.pak`、`pakchunk84-ChineseTWText-WindowsClient.pak`）。

## 1. 狀態機與步驟定義

來源：`SMC_Common_CoffeeMake.lua`、`SMC_CM_CoffeeMakeHUD.lua`、`s_CSM_CM_CoffeeMakeProcessV2.lua`

| `CoffeeMakeProcessStepType` | 數值 | UI 步驟 | Widget / 腳本 | 觸發條件 |
|---|---:|---|---|---|
| `PreCountDown` | 10 | — | `UMG_CoffeeMake_CountDown` | 開場倒數（暫停主計時） |
| `SelectBeans` | 2 | Step1（咖啡豆&杯型） | `UMG_CoffeeMake_Round_Select_1` | 固定執行 |
| `AddIns` | 5 | Step2（配料選擇） | `UMG_CoffeeMake_Round_Select_2` | 固定執行 |
| `Grind` | 3 | Step3（布粉） | `UMG_CoffeeMake_QTE_1` | 僅 `P_CoffeeStage.NeedGrind == true` |
| `Foam` | 6 | Step4（牛奶打發） | `UMG_CoffeeMake_QTE_3` | 僅已選配料含 `bNeedFoam == true`（僅 `雪頂` `33630008`） |
| `Extraction` | 4 | — | `UMG_CoffeeMake_QTE_2` | V2 流程未使用 |
| `Match` | 9 | — | `UMG_CoffeeMake_Achievement` | 由 `SelectBeans:OnEnter` 原地呼叫 `ShowMatch` |
| `Settlement` | 8 | — | 結算頁 | `ElapsedMS >= TotalDurationMS`（或普通模式清完訂單） |

流程轉移：

```text
PreCountDown -> SelectBeans (Step1) -> AddIns (Step2)
  -> 若無任何進行中訂單匹配 -> SelectBeans (於 CheckOrderMatch 處重置連擊)
  -> 若匹配且 NeedGrind == true -> Grind (Step3)
  -> 若含雪頂 (bNeedFoam == true) -> Foam (Step4)
  -> SelectBeans (OnEnter 呼叫 CheckOrderMatch 正式移除訂單、計分與加時)
```

關鍵行為：
- 無盡關卡 `40000001` 與普通關卡 1–4 皆為 `NeedGrind = false`，因此 UI 由 Step2 直接跳至 Step4，不會出現 Step3。
- `AddIns` 完成時只呼叫 `FindCurResultAnyOrderMatched()`（不移除訂單）；真正扣單、加分與加時發生在回到 `SelectBeans:OnEnter` 的 `CheckOrderMatch()`。
- 若時間在 `Foam` 階段歸零，會直接觸發結算，該杯不計分。

## 2. 關卡與無盡模式規則

### 2.1 `P_CoffeeStage` 關卡總表

| 關卡 ID | 名稱 | 模式 | 初始時長 | `NeedGrind` | 刷單模板 | 三星條件（分 / 時間 ms / 連擊） | 風險值消耗 | 單次獎勵 `21100008` |
|---|---|---|---:|---|---|---|---:|---:|
| `40000001` | 繁忙時段營業 | 無盡 (2) | 45s | false | `2001` | — | 2 / 箱 | 2000 / 箱 |
| `33671001` | 入門指南 | 普通 (1) | 90s | false | `101` | 250 / 35000 / 2 | 4 | 4000 |
| `33671002` | 小杯、中杯、大杯？ | 普通 (1) | 120s | false | `102` | 350 / 35000 / 3 | 4 | 4000 |
| `33671003` | 奶與咖的交織 | 普通 (1) | 160s | false | `103` | 450 / 35000 / 3 | 6 | 6000 |
| `33671004` | 苦中亦有甜 | 普通 (1) | 160s | false | `104` | 550 / 45000 / 3 | 6 | 6000 |
| `33671005` | 大膽的新嘗試 | 普通 (1) | 160s | true | `105` | 600 / 50000 / 3 | 15 | 15000 |
| `33671006` | 一點小小的挑戰 | 普通 (1) | 240s | true | `106` | 750 / 60000 / 4 | 15 | 15000 |
| `33671007` | 理論與實踐 | 普通 (1) | 240s | true | `107` | 1000 / 65000 / 5 | 20 | 20000 |

### 2.2 無盡模式（`40000001`）時長與獎勵

- 初始總時長 `StageTime = 45000` ms（45 秒）；剩餘時間 `< 30000` ms 時倒數轉紅（`CountDownRedTimeMS = 30000`）。
- 每完成一張訂單執行 `TotalDurationMS += AddTotalDurationMS`，客戶端無上限。
- `ScoreRewardNum`：`500=1`、`1000=2`、……、`25000=50`（每 500 分一箱，最多 50 箱 / 消耗 100 點風險值）。
- 客戶端結算協定 `CS_REQ_COFFEE_FINISH_STAGE` 上報欄位為 `stage_id`、`total_score`、`index_star`（伺服器端校驗邏輯未包含於客戶端檔案）。

### 2.3 無盡刷單階段（`C_CoffeeOrderEndlessStage`，`Group = 101`）

- 場上 `ActiveOrderList` 不會同時出現重複 `OrderID`（`_AddActiveOrder` 會略過已存在 ID）。
- 當 `ActiveOrderList` 為空時，無視 `OrderPushMS` 立即補單。
- `_UpdateEndlessDifficulty` 於 `SpawnedOrderCount >= nextStage.StartOrderNum` 時進階，故實際區間如下：

| 階段 | 表定 `StartOrderNum` | 實際發出順序（`SpawnedOrderCount`） | `MaxPendingNum` | 訂單池 `PoolID` | 補單間隔 `OrderPushMS` |
|---:|---:|---|---:|---:|---:|
| 1 | 1 | 第 1–10 張（0–9） | 3 | `3001` | 9000 ms |
| 2 | 10 | 第 11–20 張（10–19） | 3 | `4001` | 8000 ms |
| 3 | 20 | 第 21 張起（20+） | 3 | `5001` | 11000 ms |

## 3. 原料、配料與無盡訂單池

### 3.1 咖啡豆（`P_CoffeeIngre`）

| ID | 名稱 |
|---:|---|
| `33620001` | 果香型 |
| `33620003` | 木香型 |
| `33620005` | 酒香型 |

### 3.2 配料與互斥組（`P_CoffeeAddIns`、`C_CoffeeAddInsGroup`）

| ID | 名稱 | `GroupID` | 單選 `bSingle` | `bNeedFoam` |
|---:|---|---:|---|---|
| `33630001` | 牛奶 | 1（基礎配料選擇） | false | false |
| `33630002` | 冰塊 | 1（基礎配料選擇） | false | false |
| `33630007` | 熱水 | 1（基礎配料選擇） | false | false |
| `33630003` | 經典香草 | 2（糖漿） | true | false |
| `33630004` | 馥郁榛果 | 2（糖漿） | true | false |
| `33630005` | 琥珀焦糖 | 2（糖漿） | true | false |
| `33630008` | 雪頂 | 3（雪頂） | true | true |

### 3.3 無盡模式訂單池（所有項目權重 `Weight = 1`）

`Pool 3001`（20 筆）：

| `OrderID` | 咖啡豆 | 杯型 | 配料 | 基礎分 | 時限 | 加時 |
|---:|---|---|---|---:|---:|---:|
| `33611029` | 果香型 | 任意 | 無 | 50 | 50s | +1.0s |
| `33611030` | 木香型 | 任意 | 無 | 50 | 50s | +1.0s |
| `33611031` | 酒香型 | 任意 | 無 | 50 | 50s | +1.0s |
| `33611032` | 果香型 | 小杯 | 無 | 100 | 60s | +1.5s |
| `33611033` | 果香型 | 中杯 | 無 | 100 | 60s | +1.5s |
| `33611034` | 木香型 | 中杯 | 無 | 100 | 60s | +1.5s |
| `33611035` | 木香型 | 大杯 | 無 | 100 | 60s | +1.5s |
| `33611036` | 酒香型 | 小杯 | 無 | 100 | 60s | +1.5s |
| `33611037` | 酒香型 | 大杯 | 無 | 100 | 60s | +1.5s |
| `33611038` | 果香型 | 任意 | 牛奶 | 100 | 60s | +1.5s |
| `33611039` | 木香型 | 任意 | 牛奶 | 100 | 60s | +1.5s |
| `33611040` | 果香型 | 任意 | 冰塊 | 100 | 60s | +1.5s |
| `33611041` | 酒香型 | 任意 | 冰塊 | 100 | 60s | +1.5s |
| `33611042` | 木香型 | 任意 | 熱水 | 100 | 60s | +1.5s |
| `33611043` | 木香型 | 任意 | 熱水 | 100 | 60s | +1.5s |
| `33611044` | 果香型 | 任意 | 馥郁榛果 | 100 | 60s | +1.5s |
| `33611045` | 果香型 | 任意 | 琥珀焦糖 | 100 | 60s | +1.5s |
| `33611046` | 木香型 | 任意 | 馥郁榛果 | 100 | 60s | +1.5s |
| `33611047` | 木香型 | 任意 | 經典香草 | 100 | 60s | +1.5s |
| `33611048` | 酒香型 | 任意 | 經典香草 | 100 | 60s | +1.5s |

註：`33611042` 與 `33611043` 條件相同，等價於 `木香型 + 熱水` 權重加倍。

`Pool 4001`（12 筆）：

| `OrderID` | 咖啡豆 | 杯型 | 配料 | 基礎分 | 時限 | 加時 |
|---:|---|---|---|---:|---:|---:|
| `33611050` | 果香型 | 小杯 | 牛奶 | 150 | 90s | +2.5s |
| `33611051` | 果香型 | 中杯 | 冰塊 | 150 | 90s | +2.5s |
| `33611052` | 木香型 | 中杯 | 牛奶 | 150 | 90s | +2.5s |
| `33611053` | 木香型 | 大杯 | 熱水 | 150 | 90s | +2.5s |
| `33611054` | 酒香型 | 小杯 | 熱水 | 150 | 90s | +2.5s |
| `33611055` | 酒香型 | 大杯 | 馥郁榛果 | 150 | 90s | +2.5s |
| `33611056` | 果香型 | 任意 | 牛奶+經典香草 | 150 | 90s | +2.5s |
| `33611057` | 果香型 | 任意 | 冰塊+琥珀焦糖 | 150 | 90s | +2.5s |
| `33611058` | 木香型 | 任意 | 熱水+馥郁榛果 | 150 | 90s | +2.5s |
| `33611059` | 木香型 | 任意 | 牛奶+經典香草 | 150 | 90s | +2.5s |
| `33611060` | 酒香型 | 任意 | 熱水+琥珀焦糖 | 150 | 90s | +2.5s |
| `33611061` | 酒香型 | 任意 | 冰塊+馥郁榛果 | 150 | 90s | +2.5s |

`Pool 5001`（12 筆）：

| `OrderID` | 咖啡豆 | 杯型 | 配料 | 基礎分 | 時限 | 加時 |
|---:|---|---|---|---:|---:|---:|
| `33611056`–`33611061` | 同 `Pool 4001` 後半 6 筆 | 任意 | 2 項（無雪頂） | 150 | 90s | +2.5s |
| `33611062` | 果香型 | 小杯 | 馥郁榛果+雪頂 | 200 | 120s | +4.0s |
| `33611063` | 果香型 | 中杯 | 經典香草+雪頂 | 200 | 120s | +4.0s |
| `33611064` | 木香型 | 中杯 | 經典香草+雪頂 | 200 | 120s | +4.0s |
| `33611065` | 木香型 | 大杯 | 琥珀焦糖+雪頂 | 200 | 120s | +4.0s |
| `33611066` | 酒香型 | 小杯 | 經典香草+雪頂 | 200 | 120s | +4.0s |
| `33611067` | 酒香型 | 大杯 | 琥珀焦糖+雪頂 | 200 | 120s | +4.0s |

## 4. 訂單匹配與 UI 動畫

來源：`s_CSM_CM_CoffeeMakeProcessV2.lua`、`c_UMG_CoffeeMake_Main.lua`、`c_UMG_CoffeeMake_Round_Select_1.lua`、`c_UMG_CoffeeMake_Round_Select_2.lua`

1. 比對順序：將 `ActiveOrderList` 依 `RemainingMS` 升冪排序，取第一張通過 `_IsOrderMatched` 的訂單。
2. `Cup`：訂單省略杯型（Lua 為 `nil`）時接受任何值，包含未選杯的預設值 `SelectedCupSizeIndex = 0`。
3. `IngreID`：必須完全相等。
4. `AddInsList`：為**子集檢查**（`OrderData.AddInsList ⊆ PlayerAddInsList`），非完全相等。訂單無配料需求時直接回傳 `true`；多選非雪頂配料仍可能通過，但可能提前匹配到剩餘時間較短且需求較少的訂單。
5. 提交條件：
   - Step1（`Round_Select_1`）：僅檢查 `SelectedIngreID ~= 0`，不強制選杯。
   - Step2（`Round_Select_2`）：允許空列表 `{}` 直接提交。
6. 卡片動畫時長（`AnimationDurationMap`）：
   - `List_In = 0.25s`（新訂單進場）
   - `List_Out = 0.33s`（逾時離場）
   - `Finish_Out = 1.58s`（完成離場）
7. 換單行為：`CheckOrderMatch` 會立即從 `ActiveOrderList` 移除完成訂單並開啟新的 Step1 介面（背景影片 `Step_Match_Success` 的 `FinishTimer` 為 `2.5s`，不阻擋選料 UI），因此在 `Finish_Out` 動畫期間直接讀取下一張卡片並操作符合遊戲邏輯。

## 5. 計分公式

來源：`It_CoffeeMakeScoreCalculatorV2.lua`、`p_coffeeconfig.json`

```text
FinalScore = math.floor(BaseScore * TimeCoeff * FeverCoeff)
```

- `TimeCoeff`（`OrderTimeScoreTier = "20=0.6#70=1#100=1.2"`，`Ratio = RemainingMS / OrderTime * 100`）：
  - `Ratio <= 20`：`0.6`
  - `20 < Ratio <= 70`：`1.0`
  - `70 < Ratio <= 100`：`1.2`
  - 其他（`RemainingMS <= 0`、`OrderTime <= 0` 或 `Ratio > 100`）：`1.0`
- `FeverCoeff`（於 `_OnOrderMatched` 中**先將 `ConsecutiveMatchCount + 1` 再計分**）：
  - 設定值：`FeverTriggerCount = 3`、`FeverStackMultiplier = 0.1`、`FeverMaxMultiplier = 1.5`（程式預設 fallback 為 `0.2` / `2.0`）。
  - 連擊 1–2：`1.0`
  - 連擊 3–6：`1.1`、`1.2`、`1.3`、`1.4`
  - 連擊 7+：`1.5`
  - 斷連條件：`order_timeout`、`order_mismatch`（歸零）。
- 最高倍率 `1.2 * 1.5 = 1.8x`：基礎 50 → `90`、100 → `180`、150 → `270`、200 → `360`。

## 6. Step4 牛奶打發（`QTE_3`）

來源：`c_UMG_CoffeeMake_QTE_3.lua`、`c_milksteaming.data`（`ID = 33640001`）

| 參數 | 表內原始值 | 實際運行值 |
|---|---:|---|
| `OscillationFrequency` | 250 | `(250 / 100) * 0.2 = 0.5 Hz`（角速度 `π rad/s`，週期 `2.0s`） |
| `ZoneChangeInterval` | 300 | `3.0s` |
| `PerfectZoneWidth` | 10 | 條高 `10%`（中心 `±5%`） |
| `GoodZoneWidth` | 20 | 條高 `20%`（中心 `±10%`） |
| `PerfectProgressGain` | 50 | `+50%` / 次（2 次 Perfect 完成） |
| `GoodProgressGain` | 34 | `+34%` / 次（3 次 Good 完成，102%） |
| `GameBeginTimer` | 常數 | `0.25s`（`OnShow` 後才進入 `Playing`） |
| `ClickCD` | 常數 | `0.15s`（間隔小於 150ms 會被拒絕） |
| `ZoneEdgeMarginRatio` | 常數 | `0.04`（目標區中心位於條高 `14%–86%`） |
| `CursorDampingRatio` | 常數 | `0.8` |

物理與判定：
- 指標為以 `PerfectZoneCenter` 為中心的阻尼正弦波：
  - 每幀 `phase += π * dt`
  - 每幀 `amp *= (1 - 0.8 * dt)`，並限制於 `min(CursorAmplitudeHardCap, _GetMaxAllowedAmplitude())`
  - `CursorMaxAmplitude = 0.20 * MaxHeight + 50`，`CursorAmplitudeHardCap = 2.5 * CursorMaxAmplitude`
- 每次未滿 100% 的點擊（不論命中或失敗）都會額外增加振幅：
  - `amp += CursorMaxAmplitude * (0.5 + math.random() * 0.5)`
- 失敗（`Hit_Fail`）不扣進度、不斷連擊。
- 輸入觸發差異：
  - Step1 / Step2 的空白鍵於 **Pressed** 觸發。
  - Step4（`QTE_3`）的空白鍵於 **Released**（`bIsTrigger == false`）觸發；滑鼠點擊按鈕則直接觸發。

連續物理模型與雙 Perfect 策略：
- 設奶泡條總高為 `H`（`MaxHeight`）、目標區中心為 `y_c`（`PerfectZoneCenter`），進入 `Playing` 狀態（`OnShow` 後 `0.25s`）時為 `t = 0`：
  - 角速度：`ω = π rad/s`（頻率 `0.5 Hz`，完整週期 `2.0s`，每 `1.0s` 過中心一次），相位 `φ(t) = φ_0 + πt`。
  - 振幅阻尼（高幀率近似指數衰減）：`A(t) = A_0 * exp(-0.8t)`。
  - 第 1 次未滿 100% 點擊（`t = t_1`）後振幅跳升：`A(t_1+) = min(A_cap, A(t_1-) + ΔA)`，其中 `A_max = 0.20 * H + 50`、`A_cap = min(2.5 * A_max, A_allowed)`、`ΔA ∈ [0.5 * A_max, 1.0 * A_max]`。
  - 分段軌跡：`y(t) = y_c + A(t) * sin(φ_0 + πt)`。
- Perfect 有效時間窗口：命中條件為 `|y(t) - y_c| ≤ 0.05 * H`，過零點附近小角度近似總寬度 `W ≈ 0.10 * H / (π * A(t))`（例：`A = 0.25H` 約 `127 ms`，`A = 0.50H` 約 `64 ms`）。
- 雙 Perfect 觸發策略（於 `3.0s` 換區前完成）：
  - **半週期過零雙點法**（標準穩定策略，耗時約 `1.25s–2.25s`）：第 1 下於過中心點（`φ = kπ`）觸發，第 2 下等待半週期 `1.0s` 於下一次過中心點（`φ = (k+1)π`）觸發；因 `sin((k+1)π) = 0`，不受第 1 下隨機振幅跳升影響。
  - **單次過零極速雙點法**（低振幅捷徑，最快約 `0.4s`）：令第 2 下落於正中心 `φ_2 = 0`、第 1 下提前 `ClickCD = 0.15s`（`φ_1 = -0.15π`）；若進場振幅滿足 `A(t_1-) ≤ 0.05 * H / |sin(-0.15π)| ≈ 0.11 * H`（實作中以有效內縮半寬與實際冷卻時間計算），即可在同一次過零內連拿兩次 Perfect；否則自動退回半週期過零雙點法。
- 輸入觸發校準：使用空白鍵操作 Step4 時應預先送出 `KeyDown`，並於目標時刻精準送出 `KeyUp`，避免固定按住時間（`hold`）額外吃掉延遲；若改用滑鼠點擊按鈕則於按下即刻觸發。

## 7. Step3 布粉（`QTE_1`，僅普通關卡 5–7）

來源：`c_UMG_CoffeeMake_QTE_1.lua`、`Step_CSM_CM_Grind.lua`、`p_coffeeconfig.json`

- 目標時間 `GrindExactTime = 2000` ms（2.0s）；`GrindTotalTime` 未配置於表內，fallback 為 `3.0s`。
- 判定區間：`Perfect`（`Result = 3`）為 `2.0 ± 0.1s`；`Great`（`Result = 2`）為 `2.0 ± 0.5s`；其餘為 `Good`（`Result = 1`）。
- `Step_CSM_CM_Grind` 在 `Result == 3` 時會將 `ProcessData.FeverMultiplier += 0.2`，但 `It_CoffeeMakeScoreCalculatorV2` 未讀取此欄位，實際倍率仍僅由 `ConsecutiveMatchCount` 決定。

## 8. 對本工具實作的參考重點

- `任意杯` 訂單可略過點杯動作，選完咖啡豆後直接按空白鍵進入 Step2。
- 牛奶打發採用精準或黃區判定並配合 `0.15s` 冷卻與 **Key Release** 時機，避免無效點擊持續加大振幅；理想情況 2 次 Perfect 即可結束（含開場 `0.25s` 約 `0.4s` 起）。
- 換單動畫 `Finish_Out` 固定為 `1.58s`（`List_In = 0.25s`、`List_Out = 0.33s`），可用於校準讀取與等待參數。
- 無盡模式 `25000` 分即達 50 箱獎勵上限（消耗 100 點風險值）。
