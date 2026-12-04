# 投資生態圈族譜 Dashboard（33 家＋跨實體總網路圖）

## 網址
- 總網路圖（主頁）：https://maxtrader0207.github.io/investment-ecosystem-map/Ecosystem_Network_Map.html
- 使用者指引（含網站功能地圖）：https://maxtrader0207.github.io/investment-ecosystem-map/guide.html
- 根網址 https://maxtrader0207.github.io/investment-ecosystem-map/ 會自動轉到總網路圖；各家 Dashboard 從圖上點進去

## 網站有什麼
- **總網路圖**：22 個區塊，包含本期結論、預警指標、關係網路圖、風險總覽、循環融資與現金缺口、付款高峰壓力測試、我的曝險、估值與風險、實體瓶頸、變動紀錄、跨實體一致性檢查等
- **單家 Dashboard**：每家公司一頁，六個分頁（族譜圖、資金循環、明細表、時間軸、曝險試算、財務快照）
- **使用者指引**：操作方式、燈號規則、名詞、限制與常見問題

## 檔案地圖
| 路徑 | 用途 |
|---|---|
| `data/<slug>/data.json` | 各家主資料（人工維護，唯一真實來源）；含節點、來源、財務、債務到期（`dues`、`debt`）、算力合約的電力容量（節點的 `pw`、`gw`）、合約取消條款（節點的 `cancel`、`cxInfo`） |
| `data/<slug>/pending.json` | 每週自動檢查到、還沒查證的新動態 |
| `data/<slug>/dismissed.json` | 查證後決定不收錄的項目（舊聞、不實、金額太小），格式同 pending 另加 `why`；每週檢查會比對這份清單、已收錄的事件與待確認，同一件事不再重複提報 |
| `data/extras.json` | 人工維護的補充資料：實體瓶頸、AI 相關營收、匯率（`fx`）等 |
| `apply_fx.py` | 依 `extras.json` 的 `fx` 匯率，把 `data.json` 裡以當地貨幣記錄的金額（`lc` 欄位）換算成美元，並重寫帶 `{fx:JPY}`、`{usd:JPY:32600}` 記號的說明文字（`noteTpl` 等）。改匯率只要改 `fx` 一處，再執行 `python apply_fx.py .` 並重建頁面；每週檢查也會先跑一次 |
| `notify_changes.py` | 開 GitHub Issue 通知（repo 擁有者會收到 email）：有公司燈號變動時；新動態檢查不完整時（API 餘額不足、金鑰失效，或一次 3 家以上查詢失敗）。流程本身失敗（測試沒過等）由 workflow 最後一步另外通知 |
| `data/changelog.json` | 每期的變動紀錄 |
| `docs/` | 產出的頁面（GitHub Pages 的來源） |
| `template.html`、`build.py` | 單家 Dashboard 的範本與建置 |
| `network_template.html`、`build_network.py` | 總網路圖的範本與建置（一致性檢查、資金閉環、風險分數都在這裡算） |
| `stress_module.html` | 付款高峰壓力測試的模組，建置時放進總網路圖 |
| `stress_src/` | 壓力測試的原始檔（`stress_standalone.html`）與轉換腳本（`embed.py`） |
| `guide_template.html` | 使用者指引的範本；公司清單與部分數字由建置自動填入 |
| `update_prices.py`、`check_updates.py`、`notify_changes.py` | 每週流程：更新現值、檢查新動態、燈號變動時開 Issue 通知 |
| `test_all.py` | 開啟每一頁做瀏覽器測試，有錯就不發布 |
| `.github/workflows/ecomap-weekly.yml` | 每週一早上由 Claude 的排程任務觸發（GitHub 自己的排程曾漏跑，已停用）；手動執行時可勾選「全部查詢」 |
| `data/check_state.json` | 每家公司上次成功查詢新動態的日期（自動維護）。每家隔週查一次、兩批輪流，剛公布財報（`fin.rep` 的日期在過去 8 天內）的公司當週必查；查詢失敗的不記錄，下週會重試。可用環境變數 `CHECK_EVERY_DAYS`、`CHECK_EARN_DAYS`、`CHECK_ALL=1` 調整 |
| 人事與治理的查證基準 | 美股公司（`meta.ticker` 為純英文字母，或 `meta.sec: true`）的人事與治理異動一律以 SEC Form 8-K 為準：每週檢查會要求找 Item 5.02／5.03／5.07／4.01／4.02 的 8-K，標題以「治理異動（8-K）：」開頭、日期用事件日、網址須為 sec.gov；查不到 8-K 的媒體報導標為「治理傳聞（未見 8-K）」。外國發行人與未上市公司可用 `meta.sec: false` 排除。 |

## 常用指令
```bash
# 重建一家公司
python3 build.py data/nvidia/data.json template.html docs/NVIDIA_Ecosystem_Capital_Map.html
# 重建總網路圖與使用者指引
python3 build_network.py network_template.html docs/Ecosystem_Network_Map.html "data/*/data.json"
# 改了壓力測試的原始檔之後，重新產生模組
python3 stress_src/embed.py stress_src/stress_standalone.html stress_module.html
# 測試全部頁面
python3 test_all.py docs
```

本專案為資訊整理，非投資建議。

---

# 投資生態圈 Dashboard 自動更新（第 14 項）

每週一自動搜尋各實體在資料截止日之後的新交易與公告，寫進 `data/<slug>/pending.json`，重建 Dashboard。新動態會出現在「投資委員會摘要」的「🔔 待人工確認」，**不會自動改正式資料**。

## 設定步驟
1. 建一個 repo，放入：`template.html`、`build.py`、`network_template.html`、`build_network.py`（從 skill 取出）、`stress_module.html` 與 `guide_template.html`（不在 skill 裡，從本 repo 取得）、`check_updates.py`、`.github/workflows/ecomap-weekly.yml`。
2. 每家實體一個資料夾：`data/intel/data.json`、`data/meta/data.json`……；輸出放 `docs/`，GitHub Pages 指向 `docs/`。
3. 到 repo 的 Settings → Secrets → Actions 新增 `ANTHROPIC_API_KEY`。
4. 到 Actions 分頁手動執行一次「投資生態圈每週檢查」確認可用。

## 確認流程
- 看到待確認項目後，請 Claude 用 skill 查證並更新該實體的 data.json（同時把 `meta.asOf` 改成新日期），再刪除或清空 `pending.json`。
- 重建時 build.py 會自動和舊版 HTML 比對，頁面上的「🔄 與上一版相比」就是這次變更。

## 注意
- 每家每週約 1 次 API 呼叫（含最多 6 次網路搜尋），費用依模型與搜尋次數計算。
- 搜尋結果仍可能有誤或漏抓，pending 只是線索，不是已查證資料。

## 總網路圖與一致性檢查
- 每週流程最後會重建 `docs/Ecosystem_Network_Map.html`，並列出「同一筆關係在不同實體檔金額對不上」的項目。
- 結果分三種：一致、已說明（節點有 `xnote` 說明差異原因）、待確認（需要查證後修正或補 `xnote`）。

## 上市持股現值自動更新
- 節點填了 `shares`（股數）與 `pxTk`（Yahoo 報價代號）後，`update_prices.py` 每週會抓最新收盤價重算 `val`，報酬倍數跟著更新；非美元報價會自動換匯，ADR 可用 `pxMult` 設換股比例。
- 只改現值相關欄位，不會動 `verified`（人工查證日）。取不到報價時維持原值並在執行摘要列出。
- 也可以離線執行：`python update_prices.py . --prices prices.json`。
- `costUnknown: true` 的節點（金額欄是申報市值、成本未揭露）只顯示現值，不算倍數。
- 一致性檢查新增「單邊」：一方有記金額關係、另一方完全沒有對應節點。

## 放上 GitHub Pages（不用再下載 zip）
1. 把整個資料夾推到一個 repo（`docs/`、`data/`、建置檔與範本、`stress_module.html`、`.github/workflows/`）。
2. repo 的 Settings → Pages → Source 選「Deploy from a branch」，Branch 選 `main`、資料夾選 `/docs`。
3. 網址是 `https://<帳號>.github.io/<repo>/`；`docs/index.html` 會自動轉到總網路圖，各家 Dashboard 從總網路圖點進去。
4. 之後每週一的流程會自動更新現值、檢查新動態、重建並提交 `docs/`，頁面跟著更新。
- repo 若設為公開，任何人都能看到頁面；要私有需 GitHub 付費方案的私有 Pages。

## 每次建置後的自動測試
- `test_all.py docs` 會開啟每一份 Dashboard 與總網路圖、切換所有分頁並點第一張卡片；有瀏覽器錯誤就讓流程失敗、不提交。

## 部分減持與已回收
- `soldPct`：已減持的百分比（例如 25）。報酬倍數改用剩餘部位的成本計算。
- `realized`：已回收金額（US$ 十億）。有填時倍數＝（現值＋已回收）÷ 成本。

## 跨實體資金閉環
- 總網路圖會把所有有金額的關係接成有向圖，自動找出 2–4 個環節的閉環，並標出金額最小的一段；每條閉環最多允許一段金額未揭露。
