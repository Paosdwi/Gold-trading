# Data Plan

## Context provenance
- `然後可以做一個有影響到黃金價格的新聞網站給我嗎` (verbatim user request; the whole artifact — a news site focused on what moves the gold price)
- `每則重要資訊必須附上來源、發布時間、可信度、可能影響及反向情境。區分已確認事實、市場預期與你的推論` (prior user statement from Project Trading Intelligence brief; shaped the per-article fields: source, time, impact direction/strength, impact note, and fact-vs-inference labeling)
- `除了直接影響金價的大新聞，也要收錄「能從新聞發現細微變化」的內容…每一則都要標註變化是什麼、跟上一次比差在哪、可能對黃金有什麼影響` (user follow-up in this build; shaped the dedicated 細微變化 section with whatChanged / vsBefore / impactNote fields)
- `Gold news: include subtle-change signals, not just major headlines — e.g. small shifts in Fed wording, central-bank gold reserves, ETF flows, COT positioning, DXY/yields` (user preference recorded in MEMORY.md 2026-12-10; same direction as the follow-up)
- User trades XAUUSD across Asia/London/New York sessions, ICT + SNR, UTC+8 (prior user statements; shaped the driver dashboard — DXY, US yields, GLD — and Taiwan-time display)

## Tested sources
### gold-api.com spot price (plain fetch)
**Used by**: refreshMarket action (hero gold price)
**Test command**: `curl -s 'https://api.gold-api.com/price/XAU'`
**Sample output**: `{"symbol":"XAU","price":3781.379883,"currency":"USD","updatedAt":"2026-12-10T06:58:08Z"}`
**Processing**: store price + updatedAt as the spot snapshot; render with its as-of time; on failure keep last cached snapshot and label it stale.

### Yahoo Finance chart API for GC=F (plain fetch)
**Used by**: refreshMarket action (price history chart)
**Test command**: `curl -s 'https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=5d&interval=1d' -H 'User-Agent: Mozilla/5.0'`
**Sample output**: meta regularMarketPrice 3782.4, day high 3867.1, day low 3777.1, chartPreviousClose 3784.8, 52-week high 5586.2 / low 3425.2
**Processing**: daily closes for the last ~30 days rendered as the hero price chart; COMEX futures labeled as such, distinct from the spot quote.

### ctx.tool.finance_ticker — driver quotes
**Used by**: refreshMarket action (driver dashboard: GLD, UUP as DXY proxy, TLT as long-yield proxy)
**Test command**: probe-ctx snippet calling finance_ticker for GLD, UUP, TLT, GOLD, DXY, GC=F
**Sample output**: GLD exact → SPDR Gold Shares 352.71, +2.35%, as_of 2026-12-10T09:29:37Z; UUP exact → 29.92, −0.10%; TLT exact → 81.07, +0.86%. GOLD and DXY resolved `none`; `GC=F` is rejected by the tool's symbol validation.
**Processing**: one call per symbol via Promise.all; nullable fields degrade gracefully; UUP/TLT labeled as proxies, never presented as DXY or the 10Y yield themselves.

## Web-search sources
### Gold-moving news (major headlines)
**Delivered by**: refreshNews action → ctx.tool.web_search with several English queries (gold price + Fed/CPI/NFP, central bank gold buying, geopolitics safe haven, gold ETF flows), distilled by ctx.inference.complete into typed rows
**Checked with**: probe-ctx `ctx.tool.web_search("gold price news today Fed rate decision impact XAUUSD")` → 6 results with title/url/source/snippet (e.g. WSJ "Gold Dipped After Fed Decision", front-month Comex settled $3,776.10). published_at is a hint only; ordering falls back to search rank and the feed's freshness marker shown as display text.
**Processing**: dedupe by URL; each row keeps title (translated/summarized to Traditional Chinese by inference, with the original source name + verbatim URL), category （聯準會/通膨數據/美元利率/地緣政治/央行儲備/ETF資金/COT持倉/其他）, impact direction （利多/利空/中性） + strength, one-paragraph summary, impact note, and a 事實/預期/推論 label. Inference may only use snippet content — no invented figures.

### Subtle-change signals （細微變化）
**Delivered by**: refreshNews action → targeted ctx.tool.web_search queries (Fed officials wording shift, central bank gold reserves monthly change, GLD holdings flows consecutive days, COT gold positioning change, breakeven inflation expectations, dollar index / Treasury yield small move, geopolitical tone)
**Checked with**: same web_search probe channel as above (verified working); queries run at refresh time.
**Processing**: distilled into separate rows with kind=subtle and three required fields — 變化是什麼 (whatChanged), 跟上一次比 (vsBefore), 可能影響 (impactNote). If a search yields no verifiable comparison, the row is dropped rather than padded.

## Long-term data behavior
- **Refresh policy**: read action serves the latest cached snapshot from ctx.db and reports its as-of; page refreshes when the snapshot is older than ~30 minutes or via the manual refresh button; a scheduled refresh runs daily around 08:00 Taiwan time (cron trigger from the build request). Failed refreshes keep stored rows and record the error per source.
- **Growth**: news rows pruned to the newest ~60 per kind (major / subtle); market snapshots keep only the latest per instrument plus the 30-day chart series.
- **Ordering**: news newest first by source freshness then rank; subtle changes newest first.
- **Time semantics**: all timestamps rendered in Asia/Taipei (UTC+8); quote as-of times come from the sources themselves.

## Rejected approaches
- **Tried**: ctx.tool.finance_ticker with `GC=F`, `DXY`, `GOLD`
  **Why rejected**: `GC=F` fails the tool's symbol validation; DXY and GOLD resolve to `none`. Gold spot comes from gold-api.com, futures history from Yahoo's chart API, and DXY/yields are shown through the UUP/TLT ETF proxies, clearly labeled.
- **Tried**: presenting web_search `published_at` as an authoritative publish time
  **Why rejected**: the field is documented as a URL-derived hint; the UI shows source freshness text and the snapshot's own fetch time instead.
