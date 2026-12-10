# Project Trading Intelligence — 系統架構（第一版）

> 建立日期：2026-12-10（台灣時間 UTC+8）
> 商品：XAUUSD 黃金｜資金：2,500 USD（2026-12-10 使用者確認正確，使用前請再確認最新餘額）
> 平台：Vest Market（2026-12-10 使用者確認改用；原 MT5 / TradingView 不再為主）
> 策略：ICT、SNR｜週期：D1、H4、H1、M15、M5、M1｜目標 R:R ≥ 1:2、目標勝率 ≥ 50%
> 風險參數：**已確認（2026-12-10 使用者選定，以此為準）** — 單筆 $10（0.4%）、每日虧損上限 $20（0.8%，虧 2 筆即停手）、總硬上限 $100（4%，賠滿即帳戶結束）、每日最多 10 筆（上限仍有效，但每日 $20 才是實際 binding 的限制）、禁馬丁格爾及無限制攤平。舊「連虧 3 筆停手」已被每日 $20 取代（2 筆先停），不再並列兩套衝突的停手規則。舊暫定值單筆 0.8%／每日 2%／每週 5% **已作廢，不得用於實盤 sizing**。
> 核心原則：不捏造價格、回測結果或訊號；不保證獲利；缺乏證據時明說無法判斷；沒有機會就建議觀望；未經授權不得下單、修改持倉或轉移資金；初期僅用唯讀資料及模擬環境。

## 1. 系統總覽

```
公開市場資料（唯讀）
  ├─ gold-api.com  XAU 現貨價 ──────────┐
  └─ Yahoo Finance GC=F COMEX 黃金期貨 ─┤（代理 XAUUSD，有基差）
                                          ▼
                          data/fetch_xauusd.py
                                          ▼
                          data/raw/*.json / *.csv（原始資料，含來源與時間戳）
                    ┌────────────┼────────────┐
                    ▼            ▼            ▼
        analysis/technical.py  risk/position_sizer.py  backtest/backtest_ict_snr.py
        （ICT/SNR 技術分析）    （部位計算＋Vest 檢查） （規則回測，樣本外切分）
                    └────────────┼────────────┘
                                 ▼
              reports/*.md（情報報告）＋ journal/trade_log.csv（交易日誌）
                                 ▼
              automation/*.md（情報自動化模板：每日／倫敦盤前／紐約盤前／
                               數據前提醒／週六績效報告）
```

所有時間一律為台灣時間（UTC+8）。交易時段換算使用 Python `zoneinfo`，自動處理美東 EST/EDT 與倫敦 GMT/BST 夏令轉換（見 §5）。

## 2. 模組清單

| 模組 | 檔案 | 狀態 | 功能 |
|---|---|---|---|
| 資料抓取 | `data/fetch_xauusd.py` | ✅ 已實作並實測通過 | gold-api 現貨價 + Yahoo GC=F OHLCV（D1/H4/H1/M15；H4 由 1h 聚合），存 `data/raw/`，附來源、抓取時間、資料時間戳；Yahoo 429 重試 2 次、失敗 fallback 與明確錯誤 |
| 技術分析 | `analysis/technical.py` | ✅ 已實作並實測通過 | Market Structure、BOS/CHoCH（swing high/low，預設 N=5）、Liquidity Sweep、FVG、Order Block、Premium/Discount（0.5 Equilibrium）、SNR、Previous Day High/Low、三盤區間；同時輸出多頭／空頭／觀望三情境與成立／失效條件；資料不足時輸出「無法判斷」 |
| 風控計算 | `risk/position_sizer.py` | ✅ 已實作並實測通過（2026-12-10 更新為已確認風控；晚間改為 Vest USD 名目制為主） | Vest USD 名目制（`--notional --price`）：依風險 USD 與停損距離算盎司數、名目金額、保證金（25x／TLL 3x）、來回成本（Taker 0.0025%＋點差快照 $0.70）與分潤後實拿；lot 制（1 lot = 100 oz）僅供對照；已確認上限檢查（單筆 $10、每日 $20、總硬上限 $100）；輸出距離爆倉還剩多少 USD、還能承受幾筆連虧 |
| 交易日誌 | `journal/trade_log.csv`、`journal/README.md` | ✅ 已建立 | 20 欄日誌（含 `is_example` 標記，現有 2 列皆為範例、非真實交易）；README 含填寫規範、R 倍數計算、可直接執行的每週六績效報告模板 |
| 回測 | `backtest/backtest_ict_snr.py` | ✅ 骨架已實作並實測，結果不可靠（見 §6） | ICT+SNR 可程式化規則、點差／滑價／手續費參數、70/30 樣本外切分、禁未來函數（下一根開盤進場）；Win Rate、R:R、Expectancy、Profit Factor、Max Drawdown、Sharpe、最大連虧、MAE/MFE、時段績效 |
| 情報自動化模板 | `automation/*.md` | ✅ 模板已建立（優先項目） | 每日情報、倫敦盤前計畫、紐約盤前更新、重大數據前 30 分鐘提醒邏輯、每週六績效報告模板 |
| 架構文件 | `SYSTEM_ARCHITECTURE.md`（本檔） | ✅ | 系統架構、資料流、限制 |
| 測試紀錄 | `TEST_RESULTS.md` | ✅ | 各來源測試時間、回傳摘要、程式執行結果、未完成清單 |
| 後續計畫 | `NEXT_STEPS.md` | ✅ | 開發計畫與排程建議（排程由主代理經使用者確認後建立，本系統不自行建立 cron） |

## 3. 資料流與資料來源

### 3.1 已驗證可用的來源（2026-12-10 實測）

| 來源 | 用途 | 實測結果 | 限制 |
|---|---|---|---|
| gold-api.com `https://api.gold-api.com/price/XAU` | XAU 現貨價（快照） | ✅ 成功。2026-12-10 17:24 台北時間抓取：3781.38 USD，`updatedAt` 2026-12-10T06:58:08Z（資料落後抓取時間約 2.5 小時） | 免費端點資料偏舊、無 OHLCV、無 prev close；不可當即時 tick |
| Yahoo Finance chart API `query1.finance.yahoo.com/v8/finance/chart/GC%3DF`（需 User-Agent） | GC=F（COMEX 黃金期貨）OHLCV，作為 XAUUSD 代理 | ✅ 成功。2026-12-10：regularMarketPrice 3789.4，當日高 3867.1、低 3777.1；D1 65 根（3mo）、1h 84 根（5d）、15m 330 根（5d）、H4 由 1h 聚合 22 根 | 期貨代理，與現貨有基差（當日約 8 USD）；有延遲、可能 429 限流；無即時 tick；Yahoo 無 4h interval |

### 3.2 已驗證不可用的來源

- **Stooq**：被 JS 驗證擋下，不可用。
- **metals.live**：回傳空白，不可用。
- **Yahoo `XAUUSD=X`**：回傳 No data found，不要用它當主來源。

### 3.3 宏觀情報來源（尚未建立自動抓取，見 §6）

Fed 利率、CPI、PPI、NFP、PCE、DXY、美債殖利率、地緣政治、各國央行黃金儲備、黃金 ETF 資金流、COT 持倉報告：目前無可靠即時來源已串接。第一版情報報告中這些項目一律寫「待查／無法確認」，不編數字。後續優先串接免費公開來源（例如 FRED、美國勞工統計局 BLS、CFTC COT、World Gold Council、SPDR 持倉揭露），需先逐一實測可用性。

## 4. Vest Market — 平台變更與限制（重要）

2026-12-10 使用者確認改用 **Vest Market**，不再以 MT5 / TradingView 為主。以下帳戶事實**已由使用者確認**：

- **Instant 帳戶，直接購買，不用考核、不用再考，賺到錢可直接出金。**
- **帳戶大小 $2,500 USD，總虧損上限 $100，賠 $100 帳戶就結束（即總回撤 4%）。**這確認了第三方 Instant 回撤區間（2–4%）的 4% 那一端。
- 仍待使用者提供（本系統不假設數字）：分潤比例、點差、手續費、資金費率（funding rate）、合約乘數、每日回撤上限。
- 以下「無 MT5／TradingView／API」的敘述仍為第三方說法，待使用者核實，但與已確認的帳戶事實不衝突：
  - Vest Markets 據稱為 USDC 保證金的永續合約交易所，使用自家網頁平台。
  - 據稱沒有 MT5、沒有 TradingView、沒有 API（funded 帳戶）。
  - 條款據稱說明所有帳戶都是模擬帳戶。

### 4.1 對資料串接的影響

| 原計畫 | 現況 |
|---|---|
| MT5 終端機／MT5 API 串接 | ❌ 無法串接（據稱 Vest 無 MT5）。MT5 仍可作為看盤輔助，但與 Vest 帳戶無關 |
| TradingView 串接／Webhook | ❌ TradingView 無公開免費 API；據稱 Vest 亦無 TradingView 整合。TradingView 僅能人工看盤 |
| Vest 官方 API 自動抓取持倉／下單 | ❌ 據稱無 API（funded 帳戶）。**自動下單目前不可行**，且未經授權本來就不得下單 |
| Vest 網頁平台 | ⚠️ 需人工登入操作；本系統無法自動讀取 Vest 帳戶餘額、持倉或成交紀錄，需使用者手動提供 |

### 4.2 對自動化通知的影響

- **價格觸及關鍵區域通知**：本系統無即時 tick、無 Vest 串接，只能以 gold-api / Yahoo 的延遲快照輪詢比對，**會有數分鐘至數小時延遲，且可能漏觸**。不可宣稱為即時警報。可靠做法是使用者在 Vest / TradingView 自設價格警報，本系統僅做盤前／盤後整理。
- **重大數據前 30 分鐘提醒**：邏輯與模板已建立（`automation/economic_calendar_watch.md`），但排程需由主代理經使用者確認後建立；提醒本身不含即時行情。
- **每日／盤前報告**：可自動化產生（模板已備），前提是排程與資料抓取正常運作。

### 4.3 已確認風控（2026-12-10 使用者選定，以此為準）

| 項目 | 已確認數字 | 說明 |
|---|---|---|
| 單筆風險 | **$10（0.4%）** | 需連虧 10 筆才賠滿 $100 |
| 每日虧損上限 | **$20（0.8%）** | 虧 2 筆即停手；僅為總額度 $100 的 20% |
| 總虧損硬上限 | **$100（4%）** | 賠滿即帳戶結束；連虧 5 天（每天賠滿 $20）才會觸及 |
| 每日交易筆數 | 最多 10 筆 | 上限仍有效，但每日 $20 才是實際 binding 的限制 |
| 1:2 止盈 | 一筆贏 **$20** | 停損 5 USD 時，止盈 10 USD |

新風控生存筆數對照（$100 ÷ 單筆風險）：$5／筆需 20 連虧才爆、**$10／筆需 10 連虧**、$20／筆（舊值）只需 5 連虧。

> ⚠️ **舊暫定風控已作廢**：單筆 0.8%（$20）= 總額度 20%，5 連虧爆掉；每日 2%（$50）= 總額度 50%；每週 5%（$125）已超過 $100 總上限。**以上三個數字不得再用於實盤 sizing**，本系統所有文件與程式皆已標註「已作廢」。
>
> **停手規則說明**：舊「連虧 3 筆停手」已被每日 $20 取代——以 $10／筆計，2 筆連虧即達 $20 上限，會比 3 筆先停手；本系統不再並列兩套衝突的停手規則，只以每日 $20 為準。
>
> **每日上限提醒**：每日虧損上限 $20 必須遠小於 $100 總上限，現行設定僅為其 20%，留有緩衝；任何一日不得以「還沒賠滿 $100」為由繼續交易。

回測對照：6 個月日線回測（12 筆交易）的 Maximum Drawdown 為 206.30 USD（7.97%），已超過 $100 總上限（詳見 `TEST_RESULTS.md`）——再次說明舊回測的虧損規模放在這個帳戶上是不可承受的，該回測樣本僅 12 筆，結果不可靠，僅供流程驗證。

## 5. 時間與夏令處理

- 全部報告與程式輸出使用台灣時間（UTC+8，`Asia/Taipei`）。
- 交易時段換算使用 Python `zoneinfo`，自動處理夏令：
  - **冬季（目前，2026-12-10）**：倫敦 GMT，開盤 16:00 台北時間；紐約 EST，開盤 22:30 台北時間；美國數據 08:30 ET = 21:30 台北時間。
  - **夏季**：倫敦 BST，開盤 15:00 台北時間；紐約 EDT，開盤 21:30 台北時間；美國數據 08:30 ET = 20:30 台北時間。
  - 倫敦盤：約 16:00–00:30 台北時間（冬季）；紐約盤：約 22:30–05:00 台北時間（冬季）；亞洲盤：約 07:00–15:00 台北時間。
  - 倫敦／紐約重疊（黃金波動高峰）：台北時間 21:00–00:00（冬季）／20:00–23:00（夏季）。
- `analysis/technical.py` 已實測夏令切換：2026-01-15（冬季）倫敦 16:00／紐約 22:30；2026-07-15（夏季）倫敦 15:00／紐約 21:30（台北時間）。

## 6. 可直接實作的功能 vs 目前技術限制

### ✅ 可直接實作（第一版已完成）

- 每日抓取 gold-api + Yahoo GC=F，存檔備查
- D1/H4/H1/M15 技術分析報告（三情境）
- 部位計算與已確認上限檢查（單筆 $10、每日 $20、總硬上限 $100，含 Vest 檢查）
- 交易日誌與每週六績效報告模板
- ICT+SNR 回測骨架與流程驗證
- 情報自動化模板（每日／倫敦盤前／紐約盤前／數據前提醒／週六報告）

### ❌ 目前技術限制（不得假裝已解決）

| 限制 | 說明 |
|---|---|
| 無 TradingView / MT5 官方 connector | TradingView 無公開免費 API；MT5 需券商帳號／終端機或 MetaAPI 等第三方服務 |
| 無 Vest API | 據稱 Vest 無 API（funded 帳戶），無法自動讀取帳戶、持倉或下單；所有 Vest 操作需人工在網頁平台進行 |
| 無即時 tick | gold-api 資料落後約 2.5 小時；Yahoo 有延遲且可能 429；價格觸及通知只能是延遲輪詢，不可稱即時 |
| 無付費數據 | DXY、美債殖利率、Fed/CPI/NFP 即時值、COT、ETF 資金流尚未串接；第一版報告中寫「待查／無法確認」 |
| 回測樣本不足 | 6 個月日線僅 12 筆交易（< 30 筆門檻），勝率 33.33%、Expectancy 約 -0.00 R/筆，結果不可靠，僅供流程驗證；未調參數 |
| H4 需聚合 | Yahoo 無 4h interval，H4 由 1h 聚合，邊界為台北時間 00/04/08/12/16/20 |
| M5/M1 未納入自動抓取 | Yahoo 1m/5m 資料量大且限流風險高，第一版僅抓到 M15；M5/M1 留待後續評估 |
| 無自動下單 | 初期僅唯讀資料及模擬環境；未經授權不得下單、修改持倉或轉移資金 |

## 7. 檔案結構

```
~/workspace/trading-intelligence/
├── SYSTEM_ARCHITECTURE.md          本檔
├── TEST_RESULTS.md                 實測紀錄
├── NEXT_STEPS.md                   後續開發計畫與排程建議
├── data/
│   ├── fetch_xauusd.py
│   └── raw/                        xauusd_spot_*.json、gcf_1d/1h/4h/15m_*.csv/.json
├── analysis/
│   └── technical.py
├── risk/
│   └── position_sizer.py
├── backtest/
│   └── backtest_ict_snr.py
├── journal/
│   ├── trade_log.csv
│   └── README.md
├── automation/
│   ├── daily_intelligence_template.md
│   ├── london_plan_template.md
│   ├── new_york_update_template.md
│   ├── economic_calendar_watch.md
│   └── weekly_report_template.md
└── reports/
    └── 2026-12-10_first_intelligence.md
```

## 8. 使用方式（快速上手）

```bash
cd ~/workspace/trading-intelligence
python3 data/fetch_xauusd.py                                   # 抓取最新行情
python3 analysis/technical.py --file data/raw/gcf_1d_20261210.csv --timeframe D1
python3 analysis/technical.py                                  # 預設用最新 15m 資料
python3 risk/position_sizer.py --notional --price 3793.1 --sl 5  # Vest 名目制：2,500 USD、單筆 $10、SL 5 USD → 2.00 oz、名目 $7,586、保證金 $303（25x）；加 --tll 時 3x 保證金 $2,529 超過帳戶
python3 risk/position_sizer.py --risk-usd 10 --sl 5 --daily-loss-usd 20  # 每日已虧 $20 時應停手（exit 1）
python3 backtest/backtest_ict_snr.py                           # 即時抓 Yahoo 6 個月日線回測
python3 backtest/backtest_ict_snr.py --file data/raw/gcf_1d_20261210.csv
```

## 9. 免責聲明

本系統為研究與情報工具，不構成交易建議，不保證獲利。所有分析為規則彙整，行情資料為延遲代理資料（GC=F 期貨），與 Vest 永續合約報價存在差異。交易前請自行確認風控與 Vest 帳戶規則。
