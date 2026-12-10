# -*- coding: utf-8 -*-
"""
技術分析模組 technical.py — Project Trading Intelligence

商品：XAUUSD（黃金）
策略框架：ICT、SNR
平台：Vest Market（2026-12-10 使用者確認改用；原 MT5、TradingView 不再為主）
  注意：第三方評測指出 Vest Markets 為 USDC 保證金永續合約交易所，用自家網頁平台，
  沒有 MT5、沒有 TradingView、funded 帳戶沒有 API，Instant 帳戶回撤據稱僅 2-4%，
  且條款稱所有帳戶皆為模擬帳戶——以上皆為第三方說法，列為「待使用者核實」，並非已確認事實。
  本模組行情資料仍取自 Yahoo GC=F（Vest 無 API 可接），與交易平台無關。
週期：D1、H4、H1、M15、M5、M1（本模組為單一序列分析，多週期由呼叫端分別餵入）

核心原則：
- 不捏造價格、回測結果或訊號；不保證獲利。
- 沒有可靠行情資料時，主流程必須輸出「無法判斷」。
- 內建範例 OHLC 僅供單元測試（--sample），絕非真實行情，輸出會明確標註。
- 全部輸出與註解使用繁體中文，保留英文術語。

僅使用 Python 3.12 標準函式庫。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

# 時區常數（時間一律以台灣時間 UTC+8 呈現）
TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")   # 美東 EST/EDT，zoneinfo 自動處理夏令轉換
LONDON = ZoneInfo("Europe/London")        # 倫敦 GMT/BST，zoneinfo 自動處理夏令轉換
UTC = timezone.utc

# 台北時間的近似盤別（僅供參考標示；精確開盤時刻由 zoneinfo 換算）
SESSION_TAIPEI_APPROX = {
    "亞洲盤 (Asia)": "約 07:00-15:00 台北時間",
    "倫敦盤 (London)": "約 15:00-23:00 台北時間",
    "紐約盤 (New York)": "約 20:30-05:00 台北時間",
}


@dataclass
class Candle:
    """單根 K 線（OHLC）。時間以 datetime 表示，建議帶時區；無時區視為 UTC。"""
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    def body(self) -> float:
        return abs(self.close - self.open)

    def is_bullish(self) -> bool:
        return self.close > self.open

    def is_bearish(self) -> bool:
        return self.close < self.open


@dataclass
class SwingPoint:
    """Swing High / Swing Low。index 為 K 線序號，price 為價格。"""
    index: int
    time: datetime
    price: float
    kind: str  # "high" 或 "low"


@dataclass
class AnalysisResult:
    """結構化分析結果，可轉 JSON。"""
    status: str  # "可分析" 或 "無法判斷"
    reason: str = ""
    is_sample_data: bool = False
    symbol: str = "XAUUSD"
    timeframe: str = "未指定"
    candle_count: int = 0
    last_price: float | None = None
    last_time: str | None = None
    trend_bias: str = "無法判斷"  # 多頭偏多 / 空頭偏空 / 盤整 / 無法判斷
    swing_highs: list = field(default_factory=list)
    swing_lows: list = field(default_factory=list)
    bos_events: list = field(default_factory=list)       # BOS / CHoCH 事件
    liquidity_sweeps: list = field(default_factory=list)
    fvgs: list = field(default_factory=list)             # Fair Value Gap
    order_blocks: list = field(default_factory=list)
    premium_discount: dict = field(default_factory=dict)
    snr_levels: dict = field(default_factory=dict)
    previous_day: dict = field(default_factory=dict)     # Previous Day High/Low
    sessions: dict = field(default_factory=dict)         # 各盤區間
    scenarios: dict = field(default_factory=dict)        # 多頭 / 空頭 / 觀望


# ---------------------------------------------------------------------------
# 內建範例 OHLC（僅供單元測試，--sample 才使用；絕非真實行情）
# ---------------------------------------------------------------------------
# 25 根虛構 K 線，價格區間約 2644-2679，僅用來驗證演算法邏輯。
SAMPLE_CANDLES: list[dict] = [
    {"time": "2026-12-09T00:00:00+08:00", "open": 2650.0, "high": 2655.0, "low": 2648.0, "close": 2653.0},
    {"time": "2026-12-09T01:00:00+08:00", "open": 2653.0, "high": 2658.0, "low": 2651.0, "close": 2656.0},
    {"time": "2026-12-09T02:00:00+08:00", "open": 2656.0, "high": 2662.0, "low": 2654.0, "close": 2660.0},
    {"time": "2026-12-09T03:00:00+08:00", "open": 2660.0, "high": 2661.0, "low": 2652.0, "close": 2654.0},
    {"time": "2026-12-09T04:00:00+08:00", "open": 2654.0, "high": 2657.0, "low": 2649.0, "close": 2651.0},
    {"time": "2026-12-09T05:00:00+08:00", "open": 2651.0, "high": 2653.0, "low": 2645.0, "close": 2647.0},
    {"time": "2026-12-09T06:00:00+08:00", "open": 2647.0, "high": 2650.0, "low": 2644.0, "close": 2649.0},
    {"time": "2026-12-09T07:00:00+08:00", "open": 2649.0, "high": 2656.0, "low": 2648.0, "close": 2655.0},
    {"time": "2026-12-09T08:00:00+08:00", "open": 2655.0, "high": 2665.0, "low": 2654.0, "close": 2663.0},
    {"time": "2026-12-09T09:00:00+08:00", "open": 2663.0, "high": 2668.0, "low": 2660.0, "close": 2666.0},
    {"time": "2026-12-09T10:00:00+08:00", "open": 2666.0, "high": 2670.0, "low": 2662.0, "close": 2664.0},
    {"time": "2026-12-09T11:00:00+08:00", "open": 2664.0, "high": 2666.0, "low": 2658.0, "close": 2659.0},
    {"time": "2026-12-09T12:00:00+08:00", "open": 2659.0, "high": 2661.0, "low": 2655.0, "close": 2657.0},
    {"time": "2026-12-09T13:00:00+08:00", "open": 2657.0, "high": 2659.0, "low": 2650.0, "close": 2652.0},
    {"time": "2026-12-09T14:00:00+08:00", "open": 2652.0, "high": 2655.0, "low": 2646.0, "close": 2648.0},
    {"time": "2026-12-09T15:00:00+08:00", "open": 2648.0, "high": 2652.0, "low": 2645.0, "close": 2650.0},
    {"time": "2026-12-09T16:00:00+08:00", "open": 2650.0, "high": 2660.0, "low": 2649.0, "close": 2658.0},
    {"time": "2026-12-09T17:00:00+08:00", "open": 2658.0, "high": 2672.0, "low": 2657.0, "close": 2670.0},
    {"time": "2026-12-09T18:00:00+08:00", "open": 2670.0, "high": 2675.0, "low": 2668.0, "close": 2673.0},
    {"time": "2026-12-09T19:00:00+08:00", "open": 2673.0, "high": 2678.0, "low": 2671.0, "close": 2676.0},
    {"time": "2026-12-09T20:00:00+08:00", "open": 2676.0, "high": 2679.0, "low": 2672.0, "close": 2674.0},
    {"time": "2026-12-09T21:00:00+08:00", "open": 2674.0, "high": 2676.0, "low": 2669.0, "close": 2671.0},
    {"time": "2026-12-09T22:00:00+08:00", "open": 2671.0, "high": 2673.0, "low": 2665.0, "close": 2667.0},
    {"time": "2026-12-09T23:00:00+08:00", "open": 2667.0, "high": 2669.0, "low": 2663.0, "close": 2668.0},
    {"time": "2026-12-10T00:00:00+08:00", "open": 2668.0, "high": 2671.0, "low": 2666.0, "close": 2670.0},
]

MIN_CANDLES = 20  # 低於此數量視為資料不足，輸出「無法判斷」


# ---------------------------------------------------------------------------
# 資料讀取：Yahoo GC=F CSV / JSON
# ---------------------------------------------------------------------------

def _parse_time(value) -> datetime | None:
    """解析時間欄位：支援 ISO 字串、Yahoo epoch 秒、datetime 物件。"""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=UTC)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return datetime.fromtimestamp(float(text), tz=UTC)
        except ValueError:
            pass
        # 專案資料檔格式："2026-12-06 23:00:00 UTC"、"2026-12-07 04:00:00 CST（台灣時間）"
        if text.endswith(" UTC"):
            text = text[:-4] + "+00:00"
        elif text.endswith(" CST"):
            text = text[:-4] + "+08:00"
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    return None


def _to_float(value) -> float | None:
    try:
        if value is None or (isinstance(value, str) and value.strip() in ("", "null", "NaN")):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def load_csv(path: str) -> list[Candle]:
    """讀取 Yahoo Finance GC=F 風格 CSV（Date, Open, High, Low, Close, Adj Close, Volume）。"""
    candles: list[Candle] = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            return []
        field_map = {name.strip().lower(): name for name in reader.fieldnames if name}

        def pick(row, *keys):
            for key in keys:
                if key in field_map:
                    return row[field_map[key]]
            return None

        for row in reader:
            t = _parse_time(pick(row, "timestamp_unix", "timestamp_utc", "timestamp_cst",
                                 "date", "datetime", "timestamp", "time"))
            o = _to_float(pick(row, "open"))
            h = _to_float(pick(row, "high"))
            l = _to_float(pick(row, "low"))
            c = _to_float(pick(row, "close", "adj close"))
            v = _to_float(pick(row, "volume")) or 0.0
            if t is None or None in (o, h, l, c):
                continue  # 缺漏或無效列直接跳過，不補值、不捏造
            if not (h >= max(o, c) and l <= min(o, c) and h >= l):
                continue  # OHLC 邏輯矛盾的列視為無效資料
            candles.append(Candle(time=t, open=o, high=h, low=l, close=c, volume=v))
    candles.sort(key=lambda k: k.time)
    return candles


def load_json(path: str) -> list[Candle]:
    """讀取 JSON：支援 (1) Yahoo chart API 格式；(2) OHLC dict 陣列；(3) {"candles": [...]} 或 {"rows": [...]}（專案資料檔格式，時間欄位為 timestamp_unix / timestamp_utc / timestamp_cst）。"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    candles: list[Candle] = []
    if isinstance(data, dict) and "chart" in data:
        try:
            result = data["chart"]["result"][0]
            timestamps = result.get("timestamp", [])
            quote = result["indicators"]["quote"][0]
            opens = quote.get("open", [])
            highs = quote.get("high", [])
            lows = quote.get("low", [])
            closes = quote.get("close", [])
            volumes = quote.get("volume", []) or [0.0] * len(timestamps)
            for i, ts in enumerate(timestamps):
                t = _parse_time(ts)
                o, h, l, c = _to_float(opens[i]), _to_float(highs[i]), _to_float(lows[i]), _to_float(closes[i])
                if t is None or None in (o, h, l, c):
                    continue
                candles.append(Candle(time=t, open=o, high=h, low=l, close=c,
                                      volume=_to_float(volumes[i]) or 0.0))
            candles.sort(key=lambda k: k.time)
            return candles
        except (KeyError, IndexError, TypeError):
            return []
    rows = data.get("candles", data.get("rows", data)) if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []
    for row in rows:
        if not isinstance(row, dict):
            continue
        lower = {str(k).lower(): v for k, v in row.items()}
        t = _parse_time(lower.get("timestamp_unix") or lower.get("timestamp_utc")
                        or lower.get("timestamp_cst") or lower.get("date")
                        or lower.get("datetime") or lower.get("timestamp") or lower.get("time"))
        o = _to_float(lower.get("open"))
        h = _to_float(lower.get("high"))
        l = _to_float(lower.get("low"))
        c = _to_float(lower.get("close"))
        v = _to_float(lower.get("volume")) or 0.0
        if t is None or None in (o, h, l, c):
            continue
        candles.append(Candle(time=t, open=o, high=h, low=l, close=c, volume=v))
    candles.sort(key=lambda k: k.time)
    return candles


def load_file(path: str) -> list[Candle]:
    """依副檔名讀取 CSV 或 JSON；不支援的格式回傳空串列。"""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        return load_csv(path)
    if ext == ".json":
        return load_json(path)
    return []


def find_raw_files(raw_dir: str) -> list[str]:
    """在 data/raw/ 下尋找 CSV / JSON 檔案（依檔名排序）。"""
    if not os.path.isdir(raw_dir):
        return []
    found = [os.path.join(raw_dir, name) for name in sorted(os.listdir(raw_dir))
             if os.path.splitext(name)[1].lower() in (".csv", ".json")]
    return found


def sample_candles() -> list[Candle]:
    """內建範例 OHLC，僅供單元測試。"""
    out = []
    for row in SAMPLE_CANDLES:
        out.append(Candle(time=_parse_time(row["time"]), open=row["open"], high=row["high"],
                          low=row["low"], close=row["close"]))
    return out


# ---------------------------------------------------------------------------
# Market Structure：Swing High / Low、BOS / CHoCH
# ---------------------------------------------------------------------------

def find_swings(candles: list[Candle], n: int = 5) -> tuple[list[SwingPoint], list[SwingPoint]]:
    """Swing High/Low 定義：某根 K 線的高點（低點）為最近 N 根 K 線中的最高（最低）。

    實作：以該根為中心，左右各看 N 根；高點大於等於左右鄰居且不與較早的同價鄰居重複時，
    計為 Swing High（避免盤整區間重複標記）。N 可設定，預設 5。
    """
    highs: list[SwingPoint] = []
    lows: list[SwingPoint] = []
    count = len(candles)
    for i in range(count):
        left = candles[max(0, i - n):i]
        right = candles[i + 1:i + 1 + n]
        neighbours = left + right
        if not neighbours:
            continue
        if candles[i].high >= max(k.high for k in neighbours):
            if not any(k.high == candles[i].high and k.time < candles[i].time for k in neighbours):
                highs.append(SwingPoint(index=i, time=candles[i].time, price=candles[i].high, kind="high"))
        if candles[i].low <= min(k.low for k in neighbours):
            if not any(k.low == candles[i].low and k.time < candles[i].time for k in neighbours):
                lows.append(SwingPoint(index=i, time=candles[i].time, price=candles[i].low, kind="low"))
    return highs, lows


def detect_bos_choch(candles: list[Candle], swing_highs: list[SwingPoint],
                     swing_lows: list[SwingPoint]) -> list[dict]:
    """BOS（Break of Structure，順勢突破）/ CHoCH（Change of Character，結構轉變）。

    規則：以收盤價突破最近一個 Swing High / Swing Low 為準。
    - 突破方向與前一段趨勢相同 → BOS（趨勢延續）
    - 突破方向與前一段趨勢相反 → CHoCH（可能轉向）
    前一段趨勢由最近兩組 Swing High/Low 的高低關係判定；無法判定時標註「趨勢不明」。
    """
    events: list[dict] = []
    if not swing_highs or not swing_lows:
        return events

    def recent_trend() -> str:
        if len(swing_highs) >= 2 and len(swing_lows) >= 2:
            hh = swing_highs[-1].price > swing_highs[-2].price
            hl = swing_lows[-1].price > swing_lows[-2].price
            ll = swing_lows[-1].price < swing_lows[-2].price
            lh = swing_highs[-1].price < swing_highs[-2].price
            if hh and hl:
                return "上升趨勢"
            if ll and lh:
                return "下降趨勢"
        return "趨勢不明"

    broken_high: set[int] = set()
    broken_low: set[int] = set()
    for i, candle in enumerate(candles):
        prior_highs = [p for p in swing_highs if p.index < i]
        prior_lows = [p for p in swing_lows if p.index < i]
        if prior_highs:
            last_high = prior_highs[-1]
            if candle.close > last_high.price and last_high.index not in broken_high:
                broken_high.add(last_high.index)
                trend = recent_trend()
                kind = "BOS（多頭延續）" if trend == "上升趨勢" else (
                    "CHoCH（可能轉多）" if trend == "下降趨勢" else "突破前高（趨勢不明）")
                events.append({"type": kind, "direction": "多頭", "index": i,
                               "time": candle.time.astimezone(TAIPEI).isoformat(),
                               "break_price": last_high.price, "close": candle.close,
                               "note": f"收盤價 {candle.close} 突破前高 {last_high.price}"})
        if prior_lows:
            last_low = prior_lows[-1]
            if candle.close < last_low.price and last_low.index not in broken_low:
                broken_low.add(last_low.index)
                trend = recent_trend()
                kind = "BOS（空頭延續）" if trend == "下降趨勢" else (
                    "CHoCH（可能轉空）" if trend == "上升趨勢" else "跌破前低（趨勢不明）")
                events.append({"type": kind, "direction": "空頭", "index": i,
                               "time": candle.time.astimezone(TAIPEI).isoformat(),
                               "break_price": last_low.price, "close": candle.close,
                               "note": f"收盤價 {candle.close} 跌破前低 {last_low.price}"})
    return events


# ---------------------------------------------------------------------------
# Liquidity Sweep、FVG、Order Block
# ---------------------------------------------------------------------------

def detect_liquidity_sweeps(candles: list[Candle], swing_highs: list[SwingPoint],
                            swing_lows: list[SwingPoint]) -> list[dict]:
    """Liquidity Sweep（流動性掃蕩）：影線短暫突破前高／前低，但收盤價收回其內側。

    多頭掃蕩（掃下方流動性）：最低價跌破前低，但收盤價回到前低之上 → 可能誘空後反轉向上。
    空頭掃蕩（掃上方流動性）：最高價突破前高，但收盤價回到前高之下 → 可能誘多後反轉向下。
    """
    sweeps: list[dict] = []
    for i, candle in enumerate(candles):
        prior_highs = [p for p in swing_highs if p.index < i]
        prior_lows = [p for p in swing_lows if p.index < i]
        if prior_lows:
            last_low = prior_lows[-1]
            if candle.low < last_low.price and candle.close > last_low.price:
                sweeps.append({"type": "掃下方流動性（誘空）", "direction": "潛在多頭",
                               "index": i, "time": candle.time.astimezone(TAIPEI).isoformat(),
                               "swept_price": last_low.price, "wick_low": candle.low,
                               "close": candle.close,
                               "note": f"最低價 {candle.low} 跌破前低 {last_low.price} 後收回，收盤 {candle.close}"})
        if prior_highs:
            last_high = prior_highs[-1]
            if candle.high > last_high.price and candle.close < last_high.price:
                sweeps.append({"type": "掃上方流動性（誘多）", "direction": "潛在空頭",
                               "index": i, "time": candle.time.astimezone(TAIPEI).isoformat(),
                               "swept_price": last_high.price, "wick_high": candle.high,
                               "close": candle.close,
                               "note": f"最高價 {candle.high} 突破前高 {last_high.price} 後收回，收盤 {candle.close}"})
    return sweeps


def detect_fvg(candles: list[Candle]) -> list[dict]:
    """Fair Value Gap（FVG，三根 K 線缺口）：
    - 看漲 FVG：第 i 根最低價 > 第 i-2 根最高價，缺口區間為 [第 i-2 根最高價, 第 i 根最低價]。
    - 看跌 FVG：第 i 根最高價 < 第 i-2 根最低價，缺口區間為 [第 i 根最高價, 第 i-2 根最低價]。
    僅以最新收盤價判定缺口是否已被完全回補。
    """
    fvgs: list[dict] = []
    last_close = candles[-1].close if candles else None
    for i in range(2, len(candles)):
        first, third = candles[i - 2], candles[i]
        if third.low > first.high:
            gap_top, gap_bottom = third.low, first.high
            filled = last_close is not None and last_close < gap_bottom
            fvgs.append({"type": "看漲 FVG", "direction": "多頭", "index": i,
                         "time": third.time.astimezone(TAIPEI).isoformat(),
                         "top": gap_top, "bottom": gap_bottom,
                         "filled": filled,
                         "note": f"缺口 {gap_bottom} - {gap_top}，{'已被回補' if filled else '尚未回補'}"})
        elif third.high < first.low:
            gap_top, gap_bottom = first.low, third.high
            filled = last_close is not None and last_close > gap_top
            fvgs.append({"type": "看跌 FVG", "direction": "空頭", "index": i,
                         "time": third.time.astimezone(TAIPEI).isoformat(),
                         "top": gap_top, "bottom": gap_bottom,
                         "filled": filled,
                         "note": f"缺口 {gap_bottom} - {gap_top}，{'已被回補' if filled else '尚未回補'}"})
    return fvgs


def detect_order_blocks(candles: list[Candle]) -> list[dict]:
    """Order Block（訂單塊）：推動行情前的最後一根反向 K 線區間。

    規則：若某根 K 線為「推動線」（實體為過去 10 根平均實體的 1.5 倍以上），
    則往前找最近一根反向 K 線，其高低區間即為 Order Block。
    - 向上推動前的最後一根陰線 → 看漲 Order Block（需求區）
    - 向下推動前的最後一根陽線 → 看跌 Order Block（供給區）
    """
    blocks: list[dict] = []
    if len(candles) < 11:
        return blocks
    for i in range(10, len(candles)):
        avg_body = sum(k.body() for k in candles[i - 10:i]) / 10
        if avg_body == 0:
            continue
        candle = candles[i]
        if candle.body() < 1.5 * avg_body:
            continue  # 非推動線
        for j in range(i - 1, max(i - 6, -1), -1):
            prev = candles[j]
            if candle.is_bullish() and prev.is_bearish():
                if not any(b["index"] == j and b["type"] == "看漲 Order Block" for b in blocks):
                    blocks.append({"type": "看漲 Order Block", "direction": "多頭", "index": j,
                                   "time": prev.time.astimezone(TAIPEI).isoformat(),
                                   "top": prev.high, "bottom": prev.low,
                                   "note": f"向上推動前的最後一根陰線，區間 {prev.low} - {prev.high}"})
                break
            if candle.is_bearish() and prev.is_bullish():
                if not any(b["index"] == j and b["type"] == "看跌 Order Block" for b in blocks):
                    blocks.append({"type": "看跌 Order Block", "direction": "空頭", "index": j,
                                   "time": prev.time.astimezone(TAIPEI).isoformat(),
                                   "top": prev.high, "bottom": prev.low,
                                   "note": f"向下推動前的最後一根陽線，區間 {prev.low} - {prev.high}"})
                break
    return blocks


# ---------------------------------------------------------------------------
# Premium / Discount、SNR、Previous Day High/Low、交易時段
# ---------------------------------------------------------------------------

def premium_discount(candles: list[Candle], lookback: int = 20) -> dict:
    """Premium / Discount：以最近 lookback 根區間的高低點計算，0.5 Equilibrium 為分界。
    價格在 Equilibrium 之上為 Premium（溢價區，偏空操作思維）；之下為 Discount（折價區，偏多操作思維）。
    """
    window = candles[-lookback:] if len(candles) >= lookback else candles
    range_high = max(k.high for k in window)
    range_low = min(k.low for k in window)
    equilibrium = (range_high + range_low) / 2
    last = candles[-1].close
    zone = "Premium（溢價區）" if last > equilibrium else (
        "Discount（折價區）" if last < equilibrium else "Equilibrium（均衡價）")
    return {"range_high": range_high, "range_low": range_low,
            "equilibrium_0.5": round(equilibrium, 2), "last_price": last,
            "zone": zone, "lookback": len(window),
            "note": f"現價 {last} 位於 {zone}，分界 {round(equilibrium, 2)}"}


def round_number_levels(price: float) -> list[float]:
    """整數關口：最近的 10、50、100 美元整數價位（上下各取）。"""
    levels: set[float] = set()
    for step in (10, 50, 100):
        base = math.floor(price / step) * step
        for candidate in (base - step, base, base + step):
            if candidate > 0:
                levels.add(float(candidate))
    return sorted(levels)


def snr_levels(swing_highs: list[SwingPoint], swing_lows: list[SwingPoint],
               last_price: float, max_levels: int = 5) -> dict:
    """SNR（支撐／阻力）：近期 Swing 高低點 + 整數關口。
    阻力 = 高於現價的 Swing High 與整數關口（由近到遠）；支撐 = 低於現價者。
    """
    resistances = sorted({p.price for p in swing_highs if p.price > last_price})[:max_levels]
    supports = sorted({p.price for p in swing_lows if p.price < last_price}, reverse=True)[:max_levels]
    rounds = round_number_levels(last_price)
    return {"resistances": resistances,
            "supports": supports,
            "round_numbers": [r for r in rounds if r != last_price],
            "note": "阻力／支撐取自近期 Swing 高低點；整數關口為心理價位，僅供參考"}


def previous_day_high_low(candles: list[Candle]) -> dict:
    """Previous Day High / Low（前一日高低點，以台北時間的日界劃分）。"""
    if not candles:
        return {"previous_day_high": None, "previous_day_low": None, "date": None,
                "note": "無資料，無法計算前一日高低點"}
    by_day: dict[date, list[Candle]] = {}
    for k in candles:
        by_day.setdefault(k.time.astimezone(TAIPEI).date(), []).append(k)
    days = sorted(by_day)
    if len(days) < 2:
        return {"previous_day_high": None, "previous_day_low": None, "date": None,
                "note": "資料不足一日，無法計算前一日高低點"}
    prev_day = days[-2]
    day_candles = by_day[prev_day]
    return {"previous_day_high": max(k.high for k in day_candles),
            "previous_day_low": min(k.low for k in day_candles),
            "date": prev_day.isoformat(),
            "note": f"前一日（{prev_day}，台北時間）高點／低點"}


def session_ranges(day: date) -> dict:
    """各交易時段在指定日期（台北日期）的開收時間，以台北時間輸出。

    開盤時刻以當地市場時間定義，再用 zoneinfo 換算為台北時間，
    因此美東 EST/EDT、倫敦 GMT/BST 的夏令轉換會自動反映：
    - 亞洲盤：07:00 台北時間開盤，15:00 台北時間收盤
    - 倫敦盤：08:00 倫敦時間開盤，16:30 倫敦時間收盤
    - 紐約盤：09:30 美東時間開盤，16:00 美東時間收盤
    回傳同時附上當地時區縮寫（EST/EDT、GMT/BST），以便核對夏令狀態。
    """
    def fmt(dt: datetime) -> str:
        return dt.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M 台北時間")

    asia_open = datetime.combine(day, time(7, 0), tzinfo=TAIPEI)
    asia_close = datetime.combine(day, time(15, 0), tzinfo=TAIPEI)
    london_open_local = datetime.combine(day, time(8, 0), tzinfo=LONDON)
    london_close_local = datetime.combine(day, time(16, 30), tzinfo=LONDON)
    ny_open_local = datetime.combine(day, time(9, 30), tzinfo=NEW_YORK)
    ny_close_local = datetime.combine(day, time(16, 0), tzinfo=NEW_YORK)
    return {
        "date_taipei": day.isoformat(),
        "亞洲盤 (Asia)": {"open": fmt(asia_open), "close": fmt(asia_close),
                        "note": "台北時間 07:00-15:00"},
        "倫敦盤 (London)": {
            "open": fmt(london_open_local), "close": fmt(london_close_local),
            "note": f"倫敦時間 08:00-16:30（當地時區 {london_open_local.strftime('%Z')}，"
                    f"夏令 GMT/BST 由 zoneinfo 自動處理）"},
        "紐約盤 (New York)": {
            "open": fmt(ny_open_local), "close": fmt(ny_close_local),
            "note": f"美東時間 09:30-16:00（當地時區 {ny_open_local.strftime('%Z')}，"
                    f"夏令 EST/EDT 由 zoneinfo 自動處理）"},
        "approx_taipei": SESSION_TAIPEI_APPROX,
    }


def session_range_for_candle(candle: Candle, lookback_days: int = 3) -> dict:
    """計算一根 K 線所在日期前後數日的各盤區間（亞洲／倫敦／紐約）。"""
    day = candle.time.astimezone(TAIPEI).date()
    out = {}
    for offset in range(-1, lookback_days):
        d = day + timedelta(days=offset)
        out[d.isoformat()] = session_ranges(d)
    return out


# ---------------------------------------------------------------------------
# 情境輸出：多頭 / 空頭 / 觀望
# ---------------------------------------------------------------------------

def build_scenarios(result: AnalysisResult) -> dict:
    """依結構訊號組成三種情境，每種情境皆附成立條件與失效條件。

    計分邏輯（僅為規則彙整，非預測保證）：
    - 多頭分：最近 BOS/CHoCH 偏多、掃下方流動性、未回補看漲 FVG、現價在 Discount 區。
    - 空頭分：最近 BOS/CHoCH 偏空、掃上方流動性、未回補看跌 FVG、現價在 Premium 區。
    兩者皆無明確優勢 → 觀望為主。
    """
    pdh = result.previous_day.get("previous_day_high")
    pdl = result.previous_day.get("previous_day_low")
    zone = result.premium_discount.get("zone", "")
    supports = result.snr_levels.get("supports", [])
    resistances = result.snr_levels.get("resistances", [])

    bullish_signals = []
    bearish_signals = []
    for event in result.bos_events[-3:]:
        (bullish_signals if event["direction"] == "多頭" else bearish_signals).append(event["type"])
    for sweep in result.liquidity_sweeps[-3:]:
        (bullish_signals if sweep["direction"] == "潛在多頭" else bearish_signals).append(sweep["type"])
    for fvg in result.fvgs:
        if not fvg["filled"]:
            (bullish_signals if fvg["direction"] == "多頭" else bearish_signals).append(fvg["type"])
    if "Discount" in zone:
        bullish_signals.append("現價位於 Discount（折價區）")
    if "Premium" in zone:
        bearish_signals.append("現價位於 Premium（溢價區）")

    bullish = {
        "bias": "偏多" if len(bullish_signals) > len(bearish_signals) else "條件未齊",
        "supporting_signals": bullish_signals,
        "成立條件": [
            "現價站穩最近支撐／看漲 Order Block 或未回補看漲 FVG 之上",
            "出現多頭 BOS（收盤價突破前高），且回踩不跌破該突破高點",
            "若現價在 Discount 區，等待掃下方流動性後出現多頭反轉確認",
        ],
        "失效條件": [
            f"收盤價跌破最近支撐 {supports[0] if supports else '（無明確支撐）'}，多頭結構失效",
            "出現空頭 CHoCH（收盤價跌破前低），偏多情境取消",
            f"前一日低點 {pdl} 失守，短線轉弱",
        ],
        "目標參考": [
            f"上方阻力：{resistances[:3] if resistances else '無明確阻力'}",
            f"前一日高點：{pdh}",
            "目標盈虧比至少 1:2，停損設於結構失效價之外（風控見 risk/position_sizer.py）",
        ],
    }
    bearish = {
        "bias": "偏空" if len(bearish_signals) > len(bullish_signals) else "條件未齊",
        "supporting_signals": bearish_signals,
        "成立條件": [
            "現價受阻於最近阻力／看跌 Order Block 或未回補看跌 FVG 之下",
            "出現空頭 BOS（收盤價跌破前低），且反彈不站回該跌破低點",
            "若現價在 Premium 區，等待掃上方流動性後出現空頭反轉確認",
        ],
        "失效條件": [
            f"收盤價站回最近阻力 {resistances[0] if resistances else '（無明確阻力）'} 之上，空頭結構失效",
            "出現多頭 CHoCH（收盤價突破前高），偏空情境取消",
            f"前一日高點 {pdh} 被收盤價突破，短線轉強",
        ],
        "目標參考": [
            f"下方支撐：{supports[:3] if supports else '無明確支撐'}",
            f"前一日低點：{pdl}",
            "目標盈虧比至少 1:2，停損設於結構失效價之外（風控見 risk/position_sizer.py）",
        ],
    }
    neutral = {
        "bias": "觀望" if len(bullish_signals) == len(bearish_signals) else "次要情境",
        "supporting_signals": ["多空訊號互抵或結構不明"] if len(bullish_signals) == len(bearish_signals) else ["等待結構表態"],
        "成立條件": [
            "現價位於 Equilibrium（均衡價）附近，無明確 Premium/Discount 優勢",
            "多空 BOS/CHoCH、FVG、流動性掃蕩訊號互相矛盾或皆未出現",
            "重要數據／盤別轉換前，波動方向不明",
        ],
        "失效條件": [
            "出現明確 BOS + 方向性 FVG/Order Block 回踩確認，觀望情境結束，轉向多頭或空頭情境",
            "收盤價有效突破前一日高點或低點，區間被打破",
        ],
        "建議": "沒有明確機會時建議觀望，不強行交易；等待倫敦／紐約盤出現結構確認再評估。",
    }
    return {"多頭情境": bullish, "空頭情境": bearish, "觀望情境": neutral}


def trend_bias_from_events(bos_events: list[dict], zone: str) -> str:
    """由最近結構事件與 Premium/Discount 區綜合判定偏向；無明確訊號則回傳「盤整／無法判斷」。"""
    if not bos_events:
        return "盤整／方向不明"
    last = bos_events[-1]
    if "CHoCH" in last["type"]:
        return "可能轉向（CHoCH）— 需進一步確認"
    if last["direction"] == "多頭":
        return "多頭偏多" if "Discount" in zone else "多頭偏多（但現價非折價區，追價需謹慎）"
    return "空頭偏空" if "Premium" in zone else "空頭偏空（但現價非溢價區，追價需謹慎）"


# ---------------------------------------------------------------------------
# 主分析流程
# ---------------------------------------------------------------------------

def analyze(candles: list[Candle], timeframe: str = "未指定", swing_n: int = 5,
            is_sample_data: bool = False) -> AnalysisResult:
    """對一組 K 線執行完整技術分析。資料不足時回傳 status=無法判斷。"""
    if not candles or len(candles) < MIN_CANDLES:
        return AnalysisResult(
            status="無法判斷",
            reason=(f"可靠 K 線僅 {len(candles)} 根，低於最低需求 {MIN_CANDLES} 根，"
                    "無法建立 Market Structure、FVG、Order Block 等判斷。請提供足夠的 Yahoo GC=F 資料。"),
            is_sample_data=is_sample_data, timeframe=timeframe,
            candle_count=len(candles),
            last_price=candles[-1].close if candles else None,
            last_time=candles[-1].time.astimezone(TAIPEI).isoformat() if candles else None,
        )

    swing_highs, swing_lows = find_swings(candles, n=swing_n)
    bos_events = detect_bos_choch(candles, swing_highs, swing_lows)
    sweeps = detect_liquidity_sweeps(candles, swing_highs, swing_lows)
    fvgs = detect_fvg(candles)
    order_blocks = detect_order_blocks(candles)
    pd = premium_discount(candles)
    snr = snr_levels(swing_highs, swing_lows, candles[-1].close)
    prev_day = previous_day_high_low(candles)
    sessions = session_range_for_candle(candles[-1])

    result = AnalysisResult(
        status="可分析",
        reason="資料充足，已完成結構分析；以下為規則彙整，非交易建議，不保證獲利。",
        is_sample_data=is_sample_data, symbol="XAUUSD", timeframe=timeframe,
        candle_count=len(candles), last_price=candles[-1].close,
        last_time=candles[-1].time.astimezone(TAIPEI).isoformat(),
        trend_bias=trend_bias_from_events(bos_events, pd["zone"]),
        swing_highs=[{"index": p.index, "time": p.time.astimezone(TAIPEI).isoformat(), "price": p.price} for p in swing_highs],
        swing_lows=[{"index": p.index, "time": p.time.astimezone(TAIPEI).isoformat(), "price": p.price} for p in swing_lows],
        bos_events=bos_events, liquidity_sweeps=sweeps, fvgs=fvgs,
        order_blocks=order_blocks, premium_discount=pd, snr_levels=snr,
        previous_day=prev_day, sessions=sessions,
    )
    result.scenarios = build_scenarios(result)
    return result


def result_to_dict(result: AnalysisResult) -> dict:
    """AnalysisResult 轉為可 JSON 序列化的 dict。"""
    return asdict(result)


def print_report(result: AnalysisResult) -> None:
    """印出中文摘要 + JSON（供人讀與程式讀）。"""
    print("=" * 60)
    print("XAUUSD 技術分析報告（ICT / SNR 框架）")
    print("=" * 60)
    print("平台：Vest Market（第三方說法稱無 MT5／TradingView／API，待使用者核實；行情資料取自 Yahoo GC=F）")
    print(f"狀態：{result.status}")
    if result.is_sample_data:
        print("⚠ 資料來源：內建範例 OHLC（僅供單元測試），絕非真實行情，不得據此交易。")
    if result.status == "無法判斷":
        print(f"原因：{result.reason}")
        print("建議：觀望。請提供 data/raw/ 下的 Yahoo GC=F CSV/JSON 後再分析。")
        print("=" * 60)
        print(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2))
        return
    print(f"說明：{result.reason}")
    print(f"商品：{result.symbol}｜週期：{result.timeframe}｜K 線數量：{result.candle_count}")
    print(f"最新收盤價：{result.last_price}（{result.last_time}，台北時間）")
    print(f"趨勢偏向：{result.trend_bias}")
    print()
    print("【Market Structure】")
    print(f"  Swing High（{len(result.swing_highs)} 個）：{[p['price'] for p in result.swing_highs]}")
    print(f"  Swing Low（{len(result.swing_lows)} 個）：{[p['price'] for p in result.swing_lows]}")
    print("  BOS / CHoCH 事件：")
    if result.bos_events:
        for event in result.bos_events:
            print(f"    - {event['time']} {event['type']}：{event['note']}")
    else:
        print("    - 無（區間內未出現收盤價突破前高／前低）")
    print()
    print("【Liquidity Sweep（流動性掃蕩）】")
    if result.liquidity_sweeps:
        for sweep in result.liquidity_sweeps:
            print(f"  - {sweep['time']} {sweep['type']}：{sweep['note']}")
    else:
        print("  - 無")
    print()
    print("【FVG（Fair Value Gap，未回補者；已回補數量另計）】")
    unfilled = [f for f in result.fvgs if not f["filled"]]
    filled_count = len(result.fvgs) - len(unfilled)
    if unfilled:
        for fvg in unfilled:
            print(f"  - {fvg['time']} {fvg['type']} {fvg['bottom']} - {fvg['top']}：{fvg['note']}")
    else:
        print("  - 無未回補缺口")
    print(f"  （已回補 FVG 共 {filled_count} 個，詳見 JSON）")
    print()
    print("【Order Block（訂單塊）】")
    if result.order_blocks:
        for block in result.order_blocks:
            print(f"  - {block['time']} {block['type']} {block['bottom']} - {block['top']}：{block['note']}")
    else:
        print("  - 無")
    print()
    pd = result.premium_discount
    print(f"【Premium / Discount】區間 {pd['range_low']} - {pd['range_high']}，"
          f"Equilibrium 0.5 = {pd['equilibrium_0.5']}，現價位於 {pd['zone']}")
    snr = result.snr_levels
    print(f"【SNR】阻力：{snr['resistances']}｜支撐：{snr['supports']}｜整數關口：{snr['round_numbers']}")
    prev = result.previous_day
    print(f"【Previous Day High/Low】{prev.get('date')}：高點 {prev.get('previous_day_high')}／低點 {prev.get('previous_day_low')}")
    print()
    print("【交易時段（台北時間，夏令由 zoneinfo 自動處理）】")
    for day_key, day_info in result.sessions.items():
        if isinstance(day_info, dict):
            print(f"  台北日期 {day_key}：")
            for name, info in day_info.items():
                if isinstance(info, dict) and "open" in info:
                    print(f"    {name}：{info['open']} 至 {info['close']}")
                    print(f"      {info['note']}")
    print()
    print("【情境分析】")
    for name, scenario in result.scenarios.items():
        print(f"  {name}（{scenario.get('bias', '')}）")
        print(f"    支持訊號：{scenario.get('supporting_signals') or '無'}")
        print(f"    成立條件：{'; '.join(scenario.get('成立條件', []))}")
        print(f"    失效條件：{'; '.join(scenario.get('失效條件', []))}")
        refs = scenario.get("目標參考") or scenario.get("建議")
        print(f"    目標／建議：{refs}")
    print()
    print("免責聲明：本報告為規則彙整，不構成交易建議，不保證獲利；下單前請自行確認風控。")
    print("=" * 60)
    print(json.dumps(result_to_dict(result), ensure_ascii=False, indent=2))

# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="XAUUSD 技術分析（ICT / SNR）：讀取 Yahoo GC=F CSV/JSON，輸出結構化中文報告。")
    parser.add_argument("--file", help="指定 Yahoo GC=F CSV 或 JSON 檔案路徑")
    parser.add_argument("--timeframe", default="未指定", help="週期標示，例如 H1、H4、D1")
    parser.add_argument("--swing-n", type=int, default=5, help="Swing High/Low 的左右比較根數，預設 5")
    parser.add_argument("--sample", action="store_true",
                        help="使用內建範例 OHLC 做單元測試（明確標註為範例資料，非真實行情）")
    parser.add_argument("--raw-dir", default=None,
                        help="data/raw 目錄（預設為本檔上層的 data/raw）")
    args = parser.parse_args(argv)

    if args.sample:
        result = analyze(sample_candles(), timeframe=args.timeframe or "範例",
                         swing_n=args.swing_n, is_sample_data=True)
        print_report(result)
        return 0

    candles: list[Candle] = []
    source = None
    if args.file:
        if not os.path.isfile(args.file):
            result = AnalysisResult(status="無法判斷",
                                    reason=f"指定檔案不存在：{args.file}，無法取得可靠行情資料。",
                                    timeframe=args.timeframe)
            print_report(result)
            return 0
        try:
            candles = load_file(args.file)
        except (OSError, ValueError, json.JSONDecodeError, csv.Error) as exc:
            result = AnalysisResult(status="無法判斷",
                                    reason=f"檔案讀取失敗（{args.file}）：{exc}，無法取得可靠行情資料。",
                                    timeframe=args.timeframe)
            print_report(result)
            return 0
        source = args.file
    else:
        raw_dir = args.raw_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                               "data", "raw")
        files = find_raw_files(raw_dir)
        if not files:
            result = AnalysisResult(
                status="無法判斷",
                reason=(f"data/raw/ 下尚無 Yahoo GC=F CSV/JSON 檔案（搜尋目錄：{raw_dir}），"
                        "無可靠行情資料，無法判斷。請先下載資料，或以 --sample 做單元測試。"),
                timeframe=args.timeframe)
            print_report(result)
            return 0
        # 未指定檔案時，逐一讀取全部 raw 檔案，取有效 K 線最多的檔案
        # （不同週期檔案並存時，避免誤取 K 線過少的檔案導致無法判斷）
        best_candles: list[Candle] = []
        best_source = None
        for candidate in files:
            try:
                loaded = load_file(candidate)
            except (OSError, ValueError, json.JSONDecodeError, csv.Error):
                continue
            if len(loaded) > len(best_candles):
                best_candles, best_source = loaded, candidate
        if best_source is None or not best_candles:
            result = AnalysisResult(
                status="無法判斷",
                reason=(f"data/raw/ 下 {len(files)} 個檔案皆無有效 K 線，"
                        "無可靠行情資料，無法判斷。請檢查資料檔案格式。"),
                timeframe=args.timeframe)
            print_report(result)
            return 0
        candles, source = best_candles, best_source

    print(f"資料來源：{source}（共 {len(candles)} 根有效 K 線）", file=sys.stderr)
    result = analyze(candles, timeframe=args.timeframe, swing_n=args.swing_n)
    print_report(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
