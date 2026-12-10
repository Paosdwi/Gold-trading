# -*- coding: utf-8 -*-
"""
backtest_ict_snr.py -- XAUUSD ICT + SNR 回測骨架（Project Trading Intelligence）
================================================================================
僅用 Python 標準函式庫（Python 3.12）。不連接實盤、不下單。

資料來源（已驗證）：
    Yahoo Finance chart API，GC=F（COMEX 黃金期貨，XAUUSD 的代理商品），
    需帶 User-Agent。XAUUSD=X 經驗證不可用，故不使用。
    例：https://query1.finance.yahoo.com/v8/finance/chart/GC%3DF?range=6mo&interval=1d
    未指定 --file 時，程式會即時向 Yahoo 抓取 GC=F 過去 6 個月日線（僅讀取、不寫檔）。

重要提醒：GC=F 是期貨代理資料，不代表 Vest Market 永續合約的點差、滑價與資金費率。
回測成本（點差／滑價）為固定假設，資金費率未計入；實盤成本須以 Vest 帳戶實際報價為準。

平台（2026-12-10 使用者確認改用 Vest Market，不再以 MT5/TradingView 為主）：
    已確認事實（2026-12-10）：Vest Markets Instant 帳戶，直接購買，不用考核，
    賺到錢可直接出金；帳戶大小 $2,500，總虧損上限 $100（4%），賠滿即帳戶結束。
    分潤：使用者表示約 95% 歸使用者，待在出金畫面核實（非官方確認數字）。
    以下說法仍為第三方評測，待核實：據稱 Vest 為 USDC 保證金的永續合約交易所，
    用自家網頁平台，沒有 MT5、沒有 TradingView、沒有 API（funded 帳戶）；
    且其條款稱所有帳戶都是模擬帳戶。
    點差、手續費、資金費率、合約乘數、每日回撤上限：待使用者提供，本程式不編數字。

核心原則：
    * 不捏造價格、回測結果或訊號；不保證獲利。
    * 缺乏證據時明說無法判斷；樣本數不足時明確標示結果不可靠。
    * 初期僅用唯讀資料及模擬環境。

禁止未來函數（Look-ahead Bias）——硬性規則：
    * 訊號只能用「當根 K 線收盤前已知」的資料計算（即第 i 根收盤價確認後才產生訊號）。
    * 進場價一律用「下一根 K 線的開盤價」（第 i+1 根 open），絕不用第 i 根收盤價
      或第 i+1 根收盤價當作進場價。
    * 停損／停利是否觸發，只能用進場之後的 K 線（第 i+1 根起）的高低價判斷。
    * Swing 高低點、Premium/Discount、結構方向，全部只用訊號根之前（含當根）
      的 K 線計算。

ICT + SNR 規則（寫死在程式中，見下方 RULES 與函式註解）：
    R1 高週期方向（HTF Bias）：以最近 N_RANGE 根 K 線的最高價／最低價定義區間，
       均衡價 Equilibrium = (區間高 + 區間低) / 2。
       收盤價在均衡價之上為 Premium（偏空，只找做空機會），
       在均衡價之下為 Discount（偏多，只找做多機會）。
    R2 市場結構（Market Structure）：收盤價突破前 N_RANGE 根區間高＝看多結構轉強（BOS 上）；
       收盤價跌破前 N_RANGE 根區間低＝看空結構轉強（BOS 下）。結構僅作方向輔助，
       不單獨觸發交易。
    R3 流動性掃蕩（Liquidity Sweep）：做多＝當根最低價跌破前 N_SWEEP 根的最低價
       （掃掉下方流動性），但收盤價收回該低點之上（Sweep + Reclaim）；
       做空反向對稱。掃蕩必須發生在 Discount（做多）／Premium（做空）區域。
    R4 進場區（FVG / Order Block 代理）：因目前輸入為日線，真正的 M15/H1 FVG 與
       Order Block 無法在日線上精確還原，本程式以「掃蕩根 K 線的高低區間」作為
       OB 代理區：下一根開盤價必須落在掃蕩根的高低區間內才進場，否則放棄。
       【誠實標註】這是日線資料下的簡化代理，非真正的 FVG/OB 確認；
       取得 M15/H1 資料後應改為 FVG 缺口回補／OB 區域確認。
    R5 停損（SL）：放在掃蕩極值之外固定緩衝 BUFFER_USD（預設 2.00 USD）。
       做多 SL = 掃蕩根最低價 - 緩衝；做空 SL = 掃蕩根最高價 + 緩衝。
    R6 停利（TP）：固定 1:2 R:R。R = |進場價 - SL|，TP = 進場價 ± 2R。
    R7 交易時段：只在倫敦開盤前後（台北時間 15:00–17:00，註：倫敦夏令時約 16:00，
       此處取寬鬆窗口）與倫敦／紐約重疊時段（台北 21:00–00:00）交易；
       亞洲盤（台北 08:00–15:00）只觀察、不交易。
       【誠實標註】日線資料沒有盤中時段資訊，時段篩選在日線模式下無法執行，
       程式會明確標示「D1-無法判定時段」並略過時段篩選；只有在輸入為
       H1/M15 等盤中週期 CSV 時才真正執行時段篩選。
    R8 最大持有：10 根 K 線未觸及 SL/TP，於第 10 根收盤價平倉（時間出場）。

資金與風險參數（2026-12-10 使用者確認，以此為準）：
    參考資金 2,500 USD（使用者於 2026-12-10 確認正確）。
    已確認新風控：單筆風險 $10（0.4%）、每日虧損上限 $20（0.8%，虧 2 筆即停手）、
    總硬上限 $100（4%）、每日最多十筆（上限仍有效，但每日 $20 才是實際 binding 的限制）、
    禁止馬丁格爾及無限制攤平。舊「連虧 3 筆停手」已被每日 $20 取代（2 筆先停）。
    舊暫定值單筆 0.8%／每日 2%／每週 5% 已作廢，不得用於實盤 sizing。
    本回測僅執行「單筆風險 $10」的部位規模計算，其餘風控為交易執行層規則，
    不在回測訊號邏輯內（回測報告中會逐項列出未執行原因）。
    歷史提醒：TEST_RESULTS.md §2.5 的回測使用舊 0.8%（$20）執行，數字保留不改寫；
    自本次更新起，預設改用已確認的 $10（0.4%）。

部位規模：
    1 手 XAUUSD = 100 盎司，價格每波動 1 USD ＝ 每手 100 USD。
    lots = 預定風險 USD / (|進場價 - SL| × 100)，無條件捨去至 0.01 手，
    最小 0.01 手。為避免 R 極小造成槓桿失控，設上限 1.00 手（觸及上限會在報告註記）。

成本（參數，可由 CLI 調整）：
    點差 spread（預設 0.35 USD）、滑價 slippage（預設 0.10 USD）、
    手續費 commission_per_lot（預設每手 0 USD）。
    做多：進場執行價 = 下根開盤價 + 點差 + 滑價；出場執行價 = 觸發價 - 滑價。
    做空：進場執行價 = 下根開盤價 - 點差 - 滑價；出場執行價 = 觸發價 + 滑價。
    手續費於平倉時自損益扣除。資金費率未計入（Vest 永續合約須另行確認）。

同一根 K 線同時觸及 SL 與 TP 的處理：保守假設先觸及 SL（以虧損計）。

用法：
    python3 backtest/backtest_ict_snr.py [--file <csv>] [--capital 2500]
        [--spread 0.35] [--slippage 0.10] [--commission 0] [--buffer 2.0]
    CSV 欄位：date,open,high,low,close[,volume]
    date 接受 YYYY-MM-DD 或 YYYY-MM-DD HH:MM:SS（視為 UTC 時間戳記後轉台北時間；
    若只有日期，視為該日收盤日）。輸出為中文報告（stdout）。
"""

from __future__ import annotations

import argparse
import csv
import re
import json
import math
import statistics
import sys
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ---------------------------------------------------------------------------
# 寫死的規則參數（ICT + SNR，見模組 docstring R1–R8）
# ---------------------------------------------------------------------------
N_RANGE = 20          # R1：Premium/Discount 區間 lookback（根數）
N_SWEEP = 10          # R3：流動性掃蕩參考的前 N 根最低／最高價
BUFFER_USD = 2.00     # R5：SL 放在掃蕩極值外的固定緩衝（USD）
RR_TARGET = 2.0       # R6：目標盈虧比 1:2
MAX_HOLD_BARS = 10    # R8：最大持有根數
RISK_PCT = 0.004      # 單筆風險 $10（0.4%，已確認，2026-12-10）；舊 0.8% 已作廢
CAPITAL_DEFAULT = 2500.0   # 參考資金 USD（2026-12-10 使用者確認正確）
SPREAD_DEFAULT = 0.35      # 點差 USD
SLIPPAGE_DEFAULT = 0.10    # 滑價 USD
COMMISSION_DEFAULT = 0.0   # 手續費 USD / 手
MAX_LOTS = 1.00       # 部位上限（手），防 R 極小導致槓桿失控
MIN_LOTS = 0.01
OZ_PER_LOT = 100.0    # 1 手 = 100 盎司
IN_SAMPLE_RATIO = 0.70     # 樣本外切分：前 70% K 線為樣本內，後 30% 為樣本外
MIN_TRADES_RELIABLE = 30   # 樣本數門檻：總交易 < 30 筆即標示樣本不足

# R7 交易時段（台北時間 UTC+8）。僅盤中資料適用。
SESSION_LONDON_OPEN = (15, 17)   # 倫敦開盤前後 15:00–17:00（含 15:00，不含 17:00）
SESSION_OVERLAP = (21, 24)        # 倫敦／紐約重疊 21:00–00:00
SESSION_ASIA = (8, 15)            # 亞洲盤 08:00–15:00：只觀察

TW = timezone(timedelta(hours=8))  # 台北時間 UTC+8
YAHOO_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/GC%3DF"
             "?range=6mo&interval=1d")
YAHOO_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"


# ---------------------------------------------------------------------------
# 資料結構
# ---------------------------------------------------------------------------
@dataclass
class Bar:
    dt_tw: datetime          # 台北時間
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass
class Trade:
    trade_id: int
    open_time_tw: datetime
    close_time_tw: datetime
    direction: str            # LONG / SHORT
    lots: float
    entry_price: float        # 執行價（含點差／滑價）
    exit_price: float         # 執行價（含滑價）
    stop_loss: float
    take_profit: float
    pnl_usd: float
    pnl_r: float
    risk_usd: float
    mae_r: float              # 最大不利波動（R 倍數，負值或 0）
    mfe_r: float              # 最大有利波動（R 倍數）
    exit_reason: str          # TP / SL / TIME
    session: str              # 時段標籤
    entry_reason: str
    lots_capped: bool = False


# ---------------------------------------------------------------------------
# 資料讀取
# ---------------------------------------------------------------------------
def parse_csv(path: Path) -> list[Bar]:
    # 跳過的空 OHLC 列數（例如休市時段的空白 K 線），供 main() 揭露。
    parse_csv.skipped_empty = 0
    bars: list[Bar] = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        lower_map = {c.strip().lower(): c for c in fieldnames}
        # 日期欄位相容：date（本程式預設）或專案 raw 檔的 timestamp_cst / timestamp_utc
        date_col = next((lower_map[k] for k in ("date", "timestamp_cst", "timestamp_utc")
                         if k in lower_map), None)
        cols = set(lower_map)
        need = {"open", "high", "low", "close"}
        if date_col is None or not need <= cols:
            raise ValueError("CSV 缺少必要欄位，需包含 date（或 timestamp_cst／timestamp_utc）"
                             f"與 {sorted(need)}，實際為 {sorted(cols)}")
        for row in reader:
            raw = (row.get(date_col) or "").strip()
            if not raw:
                continue
            # 空 OHLC 列（例如休市時段）直接跳過，不當成 0 價，並計數揭露。
            ohlc = [row.get("open"), row.get("high"), row.get("low"), row.get("close")]
            if any(v is None or str(v).strip() == "" for v in ohlc):
                parse_csv.skipped_empty += 1
                continue
            try:
                if " " in raw or "T" in raw:
                    # "2026-12-07 07:00:00 CST"：去掉尾端時區縮寫後視為台北時間
                    cleaned = re.sub(r"\s+(CST|UTC|GMT|TW)$", "", raw).strip()
                    dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        # 無時區標記：timestamp_cst 視為台北時間，其餘視為 UTC
                        if date_col and "cst" in date_col.lower():
                            dt = dt.replace(tzinfo=TW)
                        else:
                            dt = dt.replace(tzinfo=timezone.utc)
                    dt_tw = dt.astimezone(TW)
                else:
                    d = datetime.strptime(raw, "%Y-%m-%d").date()
                    # 只有日期：視為該日（台北時間午夜，僅作日期標記）
                    dt_tw = datetime(d.year, d.month, d.day, tzinfo=TW)
            except ValueError as e:
                raise ValueError(f"無法解析日期 {raw!r}: {e}")
            bars.append(Bar(
                dt_tw=dt_tw,
                open=float(row["open"]), high=float(row["high"]),
                low=float(row["low"]), close=float(row["close"]),
                volume=float(row.get("volume") or 0),
            ))
    bars.sort(key=lambda b: b.dt_tw)
    return bars


def fetch_yahoo_gc_6mo() -> list[Bar]:
    """即時抓取 Yahoo GC=F 過去 6 個月日線（僅讀取，不寫檔）。"""
    req = urllib.request.Request(YAHOO_URL, headers={"User-Agent": YAHOO_UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    result = payload["chart"]["result"][0]
    ts = result["timestamp"]
    quote = result["indicators"]["quote"][0]
    bars: list[Bar] = []
    for i, t in enumerate(ts):
        o, h, l, c = quote["open"][i], quote["high"][i], quote["low"][i], quote["close"][i]
        if None in (o, h, l, c):
            continue
        dt_tw = datetime.fromtimestamp(t, tz=timezone.utc).astimezone(TW)
        bars.append(Bar(dt_tw=dt_tw, open=float(o), high=float(h),
                        low=float(l), close=float(c)))
    bars.sort(key=lambda b: b.dt_tw)
    return bars


def detect_timeframe(bars: list[Bar]) -> str:
    """依 K 線間隔中位數判斷是日線或盤中週期。"""
    if len(bars) < 3:
        return "未知"
    gaps = sorted((bars[i + 1].dt_tw - bars[i].dt_tw).total_seconds()
                  for i in range(len(bars) - 1))
    median_gap_h = gaps[len(gaps) // 2] / 3600
    if median_gap_h >= 20:
        return "日線（D1）"
    if median_gap_h >= 0.9:
        return "小時線（H1）"
    return f"盤中（約 {median_gap_h:.2f} 小時/根）"


def session_label(dt_tw: datetime, is_daily: bool) -> str:
    """R7：依台北時間小時判定交易時段。日線資料無法判定，誠實標示。"""
    if is_daily:
        return "D1-無法判定時段（日線無盤中資訊）"
    h = dt_tw.hour
    if SESSION_LONDON_OPEN[0] <= h < SESSION_LONDON_OPEN[1]:
        return "倫敦開盤（15:00-17:00）"
    if SESSION_OVERLAP[0] <= h < SESSION_OVERLAP[1]:
        return "倫敦／紐約重疊（21:00-00:00）"
    if SESSION_ASIA[0] <= h < SESSION_ASIA[1]:
        return "亞洲盤（08:00-15:00，僅觀察）"
    if h == 0:
        return "倫敦／紐約重疊（21:00-00:00）"  # 00:00 屬於重疊時段尾端
    return "其他時段"


def session_allowed(dt_tw: datetime, is_daily: bool) -> bool:
    """R7：日線模式下略過時段篩選（已在報告中揭露）；盤中模式只允許兩個窗口。"""
    if is_daily:
        return True
    h = dt_tw.hour
    in_london = SESSION_LONDON_OPEN[0] <= h < SESSION_LONDON_OPEN[1]
    in_overlap = SESSION_OVERLAP[0] <= h < 24 or h == 0
    return in_london or in_overlap


# ---------------------------------------------------------------------------
# 回測引擎（嚴格無未來函數：訊號根 i 只用 bars[:i+1]，進場用 bars[i+1].open）
# ---------------------------------------------------------------------------
def run_backtest(bars: list[Bar], capital: float, spread: float,
                 slippage: float, commission: float,
                 buffer_usd: float) -> tuple[list[Trade], dict]:
    is_daily = detect_timeframe(bars).startswith("日線")
    trades: list[Trade] = []
    skipped_session = 0
    skipped_zone = 0
    risk_budget = capital * RISK_PCT
    split_idx = int(len(bars) * IN_SAMPLE_RATIO)

    i = max(N_RANGE, N_SWEEP)
    while i < len(bars) - 1:  # 需留下一根作為進場根（i+1 必須存在）
        bar = bars[i]
        window = bars[i - N_RANGE:i]          # 訊號根「之前」的區間（不含當根）
        sweep_ref = bars[i - N_SWEEP:i]       # 同上
        range_high = max(b.high for b in window)
        range_low = min(b.low for b in window)
        equilibrium = (range_high + range_low) / 2.0
        prev_swing_high = max(b.high for b in sweep_ref)
        prev_swing_low = min(b.low for b in sweep_ref)

        # R2 結構：收盤價突破／跌破前 N_RANGE 區間高低
        bos_up = bar.close > range_high
        bos_down = bar.close < range_low

        direction = None
        sweep_extreme = None
        reason = ""
        # R3 + R1：做多＝Discount 區 + 下方流動性掃蕩＋收回；做空反向對稱
        if (bar.low < prev_swing_low and bar.close > prev_swing_low
                and bar.close < equilibrium):
            direction, sweep_extreme = "LONG", bar.low
            reason = (f"Discount 區（收 {bar.close:.2f} < 均衡 {equilibrium:.2f}）"
                      f"＋下方流動性掃蕩（最低 {bar.low:.2f} < 前低 {prev_swing_low:.2f}"
                      f"後收回）")
        elif (bar.high > prev_swing_high and bar.close < prev_swing_high
                and bar.close > equilibrium):
            direction, sweep_extreme = "SHORT", bar.high
            reason = (f"Premium 區（收 {bar.close:.2f} > 均衡 {equilibrium:.2f}）"
                      f"＋上方流動性掃蕩（最高 {bar.high:.2f} > 前高 {prev_swing_high:.2f}"
                      f"後收回）")
        if direction is None:
            i += 1
            continue
        if bos_up:
            reason += "；結構 BOS 上"
        elif bos_down:
            reason += "；結構 BOS 下"

        # R7 時段篩選（盤中模式才生效）
        if not session_allowed(bar.dt_tw, is_daily):
            skipped_session += 1
            i += 1
            continue

        # 進場：下一根開盤價（無未來函數）
        entry_bar = bars[i + 1]
        raw_entry = entry_bar.open
        # R4 OB 代理區：下根開盤價須落在掃蕩根高低區間內
        if not (bar.low <= raw_entry <= bar.high):
            skipped_zone += 1
            i += 1
            continue

        # R5 SL：掃蕩極值外固定緩衝
        sl = sweep_extreme - buffer_usd if direction == "LONG" else sweep_extreme + buffer_usd
        # 成本調整後的執行進場價
        entry = raw_entry + spread + slippage if direction == "LONG" else raw_entry - spread - slippage
        r_dist = abs(entry - sl)
        if r_dist <= 0:
            i += 1
            continue
        # R6 TP：1:2 R:R
        tp = entry + RR_TARGET * r_dist if direction == "LONG" else entry - RR_TARGET * r_dist

        # 部位規模：單筆風險 $10（0.4%，已確認，2026-12-10）；舊 0.8% 已作廢
        lots_raw = risk_budget / (r_dist * OZ_PER_LOT)
        lots_capped = lots_raw > MAX_LOTS
        lots = max(MIN_LOTS, min(MAX_LOTS, math.floor(lots_raw * 100) / 100))
        risk_usd = r_dist * OZ_PER_LOT * lots

        # 出場判定：自進場根（i+1）起，依序檢查每根高低價；同根 SL/TP 皆觸及視為先觸 SL
        exit_price, exit_reason, exit_idx = None, None, None
        mae_r, mfe_r = 0.0, 0.0
        for j in range(i + 1, min(len(bars), i + 1 + MAX_HOLD_BARS)):
            b = bars[j]
            if direction == "LONG":
                mae_r = min(mae_r, (b.low - entry) / r_dist)
                mfe_r = max(mfe_r, (b.high - entry) / r_dist)
                hit_sl = b.low <= sl
                hit_tp = b.high >= tp
            else:
                mae_r = min(mae_r, (entry - b.high) / r_dist)
                mfe_r = max(mfe_r, (entry - b.low) / r_dist)
                hit_sl = b.high >= sl
                hit_tp = b.low <= tp
            if hit_sl:  # 同根皆觸及亦先計 SL（保守）
                exit_price, exit_reason, exit_idx = sl, "SL", j
                break
            if hit_tp:
                exit_price, exit_reason, exit_idx = tp, "TP", j
                break
        if exit_price is None:  # R8 時間出場：持有上限根數收盤價
            exit_idx = min(len(bars) - 1, i + MAX_HOLD_BARS)
            exit_price, exit_reason = bars[exit_idx].close, "TIME"
        # 出場執行價：不利方向再扣滑價
        if direction == "LONG":
            exit_exec = exit_price - slippage
        else:
            exit_exec = exit_price + slippage
        signed = (exit_exec - entry) if direction == "LONG" else (entry - exit_exec)
        pnl = signed * OZ_PER_LOT * lots - commission * lots
        pnl_r = pnl / risk_usd if risk_usd > 0 else 0.0

        trades.append(Trade(
            trade_id=len(trades) + 1,
            open_time_tw=entry_bar.dt_tw,
            close_time_tw=bars[exit_idx].dt_tw,
            direction=direction, lots=lots,
            entry_price=entry, exit_price=exit_exec,
            stop_loss=sl, take_profit=tp,
            pnl_usd=pnl, pnl_r=pnl_r, risk_usd=risk_usd,
            mae_r=mae_r, mfe_r=mfe_r, exit_reason=exit_reason,
            session=session_label(bar.dt_tw, is_daily),
            entry_reason=reason, lots_capped=lots_capped,
        ))
        # 下一筆訊號從出場根之後開始找，避免重疊持倉（一次只持有一筆）
        i = exit_idx + 1

    info = {
        "is_daily": is_daily,
        "split_idx": split_idx,
        "split_date_tw": bars[split_idx].dt_tw if bars else None,
        "skipped_session": skipped_session,
        "skipped_zone": skipped_zone,
    }
    return trades, info


# ---------------------------------------------------------------------------
# 統計
# ---------------------------------------------------------------------------
def calc_stats(trades: list[Trade], capital: float) -> dict:
    n = len(trades)
    if n == 0:
        return {"n": 0}
    wins = [t for t in trades if t.pnl_usd > 0]
    losses = [t for t in trades if t.pnl_usd <= 0]
    win_rate = len(wins) / n
    gross_profit = sum(t.pnl_usd for t in wins)
    gross_loss = abs(sum(t.pnl_usd for t in losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")
    avg_win_r = statistics.mean([t.pnl_r for t in wins]) if wins else 0.0
    avg_loss_r = statistics.mean([t.pnl_r for t in losses]) if losses else 0.0
    rr_ratio = abs(avg_win_r / avg_loss_r) if avg_loss_r != 0 else float("inf")
    expectancy_r = statistics.mean([t.pnl_r for t in trades])
    expectancy_usd = statistics.mean([t.pnl_usd for t in trades])
    total_pnl = sum(t.pnl_usd for t in trades)

    # 權益曲線與最大回撤（依平倉順序）
    equity = [capital]
    for t in trades:
        equity.append(equity[-1] + t.pnl_usd)
    peak, max_dd, max_dd_pct = equity[0], 0.0, 0.0
    for e in equity:
        peak = max(peak, e)
        dd = peak - e
        if dd > max_dd:
            max_dd, max_dd_pct = dd, dd / peak if peak else 0.0

    # Sharpe：以權益曲線逐筆報酬（每筆報酬 = pnl / 前一筆權益），年化以 252 個交易日計。
    # 注意：此處為「逐筆報酬」的近似年化，樣本少時僅供參考；方法已揭露。
    rets = [trades[k].pnl_usd / equity[k] for k in range(n) if equity[k] != 0]
    if len(rets) >= 2 and statistics.pstdev(rets) > 0:
        sharpe = statistics.mean(rets) / statistics.pstdev(rets) * math.sqrt(252)
    else:
        sharpe = float("nan")

    # 最大連續虧損
    max_consec, cur = 0, 0
    for t in trades:
        cur = cur + 1 if t.pnl_usd <= 0 else 0
        max_consec = max(max_consec, cur)

    mae = statistics.mean([t.mae_r for t in trades])
    mfe = statistics.mean([t.mfe_r for t in trades])
    return {
        "n": n, "wins": len(wins), "losses": len(losses),
        "win_rate": win_rate, "rr_ratio": rr_ratio,
        "avg_win_r": avg_win_r, "avg_loss_r": avg_loss_r,
        "expectancy_r": expectancy_r, "expectancy_usd": expectancy_usd,
        "profit_factor": profit_factor, "total_pnl": total_pnl,
        "max_dd": max_dd, "max_dd_pct": max_dd_pct,
        "sharpe": sharpe, "max_consec_losses": max_consec,
        "mae_r": mae, "mfe_r": mfe,
        "final_equity": equity[-1],
    }


def fmt(x: float, nd: int = 2) -> str:
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return "N/A（無法計算）"
    return f"{x:.{nd}f}"


def print_stats(title: str, stats: dict) -> None:
    if stats.get("n", 0) == 0:
        print(f"  【{title}】無交易。")
        return
    print(f"  【{title}】交易筆數：{stats['n']}（勝 {stats['wins']}／敗 {stats['losses']}）")
    print(f"    Win Rate（勝率）：{stats['win_rate'] * 100:.2f}%")
    print(f"    Risk Reward Ratio（平均獲利 R / 平均虧損 R 絕對值）：{fmt(stats['rr_ratio'])}")
    print(f"    平均獲利：{fmt(stats['avg_win_r'])} R；平均虧損：{fmt(stats['avg_loss_r'])} R")
    print(f"    Expectancy（期望值）：{fmt(stats['expectancy_r'])} R／筆（{fmt(stats['expectancy_usd'])} USD／筆）")
    print(f"    Profit Factor：{fmt(stats['profit_factor'])}")
    print(f"    總損益：{fmt(stats['total_pnl'])} USD；期末權益：{fmt(stats['final_equity'])} USD")
    print(f"    Maximum Drawdown：{fmt(stats['max_dd'])} USD（{stats['max_dd_pct'] * 100:.2f}%）")
    print(f"    Sharpe Ratio（逐筆報酬年化近似，方法見程式註解）：{fmt(stats['sharpe'])}")
    print(f"    最大連續虧損：{stats['max_consec_losses']} 筆")
    print(f"    MAE（平均最大不利波動）：{fmt(stats['mae_r'])} R；MFE（平均最大有利波動）：{fmt(stats['mfe_r'])} R")


def print_session_stats(trades: list[Trade]) -> None:
    print("  【不同交易時段績效】")
    groups: dict[str, list[Trade]] = {}
    for t in trades:
        groups.setdefault(t.session, []).append(t)
    if not groups:
        print("    無交易。")
        return
    for session, ts in groups.items():
        s = calc_stats(ts, CAPITAL_DEFAULT)
        print(f"    {session}：{s['n']} 筆，勝率 {s['win_rate'] * 100:.2f}%，"
              f"期望值 {fmt(s['expectancy_r'])} R／筆，總損益 {fmt(s['total_pnl'])} USD")


# ---------------------------------------------------------------------------
# 主程式
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="XAUUSD ICT + SNR 回測骨架（僅標準函式庫）")
    ap.add_argument("--file", default=None, help="OHLC CSV 路徑（欄位 date,open,high,low,close[,volume]）；未指定則即時抓取 Yahoo GC=F 6 個月日線")
    ap.add_argument("--capital", type=float, default=CAPITAL_DEFAULT, help="參考資金 USD（預設 2500，2026-12-10 使用者確認正確）")
    ap.add_argument("--spread", type=float, default=SPREAD_DEFAULT, help="點差 USD（預設 0.35）")
    ap.add_argument("--slippage", type=float, default=SLIPPAGE_DEFAULT, help="滑價 USD（預設 0.10）")
    ap.add_argument("--commission", type=float, default=COMMISSION_DEFAULT, help="手續費 USD／手（預設 0）")
    ap.add_argument("--buffer", type=float, default=BUFFER_USD, help="SL 緩衝 USD（預設 2.00）")
    args = ap.parse_args(argv)

    print("=" * 72)
    print("XAUUSD ICT + SNR 回測報告（骨架版・流程驗證用）")
    print("=" * 72)
    print("商品：XAUUSD（黃金；回測資料為 Yahoo GC=F COMEX 黃金期貨代理）")
    print(f"參考資金：{args.capital:.2f} USD（2026-12-10 使用者確認正確）")
    print("平台：Vest Market（2026-12-10 使用者確認改用，不再以 MT5/TradingView 為主）")
    print("策略：ICT、SNR；目標 R:R ≥ 1:2、目標勝率 ≥ 50%")
    print("時間一律為台灣時間（UTC+8）。本報告不保證獲利。")
    print("風險參數（已確認，2026-12-10 使用者選定）：")
    print("  單筆風險 $10（0.4%）、每日虧損上限 $20（0.8%，虧 2 筆即停手）、")
    print("  總硬上限 $100（4%）、每日最多十筆（上限仍有效，但每日 $20 才是實際 binding 的限制）、禁止馬丁格爾及無限制攤平。")
    print("  舊暫定值單筆 0.8%／每日 2%／每週 5% 已作廢；舊「連虧 3 筆停手」已被每日 $20 取代。")
    print("  本回測僅執行單筆風險 $10 的部位規模計算，其餘為交易執行層規則。")
    print(f"成本參數：點差 {args.spread} USD、手續費 {args.commission} USD／手、滑價 {args.slippage} USD")
    print(f"規則：SL 緩衝 {args.buffer} USD、TP 固定 {RR_TARGET}:1 R:R、最大持有 {MAX_HOLD_BARS} 根 K 線")
    print()

    try:
        if args.file:
            bars = parse_csv(Path(args.file))
            source = f"CSV 檔案：{args.file}"
        else:
            print("未指定 --file，即時抓取 Yahoo GC=F 過去 6 個月日線……")
            bars = fetch_yahoo_gc_6mo()
            source = "Yahoo Finance chart API：GC=F，range=6mo，interval=1d（即時抓取）"
    except Exception as e:
        print(f"錯誤：無法取得資料：{e}", file=sys.stderr)
        return 1
    if len(bars) < N_RANGE + 2:
        print(f"錯誤：資料僅 {len(bars)} 根 K 線，不足以計算（至少需要 {N_RANGE + 2} 根）。")
        return 1

    print(f"資料來源：{source}")
    if args.file and getattr(parse_csv, "skipped_empty", 0):
        print(f"  注意：CSV 中有 {parse_csv.skipped_empty} 根空 OHLC 列（休市時段空白 K 線）已跳過，不計入。")
    print(f"資料區間（台北時間）：{bars[0].dt_tw:%Y-%m-%d} ～ {bars[-1].dt_tw:%Y-%m-%d}，共 {len(bars)} 根 K 線")
    print(f"資料週期判定：{detect_timeframe(bars)}")
    print(f"價格區間：最低 {min(b.low for b in bars):.2f} ～ 最高 {max(b.high for b in bars):.2f} USD")
    print()

    trades, info = run_backtest(bars, args.capital, args.spread, args.slippage,
                                 args.commission, args.buffer)
    print("回測規則執行摘要：")
    print(f"  樣本內／樣本外切分：前 70% K 線為樣本內，後 30% 為樣本外"
          f"（切分日台北時間 {info['split_date_tw']:%Y-%m-%d}）")
    print(f"  因時段不符而略過的訊號：{info['skipped_session']} 筆"
          f"{'（日線模式下時段篩選不生效，此數恆為 0）' if info['is_daily'] else ''}")
    print(f"  因開盤價未落入掃蕩根區間（FVG/OB 代理區）而放棄：{info['skipped_zone']} 筆")
    print(f"  部位觸及 1.00 手上限的交易：{sum(1 for t in trades if t.lots_capped)} 筆")
    print(f"  總交易筆數：{len(trades)} 筆")
    print()

    # 樣本內／外
    split_date = info["split_date_tw"]
    in_sample = [t for t in trades if t.open_time_tw < split_date]
    out_sample = [t for t in trades if t.open_time_tw >= split_date]

    print("── 統計指標 ──")
    print_stats("全部交易", calc_stats(trades, args.capital))
    print()
    print_stats("樣本內（前 70% K 線期間開倉）", calc_stats(in_sample, args.capital))
    print()
    print_stats("樣本外（後 30% K 線期間開倉）", calc_stats(out_sample, args.capital))
    print()
    print_session_stats(trades)
    print()

    print("── 交易明細 ──")
    if not trades:
        print("  無交易。")
    for t in trades:
        tag = "（樣本外）" if t.open_time_tw >= split_date else "（樣本內）"
        print(f"  #{t.trade_id}{tag} {t.direction} {t.lots:.2f} 手｜"
              f"開 {t.open_time_tw:%Y-%m-%d %H:%M} {t.entry_price:.2f}｜"
              f"平 {t.close_time_tw:%Y-%m-%d %H:%M} {t.exit_price:.2f}（{t.exit_reason}）｜"
              f"SL {t.stop_loss:.2f}／TP {t.take_profit:.2f}｜"
              f"損益 {t.pnl_usd:+.2f} USD（{t.pnl_r:+.2f} R）｜"
              f"MAE {t.mae_r:.2f} R／MFE {t.mfe_r:.2f} R｜{t.session}")
        print(f"      進場理由：{t.entry_reason}")
    print()

    # Vest 帳戶規則檢查（每份回測報告皆須列出）
    all_stats = calc_stats(trades, args.capital)
    print("── Vest 帳戶規則檢查（已確認事實，2026-12-10）──")
    print("  Instant 帳戶（已確認：直接購買，不用考核，賺到錢可直接出金）；帳戶 $2,500；")
    print("  總虧損上限 $100（4%），賠滿即帳戶結束；單筆 $10、每日上限 $20（虧 2 筆即停手）。")
    print("  分潤：使用者表示約 95% 歸使用者，待在出金畫面核實（非官方確認數字）。")
    print("  以下說法仍為第三方評測，待核實：據稱 Vest 為 USDC 保證金永續合約交易所，")
    print("  用自家網頁平台，沒有 MT5、沒有 TradingView、沒有 API（funded 帳戶）；")
    print("  且其條款稱所有帳戶都是模擬帳戶。")
    print("  待使用者提供：點差／滑價／資金費率、合約乘數、每日回撤上限、獲利目標、是否為模擬帳戶")
    print("  （回測用 GC=F 固定假設不代表實盤）。")
    print("  舊暫定值單筆 0.8%／每日 2%／每週 5% 已作廢，不得用於實盤 sizing。")
    if all_stats.get("n", 0) > 0:
        print(f"  本次回測 Maximum Drawdown：{fmt(all_stats['max_dd'])} USD"
              f"（{all_stats['max_dd_pct'] * 100:.2f}%）——請與核實後的總回撤上限對照，"
              f"若回撤已接近或超過上限，策略參數與風控必須先調整，不得直接實盤。")
        print(f"  本次回測總損益：{fmt(all_stats['total_pnl'])} USD；"
              f"最大連續虧損：{all_stats['max_consec_losses']} 筆。")
    else:
        print("  本次回測無交易，無法對照回撤。")
    print()

    print("── 誠實聲明與限制 ──")
    if len(trades) < MIN_TRADES_RELIABLE:
        print(f"  ★ 樣本不足，結果不可靠，僅供流程驗證（總交易 {len(trades)} 筆 < {MIN_TRADES_RELIABLE} 筆門檻）。")
        print("    絕對不要依此結果判斷策略有效或無效，也不要據此調參數或進行實盤交易。")
    else:
        print(f"  總交易 {len(trades)} 筆，達 {MIN_TRADES_RELIABLE} 筆門檻，但仍為骨架版初步結果，"
              "不構成策略有效的證明。")
    if info["is_daily"]:
        print("  限制：(1) 本次輸入為日線資料，M15/H1 的 FVG／Order Block 僅以掃蕩根區間代理，"
              "非真正確認；(2) 時段篩選在日線模式下無法執行，時段績效表僅列 D1 類別；")
    else:
        print("  限制：(1) 本次輸入為盤中週期，FVG／Order Block 仍以掃蕩根區間代理，"
              "非真正的 FVG 缺口回補／OB 區域確認；(2) 時段篩選已執行，"
              "但樣本期僅數日，時段績效不具統計意義；")
    print("  (3) GC=F 為期貨代理，與 Vest 永續合約報價存在差異：不代表 Vest 的點差、滑價與資金費率，")
    print("  且未計入資金費率、隔夜利息、真實流動性與拒單；滑價與點差為固定假設；")
    print("  (4) 樣本外切分僅按 K 線日期 70/30，前測期短，過擬合風險未排除；")
    print("  (5) 每日虧損上限 $20、總硬上限 $100、每日最多十筆等風控未在回測內執行，")
    print("  屬於交易執行層規則（已確認值）；")
    print("  (6) Vest 分潤、點差、資金費率等細節尚未經使用者提供，")
    print("  在提供前不得以本報告作為實盤依據。")
    print("  本程式未對參數做任何優化；未為了好看而調參數。")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
