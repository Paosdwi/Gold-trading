# -*- coding: utf-8 -*-
"""
XAUUSD 資料抓取程式（Project Trading Intelligence）
僅用 Python 標準函式庫（urllib / json / csv / datetime）。

資料限制說明（請先閱讀）：
1. GC=F 是 COMEX 黃金期貨（Gold Futures），作為 XAUUSD 現貨的代理（proxy），
   與現貨 XAUUSD 之間存在基差（basis / spread），期貨價不等於現貨價，
   不可直接混用於精確的現貨進出場價位計算。
2. Yahoo Finance 有延遲（非即時 tick），且可能限流（HTTP 429）；
   本程式遇 429 / 網路失敗時最多重試 2 次（間隔 5 秒），失敗不捏造價格。
3. gold-api.com 提供 XAU 現貨價，但其更新頻率與延遲以該 API 回傳的
   updatedAt 為準；本程式同時記錄抓取時間與資料時間戳。
4. 本程式抓取的是 OHLCV K 線（非即時 tick），不適合做 tick 級回測。
5. Yahoo 不提供 4h interval，H4 由 1h K 線聚合（resample）而成；
   XAUUSD=X 在 Yahoo 回傳 No data found，故不使用，改用 GC=F 為主來源。
"""
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

CST = timezone(timedelta(hours=8))
UTC = timezone.utc
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAW_DIR = os.path.join(BASE_DIR, "raw")
os.makedirs(RAW_DIR, exist_ok=True)
GOLD_API_URL = "https://api.gold-api.com/price/XAU"
YAHOO_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/GC%3DF"
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
YAHOO_JOBS = [("1d", "1d", "3mo"), ("1h", "1h", "5d"), ("15m", "15m", "5d")]


def now_str():
    """回傳 (台灣時間字串, UTC 時間字串)。"""
    now_utc = datetime.now(UTC)
    now_cst = now_utc.astimezone(CST)
    return (
        now_cst.strftime("%Y-%m-%d %H:%M:%S CST"),
        now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
    )


def fetch_url(url, max_retries=2, retry_delay=5):
    """抓取 URL，遇 429 / 網路失敗重試最多 2 次，失敗回傳 (None, 錯誤訊息)。"""
    last_err = ""
    for attempt in range(max_retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.read().decode("utf-8"), ""
        except urllib.error.HTTPError as e:
            last_err = "HTTP %s %s" % (e.code, e.reason)
            print("  [警告] 抓取失敗（第 %s 次）：%s -> %s" % (attempt + 1, url, last_err), flush=True)
            try:
                body = e.read().decode("utf-8", errors="ignore")[:200]
                if body:
                    print("  [警告] 回應內容摘要：%s" % body, flush=True)
            except Exception:
                pass
        except Exception as e:
            last_err = "%s: %s" % (type(e).__name__, e)
            print("  [警告] 抓取失敗（第 %s 次）：%s -> %s" % (attempt + 1, url, last_err), flush=True)
        if attempt < max_retries:
            print("  [資訊] %s 秒後重試…" % retry_delay, flush=True)
            time.sleep(retry_delay)
    return None, last_err


def fetch_spot(date_tag):
    """抓 gold-api XAU 現貨價，成功回傳 (record, '')，失敗回傳 (None, 錯誤訊息)。"""
    print("[1/2] 抓取 gold-api XAU 現貨價…", flush=True)
    print("  來源：%s" % GOLD_API_URL, flush=True)
    raw, err = fetch_url(GOLD_API_URL)
    fetch_cst, fetch_utc = now_str()
    if raw is None:
        print("  [錯誤] gold-api 抓取失敗：%s" % err, flush=True)
        return None, err
    try:
        data = json.loads(raw)
    except Exception as e:
        print("  [錯誤] gold-api JSON 解析失敗：%s，原始內容：%s" % (e, raw[:200]), flush=True)
        return None, "JSON 解析失敗：%s" % e
    price = data.get("price")
    print("  [成功] XAU 現貨價：%s USD，updatedAt：%s" % (price, data.get("updatedAt")), flush=True)
    record = {
        "symbol": "XAUUSD",
        "source": "gold-api.com",
        "source_url": GOLD_API_URL,
        "fetch_time_cst": fetch_cst,
        "fetch_time_utc": fetch_utc,
        "data_timestamp": data.get("updatedAt"),
        "data_timestamp_note": "gold-api 回傳的 updatedAt（資料時間戳，非抓取時間）",
        "price_usd": price,
        "prev_close_price": data.get("prevClosePrice"),
        "open_price": data.get("openPrice"),
        "low_price": data.get("lowPrice"),
        "high_price": data.get("highPrice"),
        "change": data.get("ch"),
        "change_percent": data.get("chp"),
        "raw": data,
    }
    path = os.path.join(RAW_DIR, "xauusd_spot_%s.json" % date_tag)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    print("  [已存檔] %s" % path, flush=True)
    return record, ""


def parse_yahoo(raw):
    """解析 Yahoo chart API 回傳，取 meta 與 OHLCV 列表。"""
    data = json.loads(raw)
    chart = data.get("chart", {})
    if chart.get("error"):
        return None, None, "Yahoo API error：%s" % chart["error"]
    results = chart.get("result") or []
    if not results:
        return None, None, "Yahoo 回傳 No data found（result 為空）"
    r = results[0]
    meta = r.get("meta", {})
    timestamps = r.get("timestamp") or []
    quote = (r.get("indicators", {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []
    rows = []
    for i, ts in enumerate(timestamps):
        dt_utc = datetime.fromtimestamp(ts, tz=UTC)
        dt_cst = dt_utc.astimezone(CST)
        rows.append({
            "timestamp_utc": dt_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "timestamp_cst": dt_cst.strftime("%Y-%m-%d %H:%M:%S CST"),
            "timestamp_unix": ts,
            "open": opens[i] if i < len(opens) else None,
            "high": highs[i] if i < len(highs) else None,
            "low": lows[i] if i < len(lows) else None,
            "close": closes[i] if i < len(closes) else None,
            "volume": volumes[i] if i < len(volumes) else None,
        })
    return meta, rows, ""


def aggregate_4h(rows_1h):
    """將 1h K 線聚合為 4h K 線（以台灣時間 00/04/08/12/16/20 時為邊界）。"""
    buckets = {}
    for r in rows_1h:
        dt = datetime.strptime(r["timestamp_cst"], "%Y-%m-%d %H:%M:%S CST")
        bucket_hour = (dt.hour // 4) * 4
        key = dt.replace(hour=bucket_hour, minute=0, second=0)
        buckets.setdefault(key, []).append(r)
    out = []
    for key in sorted(buckets):
        grp = sorted(buckets[key], key=lambda x: x["timestamp_unix"])
        opens = [x["open"] for x in grp if x["open"] is not None]
        closes = [x["close"] for x in grp if x["close"] is not None]
        highs = [x["high"] for x in grp if x["high"] is not None]
        lows = [x["low"] for x in grp if x["low"] is not None]
        vols = [x["volume"] for x in grp if x["volume"] is not None]
        if not opens:
            continue
        out.append({
            "timestamp_utc": grp[0]["timestamp_utc"],
            "timestamp_cst": key.strftime("%Y-%m-%d %H:%M:%S CST"),
            "timestamp_unix": int(key.replace(tzinfo=CST).timestamp()),
            "open": opens[0],
            "high": max(highs) if highs else None,
            "low": min(lows) if lows else None,
            "close": closes[-1],
            "volume": sum(vols) if vols else None,
        })
    return out


def save_csv_json(label, rows, meta, url, interval, range_, date_tag, note):
    """存 CSV 與 JSON（含來源、抓取時間、資料時間戳）。"""
    fetch_cst, fetch_utc = now_str()
    csv_path = os.path.join(RAW_DIR, "gcf_%s_%s.csv" % (label, date_tag))
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["timestamp_cst", "timestamp_utc", "timestamp_unix", "open", "high", "low", "close", "volume"])
        w.writeheader()
        w.writerows(rows)
    print("  [已存檔] %s" % csv_path, flush=True)
    rmt = meta.get("regularMarketTime") if meta else None
    json_path = os.path.join(RAW_DIR, "gcf_%s_%s.json" % (label, date_tag))
    record = {
        "symbol": "GC=F",
        "symbol_note": "COMEX 黃金期貨，作為 XAUUSD 現貨的代理，與現貨有基差",
        "source": "Yahoo Finance chart API",
        "source_url": url,
        "interval": interval,
        "range": range_,
        "fetch_time_cst": fetch_cst,
        "fetch_time_utc": fetch_utc,
        "data_timestamp": rmt,
        "data_timestamp_note": note,
        "regular_market_price": meta.get("regularMarketPrice") if meta else None,
        "previous_close": meta.get("previousClose") if meta else None,
        "currency": meta.get("currency") if meta else None,
        "exchange": meta.get("exchangeName") if meta else None,
        "rows": rows,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    print("  [已存檔] %s" % json_path, flush=True)


def fetch_yahoo(date_tag):
    """抓 Yahoo GC=F 各週期，成功回傳 ({週期: rows}, {週期: 錯誤})，失敗的週期記錄並跳過。"""
    print("[2/2] 抓取 Yahoo Finance GC=F（COMEX 黃金期貨，XAUUSD 代理）…", flush=True)
    results = {}
    errors = {}
    rows_1h = None
    for label, interval, range_ in YAHOO_JOBS:
        url = "%s?range=%s&interval=%s" % (YAHOO_BASE, range_, interval)
        print("  週期 %s（interval=%s, range=%s）…" % (label, interval, range_), flush=True)
        raw, err = fetch_url(url)
        if raw is None:
            print("  [錯誤] Yahoo %s 抓取失敗：%s，已跳過此週期（不捏造價格）" % (label, err), flush=True)
            errors[label] = err
            continue
        meta, rows, perr = parse_yahoo(raw)
        if perr:
            print("  [錯誤] Yahoo %s 解析失敗：%s，已跳過此週期" % (label, perr), flush=True)
            errors[label] = perr
            continue
        if not rows:
            print("  [錯誤] Yahoo %s 無資料，已跳過此週期" % label, flush=True)
            errors[label] = "無資料"
            continue
        rmt = meta.get("regularMarketTime")
        rmt_note = ""
        if rmt:
            rmt_dt = datetime.fromtimestamp(rmt, tz=UTC).astimezone(CST)
            rmt_note = rmt_dt.strftime("%Y-%m-%d %H:%M:%S CST")
        print("  [成功] %s：%s 根 K 線，regularMarketPrice=%s，previousClose=%s，regularMarketTime=%s，第一根=%s，最後一根=%s" % (
            label, len(rows), meta.get("regularMarketPrice"), meta.get("previousClose"),
            rmt_note or rmt, rows[0]["timestamp_cst"], rows[-1]["timestamp_cst"]), flush=True)
        results[label] = rows
        if label == "1h":
            rows_1h = rows
        save_csv_json(label, rows, meta, url, interval, range_, date_tag,
                      "Yahoo regularMarketTime（資料時間戳）；Yahoo 有延遲，非即時 tick")
    if rows_1h:
        print("  週期 4h（由 1h 聚合，Yahoo 無 4h interval）…", flush=True)
        rows_4h = aggregate_4h(rows_1h)
        results["4h"] = rows_4h
        print("  [成功] 4h：%s 根 K 線（由 %s 根 1h 聚合）" % (len(rows_4h), len(rows_1h)), flush=True)
        save_csv_json("4h", rows_4h, None, "%s?range=5d&interval=1h" % YAHOO_BASE,
                      "4h", "5d（源自 1h）", date_tag,
                      "Yahoo 有延遲，非即時 tick；H4 為 1h 聚合 K 線")
    else:
        print("  [警告] 無 1h 資料，無法聚合 4h，已跳過 4h", flush=True)
        errors["4h"] = "無 1h 資料可聚合"
    return results, errors


def main():
    fetch_cst, fetch_utc = now_str()
    date_tag = datetime.now(CST).strftime("%Y%m%d")
    print("=" * 60)
    print("XAUUSD 資料抓取（Project Trading Intelligence）")
    print("抓取時間（台灣）：%s" % fetch_cst)
    print("抓取時間（UTC）：%s" % fetch_utc)
    print("存檔目錄：%s" % RAW_DIR)
    print("=" * 60, flush=True)
    spot, spot_err = fetch_spot(date_tag)
    yahoo_results, yahoo_errors = fetch_yahoo(date_tag)
    print("-" * 60)
    print("【摘要】", flush=True)
    if spot:
        print("  gold-api 現貨：成功，XAU %s USD，updatedAt=%s" % (spot.get("price_usd"), spot.get("data_timestamp")), flush=True)
    else:
        print("  gold-api 現貨：失敗（%s）" % spot_err, flush=True)
    for label in ["1d", "1h", "4h", "15m"]:
        if label in yahoo_results:
            print("  Yahoo GC=F %s：成功，%s 根 K 線" % (label, len(yahoo_results[label])), flush=True)
        else:
            print("  Yahoo GC=F %s：失敗（%s）" % (label, yahoo_errors.get(label, "未知錯誤")), flush=True)
    if spot is None and not yahoo_results:
        err_path = os.path.join(RAW_DIR, "fetch_error_%s.json" % date_tag)
        err_record = {
            "fetch_time_cst": fetch_cst,
            "fetch_time_utc": fetch_utc,
            "spot_error": spot_err,
            "yahoo_errors": yahoo_errors,
            "message": "兩個來源皆失敗，未取得任何價格，未捏造任何價格。",
        }
        with open(err_path, "w", encoding="utf-8") as f:
            json.dump(err_record, f, ensure_ascii=False, indent=2)
        print("  [錯誤] 兩個來源皆失敗，已寫出錯誤檔：%s" % err_path, flush=True)
        print("抓取失敗：兩個來源皆無資料，退出碼 1", flush=True)
        return 1
    print("抓取完成（至少一個來源成功），退出碼 0", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
