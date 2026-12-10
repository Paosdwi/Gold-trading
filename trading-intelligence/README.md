# Trading Intelligence — XAUUSD

黃金（XAUUSD）交易情報、技術分析、量化研究、風控與交易日誌系統。Python 3.12，只用標準函式庫。

## 結構

| 路徑 | 內容 |
|---|---|
| `data/fetch_xauusd.py` | 抓取 gold-api 現貨價 + Yahoo Finance GC=F OHLCV（D1/H4/H1/M15） |
| `analysis/technical.py` | Market Structure、BOS/CHoCH、Liquidity Sweep、FVG、Order Block、Premium/Discount、SNR、PDH/PDL、三盤區間；輸出多頭／空頭／觀望三情境 |
| `risk/position_sizer.py` | 以損定倉計算器（Vest Instant 模式：單筆 $10、每日 $20、總上限 $100） |
| `backtest/backtest_ict_snr.py` | ICT + SNR 規則化回測骨架（含價差、滑價、70/30 樣本外切分） |
| `journal/` | 交易日誌 CSV + 週績效報告說明 |
| `automation/` | 每日 08:00 情報、15:00 倫敦盤計畫、21:00 紐約盤更新、週六績效報告的模板 |
| `reports/` | 已產出的情報報告 |
| `jianghe_complete_logic.md` | 交易員江河方法的完整邏輯整理（裸 K、N 字形、ABC 模型、左／右進場、以損定倉、動態離場） |

## 風控（已確認）

資金 $2,500（Vest Instant）：單筆 $10（0.4%）、每日最多虧 $20（虧 2 筆停手）、總硬上限 $100。舊暫定值 0.8% / 2% / 5% 已作廢。

## 執行

```bash
python3 data/fetch_xauusd.py
python3 analysis/technical.py
python3 risk/position_sizer.py --balance 2500 --risk-usd 10 --sl 5
python3 backtest/backtest_ict_snr.py
```

## 誠實聲明

- 6 個月日線回測只有 12 筆交易、勝率 33.33%、Profit Factor 0.79，樣本不足，不可解讀為策略有效或無效。
- 江河方法高度主觀，來源資料沒有可驗證的勝率、盈虧比與最大回撤，請當作決策流程與紀律框架，不是已驗證的優勢。
- 本系統不下單、不保證獲利。
