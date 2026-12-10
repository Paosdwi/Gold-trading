# gold-trading

黃金（XAUUSD）交易情報系統與即時金價新聞網站。Public portfolio project — code, docs and reports only; no live trading, no credentials, no personal data.

## 專案一覽

| 資料夾 | 內容 |
|---|---|
| `trading-intelligence/` | XAUUSD 交易情報、技術分析、量化回測、風控計算器、交易日誌與自動化報告模板（Python 3.12 標準函式庫） |
| `gold-news-website/` | 影響金價的新聞網站原始碼：即時 XAU 現貨價、COMEX 期貨走勢、GLD / UUP / TLT 連動報價、繁體中文新聞串流與「細微變化雷達」（TypeScript + React 前端、後端 actions、Drizzle + SQLite） |

## 交易設定（摘要）

- 商品：XAUUSD 黃金（Vest Market GOLD-PERP）
- 資金：$2,500（Vest Instant 帳戶）
- 風控：單筆 $10（0.4%）、每日最多虧 $20（虧 2 筆停手）、總硬上限 $100（賠滿帳戶結束）
- 策略：ICT + SNR，輔以裸 K N 字形（推動—回撤—推動）與 ABC 抓轉折模型
- 目標：盈虧比 ≥ 1:2、勝率 50%+（目標值，非保證）

## 快速開始

```bash
# 交易情報系統
cd trading-intelligence
python3 data/fetch_xauusd.py
python3 analysis/technical.py
python3 risk/position_sizer.py --balance 2500 --risk-usd 10 --sl 5

# 新聞網站（需 Bun）
cd gold-news-website
bun install
bun run dev
```

## 注意事項

- 本倉庫不下單、不保證獲利；回測樣本小（見 `trading-intelligence/TEST_RESULTS.md`），結果不可解讀為策略有效性的證明。
- 行情來源為公開 API（gold-api、Yahoo Finance GC=F），與交易平台即時價可能有落差與延遲，下單前以平台價為準。
- 新聞網站的即時刷新與資料庫原本跑在託管環境上，單純把原始碼 clone 下來不會自動有同樣的排程刷新；部署方式見 `gold-news-website/README.md`。
