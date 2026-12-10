import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshStatusLine, SafeAreaTopScrim } from "@hatch/space-sdk/client";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, type ApiResponse } from "./api";

type Dashboard = ApiResponse<typeof api, "getDashboard">;
type Quote = Dashboard["quotes"][number];
type Article = Dashboard["headlines"][number];

const STALE_MS = 30 * 60 * 1000;

export function App() {
  const queryClient = useQueryClient();
  const dashboard = useQuery({ queryKey: ["dashboard"], queryFn: () => api.getDashboard({}) });
  const refresh = useMutation({
    mutationFn: () => api.refreshFeed({}),
    onError: () => {},
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
  });
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;

  const data = dashboard.data;
  // First open (or a stale snapshot): refresh once in the background; the
  // stored snapshot stays on screen while it runs.
  useEffect(() => {
    if (!data) return;
    const asOf = data.status.asOf ? new Date(data.status.asOf).getTime() : 0;
    if (!data.status.running && Date.now() - asOf > STALE_MS) {
      refreshRef.current.mutate();
    }
  }, [data]);

  const [category, setCategory] = useState<string>("全部");
  const spot = data?.quotes.find((q) => q.key === "spot");
  const futures = data?.quotes.find((q) => q.key === "futures");
  const drivers = (data?.quotes ?? []).filter((q) => ["GLD", "UUP", "TLT"].includes(q.key));
  const categories = useMemo(
    () => ["全部", ...Array.from(new Set((data?.headlines ?? []).map((a) => a.category)))],
    [data],
  );
  const headlines = (data?.headlines ?? []).filter((a) => category === "全部" || a.category === category);
  const topHeadline = data?.headlines[0];
  // Signals whose source gave no previous-period comparison are segregated
  // to the end of the radar and badged in the card; they are not presented
  // as complete subtle-change entries.
  const subtles = [...(data?.subtles ?? [])].sort(
    (a, b) => Number(lacksComparison(a)) - Number(lacksComparison(b)),
  );

  return (
    <div className="min-h-screen bg-[var(--bg)] text-[var(--text)]">
      <SafeAreaTopScrim backgroundColor="var(--bg)" />
      <main className="mx-auto w-full max-w-3xl px-4 pb-10">
        {/* ── Hero: live gold price ─────────────────────────────── */}
        <section className="pt-5">
          <div className="flex items-start justify-between gap-3">
            <p className="text-sm text-[var(--dim)]">XAU 現貨 · USD / 盎司</p>
            <button
              type="button"
              onClick={() => refresh.mutate()}
              disabled={refresh.isPending}
              className="rounded-full border border-[var(--border)] px-4 text-sm font-medium disabled:opacity-50"
            >
              {refresh.isPending ? "更新中…" : "更新情報"}
            </button>
          </div>
          {spot?.price != null ? (
            <p className="font-display mt-1 text-5xl font-black tracking-tight text-[var(--gold)]">
              {fmtPrice(spot.price)}
            </p>
          ) : (
            <p className="font-display mt-1 text-5xl font-black tracking-tight text-[var(--dim)]">—</p>
          )}
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            {futures?.changePercent != null && (
              <span style={{ color: futures.changePercent >= 0 ? "var(--up)" : "var(--down)" }} className="font-semibold">
                期貨今日 {futures.changePercent >= 0 ? "▲" : "▼"} {Math.abs(futures.changePercent).toFixed(2)}%
                {futures.change != null && `（${futures.change >= 0 ? "+" : ""}${fmtPrice(futures.change)}）`}
              </span>
            )}
            {futures?.high != null && futures?.low != null && (
              <span className="text-[var(--dim)]">
                日高 {fmtPrice(futures.high)} · 日低 {fmtPrice(futures.low)}
              </span>
            )}
            {spot?.asOf && <span className="text-[var(--dim)]">報價時間 {fmtTime(spot.asOf)}（台北時間）</span>}
          </div>
          <RefreshStatusLine
            status={data?.status}
            mutation={refresh}
            locale="zh-TW"
            text={{
              refreshing: "正在更新金價與新聞…",
              updated: "已更新",
              lastUpdated: "上次更新",
              failed: "更新失敗，顯示上次的資料",
              slow: "更新比平常久，仍在進行…",
            }}
            className="mt-1 text-xs text-[var(--dim)]"
          />
          {data && data.chart.length > 1 && (
            <div className="mt-3 h-44 w-full" aria-label="COMEX 黃金期貨近三個月日線走勢">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.chart} margin={{ top: 6, right: 4, bottom: 0, left: 4 }}>
                  <CartesianGrid stroke="var(--border)" strokeDasharray="2 4" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tick={{ fontSize: 11, fill: "var(--dim)" }}
                    tickFormatter={(d: string) => d.slice(5)}
                    minTickGap={40}
                    axisLine={{ stroke: "var(--border)" }}
                    tickLine={false}
                  />
                  <YAxis
                    domain={["dataMin - 40", "dataMax + 40"]}
                    tick={{ fontSize: 11, fill: "var(--dim)" }}
                    tickFormatter={(v: number) => v.toLocaleString("en-US")}
                    width={52}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    formatter={(value) => [fmtPrice(Number(value)), "GC=F 收盤"]}
                    labelFormatter={(d) => String(d)}
                    contentStyle={{ background: "var(--surface)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 13 }}
                  />
                  <Line type="monotone" dataKey="close" stroke="var(--gold)" strokeWidth={2} dot={false} />
                </LineChart>
              </ResponsiveContainer>
              <p className="mt-1 text-xs text-[var(--dim)]">COMEX 黃金期貨（GC=F）近三個月日收盤</p>
            </div>
          )}
          {topHeadline && (
            <p className="font-display mt-4 border-l-2 border-[var(--gold)] pl-3 text-lg font-bold leading-snug">
              {topHeadline.title}
            </p>
          )}
        </section>

        {/* ── Drivers ───────────────────────────────────────────── */}
        {drivers.length > 0 && (
          <section className="mt-6 grid grid-cols-3 gap-3 border-y border-[var(--border)] py-4">
            {drivers.map((q) => (
              <DriverCell key={q.key} quote={q} />
            ))}
          </section>
        )}

        {/* ── Headlines ─────────────────────────────────────────── */}
        <section className="mt-8">
          <h2 className="font-display text-2xl font-bold">影響金價的新聞</h2>
          {categories.length > 1 && (
            <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="依分類篩選新聞">
              {categories.map((c) => (
                <button
                  key={c}
                  type="button"
                  onClick={() => setCategory(c)}
                  aria-pressed={category === c}
                  className={`rounded-full px-3 text-sm ${
                    category === c
                      ? "bg-[var(--accent)] font-semibold text-[var(--on-accent)]"
                      : "border border-[var(--border)] text-[var(--dim)]"
                  }`}
                >
                  {c}
                </button>
              ))}
            </div>
          )}
          {dashboard.isPending && <p className="mt-6 text-[var(--dim)]">載入中…</p>}
          {data && headlines.length === 0 && (
            <p className="mt-6 text-[var(--dim)]">
              {refresh.isPending ? "正在抓取最新新聞，請稍候…" : "目前沒有這個分類的新聞。按「更新情報」再抓一次。"}
            </p>
          )}
          <div className="mt-2 divide-y divide-[var(--border)]">
            {headlines.map((a) => (
              <HeadlineRow key={a.id} article={a} />
            ))}
          </div>
        </section>

        {/* ── Subtle changes ────────────────────────────────────── */}
        <section className="mt-10">
          <h2 className="font-display text-2xl font-bold">細微變化雷達</h2>
          <p className="mt-1 text-sm text-[var(--dim)]">
            不是大標題，而是趨勢悄悄轉向的小訊號：措辭、儲備、資金流與持倉的邊際變化。
          </p>
          {data && data.subtles.length === 0 && (
            <p className="mt-6 text-[var(--dim)]">
              {refresh.isPending ? "正在追蹤細微變化，請稍候…" : "目前還沒有抓到細微變化訊號。按「更新情報」再抓一次。"}
            </p>
          )}
          <div className="mt-3 space-y-3">
            {subtles.map((a) => (
              <SubtleCard key={a.id} article={a} />
            ))}
          </div>
        </section>

        <footer className="mt-10 border-t border-[var(--border)] pt-4 text-xs leading-relaxed text-[var(--dim)]">
          價格來源：gold-api.com（現貨）、Yahoo Finance（COMEX 期貨）、GLD / UUP / TLT 為 ETF 代理報價，UUP
          代表美元方向、TLT 代表長天期美債方向，不是 DXY 與殖利率本身。新聞摘要由 AI 依來源原文整理，重要決策請回原文確認。
        </footer>
      </main>
    </div>
  );
}

function DriverCell({ quote }: { quote: Quote }) {
  const pct = quote.changePercent;
  return (
    <div>
      <p className="text-xs text-[var(--dim)]">{quote.name}</p>
      <p className="font-display mt-0.5 text-xl font-bold">{quote.price != null ? fmtPrice(quote.price) : "—"}</p>
      {pct != null && (
        <p className="text-sm font-medium" style={{ color: pct >= 0 ? "var(--up)" : "var(--down)" }}>
          {pct >= 0 ? "▲" : "▼"} {Math.abs(pct).toFixed(2)}%
        </p>
      )}
      {quote.asOf && <p className="mt-0.5 text-xs text-[var(--dim)]">報價 {fmtTime(quote.asOf)}</p>}
    </div>
  );
}

function ImpactChip({ impact, strength }: { impact: Article["impact"]; strength?: number }) {
  const label = impact === "bullish" ? "利多" : impact === "bearish" ? "利空" : "中性";
  const color = impact === "bullish" ? "var(--up)" : impact === "bearish" ? "var(--down)" : "var(--dim)";
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold"
      style={{ color, border: `1px solid ${color}` }}
    >
      {label}
      {strength != null && strength > 1 && <span aria-label={`強度 ${strength}`}>{"●".repeat(strength - 1)}</span>}
    </span>
  );
}

const NATURE_LABEL: Record<Article["nature"], string> = {
  fact: "已確認事實",
  expectation: "市場預期",
  inference: "分析推論",
};

function SourceLine({ article }: { article: Article }) {
  return (
    <p className="mt-2 text-xs text-[var(--dim)]">
      <a
        href={article.sourceUrl}
        target="_blank"
        rel="noreferrer"
        className="font-medium text-[var(--gold)] underline decoration-dotted underline-offset-2"
      >
        {article.sourceName}
      </a>
      {article.freshness && <span> · {article.freshness}</span>}
      <span> · {NATURE_LABEL[article.nature]}</span>
    </p>
  );
}

function HeadlineRow({ article }: { article: Article }) {
  return (
    <article className="py-4">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium text-[var(--dim)]">{article.category}</span>
        <ImpactChip impact={article.impact} strength={article.strength} />
      </div>
      <h3 className="font-display mt-1.5 text-lg font-bold leading-snug">{article.title}</h3>
      <p className="mt-1 text-sm leading-relaxed">{article.summary}</p>
      {article.impactNote && (
        <p className="mt-1.5 text-sm leading-relaxed text-[var(--dim)]">
          <span className="font-semibold text-[var(--text)]">對金價：</span>
          {article.impactNote}
        </p>
      )}
      <SourceLine article={article} />
    </article>
  );
}

function lacksComparison(article: Article): boolean {
  return !article.vsBefore || article.vsBefore.includes("未提供");
}

function SubtleCard({ article }: { article: Article }) {
  const lacking = lacksComparison(article);
  return (
    <article className="rounded-[var(--radius)] border border-dashed border-[var(--border)] bg-[var(--surface)] p-4">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium text-[var(--dim)]">{article.category}</span>
        <ImpactChip impact={article.impact} />
        {lacking && (
          <span className="rounded-full border border-[var(--border)] px-2 py-0.5 text-xs text-[var(--dim)]">
            對照資料不足
          </span>
        )}
      </div>
      <h3 className="font-display mt-1.5 text-base font-bold leading-snug">{article.title}</h3>
      <dl className="mt-2 space-y-1.5 text-sm leading-relaxed">
        {article.whatChanged && (
          <div>
            <dt className="inline font-semibold">變化：</dt>
            <dd className="inline">{article.whatChanged}</dd>
          </div>
        )}
        {article.vsBefore && !lacking && (
          <div>
            <dt className="inline font-semibold">對比上次：</dt>
            <dd className="inline">{article.vsBefore}</dd>
          </div>
        )}
        {article.impactNote && (
          <div>
            <dt className="inline font-semibold">可能影響：</dt>
            <dd className="inline">{article.impactNote}</dd>
          </div>
        )}
      </dl>
      <SourceLine article={article} />
    </article>
  );
}

function fmtPrice(value: number): string {
  return value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function fmtTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return new Intl.DateTimeFormat("zh-TW", {
    timeZone: "Asia/Taipei",
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(d);
}
