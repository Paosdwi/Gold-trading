// Actions for the gold-price news site.
//
// Data flow: `refreshFeed` is the only writer. It pulls the XAU spot price
// (gold-api.com), COMEX GC=F history (Yahoo chart API), driver quotes
// (GLD / UUP / TLT via finance_ticker) and gold-moving news
// (ctx.tool.web_search), distills the news into typed Traditional Chinese
// rows with ctx.inference, and saves everything through `refreshData` —
// so a failed or empty fetch keeps the stored rows and records why.
// `getDashboard` only reads the stored snapshot plus the refresh status.
//
// Article source URLs are always copied verbatim from the search result a
// row was distilled from (the model returns a sourceIndex, never a URL).

import {
defineAction,
refreshData,
refreshStatus,
refreshStatusSchema,
z,
type ActionsModule,
type Ctx,
} from "@hatch/space-sdk";
import { asc, desc } from "drizzle-orm";
import type { BatchItem } from "drizzle-orm/batch";
import * as schema from "./schema";

const FEED_REFRESH = "feed";

const quoteOut = z.object({
  key: z.string(),
  name: z.string(),
  price: z.number().nullable(),
  change: z.number().nullable(),
  changePercent: z.number().nullable(),
  high: z.number().nullable(),
  low: z.number().nullable(),
  asOf: z.string().nullable(),
});

const articleOut = z.object({
  id: z.number(),
  kind: z.enum(["headline", "subtle"]),
  title: z.string(),
  summary: z.string(),
  category: z.string(),
  impact: z.enum(["bullish", "bearish", "neutral"]),
  strength: z.number(),
  nature: z.enum(["fact", "expectation", "inference"]),
  impactNote: z.string(),
  whatChanged: z.string().nullable(),
  vsBefore: z.string().nullable(),
  sourceName: z.string(),
  sourceUrl: z.string(),
  freshness: z.string().nullable(),
});

export const Actions = {
  getDashboard: defineAction({
    description:
      "Reads the stored gold dashboard: latest XAU spot and driver quotes, the GC=F daily chart series, major gold-moving headlines, subtle-change signals, and the feed refresh status.",
    request: z.object({}),
    response: z.object({
      quotes: z.array(quoteOut),
      chart: z.array(z.object({ date: z.string(), close: z.number() })),
      headlines: z.array(articleOut),
      subtles: z.array(articleOut),
      status: refreshStatusSchema,
    }),
    async handler(ctx) {
      const db = ctx.db<typeof schema>();
      const quoteRows = await db.select().from(schema.quotes).orderBy(asc(schema.quotes.id));
      const chartRows = await db.select().from(schema.chartPoints).orderBy(asc(schema.chartPoints.id));
      const articleRows = await db
        .select()
        .from(schema.articles)
        .orderBy(desc(schema.articles.id))
        .limit(80);
      const toOut = (row: (typeof articleRows)[number]): z.infer<typeof articleOut> => ({
        id: row.id,
        kind: row.kind,
        title: row.title,
        summary: row.summary,
        category: row.category,
        impact: row.impact,
        strength: row.strength,
        nature: row.nature,
        impactNote: row.impactNote,
        whatChanged: row.whatChanged,
        vsBefore: row.vsBefore,
        sourceName: row.sourceName,
        sourceUrl: row.sourceUrl,
        freshness: row.freshness,
      });
      return {
        quotes: quoteRows.map((row) => ({
          key: row.key,
          name: row.name,
          price: row.price,
          change: row.change,
          changePercent: row.changePercent,
          high: row.high,
          low: row.low,
          asOf: row.asOf,
        })),
        chart: chartRows.map((row) => ({ date: row.date, close: row.close })),
        headlines: articleRows.filter((r) => r.kind === "headline").map(toOut),
        subtles: articleRows.filter((r) => r.kind === "subtle").map(toOut),
        status: await refreshStatus(ctx, FEED_REFRESH),
      };
    },
  }),

  refreshFeed: defineAction({
    description:
      "Refreshes the whole gold feed: spot and futures prices, driver quotes, major gold-moving headlines and subtle-change signals. Stored data is kept when a source fails.",
    request: z.object({}),
    response: z.object({ status: refreshStatusSchema }),
    async handler(ctx) {
      const status = await runFeedRefresh(ctx);
      ctx.invalidateQueries();
      return { status };
    },
  }),
} satisfies ActionsModule;

// ---------------------------------------------------------------------------
// Refresh pipeline
// ---------------------------------------------------------------------------

type QuoteInput = z.infer<typeof quoteOut>;
type ArticleInput = Omit<z.infer<typeof articleOut>, "id">;
type FeedData = {
  quotes: QuoteInput[];
  chart: { date: string; close: number }[];
  articles: ArticleInput[];
};

function runFeedRefresh(ctx: Ctx) {
  const db = ctx.db<typeof schema>();
  return refreshData(ctx, FEED_REFRESH, {
    label: "gold feed",
    timeoutMs: 280_000,
    fetch: (signal) => fetchFeed(ctx, signal),
    save: async (data) => {
      const statements: BatchItem<"sqlite">[] = [];
      if (data.quotes.length) {
        statements.push(db.delete(schema.quotes));
        statements.push(db.insert(schema.quotes).values(data.quotes));
      }
      if (data.chart.length) {
        statements.push(db.delete(schema.chartPoints));
        statements.push(db.insert(schema.chartPoints).values(data.chart));
      }
      if (data.articles.length) {
        statements.push(db.delete(schema.articles));
        statements.push(db.insert(schema.articles).values(data.articles));
      }
      const [first, ...rest] = statements;
      if (first) await db.batch([first, ...rest]);
    },
  });
}

async function fetchFeed(ctx: Ctx, signal: AbortSignal): Promise<FeedData> {
  const [market, headlines, subtles] = await Promise.all([
    fetchQuotes(ctx, signal).catch(() => ({ quotes: [] as QuoteInput[], chart: [] as { date: string; close: number }[] })),
    distillHeadlines(ctx).catch(() => [] as ArticleInput[]),
    distillSubtles(ctx).catch(() => [] as ArticleInput[]),
  ]);
  return {
    quotes: market.quotes,
    chart: market.chart,
    articles: [...headlines, ...subtles],
  };
}

// --- Prices -----------------------------------------------------------------

async function fetchQuotes(
  ctx: Ctx,
  signal: AbortSignal,
): Promise<{ quotes: QuoteInput[]; chart: { date: string; close: number }[] }> {
  const quotes: QuoteInput[] = [];
  let chart: { date: string; close: number }[] = [];

  const [spot, futures, drivers] = await Promise.all([
    fetch("https://api.gold-api.com/price/XAU", { signal })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null),
    fetch("https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=3mo&interval=1d", {
      signal,
      headers: { "User-Agent": "Mozilla/5.0" },
    })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null),
    Promise.all(
      ["GLD", "UUP", "TLT"].map((symbol) =>
        ctx.tool
          .finance_ticker(symbol, {})
          .then((r) => r.content.instrument)
          .catch(() => null),
      ),
    ),
  ]);

  const spotData = spot as { price?: number; updatedAt?: string } | null;
  if (spotData?.price != null) {
    quotes.push({
      key: "spot",
      name: "XAU 現貨",
      price: spotData.price,
      change: null,
      changePercent: null,
      high: null,
      low: null,
      asOf: spotData.updatedAt ?? null,
    });
  }

  const result = (futures as { chart?: { result?: unknown[] } } | null)?.chart?.result?.[0] as
    | {
        meta?: {
          regularMarketPrice?: number;
          regularMarketDayHigh?: number;
          regularMarketDayLow?: number;
          chartPreviousClose?: number;
          regularMarketChangePercent?: number;
        };
        timestamp?: number[];
        indicators?: { quote?: { close?: (number | null)[] }[] };
      }
    | undefined;
  const meta = result?.meta;
  const price = meta?.regularMarketPrice;
  if (result && meta && price != null) {
    chart = (result.timestamp ?? [])
      .map((ts, i) => ({
        date: new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York" }).format(new Date(ts * 1000)),
        close: result.indicators?.quote?.[0]?.close?.[i] ?? null,
      }))
      .filter((p): p is { date: string; close: number } => p.close != null);
    // Day change is measured against the previous daily close in the series
    // (meta.chartPreviousClose is the close before the whole 3-month window).
    const prev = chart.length >= 2 ? chart[chart.length - 2]?.close ?? null : meta.chartPreviousClose ?? null;
    quotes.push({
      key: "futures",
      name: "COMEX 黃金期貨 GC=F",
      price,
      change: prev != null ? price - prev : null,
      changePercent: meta.regularMarketChangePercent ?? (prev ? ((price - prev) / prev) * 100 : null),
      high: meta.regularMarketDayHigh ?? null,
      low: meta.regularMarketDayLow ?? null,
      asOf: null,
    });
  }

  const driverNames: Record<string, string> = {
    GLD: "GLD 黃金 ETF",
    UUP: "UUP 美元指數代理",
    TLT: "TLT 長天期美債代理",
  };
  ["GLD", "UUP", "TLT"].forEach((symbol, i) => {
    const inst = drivers[i];
    if (inst?.price != null) {
      quotes.push({
        key: symbol,
        name: driverNames[symbol] ?? symbol,
        price: inst.price,
        change: inst.change ?? null,
        changePercent: inst.change_percent ?? null,
        high: inst.high ?? null,
        low: inst.low ?? null,
        asOf: inst.as_of ?? null,
      });
    }
  });

  return { quotes, chart };
}

// --- News search --------------------------------------------------------------

type SearchHit = {
  title: string;
  url: string;
  source: string;
  snippet: string;
  freshness: string | null;
};

async function searchHits(ctx: Ctx, queries: string[], cap: number): Promise<SearchHit[]> {
  const results = await Promise.all(
    queries.map((q) => ctx.tool.web_search(q).then((r) => r.content.results).catch(() => [])),
  );
  const seen = new Set<string>();
  const hits: SearchHit[] = [];
  for (const list of results) {
    for (const item of list) {
      if (!item.url || seen.has(item.url)) continue;
      seen.add(item.url);
      hits.push({
        title: item.title,
        url: item.url,
        source: item.source ?? item.url,
        snippet: cleanSnippet(item.snippet ?? ""),
        freshness: item.last_updated_raw ?? null,
      });
      if (hits.length >= cap) return hits;
    }
  }
  return hits;
}

// Search snippets arrive with crawler chrome ("Last Updated: … Last Crawl: …")
// and markdown noise; strip it so neither the model nor the fallback rows
// ever show it.
function cleanSnippet(raw: string): string {
  return raw
    .replace(/^Last Updated:[^\n]*\n?/i, "")
    .replace(/^Last Crawl:[^\n]*\n?/i, "")
    .replace(/\*{2,}/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 500);
}

// One retry: a single distillation failure (validation or timeout) should
// not drop the whole section to raw fallback rows.
async function distill<T>(run: () => Promise<T>): Promise<T> {
  try {
    return await run();
  } catch {
    return await run();
  }
}

function hitsPrompt(hits: SearchHit[]): string {
  return hits
    .map((h, i) => `[${i}] 來源：${h.source}\n標題：${h.title}\n摘要：${h.snippet}`)
    .join("\n\n");
}

// --- Headlines ----------------------------------------------------------------

const HEADLINE_CATEGORIES = [
  "聯準會與利率",
  "通膨與經濟數據",
  "美元與殖利率",
  "地緣政治",
  "央行儲備",
  "ETF 資金流",
  "COT 持倉",
  "其他",
] as const;

const headlineSchema = z.object({
  articles: z
    .array(
      z.object({
        sourceIndex: z.number().int(),
        title: z.string(),
        summary: z.string(),
        category: z.enum(HEADLINE_CATEGORIES),
        impact: z.enum(["bullish", "bearish", "neutral"]),
        strength: z.number().int().min(1).max(3),
        nature: z.enum(["fact", "expectation", "inference"]),
        impactNote: z.string(),
      }),
    )
    .max(12),
});

async function distillHeadlines(ctx: Ctx): Promise<ArticleInput[]> {
  const hits = await searchHits(
    ctx,
    [
      "gold price news today Federal Reserve interest rate decision impact",
      "gold price CPI inflation data nonfarm payrolls impact",
      "gold price geopolitics safe haven central bank buying news",
      "gold ETF flows COT positioning dollar treasury yields gold news",
    ],
    18,
  );
  if (!hits.length) return [];
  try {
    const out = await distill(() =>
      ctx.inference.complete(
        `你是一位黃金（XAUUSD）市場情報編輯。以下編號的新聞搜尋結果是今天與黃金價格相關的報導。請挑出真正會影響金價的項目（最多 10 則），用繁體中文整理：\n` +
        `- title：繁體中文標題，忠實原意，不要誇大\n` +
        `- summary：2-3 句繁體中文摘要，只用原文有寫的內容與數字，禁止捏造\n` +
        `- category：從給定分類選一個\n` +
        `- impact：這則消息對金價的方向（bullish 利多 / bearish 利空 / neutral 中性）\n` +
        `- strength：影響強度 1（弱）到 3（強）\n` +
        `- nature：fact（已確認事實）/ expectation（市場預期）/ inference（分析推論）\n` +
        `- impactNote：一句話說明可能如何影響金價，以及什麼情況會反向\n` +
        `- sourceIndex：這則內容依據的搜尋結果編號\n\n` +
          hitsPrompt(hits),
        { schema: headlineSchema, timeout_secs: 120 },
      ),
    );
    return out.articles.flatMap((a) => {
      const hit = hits[a.sourceIndex];
      if (!hit) return [];
      return [
        {
          kind: "headline" as const,
          title: a.title,
          summary: a.summary,
          category: a.category,
          impact: a.impact,
          strength: a.strength,
          nature: a.nature,
          impactNote: a.impactNote,
          whatChanged: null,
          vsBefore: null,
          sourceName: hit.source,
          sourceUrl: hit.url,
          freshness: hit.freshness,
        },
      ];
    });
  } catch {
    return fallbackRows(hits, "headline");
  }
}

// --- Subtle changes （細微變化） ------------------------------------------------

const SUBTLE_CATEGORIES = [
  "Fed 措辭",
  "央行儲備",
  "ETF 資金流",
  "COT 持倉",
  "美元與殖利率",
  "地緣政治語氣",
  "通膨預期",
  "其他",
] as const;

const subtleSchema = z.object({
  signals: z
    .array(
      z.object({
        sourceIndex: z.number().int(),
        title: z.string(),
        category: z.enum(SUBTLE_CATEGORIES),
        whatChanged: z.string(),
        vsBefore: z.string(),
        impactNote: z.string(),
        impact: z.enum(["bullish", "bearish", "neutral"]),
      }),
    )
    .max(10),
});

async function distillSubtles(ctx: Ctx): Promise<ArticleInput[]> {
  const hits = await searchHits(
    ctx,
    [
      "Fed officials speech wording shift rate outlook gold",
      "central bank gold reserves monthly change tonnes buying",
      "gold ETF GLD holdings inflows outflows streak days",
      "CFTC COT gold futures net long positioning change",
      "inflation expectations breakeven rate dollar index treasury yield move",
    ],
    18,
  );
  if (!hits.length) return [];
  try {
    const out = await distill(() =>
      ctx.inference.complete(
        `你是一位黃金（XAUUSD）市場情報編輯，專門捕捉「細微變化」——不是大標題事件，而是能看出趨勢正在悄悄轉向的小訊號。以下編號的新聞搜尋結果涵蓋：Fed 官員措辭、央行黃金儲備、黃金 ETF 資金流、COT 持倉、美元指數與美債殖利率、通膨預期、地緣政治語氣。請挑出有具體變化可述的項目（最多 8 則），用繁體中文整理：\n` +
          `- title：繁體中文短標題，點出變化本身\n` +
          `- category：從給定分類選一個\n` +
          `- whatChanged：變化是什麼，寫出原文有的具體數字或措辭，禁止捏造\n` +
          `- vsBefore：跟上一次（上週／上月／前次發言）比差在哪；原文沒有對照資訊就寫「來源未提供前次對照」\n` +
          `- impactNote：一句話說明這個細微變化可能對金價的含意，以及為何值得追蹤\n` +
          `- impact：傾向方向（bullish 利多 / bearish 利空 / neutral 中性）\n` +
          `- sourceIndex：依據的搜尋結果編號\n\n` +
          hitsPrompt(hits),
        { schema: subtleSchema, timeout_secs: 120 },
      ),
    );
    return out.signals.flatMap((s) => {
      const hit = hits[s.sourceIndex];
      if (!hit) return [];
      return [
        {
          kind: "subtle" as const,
          title: s.title,
          summary: s.whatChanged,
          category: s.category,
          impact: s.impact,
          strength: 1,
          nature: "inference" as const,
          impactNote: s.impactNote,
          whatChanged: s.whatChanged,
          vsBefore: s.vsBefore,
          sourceName: hit.source,
          sourceUrl: hit.url,
          freshness: hit.freshness,
        },
      ];
    });
  } catch {
    return fallbackRows(hits, "subtle");
  }
}

// When distillation is unavailable, keep the real search results as-is
// (original headline + snippet) instead of inventing analysis.
function fallbackRows(hits: SearchHit[], kind: "headline" | "subtle"): ArticleInput[] {
  return hits.slice(0, kind === "headline" ? 10 : 8).map((hit) => ({
    kind,
    title: hit.title,
    summary: hit.snippet,
    category: "其他",
    impact: "neutral" as const,
    strength: 1,
    nature: "fact" as const,
    impactNote: "",
    whatChanged: kind === "subtle" ? hit.snippet : null,
    vsBefore: kind === "subtle" ? null : null,
    sourceName: hit.source,
    sourceUrl: hit.url,
    freshness: hit.freshness,
  }));
}
